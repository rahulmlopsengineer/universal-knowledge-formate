import Link from "next/link";
import { signUp } from "@/app/auth/actions";
import { AuthError, AuthPanel } from "@/components/auth/AuthPanel";

export default async function RegisterPage({ searchParams }: { searchParams: Promise<{ error?: string }> }) {
  const { error } = await searchParams;
  return <AuthPanel title="Create your account" description="A free account adds usage history and account features. UKF package files continue to be processed locally.">
    <AuthError code={error}/>
    <form className="auth-form" action={signUp}>
      <label>Name<input name="display_name" autoComplete="name" maxLength={100}/></label>
      <label>Email<input name="email" type="email" autoComplete="email" maxLength={320} required/></label>
      <label>Password<input name="password" type="password" autoComplete="new-password" minLength={12} maxLength={512} required/><small>Use at least 12 characters.</small></label>
      <button className="btn btn-primary" type="submit">Create account</button>
    </form>
    <div className="auth-links"><span>Already registered? <Link href="/login">Sign in</Link></span></div>
  </AuthPanel>;
}
