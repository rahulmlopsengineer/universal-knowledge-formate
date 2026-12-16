import { NextResponse } from "next/server";
import { getVerifiedAccount } from "@/lib/supabase/auth";
import { getUserEntitlements } from "@/lib/permissions";

export async function GET() {
  const account = await getVerifiedAccount();
  if (!account) return NextResponse.json({ error: "authentication_required" }, { status: 401 });
  const [entitlements, packages, usage] = await Promise.all([
    getUserEntitlements(account.supabase),
    account.supabase.from("user_packages").select("id,local_package_id,title,package_size,document_count,chunk_count,validation_status,created_at").order("created_at", { ascending: false }).limit(25),
    account.supabase.from("usage_periods").select("feature_key,period_start,used,updated_at").order("period_start", { ascending: false }).limit(100),
  ]);
  if (packages.error || usage.error) return NextResponse.json({ error: "account_data_unavailable" }, { status: 503 });
  return NextResponse.json({ user: { id: account.userId, email: account.email, display_name: account.profile.display_name, role: account.profile.role }, entitlements, packages: packages.data, usage: usage.data });
}
