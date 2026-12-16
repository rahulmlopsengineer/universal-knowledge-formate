"use server";

import { redirect } from "next/navigation";
import { revalidatePath } from "next/cache";
import { getSupabaseConfig } from "@/lib/supabase/config";
import { createSupabaseServerClient } from "@/lib/supabase/server";

function field(data: FormData, key: string, max = 512, trim = true) {
  const value = data.get(key);
  return typeof value === "string" ? (trim ? value.trim() : value).slice(0, max) : "";
}

function safeNext(value: string) {
  return value.startsWith("/") && !value.startsWith("//") && !value.includes("\\") ? value : "/dashboard";
}

function requireConfigured() {
  if (!getSupabaseConfig()) redirect("/login?error=auth_not_configured");
}

export async function signIn(data: FormData) {
  requireConfigured();
  const email = field(data, "email", 320).toLowerCase();
  const password = field(data, "password", 512, false);
  const next = safeNext(field(data, "next", 512));
  if (!email || !password || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) redirect("/login?error=invalid");
  const supabase = await createSupabaseServerClient();
  const { error } = await supabase.auth.signInWithPassword({ email, password });
  if (error) redirect("/login?error=invalid");
  redirect(next);
}

export async function signUp(data: FormData) {
  requireConfigured();
  const email = field(data, "email", 320).toLowerCase();
  const password = field(data, "password", 512, false);
  const displayName = field(data, "display_name", 100);
  if (!email || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email) || password.length < 12) redirect("/register?error=validation");
  const supabase = await createSupabaseServerClient();
  const siteUrl = process.env.NEXT_PUBLIC_SITE_URL || "http://localhost:3000";
  const { data: result, error } = await supabase.auth.signUp({
    email,
    password,
    options: { emailRedirectTo: new URL("/auth/callback?next=/dashboard", siteUrl).toString(), data: { display_name: displayName } },
  });
  if (error) redirect("/register?error=signup");
  if (!result.session) redirect("/login?message=verify_email");
  redirect("/dashboard");
}

export async function signInWithGoogle() {
  requireConfigured();
  if (process.env.NEXT_PUBLIC_SUPABASE_GOOGLE_ENABLED !== "true") redirect("/login?error=google_disabled");
  const supabase = await createSupabaseServerClient();
  const siteUrl = process.env.NEXT_PUBLIC_SITE_URL || "http://localhost:3000";
  const { data, error } = await supabase.auth.signInWithOAuth({
    provider: "google",
    options: { redirectTo: new URL("/auth/callback?next=/dashboard", siteUrl).toString(), queryParams: { access_type: "offline", prompt: "consent" } },
  });
  if (error || !data.url) redirect("/login?error=oauth");
  redirect(data.url);
}

export async function requestPasswordReset(data: FormData) {
  requireConfigured();
  const email = field(data, "email", 320).toLowerCase();
  if (!email || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) redirect("/forgot-password?message=sent");
  const supabase = await createSupabaseServerClient();
  const siteUrl = process.env.NEXT_PUBLIC_SITE_URL || "http://localhost:3000";
  await supabase.auth.resetPasswordForEmail(email, { redirectTo: new URL("/auth/callback?next=/dashboard/settings", siteUrl).toString() });
  // Keep the response identical whether the address exists, to reduce account enumeration.
  redirect("/forgot-password?message=sent");
}

export async function updateAccount(data: FormData) {
  requireConfigured();
  const supabase = await createSupabaseServerClient();
  const { data: auth } = await supabase.auth.getClaims();
  const userId = auth?.claims?.sub;
  if (!userId) redirect("/login?next=/dashboard/settings");
  const displayName = field(data, "display_name", 100);
  const password = field(data, "new_password", 512, false);
  if (password && password.length < 12) redirect("/dashboard/settings?error=password_policy");
  const profile = await supabase.from("profiles").update({ display_name: displayName }).eq("id", userId);
  if (profile.error) redirect("/dashboard/settings?error=save");
  if (password) {
    const changed = await supabase.auth.updateUser({ password });
    if (changed.error) redirect("/dashboard/settings?error=password");
  }
  revalidatePath("/dashboard", "page");
  redirect("/dashboard/settings?saved=1");
}

export async function signOut() {
  if (!getSupabaseConfig()) redirect("/");
  const supabase = await createSupabaseServerClient();
  await supabase.auth.signOut({ scope: "global" });
  revalidatePath("/", "layout");
  redirect("/");
}
