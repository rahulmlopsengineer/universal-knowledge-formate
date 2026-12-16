import Link from "next/link";
import { signIn, signInWithGoogle } from "@/app/auth/actions";
import { AuthError, AuthPanel } from "@/components/auth/AuthPanel";
import { isSupabaseConfigured } from "@/lib/supabase/config";

export default async function LoginPage({ searchParams }: { searchParams: Promise<{ error?: string; message?: string; next?: string }> }) {
  const query = await searchParams;
  return <AuthPanel title="Welcome back" description="Sign in to your UKF account. Your documents remain on your computer unless you separately choose a cloud feature.">
    {query.message === "verify_email" && <div className="notice">Check your inbox and verify your email before signing in.</div>}
    {query.message === "reset_sent" && <div className="notice">If the address is registered, a password recovery link is on its way.</div>}
    <AuthError code={query.error}/>
    <form className="auth-form" action={signIn}>
      <input type="hidden" name="next" value={query.next || "/dashboard"}/>
      <label>Email<input name="email" type="email" autoComplete="email" maxLength={320} required/></label>
      <label>Password<input name="password" type="password" autoComplete="current-password" maxLength={512} required/></label>
      <button className="btn btn-primary" type="submit">Sign in</button>
    </form>
    {process.env.NEXT_PUBLIC_SUPABASE_GOOGLE_ENABLED === "true" && isSupabaseConfigured() && <form action={signInWithGoogle}><button className="btn" type="submit">Continue with Google</button></form>}
    <div className="auth-links"><Link href="/forgot-password">Forgot password?</Link><span>New to UKF? <Link href="/register">Create an account</Link></span></div>
  </AuthPanel>;
}
