import { redirect } from "next/navigation";
import { createSupabaseServerClient } from "./server";
import { isSupabaseConfigured } from "./config";

export async function getVerifiedAccount() {
  if (!isSupabaseConfigured()) return null;
  const supabase = await createSupabaseServerClient();
  const { data, error } = await supabase.auth.getClaims();
  const claims = data?.claims;
  if (error || typeof claims?.sub !== "string") return null;
  const { data: profile, error: profileError } = await supabase.from("profiles").select("role,account_status,display_name").eq("id", claims.sub).maybeSingle();
  if (profileError || !profile || profile.account_status !== "active") return null;
  return { supabase, claims, userId: claims.sub, email: typeof claims.email === "string" ? claims.email : "", profile };
}

export async function requireAccount(next = "/dashboard") {
  const account = await getVerifiedAccount();
  if (!account) redirect(`/login?next=${encodeURIComponent(next)}`);
  return account;
}

export async function requireAdmin() {
  const account = await requireAccount("/admin");
  if (account.profile.role !== "admin") redirect("/dashboard?error=forbidden");
  if (account.claims.aal !== "aal2") redirect("/dashboard/settings?mfa=required");
  return account;
}
