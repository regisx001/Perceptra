# Perceptra — Backend Feature Map (presentation reference)

Flask app factory + blueprints + service layer. Everything below is under `src/`.

---

## 0. Architecture in one slide

```
src/app.py                       create_app(): registers blueprints, CORS, JWT, logging, SPA fallback
  ├── src/config.py              Config: JWT, storage paths, allowed extensions, max upload size
  ├── src/extensions.py          db (SQLAlchemy) · migrate · bcrypt · jwt  + sqlite PRAGMA hook
  │
  ├── src/routes/*.py            HTTP layer only: parse request → call service → jsonify
  │        ↕
  ├── src/services/*.py          business logic / orchestration
  │        ├── src/services/*_engine.py    pure algorithms (no DB)
  │        └── src/services/storage.py     fsspec file persistence
  │        ↕
  └── src/models/*.py            SQLAlchemy tables
```

Golden rule to say out loud: **routes do not touch the filesystem or compute features.**
Every route delegates to a service; heavy math lives in `*_engine.py`.

---

## 1. Authentication & accounts

| | |
|---|---|
| Route file | `src/routes/auth.py` |
| Model | `src/models/user.py` (`User`, bcrypt `set_password` / `check_password`) |
| Guard | `flask_jwt_extended` — `@jwt_required()` on every protected route |

Routes (`/api/v1/auth`):
- `POST /api/v1/auth/register`
- `POST /api/v1/auth/login`
- `POST /api/v1/auth/refresh`
- `GET  /api/v1/auth/me`

---

## 2. Upload (file ingestion) ← the entry point of the whole product

| | |
|---|---|
| Route file | `src/routes/images.py` → `upload_image()` |
| Service | `src/services/image_service.py` → `ImageService.upload_image()` |
| Storage | `src/services/storage.py` → `Storage.save()` / `generate_key()` |
| Model | `src/models/image.py` (`Image`) |
| Config | `MAX_CONTENT_LENGTH`, `ALLOWED_EXTENSIONS`, `STORAGE_BASE_PATH` in `src/config.py` |

Route: `POST /api/v1/images` (multipart, field `file` + optional `category_id`)

Pipeline inside `ImageService.upload_image()` — narrate these 4 steps:
1. `_verify_category_ownership()` — category must belong to the user (before any disk write)
2. `_validate_image_bytes()` — real format/dimensions/mime/checksum via Pillow → `ValidatedImageMetadata`
3. `Storage.save(directory="users/{user_id}")` — physical write, UUID key, atomic write
4. Insert `Image` row with `processing_status="pending"`, `source_type="upload"`; **compensating delete** of the file if the DB commit fails

On-disk layout (`STORAGE_BASE_PATH`, default `storage/`):
```
storage/users/<user_id>/<uuid>.<ext>       user uploads
storage/derived/<...>                      transformed derivatives
storage/datasets/<dataset>/<category>/...  bulk-ingested datasets (GHIM-10K)
```

---

## 3. Image library management

Routes file `src/routes/images.py`, service `src/services/image_service.py`, model `src/models/image.py`.

| Method | Path | Handler | Notes |
|---|---|---|---|
| POST | `/api/v1/images` | `upload_image` | section 2 |
| GET | `/api/v1/images` | `list_images` | filters: `category_id`, `uncategorized`, `favorites`, `source_type`, pagination |
| GET | `/api/v1/images/<image_id>` | `get_image` | metadata only |
| GET | `/api/v1/images/<image_id>/file` | `get_image_file` | streams bytes; `?download=true`, `?preview=true` (downscaled) |
| POST | `/api/v1/images/<image_id>/favorite` | `toggle_image_favorite` | `FavoriteImage` |
| PATCH | `/api/v1/images/<image_id>` | `update_image_category` | reassign category |
| POST | `/api/v1/images/bulk-assign` | `bulk_assign_category` | |
| DELETE | `/api/v1/images/<image_id>` | `delete_image` | DB row + stored file |
| POST | `/api/v1/images/bulk-delete` | `bulk_delete_images` | |
| POST | `/api/v1/images/<image_id>/transform-validate` | `transform_validate_route` | pure math check on width/height metadata |
| POST | `/api/v1/images/<image_id>/transform` | `transform_image_route` | creates a **child** `Image` (`source_type="derived"`, `parent_image_id`) |
| GET | `/api/v1/images/<image_id>/derivatives` | `list_derivatives_route` | |

