import { updateAccount, signOut } from "@/app/auth/actions";
import { AuthError } from "@/components/auth/AuthPanel";
import { MfaEnrollment } from "@/components/auth/MfaEnrollment";
import { requireAccount } from "@/lib/supabase/auth";
import { isSupabaseConfigured } from "@/lib/supabase/config";

export default async function AccountSettingsPage({ searchParams }: { searchParams: Promise<{ error?: string; saved?: string; mfa?: string }> }) {
  const query = await searchParams;
  const account = await requireAccount("/dashboard/settings");
  return <main className="shell page dashboard-page"><div className="page-title"><div className="eyebrow">Account</div><h1 className="display">Settings and security</h1><p>Manage your profile, password and authenticator.</p></div>
    {query.saved && <div className="notice" role="status">Account settings saved.</div>}{query.mfa === "required" && <div className="info-banner">Administrator pages require a verified authenticator and AAL2 session. Enroll below, then sign in again if prompted.</div>}<AuthError code={query.error}/>
    <div className="dashboard-columns"><section className="panel"><h2>Profile and password</h2><form className="auth-form" action={updateAccount}><label>Email<input value={account.email} readOnly/></label><label>Display name<input name="display_name" defaultValue={account.profile.display_name} maxLength={100}/></label><label>New password<input name="new_password" type="password" autoComplete="new-password" minLength={12} maxLength={512}/><small>Leave blank to keep the current password.</small></label><button className="btn btn-primary" type="submit">Save account settings</button></form></section>
      <section className="panel"><h2>Multi-factor authentication</h2><p className="sub">Enroll an authenticator app. Administrator access requires AAL2.</p><MfaEnrollment configured={isSupabaseConfigured()}/><form action={signOut} style={{marginTop:20}}><button className="btn" type="submit">Sign out of all sessions</button></form></section>
    </div>
  </main>;
}
