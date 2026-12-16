import Link from "next/link";
import type { ReactNode } from "react";

export function AuthPanel({ title, description, children }: { title: string; description: string; children: ReactNode }) {
  return <main className="shell page auth-page"><section className="panel auth-panel"><Link className="eyebrow" href="/">UKF · Your knowledge, your control</Link><h1 className="display">{title}</h1><p className="sub">{description}</p>{children}</section></main>;
}

export function AuthError({ code }: { code?: string }) {
  if (!code) return null;
  const message: Record<string, string> = {
    auth_not_configured: "Account sign-in is not configured yet. An administrator must set the Supabase URL and publishable key.",
    invalid: "Sign-in failed. Check your email and password, then try again.",
    validation: "Enter a valid email and a password with at least 12 characters.",
    signup: "We could not create the account. Check the email address or try again later.",
    google_disabled: "Google sign-in is not enabled for this deployment.",
    oauth: "Google sign-in could not be completed.",
    account_unavailable: "This account is unavailable. Contact the site administrator.",
    password_policy: "Use a password with at least 12 characters.",
    save: "Account settings could not be saved.",
    password: "The password could not be updated. Sign in again and retry.",
    forbidden: "This account does not have administrator access.",
  };
  return <div className="error" role="alert">{message[code] || "The request could not be completed."}</div>;
}
