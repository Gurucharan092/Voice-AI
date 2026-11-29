import { FormEvent, useState } from 'react';
import { Link, Navigate, useLocation, useNavigate } from 'react-router-dom';
import { useAuth } from './AuthContext';
import { demoAuthEnabled, supabase } from '../lib/supabase';
import type { DemoRole } from '../lib/supabase';
import SignOutButton from './SignOutButton';

export default function LoginPage() {
  const { session, role, loading, authError, signIn, signOut } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [selectedRole, setSelectedRole] = useState<'emt' | 'er'>('emt');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [confirmationNeeded, setConfirmationNeeded] = useState(false);
  const [confirmationSent, setConfirmationSent] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [resending, setResending] = useState(false);

  if (!loading && session && (role === 'emt' || role === 'er')) {
    return <Navigate to={role === 'emt' ? '/emt' : '/er'} replace />;
  }

  if (demoAuthEnabled) {
    return <DemoLogin />;
  }

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError(null);
    setConfirmationNeeded(false);
    setConfirmationSent(false);
    setSubmitting(true);
    try {
      const portalRole = await signIn(email, password);
      if (portalRole === 'admin') {
        await signOut();
        throw new Error('Admin accounts sign in through the separate admin app.');
      }
      if (portalRole !== selectedRole) {
        await signOut();
        throw new Error(`This account is assigned to the ${portalRole.toUpperCase()} portal. Select ${portalRole.toUpperCase()} and sign in again.`);
      }
      const intendedPath = (location.state as { from?: string } | null)?.from;
      navigate(intendedPath === `/${portalRole}` ? intendedPath : `/${portalRole}`, {
        replace: true,
      });
    } catch (submitError) {
      const message = submitError instanceof Error ? submitError.message : 'Sign-in failed';
      setError(message);
      setConfirmationNeeded(message.toLowerCase().includes('email not confirmed'));
    } finally {
      setSubmitting(false);
    }
  };

  const resendConfirmation = async () => {
    setError(null);
    setResending(true);
    try {
      if (!supabase) throw new Error('Supabase sign-in is not configured for this deployment.');
      const { error: resendError } = await supabase.auth.resend({
        type: 'signup',
        email,
        options: { emailRedirectTo: window.location.origin },
      });
      if (resendError) throw resendError;
      setConfirmationSent(true);
    } catch (resendError) {
      setError(resendError instanceof Error ? resendError.message : 'Unable to resend confirmation email');
    } finally {
      setResending(false);
    }
  };

  if (!loading && session && role === 'admin') {
    return (
      <main className="min-h-screen grid place-items-center bg-slate-950 px-4 py-10 text-slate-100">
        <section className="w-full max-w-md space-y-4 rounded-3xl border border-slate-800 bg-slate-900 p-7">
          <h1 className="text-2xl font-black">Admin account</h1>
          <p className="text-sm text-slate-300">Administrator sign-in is available only in the separate admin app.</p>
          <SignOutButton />
        </section>
      </main>
    );
  }

  return (
    <main className="min-h-screen grid place-items-center bg-slate-950 px-4 py-10 text-slate-100">
      <form
        onSubmit={handleSubmit}
        className="w-full max-w-md space-y-5 rounded-3xl border border-slate-800 bg-slate-900 p-7 shadow-2xl"
      >
        <div>
          <p className="text-sm font-bold uppercase tracking-[0.2em] text-amber-400">GoldenHour Voice</p>
          <h1 className="mt-2 text-3xl font-black">Portal sign in</h1>
          <p className="mt-2 text-sm text-slate-400">Choose your portal, then sign in with its assigned account.</p>
        </div>
        <fieldset className="space-y-2">
          <legend className="mb-2 text-sm font-semibold">Sign in to</legend>
          <div className="grid grid-cols-2 gap-3">
            {([
              ['emt', 'EMT', 'Ambulance handover'],
              ['er', 'ER', 'Emergency room board'],
            ] as const).map(([value, title, description]) => (
              <button
                key={value}
                type="button"
                aria-pressed={selectedRole === value}
                onClick={() => setSelectedRole(value)}
                className={`rounded-xl border p-3 text-left ${
                  selectedRole === value
                    ? 'border-amber-400 bg-amber-400/10'
                    : 'border-slate-700 bg-slate-950'
                }`}
              >
                <span className="block font-black">{title}</span>
                <span className="mt-1 block text-xs text-slate-400">{description}</span>
              </button>
            ))}
          </div>
        </fieldset>
        <label className="block space-y-1.5 text-sm font-semibold">
          Email
          <input
            type="email"
            autoComplete="username"
            required
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            className="w-full rounded-xl border border-slate-700 bg-slate-950 px-4 py-3 text-base outline-none focus:border-amber-400"
          />
        </label>
        <label className="block space-y-1.5 text-sm font-semibold">
          Password
          <input
            type="password"
            autoComplete="current-password"
            required
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            className="w-full rounded-xl border border-slate-700 bg-slate-950 px-4 py-3 text-base outline-none focus:border-amber-400"
          />
        </label>
        {(error || authError) && (
          <p role="alert" className="rounded-xl border border-rose-500/40 bg-rose-500/10 px-4 py-3 text-sm text-rose-200">
            {error || authError}
          </p>
        )}
        {confirmationNeeded && (
          <div className="space-y-2 rounded-xl border border-amber-500/40 bg-amber-500/10 p-4 text-sm">
            <p className="text-amber-100">Confirm your email using the link Supabase sent before signing in.</p>
            <button
              type="button"
              onClick={() => void resendConfirmation()}
              disabled={resending || confirmationSent || !email}
              className="font-bold text-amber-300 underline disabled:opacity-60"
            >
              {confirmationSent ? 'Confirmation email sent' : resending ? 'Sending…' : 'Resend confirmation email'}
            </button>
          </div>
        )}
        <button
          type="submit"
          disabled={submitting || loading}
          className="w-full rounded-xl bg-amber-400 px-4 py-3 font-black text-slate-950 disabled:cursor-wait disabled:opacity-60"
        >
          {submitting ? 'Signing in…' : `Sign in to ${selectedRole.toUpperCase()}`}
        </button>
        <p className="text-xs leading-relaxed text-slate-500">
          New here? <Link to="/signup" className="font-bold text-amber-300 underline">Create an account</Link>.
        </p>
      </form>
    </main>
  );
}

