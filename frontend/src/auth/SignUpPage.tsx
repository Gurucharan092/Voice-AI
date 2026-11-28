import { FormEvent, useState } from 'react';
import { Link } from 'react-router-dom';
import { supabase } from '../lib/supabase';

type RequestedRole = 'emt' | 'er';

export default function SignUpPage() {
  const [role, setRole] = useState<RequestedRole>('emt');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError(null);
    if (!supabase) {
      setError('Supabase sign-up is not configured for this deployment.');
      return;
    }
    if (password !== confirmPassword) {
      setError('Passwords do not match.');
      return;
    }

    setSubmitting(true);
    try {
      const { data, error: signUpError } = await supabase.auth.signUp({
        email,
        password,
        options: {
          data: { portal_role: role },
          emailRedirectTo: window.location.origin,
        },
      });
      if (signUpError) throw signUpError;
      if (data.session) {
        await supabase.auth.signOut();
      }
      setSuccess(true);
    } catch (signUpError) {
      setError(signUpError instanceof Error ? signUpError.message : 'Sign-up failed');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <main className="min-h-screen grid place-items-center bg-slate-950 px-4 py-10 text-slate-100">
      <form
        onSubmit={handleSubmit}
        className="w-full max-w-md space-y-5 rounded-3xl border border-slate-800 bg-slate-900 p-7 shadow-2xl"
      >
        <div>
          <p className="text-sm font-bold uppercase tracking-[0.2em] text-amber-400">GoldenHour Voice</p>
          <h1 className="mt-2 text-3xl font-black">Create account</h1>
          <p className="mt-2 text-sm text-slate-400">Choose the portal you need access to.</p>
        </div>

        {success ? (
          <section role="status" className="space-y-3 rounded-xl border border-emerald-500/40 bg-emerald-500/10 p-4 text-sm">
            <p className="font-bold text-emerald-200">Account request received.</p>
            <p className="text-slate-200">
              {role === 'er'
                ? 'ER accounts require administrator approval before portal access. Check your email for any verification step.'
                : 'Your EMT profile is created. Check your email for verification, then sign in.'}
            </p>
            <Link to="/login" className="inline-block font-bold text-amber-300 underline">Go to sign in</Link>
          </section>
        ) : (
          <>
            <fieldset className="space-y-2">
              <legend className="mb-2 text-sm font-semibold">Portal</legend>
              <div className="grid grid-cols-2 gap-3">
                {([
                  ['emt', 'EMT', 'Approved after account creation'],
                  ['er', 'ER', 'Requires administrator approval'],
                ] as const).map(([value, title, description]) => (
                  <button
                    key={value}
                    type="button"
                    aria-pressed={role === value}
                    onClick={() => setRole(value)}
                    className={`rounded-xl border p-3 text-left ${
                      role === value
                        ? 'border-amber-400 bg-amber-400/10'
                        : 'border-slate-700 bg-slate-950'
                    }`}
                  >
                    <span className="block font-black">{title}</span>
                    <span className="mt-1 block text-xs leading-relaxed text-slate-400">{description}</span>
                  </button>
                ))}
              </div>
            </fieldset>

            <label className="block space-y-1.5 text-sm font-semibold">
              Email
              <input
                type="email"
                autoComplete="email"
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
                autoComplete="new-password"
                minLength={8}
                required
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                className="w-full rounded-xl border border-slate-700 bg-slate-950 px-4 py-3 text-base outline-none focus:border-amber-400"
              />
            </label>
            <label className="block space-y-1.5 text-sm font-semibold">
              Confirm password
              <input
                type="password"
                autoComplete="new-password"
                minLength={8}
                required
                value={confirmPassword}
                onChange={(event) => setConfirmPassword(event.target.value)}
                className="w-full rounded-xl border border-slate-700 bg-slate-950 px-4 py-3 text-base outline-none focus:border-amber-400"
              />
            </label>
            {error && (
              <p role="alert" className="rounded-xl border border-rose-500/40 bg-rose-500/10 px-4 py-3 text-sm text-rose-200">
                {error}
              </p>
            )}
            <button
              type="submit"
              disabled={submitting}
              className="w-full rounded-xl bg-amber-400 px-4 py-3 font-black text-slate-950 disabled:cursor-wait disabled:opacity-60"
            >
              {submitting ? 'Creating account…' : `Create ${role.toUpperCase()} account`}
            </button>
            <p className="text-center text-sm text-slate-400">
              Already registered? <Link to="/login" className="font-bold text-amber-300 underline">Sign in</Link>
            </p>
          </>
        )}
      </form>
    </main>
  );
}
