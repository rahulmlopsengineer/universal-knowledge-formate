import { saveFeaturePolicy, setAccountStatus } from "@/app/admin/actions";
import { AuthError } from "@/components/auth/AuthPanel";
import { requireAdmin } from "@/lib/supabase/auth";

const label = (value: string) => value.replaceAll("_", " ").replace(/\b\w/g, (letter) => letter.toUpperCase());
export default async function AdminPage({ searchParams }: { searchParams: Promise<{ error?: string; saved?: string }> }) {
  const query = await searchParams;
  const account = await requireAdmin();
  const [summary, plans, policies, users] = await Promise.all([
    account.supabase.rpc("admin_dashboard_summary"),
    account.supabase.from("plans").select("plan_key,display_name,active,sort_order").order("sort_order"),
    account.supabase.from("plan_features").select("plan_key,feature_key,enabled,quota_limit,quota_period,max_file_bytes,max_storage_bytes,features(display_name,implemented)").order("plan_key").order("feature_key"),
    account.supabase.from("profiles").select("id,display_name,role,account_status,created_at").order("created_at", { ascending: false }).limit(50),
  ]);
  const failed = summary.error || plans.error || policies.error || users.error;
  return <main className="shell page dashboard-page"><div className="page-title"><div className="eyebrow">Administrator · MFA verified</div><h1 className="display">Account and quota controls</h1><p>Account-level metadata only. This console never reads document text or package bytes.</p></div>
    {query.saved && <div className="notice" role="status">Changes saved.</div>}<AuthError code={query.error}/>
    {failed ? <div className="error">Administrator data could not be loaded.</div> : <>
      <section className="grid grid-4 dashboard-summary">{Object.entries((summary.data || {}) as Record<string, number>).map(([key, value]) => <article className="panel" key={key}><div className="small">{label(key)}</div><h2>{Number(value).toLocaleString()}</h2></article>)}</section>
      <section className="panel dashboard-packages"><div className="eyebrow">Plans</div><h2>Feature access and quota settings</h2><p className="sub">Premium is seeded inactive and its features disabled. Plan activation or payment fulfillment is not simulated here.</p>
        <div className="table-wrap"><table className="data-table"><thead><tr><th>Plan / feature</th><th>Enabled</th><th>Period</th><th>Limit</th><th>Max file bytes</th><th>Save</th></tr></thead><tbody>{(policies.data || []).map((item: any) => <tr key={`${item.plan_key}-${item.feature_key}`}><td>{plans.data?.find((plan) => plan.plan_key === item.plan_key)?.display_name || item.plan_key}<div className="small">{item.features?.display_name || label(item.feature_key)} {item.features?.implemented ? "· implemented" : "· not implemented"}</div></td><td colSpan={5}><form action={saveFeaturePolicy} className="quota-form"><input type="hidden" name="plan" value={item.plan_key}/><input type="hidden" name="feature" value={item.feature_key}/><label><input name="enabled" type="checkbox" defaultChecked={item.enabled}/> Enabled</label><select name="period" defaultValue={item.quota_period}><option value="daily">Daily</option><option value="monthly">Monthly</option><option value="none">No period</option></select><input name="quota_limit" type="number" min="0" max={item.plan_key === "premium" ? 1000000000 : 100000} defaultValue={item.quota_limit ?? ""} placeholder="Unlimited"/><input name="max_file_bytes" type="number" min="0" max="1073741824" defaultValue={item.max_file_bytes ?? ""} placeholder="No limit"/><button className="btn btn-primary" type="submit">Save</button></form></td></tr>)}</tbody></table></div>
      </section>
      <section className="panel dashboard-packages"><div className="eyebrow">Users</div><h2>Account status</h2><p className="sub">Email addresses and private package content are intentionally not shown here.</p><div className="table-wrap"><table className="data-table"><thead><tr><th>Account</th><th>Role</th><th>Status</th><th>Created</th><th>Change status</th></tr></thead><tbody>{(users.data || []).map((user) => <tr key={user.id}><td className="mono">{user.id}</td><td>{user.role}</td><td>{user.account_status}</td><td>{new Date(user.created_at).toLocaleDateString()}</td><td>{user.id === account.userId || user.role === "admin" ? "Protected admin account" : <form action={setAccountStatus} className="user-status-form"><input type="hidden" name="user_id" value={user.id}/><select name="status" defaultValue={user.account_status}><option value="active">Active</option><option value="suspended">Suspended</option></select><button className="btn" type="submit">Update</button></form>}</td></tr>)}</tbody></table></div></section>
    </>}
  </main>;
}
