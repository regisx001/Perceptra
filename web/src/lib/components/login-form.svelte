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
	let isSubmitting = $state(false);
	let isSuccess = $state(false);
	let errorMessage = $state<string | null>(null);

	async function handleSubmit(e: SubmitEvent) {
		e.preventDefault();
		errorMessage = null;
		isSubmitting = true;
		progress.start();

		try {
			await auth.login(email, password);
			isSuccess = true;
			progress.done();
			// Brief delay to allow the user to see the success state
			setTimeout(async () => {
				await goto("/");
			}, 900);
		} catch (err: any) {
			progress.done();
			isSubmitting = false;
			errorMessage = err?.message || "Failed to sign in. Please verify your credentials.";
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
			{m.auth_login_title()}
		</h1>
		<p class="text-sm text-balance text-muted-foreground leading-normal">
			{m.auth_login_subtitle()}
		</p>
	</div>

	{#if isSuccess}
		<div
			class="flex items-center justify-center gap-2.5 rounded-lg border border-emerald-500/30 bg-emerald-500/10 p-3.5 text-sm font-medium text-emerald-600 dark:text-emerald-400 animate-in fade-in zoom-in-95 duration-200"
		>
			<CheckCircle2Icon class="size-4 shrink-0 text-emerald-500" />
			<span>{m.auth_login_success()}</span>
		</div>
	{/if}

	{#if errorMessage}
		<div class="rounded-md bg-destructive/15 p-3 text-sm text-destructive border border-destructive/20 text-center font-medium animate-in fade-in duration-150">
			{errorMessage}
		</div>
	{/if}

	<FieldGroup>
		<Field>
			<FieldLabel for="email-{id}">{m.auth_email_label()}</FieldLabel>
			<Input
				id="email-{id}"
				type="email"
				autocomplete="email"
				placeholder={m.auth_email_placeholder()}
				bind:value={email}
				disabled={isSubmitting || isSuccess}
				required
			/>
		</Field>

		<Field>
			<div class="flex items-center justify-between">
				<FieldLabel for="password-{id}">{m.auth_password_label()}</FieldLabel>
				<a
					href="/forgot-password"
					class="text-xs text-muted-foreground underline-offset-4 hover:underline hover:text-foreground transition-colors"
				>
					{m.auth_forgot_password()}
				</a>
			</div>
			<Input
				id="password-{id}"
				type="password"
				autocomplete="current-password"
				bind:value={password}
				disabled={isSubmitting || isSuccess}
				required
			/>
		</Field>

		<Button
			type="submit"
			class={cn("w-full mt-1 transition-all duration-200", isSuccess && "bg-emerald-600 hover:bg-emerald-600 text-white")}
			disabled={isSubmitting || isSuccess}
		>
			{#if isSuccess}
				<CheckCircle2Icon class="size-4 animate-in zoom-in duration-200 me-2" />
				Success!
			{:else if isSubmitting}
				<Loader2Icon class="size-4 animate-spin me-2" />
				Signing in...
			{:else}
				{m.auth_signin_button()}
			{/if}
		</Button>

		<FieldDescription class="text-center pt-1 text-sm text-muted-foreground">
			{m.auth_no_account()}
			<a
				href="/register"
				class="font-medium text-foreground underline underline-offset-4 hover:text-primary transition-colors ms-1"
			>
				{m.auth_sign_up_link()}
			</a>
		</FieldDescription>
	</FieldGroup>
</form>
