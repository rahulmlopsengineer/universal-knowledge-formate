import Link from "next/link";
import { requireAccount } from "@/lib/supabase/auth";
import { getUserEntitlements } from "@/lib/permissions";

const pretty = (value: string) => value.replaceAll("_", " ").replace(/\b\w/g, (letter) => letter.toUpperCase());
const size = (bytes: number) => bytes < 1024 * 1024 ? `${Math.round(bytes / 1024)} KB` : `${(bytes / 1024 / 1024).toFixed(1)} MB`;

export default async function DashboardPage() {
  const account = await requireAccount();
  const [entitlements, packages, usage] = await Promise.all([
    getUserEntitlements(account.supabase),
    account.supabase.from("user_packages").select("id,local_package_id,title,package_size,document_count,chunk_count,validation_status,created_at").order("created_at", { ascending: false }).limit(10),
    account.supabase.from("usage_periods").select("feature_key,period_start,used,updated_at").order("period_start", { ascending: false }).limit(100),
  ]);
  const features = Object.entries(entitlements.features || {}).filter(([, feature]) => feature.implemented);
  const recentUsage = (usage.data || []).slice(0, 8);
  return <main className="shell page dashboard-page">
    <div className="page-title"><div className="eyebrow">Account dashboard</div><h1 className="display">Welcome{account.profile.display_name ? `, ${account.profile.display_name}` : " to UKF"}</h1><p>Plan, feature access and account-owned activity.</p></div>
    {packages.error || usage.error ? <div className="error" role="alert">Dashboard data could not be loaded. Refresh or check your Supabase project status.</div> : null}
    <section className="grid grid-3 dashboard-summary">
      <article className="panel"><div className="small">CURRENT PLAN</div><h2>{entitlements.plan_name}</h2><div className="small">Premium access is unavailable until the plan is enabled by an authorized administrator or verified payment integration.</div></article>
      <article className="panel"><div className="small">UKF PACKAGES</div><h2>{packages.data?.length || 0}</h2><div className="small">Metadata records · package files stay on the computer that created them.</div></article>
      <article className="panel"><div className="small">ACCOUNT</div><h2>{account.profile.account_status === "active" ? "Active" : "Unavailable"}</h2><div className="small">{account.email || account.userId}</div></article>
    </section>
    <div className="dashboard-columns">
      <section className="panel"><div className="section-title-row"><div><div className="eyebrow">Entitlements</div><h2>Features and remaining quota</h2></div><Link href="/dashboard/settings">Settings →</Link></div>
        <div className="dashboard-feature-list">{features.map(([key, feature]) => <div className="dashboard-feature" key={key}><div><b>{pretty(key)}</b><span>{feature.period === "none" ? "No usage period" : `${feature.used} used / ${feature.period}`}</span></div><div className={feature.enabled ? "feature-enabled" : "feature-disabled"}>{!feature.enabled ? "Unavailable" : feature.remaining === null ? "Available" : `${feature.remaining} left`}</div></div>)}</div>
        <div className="notice">Usage reservations are recorded when an authenticated account starts a supported operation. The local engine remains user-controlled, so account quotas are not tamper-proof against a user modifying their own local software.</div>
      </section>
      <section className="panel"><div className="section-title-row"><div><div className="eyebrow">Recent activity</div><h2>Usage periods</h2></div></div>
        {recentUsage.length ? recentUsage.map((item) => <div className="summaryrow" key={`${item.feature_key}-${item.period_start}`}><span>{pretty(item.feature_key)} · {item.period_start}</span><b>{item.used}</b></div>) : <p className="sub">No account usage has been recorded yet.</p>}
      </section>
    </div>
    <section className="panel dashboard-packages"><div className="section-title-row"><div><div className="eyebrow">My packages</div><h2>Local package metadata</h2></div><Link href="/convert">Create a package →</Link></div>
      {packages.data?.length ? <div className="table-wrap"><table className="data-table"><thead><tr><th>Package</th><th>Created</th><th>Documents</th><th>Size</th><th>Check</th></tr></thead><tbody>{packages.data.map((item) => <tr key={item.id}><td><b>{item.title || item.local_package_id.slice(0, 10)}</b><div className="small mono">{item.local_package_id}</div></td><td>{new Date(item.created_at).toLocaleDateString()}</td><td>{item.document_count}</td><td>{size(item.package_size)}</td><td>{item.validation_status}</td></tr>)}</tbody></table></div> : <p className="sub">No packages are linked to this account yet. Package content remains local; the account stores metadata only.</p>}
    </section>
  </main>;
}
