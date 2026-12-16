"use server";
import { revalidatePath } from "next/cache";
import { redirect } from "next/navigation";
import { requireAdmin } from "@/lib/supabase/auth";

const LIMITS: Record<string, number> = { guest: 0, free: 100_000, premium: 1_000_000_000 };
export async function saveFeaturePolicy(data: FormData) {
  const account = await requireAdmin();
  const plan = String(data.get("plan") || "");
  const feature = String(data.get("feature") || "");
  const enabled = data.get("enabled") === "on";
  const period = String(data.get("period") || "none");
  const quotaRaw = String(data.get("quota_limit") || "");
  const bytesRaw = String(data.get("max_file_bytes") || "");
  if (!["guest", "free", "premium"].includes(plan) || !/^[a-z][a-z0-9_]{1,63}$/.test(feature)
      || !["daily", "monthly", "none"].includes(period)
      || (quotaRaw && (!/^\d+$/.test(quotaRaw) || Number(quotaRaw) > LIMITS[plan]))
      || (bytesRaw && (!/^\d+$/.test(bytesRaw) || Number(bytesRaw) > 1_073_741_824))) redirect("/admin?error=invalid_policy");
  const { error } = await account.supabase.from("plan_features").update({
    enabled, quota_period: period, quota_limit: quotaRaw ? Number(quotaRaw) : null,
    max_file_bytes: bytesRaw ? Number(bytesRaw) : null,
  }).eq("plan_key", plan).eq("feature_key", feature);
  if (error) redirect("/admin?error=save");
  revalidatePath("/admin");
  redirect("/admin?saved=1");
}

export async function setAccountStatus(data: FormData) {
  const account = await requireAdmin();
  const id = String(data.get("user_id") || "");
  const status = String(data.get("status") || "");
  if (!/^[0-9a-f-]{36}$/i.test(id) || !["active", "suspended"].includes(status) || id === account.userId) redirect("/admin?error=invalid_user_change");
  const target = await account.supabase.from("profiles").select("role").eq("id", id).maybeSingle();
  if (target.error || !target.data || (target.data.role === "admin" && status === "suspended")) redirect("/admin?error=invalid_user_change");
  const { error } = await account.supabase.from("profiles").update({ account_status: status }).eq("id", id);
  if (error) redirect("/admin?error=save");
  revalidatePath("/admin");
  redirect("/admin?saved=1");
}
