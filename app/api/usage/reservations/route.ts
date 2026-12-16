import { NextRequest, NextResponse } from "next/server";
import { getVerifiedAccount } from "@/lib/supabase/auth";
import { reserveUsage } from "@/lib/permissions";

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;
export async function POST(request: NextRequest) {
  const account = await getVerifiedAccount();
  if (!account) return NextResponse.json({ error: "authentication_required" }, { status: 401 });
  let body: unknown;
  try { body = await request.json(); } catch { return NextResponse.json({ error: "invalid_json" }, { status: 400 }); }
  if (!body || typeof body !== "object") return NextResponse.json({ error: "invalid_request" }, { status: 400 });
  const value = body as Record<string, unknown>;
  if (typeof value.feature !== "string" || !/^[a-z][a-z0-9_]{1,63}$/.test(value.feature)
      || !Number.isSafeInteger(value.amount) || Number(value.amount) < 1
      || !UUID.test(String(value.idempotency_key || ""))
      || (value.resource_bytes !== undefined && (!Number.isSafeInteger(value.resource_bytes) || Number(value.resource_bytes) < 0))) {
    return NextResponse.json({ error: "invalid_request" }, { status: 400 });
  }
  try {
    const reservation = await reserveUsage(account.supabase, { feature: value.feature, amount: Number(value.amount), idempotencyKey: String(value.idempotency_key), resourceBytes: Number(value.resource_bytes || 0) });
    return NextResponse.json(reservation, { status: 201, headers: { "Cache-Control": "no-store" } });
  } catch (error) {
    const message = error instanceof Error ? error.message : "quota_unavailable";
    if (message.includes("quota_exceeded")) return NextResponse.json({ error: "quota_exceeded" }, { status: 429 });
    if (message.includes("file_size_limit_exceeded")) return NextResponse.json({ error: "file_size_limit_exceeded" }, { status: 413 });
    if (message.includes("feature_not_available")) return NextResponse.json({ error: "feature_not_available" }, { status: 403 });
    return NextResponse.json({ error: "quota_unavailable" }, { status: 503 });
  }
}