Extra files for this block:
- `src/models/favorite.py` — `FavoriteImage`
- `src/services/transform_engine.py` — `TransformEngine` (`compute_output_dimensions`, `apply_transform`), `InvalidTransformParamsError`

---

## 4. Categories (folders for images)

| | |
|---|---|
| Route file | `src/routes/categories.py` |
| Model | `src/models/category.py` (`Category`, self-referencing parent for hierarchy) |

Routes (`/api/v1/categories`): `POST ""` · `GET ""` · `GET /<category_id>` · `PATCH /<category_id>` · `DELETE /<category_id>` — all JWT-protected, all scoped to the caller.

---

## 5. Descriptor / feature extraction ← "where the CV happens"

Three layers, say them in this order:

**5.1 HTTP layer** — `src/routes/descriptors.py` (uses Flask-RESTful `Api` on `descriptors_bp`)

| Method | Path | Resource class |
|---|---|---|
| POST | `/api/v1/descriptors/extract/<image_id>` | `SingleImageDescriptorResource` |
| POST | `/api/v1/descriptors/extract-batch` | `BatchDescriptorResource` (max 50 ids) |
| GET | `/api/v1/images/<image_id>/descriptors` | `ImageDescriptorViewResource` |

Note for the slide: this blueprint is registered with `url_prefix="/api/v1"` (not `/api/v1/descriptors`) because it serves both `/descriptors/...` and `/images/<id>/descriptors`.

**5.2 Orchestration** — `src/services/descriptor_service.py` → `DescriptorService`
- `get_image()` — ownership/access check
- `extract_for_image(image_id, user_id, feature_types, force)` — read bytes from `Storage`, call the engine, **upsert** into `image_features`; skips already-computed types unless `force=True`; sets `processing_status`
- `extract_batch()` — same over up to 50 images
- `get_descriptors()` — read back stored vectors + status

**5.3 Algorithms** — `src/services/descriptor_engine.py` → `DescriptorEngine` (stateless, no DB)

| Feature type | Method | Output |
|---|---|---|
| `color_histogram` | `extract_color_histogram` | 768-D L1-normalized HSV histogram |
| `color_moments` | `extract_color_moments` | mean/std/skewness per HSV channel |
| `dominant_colors` (+`_10`, `_20`) | `extract_dominant_colors` | MiniBatchKMeans clusters in RGB |
| `glcm` | `extract_glcm` | texture, 4 angles (0/45/90/135) |
| `lbp_histogram` | `extract_lbp_histogram` | 256-bin LBP (P=8, R=1) |

Also: `decode_image_rgb()` (EXIF-corrected decode, done **once**), `extract()` (single decode → all requested features), `SUPPORTED_FEATURE_TYPES`, `EXTRACTOR_VERSION = "1.0.0"`, errors `InvalidImageStreamError` / `UnsupportedFeatureTypeError`.

**5.4 Persistence** — `src/models/image_feature.py` → `ImageFeature`
Columns: `image_id`, `feature_type`, `extractor_version`, `feature_values` (JSON), `parameters` (JSON).
Unique constraint `(image_id, feature_type, extractor_version)` → idempotent re-extraction and versioned features.

---

## 6. Visual query / similarity search (the CBIR product)

| | |
|---|---|
| Route file | `src/routes/query.py` |
| Orchestration | `src/services/query_service.py` → `QueryService.search()` / `.feedback()` |
| Algorithms | `src/services/similarity_engine.py`, `src/services/relevance_feedback.py` |
| Models | `src/models/retrieval.py` (`RetrievalQuery`, `RetrievalIteration`, `RetrievalResult`, `RelevanceFeedback`) |

Routes (`/api/v1/query`):
- `GET  /api/v1/query/config` — public: available descriptors, metrics, defaults
- `POST /api/v1/query/search` — multipart `file` **or** JSON `image_id`; params `scope`, `category_id`, `top_k`, `metric`, `normalization`, `descriptors`, `weights`
- `POST /api/v1/query/feedback` — `session_id`, `relevant_ids`, `irrelevant_ids`, `iteration`

`QueryService.search()` steps (numbered comments exist in the file):
1. Resolve query features (on-the-fly extraction if the query image has no vectors yet)
2. Candidate filtering — scope (`dataset` / `upload` / `both`), category, exclude self
3. Bulk-fetch candidate feature vectors
4. `SimilarityEngine.aggregate_multi_feature_similarity()` per candidate, then rank
5. Persist `RetrievalQuery` + iteration 0 + `RetrievalResult` rows; query image saved to `queries/<user_id>/<query_id>.jpg`
6. Keep an in-memory session for fast feedback iterations

