import { NextRequest, NextResponse } from "next/server";
import { getVerifiedAccount } from "@/lib/supabase/auth";
import { recordUsage } from "@/lib/permissions";

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;
export async function POST(request: NextRequest) {
  const account = await getVerifiedAccount();
  if (!account) return NextResponse.json({ error: "authentication_required" }, { status: 401 });
  let body: unknown;
  try { body = await request.json(); } catch { return NextResponse.json({ error: "invalid_json" }, { status: 400 }); }
  const id = body && typeof body === "object" ? (body as Record<string, unknown>).reservation_id : null;
  if (typeof id !== "string" || !UUID.test(id)) return NextResponse.json({ error: "invalid_request" }, { status: 400 });
  try { return NextResponse.json(await recordUsage(account.supabase, id), { headers: { "Cache-Control": "no-store" } }); }
  catch { return NextResponse.json({ error: "reservation_unavailable" }, { status: 404 }); }
}
