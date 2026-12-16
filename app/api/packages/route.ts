import { NextRequest, NextResponse } from "next/server";
import { getVerifiedAccount } from "@/lib/supabase/auth";

export async function POST(request: NextRequest) {
  const account = await getVerifiedAccount();
  if (!account) return NextResponse.json({ error: "authentication_required" }, { status: 401 });
  let body: unknown;
  try { body = await request.json(); } catch { return NextResponse.json({ error: "invalid_json" }, { status: 400 }); }
  if (!body || typeof body !== "object") return NextResponse.json({ error: "invalid_request" }, { status: 400 });
  const data = body as Record<string, unknown>;
  const localId = data.local_package_id;
  const title = typeof data.title === "string" ? data.title.slice(0, 160) : "";
  const size = Number(data.package_size), documents = Number(data.document_count), chunks = Number(data.chunk_count);
  if (typeof localId !== "string" || !/^[a-f0-9]{32}$/.test(localId)
      || !Number.isSafeInteger(size) || size < 0 || !Number.isSafeInteger(documents) || documents < 0
      || !Number.isSafeInteger(chunks) || chunks < 0 || data.validation_status !== "valid") {
    return NextResponse.json({ error: "invalid_package_metadata" }, { status: 400 });
  }
  const { data: saved, error } = await account.supabase.from("user_packages").upsert({
    user_id: account.userId, local_package_id: localId, title, package_size: size,
    document_count: documents, chunk_count: chunks, validation_status: "valid", storage_backend: "local",
  }, { onConflict: "user_id,local_package_id" }).select("id").single();
  if (error) return NextResponse.json({ error: "package_metadata_unavailable" }, { status: 503 });
  return NextResponse.json({ id: saved.id }, { status: 201, headers: { "Cache-Control": "no-store" } });
}
