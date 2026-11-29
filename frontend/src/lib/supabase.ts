import { createClient } from '@supabase/supabase-js';

const supabaseUrl = (import.meta.env.VITE_SUPABASE_URL as string | undefined)?.trim();
const supabaseAnonKey = (import.meta.env.VITE_SUPABASE_ANON_KEY as string | undefined)?.trim();

// Placeholder values copied from .env.example count as "not configured".
const supabaseConfigured = Boolean(
  supabaseUrl &&
    supabaseAnonKey &&
    !supabaseUrl.includes('your-project') &&
    !supabaseAnonKey.startsWith('your-'),
);

export const supabase = supabaseConfigured ? createClient(supabaseUrl!, supabaseAnonKey!) : null;

/**
 * Demo sign-in: used when this build has no Supabase settings, so anyone can open the EMT or ER
 * portal without an account (the backend accepts the demo tokens only while its own Supabase
 * settings are missing). The role is kept per browser tab, so one tab can be EMT and another ER.
 */
export const demoAuthEnabled = !supabase;
export type DemoRole = 'emt' | 'er';
const DEMO_ROLE_KEY = 'goldenhour.demoRole';

export function getDemoRole(): DemoRole | null {
  try {
    const value = window.sessionStorage.getItem(DEMO_ROLE_KEY);
    return value === 'emt' || value === 'er' ? value : null;
  } catch {
    return null;
  }
}

export function setDemoRole(role: DemoRole | null): void {
  try {
    if (role) window.sessionStorage.setItem(DEMO_ROLE_KEY, role);
    else window.sessionStorage.removeItem(DEMO_ROLE_KEY);
  } catch {
    // Storage can be unavailable (private mode); demo sign-in then lasts until reload.
  }
}

export function demoToken(role: DemoRole): string {
  return `demo-${role}`;
}

/** Bearer token for API and WebSocket calls: the Supabase session, or the demo role's token. */
export async function getAccessToken(): Promise<string | null> {
  if (supabase) {
    const { data } = await supabase.auth.getSession();
    return data.session?.access_token ?? null;
  }
  const role = getDemoRole();
  return role ? demoToken(role) : null;
}
