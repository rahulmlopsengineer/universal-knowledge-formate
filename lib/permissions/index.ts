import type { SupabaseClient } from "@supabase/supabase-js";

export type FeatureLimit = {
  enabled: boolean;
  limit: number | null;
  period: "daily" | "monthly" | "none";
  max_file_bytes: number | null;
  max_storage_bytes: number | null;
  used: number;
  remaining: number | null;
  implemented: boolean;
};
export type Entitlements = { plan_key: "guest" | "free" | "premium"; plan_name: string; features: Record<string, FeatureLimit> };

export async function getUserEntitlements(supabase: SupabaseClient) {
  const { data, error } = await supabase.rpc("get_user_entitlements");
  if (error) throw new Error("Could not load account permissions.");
  return data as Entitlements;
}

export async function canUseFeature(supabase: SupabaseClient, feature: string) {
  const entitlements = await getUserEntitlements(supabase);
  return entitlements.features[feature]?.enabled === true;
}

export async function getFeatureLimit(supabase: SupabaseClient, feature: string) {
  const entitlements = await getUserEntitlements(supabase);
  return entitlements.features[feature] ?? null;
}

export async function getRemainingQuota(supabase: SupabaseClient, feature: string) {
  const item = await getFeatureLimit(supabase, feature);
  return item?.remaining ?? null;
}

export async function checkQuota(supabase: SupabaseClient, feature: string, amount: number, resourceBytes = 0) {
  const item = await getFeatureLimit(supabase, feature);
  return Boolean(item?.enabled && Number.isSafeInteger(amount) && amount > 0
    && (item.remaining === null || item.remaining >= amount)
    && (item.max_file_bytes === null || resourceBytes <= item.max_file_bytes));
}

export async function reserveUsage(supabase: SupabaseClient, input: { feature: string; amount: number; idempotencyKey: string; resourceBytes?: number }) {
  const { data, error } = await supabase.rpc("reserve_feature_usage", {
    p_feature_key: input.feature,
    p_amount: input.amount,
    p_idempotency_key: input.idempotencyKey,
    p_resource_bytes: input.resourceBytes ?? 0,
  });
  if (error) throw new Error(error.message);
  return data as { reservation_id: string; status: string; replayed: boolean };
}

export async function recordUsage(supabase: SupabaseClient, reservationId: string) {
  const { data, error } = await supabase.rpc("finalize_feature_usage", { p_reservation_id: reservationId });
  if (error) throw new Error("Could not finalize usage record.");
  return data as { reservation_id: string; status: string; replayed: boolean };
}