/** Shown instead of the sign-in form when this build has no Supabase settings (e.g. docker compose). */
function DemoLogin() {
  const { signInDemo } = useAuth();
  const navigate = useNavigate();
  const [pending, setPending] = useState<DemoRole | null>(null);
  const [error, setError] = useState<string | null>(null);

  const open = async (demoRole: DemoRole) => {
    setError(null);
    setPending(demoRole);
    try {
      await signInDemo(demoRole);
      navigate(`/${demoRole}`, { replace: true });
    } catch (demoError) {
      setError(demoError instanceof Error ? demoError.message : 'Unable to open the demo portal');
    } finally {
      setPending(null);
    }
  };

  return (
    <main className="min-h-screen grid place-items-center bg-slate-950 px-4 py-10 text-slate-100">
      <section className="w-full max-w-md space-y-5 rounded-3xl border border-slate-800 bg-slate-900 p-7 shadow-2xl">
        <div>
          <p className="text-sm font-bold uppercase tracking-[0.2em] text-amber-400">GoldenHour Voice</p>
          <h1 className="mt-2 text-3xl font-black">Voice-first ambulance → ER handover</h1>
          <p className="mt-2 text-sm text-slate-400">
            The paramedic speaks the handover; the ER sees a structured, triaged case before the ambulance arrives.
          </p>
        </div>
        <div className="grid grid-cols-2 gap-3">
          {([
            ['emt', 'EMT', 'Ambulance: speak the handover'],
            ['er', 'ER', 'Hospital: live incoming board'],
          ] as const).map(([value, title, description]) => (
            <button
              key={value}
              type="button"
              disabled={pending !== null}
              onClick={() => void open(value)}
              className="rounded-xl border border-amber-400/60 bg-amber-400/10 p-4 text-left hover:bg-amber-400/20 disabled:cursor-wait disabled:opacity-60"
            >
              <span className="block text-lg font-black">{pending === value ? 'Opening…' : `Open ${title}`}</span>
              <span className="mt-1 block text-xs text-slate-300">{description}</span>
            </button>
          ))}
        </div>
        <p className="text-xs leading-relaxed text-slate-400">
          Tip: open the ER board in one browser tab and the EMT screen in another to watch a handover arrive live.
        </p>
        {error && (
          <p role="alert" className="rounded-xl border border-rose-500/40 bg-rose-500/10 px-4 py-3 text-sm text-rose-200">
            {error}
          </p>
        )}
        <p className="rounded-xl border border-sky-500/40 bg-sky-500/10 px-4 py-3 text-xs leading-relaxed text-sky-200">
          <strong>Demo mode:</strong> account sign-in is not set up on this server (<code>SUPABASE_URL</code> /{' '}
          <code>SUPABASE_ANON_KEY</code> not set), so both portals open without an account. Add those keys to switch
          on real EMT / ER accounts.
        </p>
      </section>
    </main>
  );
}
