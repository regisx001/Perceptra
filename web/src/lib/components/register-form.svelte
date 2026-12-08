<script lang="ts">
	import { Button } from "#lib/components/ui/button/index.js";
	import {
		FieldGroup,
		Field,
		FieldLabel,
		FieldDescription,
	} from "#lib/components/ui/field/index.js";
	import { Input } from "#lib/components/ui/input/index.js";
	import { cn, type WithElementRef } from "#lib/utils.js";
	import * as m from "#lib/paraglide/messages.js";
	import { auth } from "#lib/auth.js";
	import { progress } from "#lib/progress.svelte.js";
	import { goto } from "$app/navigation";
	import CheckCircle2Icon from "@lucide/svelte/icons/check-circle-2";
	import Loader2Icon from "@lucide/svelte/icons/loader-2";
	import type { HTMLFormAttributes } from "svelte/elements";

	let {
		ref = $bindable(null),
		class: className,
		...restProps
	}: WithElementRef<HTMLFormAttributes> = $props();

	const id = $props.id();
	let email = $state("");
	let password = $state("");
	let confirmPassword = $state("");
	let isSubmitting = $state(false);
	let isSuccess = $state(false);
	let errorMessage = $state<string | null>(null);

	async function handleSubmit(e: SubmitEvent) {
		e.preventDefault();
		errorMessage = null;

		if (password !== confirmPassword) {
			errorMessage = "Passwords do not match.";
			return;
		}

		if (password.length < 6) {
			errorMessage = "Password must be at least 6 characters long.";
			return;
		}

		isSubmitting = true;
		progress.start();

		try {
			await auth.register(email, password);
			isSuccess = true;
			progress.done();
			// Brief delay to allow the user to see the success state
			setTimeout(async () => {
				await goto("/");
			}, 900);
		} catch (err: any) {
			progress.done();
			isSubmitting = false;
			errorMessage = err?.message || "Registration failed. Please try again.";
		}
	}
</script>

<form
	class={cn("flex w-full flex-col gap-6", className)}
	bind:this={ref}
	onsubmit={handleSubmit}
	{...restProps}
>
	<div class="flex flex-col items-center gap-1.5 text-center">
		<h1 class="text-2xl font-bold tracking-tight text-foreground sm:text-3xl">
			{m.auth_register_title()}
		</h1>
		<p class="text-sm text-balance text-muted-foreground leading-normal">
			{m.auth_register_subtitle()}
		</p>
	</div>

	{#if isSuccess}
		<div
			class="flex items-center justify-center gap-2.5 rounded-lg border border-emerald-500/30 bg-emerald-500/10 p-3.5 text-sm font-medium text-emerald-600 dark:text-emerald-400 animate-in fade-in zoom-in-95 duration-200"
		>
			<CheckCircle2Icon class="size-4 shrink-0 text-emerald-500" />
			<span>{m.auth_register_success()}</span>
		</div>
	{/if}

	{#if errorMessage}
		<div class="rounded-md bg-destructive/15 p-3 text-sm text-destructive border border-destructive/20 text-center font-medium animate-in fade-in duration-150">
			{errorMessage}
		</div>
	{/if}

	<FieldGroup>
		<Field>
			<FieldLabel for="reg-email-{id}">{m.auth_email_label()}</FieldLabel>
			<Input
				id="reg-email-{id}"
				type="email"
				autocomplete="email"
				placeholder={m.auth_email_placeholder()}
				bind:value={email}
				disabled={isSubmitting || isSuccess}
				required
			/>
		</Field>

		<Field>
			<FieldLabel for="reg-password-{id}">{m.auth_password_label()}</FieldLabel>
			<Input
				id="reg-password-{id}"
				type="password"
				autocomplete="new-password"
				bind:value={password}
				disabled={isSubmitting || isSuccess}
				required
			/>
		</Field>

		<Field>
			<FieldLabel for="reg-confirm-{id}">{m.auth_confirm_password_label()}</FieldLabel>
			<Input
				id="reg-confirm-{id}"
				type="password"
				autocomplete="new-password"
				bind:value={confirmPassword}
				disabled={isSubmitting || isSuccess}
				required
			/>
		</Field>

		<Button
			type="submit"
			class="w-full mt-1 gap-2"
			disabled={isSubmitting || isSuccess}
		>
			{#if isSubmitting}
				<Loader2Icon class="size-4 animate-spin" />
				<span>{m.auth_signup_button()}</span>
			{:else if isSuccess}
				<CheckCircle2Icon class="size-4" />
				<span>{m.auth_signup_button()}</span>
			{:else}
				{m.auth_signup_button()}
			{/if}
		</Button>

		<FieldDescription class="text-center pt-1 text-sm text-muted-foreground">
			{m.auth_has_account()}
			<a
				href="/login"
				class="font-medium text-foreground underline underline-offset-4 hover:text-primary transition-colors ms-1"
			>
				{m.auth_sign_in_link()}
			</a>
		</FieldDescription>
	</FieldGroup>
</form>
