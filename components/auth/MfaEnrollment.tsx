"use client";
import { useState } from "react";
import { useRouter } from "next/navigation";
import { createSupabaseBrowserClient } from "@/lib/supabase/browser";

type TotpSetup = { id: string; totp: { qr_code: string; secret: string; uri: string } };
export function MfaEnrollment({ configured }: { configured: boolean }) {
  const router = useRouter();
  const [setup, setSetup] = useState<TotpSetup | null>(null);
  const [code, setCode] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);

  async function start() {
    setBusy(true); setMessage("");
    try {
      const client = createSupabaseBrowserClient();
      const { data: factors, error: listError } = await client.auth.mfa.listFactors();
      if (listError) throw listError;
      const verified = factors.totp.find((factor: { status: string }) => factor.status === "verified");
      if (verified) { setMessage("A verified authenticator is already enabled on this account."); setBusy(false); return; }
      const { data, error } = await client.auth.mfa.enroll({ factorType: "totp", friendlyName: "UKF authenticator" });
      if (error) throw error;
      setSetup(data as TotpSetup);
    } catch { setMessage("Could not start authenticator setup. Sign in again and retry."); }
    finally { setBusy(false); }
  }

  async function verify(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault(); if (!setup || !/^\d{6,8}$/.test(code)) return;
    setBusy(true); setMessage("");
    try {
      const client = createSupabaseBrowserClient();
      const { error } = await client.auth.mfa.challengeAndVerify({ factorId: setup.id, code });
      if (error) throw error;
      setSetup(null); setMessage("Authenticator verified. Administrator routes now require this MFA level."); router.refresh();
    } catch { setMessage("That verification code was not accepted. Check the authenticator app and retry."); }
    finally { setBusy(false); }
  }

  if (!configured) return <div className="notice">Configure Supabase to enroll an authenticator.</div>;
  return <div className="mfa-box">
    {!setup ? <button className="btn" type="button" disabled={busy} onClick={start}>{busy ? "Checking account…" : "Set up authenticator"}</button> : <>
      <p className="small">Scan this QR code with an authenticator app, or enter the setup key manually.</p>
      <img className="mfa-qr" src={setup.totp.qr_code} alt="Authenticator setup QR code"/>
      <code className="mfa-secret">{setup.totp.secret}</code>
      <form className="auth-form" onSubmit={verify}><label>Verification code<input value={code} onChange={(event) => setCode(event.target.value.replace(/\D/g, "").slice(0, 8))} inputMode="numeric" autoComplete="one-time-code" minLength={6} maxLength={8} required/></label><button className="btn btn-primary" disabled={busy}>{busy ? "Verifying…" : "Verify and enable MFA"}</button></form>
    </>}
    {message && <p className="notice" role="status">{message}</p>}
  </div>;
}
