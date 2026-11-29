import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import type { Session } from '@supabase/supabase-js';
import { apiUrl } from '../lib/api';
import { demoToken, getDemoRole, setDemoRole, supabase } from '../lib/supabase';
import type { DemoRole } from '../lib/supabase';

export type PortalRole = 'emt' | 'er' | 'admin';

interface AuthContextValue {
  session: Session | null;
  role: PortalRole | null;
  loading: boolean;
  authError: string | null;
  signIn: (email: string, password: string) => Promise<PortalRole>;
  /** Demo mode only (no Supabase configured): open a portal without an account. */
  signInDemo: (role: DemoRole) => Promise<void>;
  signOut: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

/** Minimal stand-in session for demo mode; only access_token is read by the app. */
function demoSession(role: DemoRole): Session {
  return { access_token: demoToken(role) } as unknown as Session;
}

async function getPortalRole(accessToken: string): Promise<PortalRole> {
  const response = await fetch(apiUrl('/api/me'), {
    headers: { Authorization: `Bearer ${accessToken}` },
  });
  const body = (await response.json()) as { role?: string; detail?: string };
  if (!response.ok) throw new Error(body.detail || 'Unable to verify portal access');
  if (body.role !== 'emt' && body.role !== 'er' && body.role !== 'admin') {
    throw new Error('Your account has no portal role assigned');
  }
  return body.role;
}

export function AuthProvider({ children }: { children: React.ReactNode }) {
  // In demo mode a role picked earlier in this tab is restored straight away.
  const initialDemoRole = supabase ? null : getDemoRole();
  const [session, setSession] = useState<Session | null>(
    initialDemoRole ? demoSession(initialDemoRole) : null,
  );
  const [role, setRole] = useState<PortalRole | null>(initialDemoRole);
  const [loading, setLoading] = useState(Boolean(supabase));
  const [authError, setAuthError] = useState<string | null>(null);

  const syncSession = useCallback(async (nextSession: Session | null) => {
    setSession(nextSession);
    setRole(null);
    setAuthError(null);
    if (!nextSession) {
      setLoading(false);
      return;
    }
    try {
      setRole(await getPortalRole(nextSession.access_token));
    } catch (error) {
      setAuthError(error instanceof Error ? error.message : 'Unable to verify portal access');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!supabase) return;
    let active = true;
    const syncIfActive = async (nextSession: Session | null) => {
      if (active) await syncSession(nextSession);
    };
    const { data } = supabase.auth.onAuthStateChange((_event, nextSession) => {
      window.setTimeout(() => void syncIfActive(nextSession), 0);
    });
    void supabase.auth.getSession().then(({ data: sessionData, error }) => {
      if (!active) return;
      if (error) {
        setAuthError(error.message);
        setLoading(false);
        return;
      }
      void syncSession(sessionData.session);
    });
    return () => {
      active = false;
      data.subscription.unsubscribe();
    };
  }, [syncSession]);

  const signIn = useCallback(async (email: string, password: string): Promise<PortalRole> => {
    if (!supabase) throw new Error('Supabase sign-in is not configured for this deployment.');
    setLoading(true);
    setAuthError(null);
    const { data, error } = await supabase.auth.signInWithPassword({ email, password });
    if (error || !data.session) {
      setLoading(false);
      throw new Error(error?.message || 'Sign-in failed');
    }
    setSession(data.session);
    try {
      const portalRole = await getPortalRole(data.session.access_token);
      setRole(portalRole);
      setLoading(false);
      return portalRole;
    } catch (roleError) {
      await supabase.auth.signOut();
      setSession(null);
      setRole(null);
      setLoading(false);
      throw roleError;
    }
  }, []);

  const signInDemo = useCallback(async (demoRole: DemoRole): Promise<void> => {
    setAuthError(null);
    // Ask the backend first, so a server that has real sign-in switched on says so clearly.
    const verifiedRole = await getPortalRole(demoToken(demoRole));
    setDemoRole(demoRole);
    setSession(demoSession(demoRole));
    setRole(verifiedRole);
  }, []);

  const signOut = useCallback(async () => {
    if (!supabase) {
      setDemoRole(null);
      setSession(null);
      setRole(null);
      return;
    }
    const { error } = await supabase.auth.signOut();
    if (error) throw error;
    setSession(null);
    setRole(null);
  }, []);

  const value = useMemo(
    () => ({ session, role, loading, authError, signIn, signInDemo, signOut }),
    [session, role, loading, authError, signIn, signInDemo, signOut],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext);
  if (!context) throw new Error('useAuth must be used within AuthProvider');
  return context;
}
