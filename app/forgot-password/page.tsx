import Link from "next/link";
import { requestPasswordReset } from "@/app/auth/actions";
import { AuthPanel } from "@/components/auth/AuthPanel";

export default async function ForgotPasswordPage({ searchParams }: { searchParams: Promise<{ message?: string }> }) {
  const { message } = await searchParams;
  return <AuthPanel title="Reset your password" description="Enter your account email. If it is registered, Supabase will send a secure recovery link.">
    {message === "sent" && <div className="notice" role="status">If the address is registered, a recovery link is on its way.</div>}
    <form className="auth-form" action={requestPasswordReset}>
      <label>Email<input name="email" type="email" autoComplete="email" maxLength={320} required/></label>
      <button className="btn btn-primary" type="submit">Send recovery link</button>
    </form>
    <div className="auth-links"><Link href="/login">Back to sign in</Link></div>
  </AuthPanel>;
}