`SimilarityEngine`: `normalize_vector()` (none/l2/minmax/zscore), `compute_similarity()` (cosine/euclidean/manhattan), `aggregate_multi_feature_similarity()` (convex weights).

`FeatureRelevanceEstimator.estimate_weights()` (`relevance_feedback.py`) — Group 13 FRE: turns relevant/irrelevant judgments into new descriptor weights + refined query centroid.

---

## 7. Retrieval history & analytics

Route file `src/routes/analytics.py` (two blueprints in one file), models `src/models/retrieval.py`.

History — `/api/v1/retrieval-history`:
`GET ""` · `GET /<query_id>` · `GET /<query_id>/file` · `DELETE /<query_id>` · `GET /<query_id>/iterations` · `GET /<query_id>/iterations/<iteration_id>`

Analytics — `/api/v1/analytics`:
`GET /overview` · `GET /activity` · `GET /feedback` · `GET /descriptors` · `GET /performance`

---

## 8. Dataset ingestion (bulk, CLI — not HTTP)

| | |
|---|---|
| CLI | `src/cli.py` — `dataset ingest` / `dataset clear` / `dataset status`, `benchmark`, `db upgrade`, `db migrate`, `serve`, `dev` |
| Service | `src/services/dataset_service.py` → `DatasetIngestionService` (`scan_folder`, `ensure_categories`, `ingest_dataset`, `remove_dataset`), `IngestionStats` |

This is how `storage/datasets/GHIM-10K/*` got in: scan → categories → copy to storage → extract all descriptors → `processing_status="indexed"`.

---

## 9. Support & infrastructure files

| File | Role |
|---|---|
| `src/routes/__init__.py` | blueprint exports |
| `src/services/__init__.py` | service exports |
| `src/models/__init__.py` | model exports |
| `src/models/retrieval.py` | 4 retrieval/history/feedback tables (largest model file, 156 lines) |
| `migrations/versions/*` | Alembic history: users → categories/images/features → UUID ids → processing_status → retrieval history/feedback → favorites |
| `Dockerfile`, `docker-compose.yml`, `nginx/`, `docker-entrypoint.sh` | container: Flask behind Gunicorn behind Nginx |
| `tests/` | one file per feature: `test_images_api`, `test_descriptors`, `test_query_api`, `test_similarity`, `test_relevance_feedback`, `test_dominant_colors_clusters`, `test_adjustments`, `test_history_and_analytics`, `test_favorites_api`, `test_categories_api`, `test_storage`, `test_dataset_service` |

---

## 10. One-table cheat sheet: feature → file → route

| Feature | Route file | Service | Model | Base route |
|---|---|---|---|---|
| Auth | `routes/auth.py` | — (bcrypt inline) | `models/user.py` | `/api/v1/auth` |
| Upload | `routes/images.py` | `image_service.py` | `models/image.py` | `POST /api/v1/images` |
| Image library / transform | `routes/images.py` | `image_service.py`, `transform_engine.py` | `models/image.py`, `models/favorite.py` | `/api/v1/images` |
| Categories | `routes/categories.py` | — | `models/category.py` | `/api/v1/categories` |
| Feature extraction | `routes/descriptors.py` | `descriptor_service.py`, `descriptor_engine.py` | `models/image_feature.py` | `/api/v1/descriptors`, `/api/v1/images/<id>/descriptors` |
| Similarity search | `routes/query.py` | `query_service.py`, `similarity_engine.py` | `models/retrieval.py` | `/api/v1/query` |
| Relevance feedback (FRE) | `routes/query.py` | `relevance_feedback.py` | `models/retrieval.py` | `POST /api/v1/query/feedback` |
| History | `routes/analytics.py` | `storage.py` (file stream) | `models/retrieval.py` | `/api/v1/retrieval-history` |
| Analytics | `routes/analytics.py` | — (SQL aggregates) | `models/retrieval.py` | `/api/v1/analytics` |
| Dataset ingestion | `cli.py` | `dataset_service.py` | all | CLI |
| File storage | — | `storage.py` | — | underlying layer |

Non-API routes registered in `src/app.py`:
- `GET /api/v1/version`
- `GET /` → JSON status if no frontend build, else SPA (`FRONTEND_DIST_DIR`) with `/api/*` excluded from the catch-all.
