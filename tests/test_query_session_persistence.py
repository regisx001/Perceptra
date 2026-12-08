"""
Tests that query sessions survive across Gunicorn workers and server restarts.

Sessions are rebuilt from the database (RetrievalQuery + RetrievalIteration +
ImageFeature/Image), so relevance feedback must work even when the request is
served by a different process than the one that ran the initial search.
"""
import io
import pytest
from PIL import Image as PILImage

from src.app import create_app
from src.extensions import db
from src.models.image import Image
from src.models.image_feature import ImageFeature
from src.models.user import User
from src.services.descriptor_engine import DescriptorEngine, EXTRACTOR_VERSION
from tests.conftest import TestConfig


def create_test_image_bytes(color=(255, 0, 0)) -> bytes:
    img = PILImage.new("RGB", (64, 64), color=color)
    buf = io.BytesIO()
    img.save(buf, format="JPEG")
    return buf.getvalue()


def make_file_config(db_path, storage_path):
    class FileConfig(TestConfig):
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{db_path}"
        STORAGE_BASE_PATH = str(storage_path)
    return FileConfig


def seed_candidates(app, n=3):
    """Seed candidate images with real extracted features. Returns list of ids."""
    colors = [(255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 0)]
    ids = []
    with app.app_context():
        for i in range(n):
            raw = create_test_image_bytes(colors[i % len(colors)])
            img = Image(
                id=f"cand-{i}",
                filename=f"cand_{i}.jpg",
                storage_key=f"test/cand_{i}.jpg",
                source_type="dataset",
                mime_type="image/jpeg",
                file_size=len(raw),
                width=64,
                height=64,
                checksum=f"chk-{i}",
            )
            db.session.add(img)
            ext = DescriptorEngine.extract(raw)
            for ft, (params, fvalues) in ext.items():
                db.session.add(ImageFeature(
                    image_id=img.id,
                    feature_type=ft,
                    extractor_version=EXTRACTOR_VERSION,
                    feature_values=fvalues,
                    parameters=params,
                ))
            ids.append(img.id)
        db.session.commit()
    return ids


def register_and_login(client, email="persist@example.com", password="password123"):
    res = client.post("/api/v1/auth/register", json={"email": email, "password": password})
    assert res.status_code == 201
    token = res.get_json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def run_search(client, headers, color=(240, 10, 10)):
    query_bytes = create_test_image_bytes(color)
    res = client.post(
        "/api/v1/query/search",
        headers=headers,
        data={
            "file": (io.BytesIO(query_bytes), "query.jpg"),
            "scope": "both",
            "top_k": 5,
            "metric": "cosine",
        },
        content_type="multipart/form-data",
    )
    assert res.status_code == 200
    data = res.get_json()
    assert data["success"] is True
    return data


def run_feedback(client, headers, session_id, relevant, irrelevant, iteration=1):
    return client.post(
        "/api/v1/query/feedback",
        headers=headers,
        json={
            "session_id": session_id,
            "relevant_ids": relevant,
            "irrelevant_ids": irrelevant,
            "iteration": iteration,
        },
    )


def test_feedback_works_without_in_memory_state(app, client, db_session):
    """Simulates a different Gunicorn worker: drop all session state between
    search and feedback. With DB-backed sessions this must still succeed."""
    headers = register_and_login(client)
    candidate_ids = seed_candidates(app, n=3)

    search_data = run_search(client, headers)
    session_id = search_data["session_id"]

    # Simulate worker switch: tear down the SQLAlchemy session so nothing
    # request-local survives into the feedback call.
    db.session.remove()

    fb_res = run_feedback(client, headers, session_id, [candidate_ids[0]], [candidate_ids[1]], iteration=1)
    assert fb_res.status_code == 200
    fb_data = fb_res.get_json()
    assert fb_data["success"] is True
    assert fb_data["iteration"] == 1
    assert len(fb_data["results"]) > 0


def test_session_survives_app_restart(tmp_path):
    """Simulates a full server restart: run the search on one app instance,
    then serve the feedback request from a brand-new app instance backed by
    the same on-disk database (same as a container restart with a volume)."""
    db_path = tmp_path / "perceptra.db"
    storage_path = tmp_path / "storage"
    config = make_file_config(db_path, storage_path)

    app1 = create_app(config_class=config)
    with app1.app_context():
        db.create_all()
    client1 = app1.test_client()
    headers = register_and_login(client1)
    candidate_ids = seed_candidates(app1, n=3)
    search_data = run_search(client1, headers)
    session_id = search_data["session_id"]

    # "Restart": new app instance, new in-memory everything, same DB file
    app2 = create_app(config_class=config)
    client2 = app2.test_client()

    fb_res = run_feedback(client2, headers, session_id, [candidate_ids[0]], [candidate_ids[1]], iteration=1)
    assert fb_res.status_code == 200
    fb_data = fb_res.get_json()
    assert fb_data["success"] is True
    assert fb_data["results"][0]["image_id"] == candidate_ids[0]

    with app2.app_context():
        db.session.remove()
        db.drop_all()


def test_feedback_unknown_session_returns_404(app, client):
    headers = register_and_login(client, email="nf@example.com")
    res = run_feedback(client, headers, "nonexistent-session-id", [], [], iteration=1)
    assert res.status_code == 404
    assert "expired or not found" in res.get_json()["error"]


def test_feedback_wrong_user_returns_403(app, client, db_session):
    headers_a = register_and_login(client, email="user_a@example.com")
    candidate_ids = seed_candidates(app, n=2)
    session_id = run_search(client, headers_a)["session_id"]

    headers_b = register_and_login(client, email="user_b@example.com")
    res = run_feedback(client, headers_b, session_id, [candidate_ids[0]], [], iteration=1)
    assert res.status_code == 403


def test_multiple_feedback_iterations_across_workers(app, client, db_session):
    """Each iteration must build on the previous one (weights/query vector),
    even with session state dropped between calls (different worker)."""
    headers = register_and_login(client, email="multi@example.com")
    candidate_ids = seed_candidates(app, n=3)
    session_id = run_search(client, headers)["session_id"]

    for i in (1, 2, 3):
        db.session.remove()  # simulate worker switch before every call
        res = run_feedback(client, headers, session_id, [candidate_ids[0]], [candidate_ids[1]], iteration=i)
        assert res.status_code == 200
        data = res.get_json()
        assert data["iteration"] == i
        assert data["results"][0]["image_id"] == candidate_ids[0]

    # All iterations must be persisted in the DB
    with app.app_context():
        from src.models.retrieval import RetrievalIteration
        iters = RetrievalIteration.query.filter_by(query_id=session_id).order_by(RetrievalIteration.iteration_number).all()
        assert [it.iteration_number for it in iters] == [0, 1, 2, 3]
