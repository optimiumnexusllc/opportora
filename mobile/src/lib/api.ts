/**
 * Client de l'API Opportora.
 * Sécurité : HTTPS obligatoire hors développement ; jeton d'accès (15 min) gardé en mémoire uniquement ;
 * jeton de rafraîchissement dans le trousseau chiffré du téléphone (Keychain iOS / Keystore Android),
 * avec rotation à chaque usage côté serveur.
 */
import Constants from 'expo-constants';
import * as SecureStore from 'expo-secure-store';

const REFRESH_KEY = 'opportora.refresh_token';
const configured = (Constants.expoConfig?.extra as { apiUrl?: string } | undefined)?.apiUrl ?? '';
export const API_URL = (process.env.EXPO_PUBLIC_API_URL || configured).replace(/\/$/, '');

if (!__DEV__ && !API_URL.startsWith('https://')) {
  throw new Error("L'adresse de l'API doit être en HTTPS");
}

export type Tender = {
  id: number;
  title: string;
  reference: string;
  buyer: string;
  country: string;
  zone: string;
  url: string;
  deadline: string | null;
  amount: number | null;
  currency: string;
  summary: string;
  checklist: string[];
  international: boolean | null;
  local_partner: boolean;
  score?: number;
  reasons?: string[];
  status?: 'new' | 'saved' | 'applied' | 'dismissed';
  match_id?: number;
};

export type Me = {
  user: { email: string; full_name: string; is_admin: boolean };
  company: { name: string; country: string; language: string; currency: string; target_countries: string[] };
  subscription: { plan: string; status: string; until: string } | null;
};

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

let accessToken: string | null = null;
let refreshing: Promise<boolean> | null = null;
let onLoggedOut: (() => void) | null = null;

export function setLoggedOutHandler(fn: () => void) {
  onLoggedOut = fn;
}

async function saveTokens(data: { access_token: string; refresh_token: string }) {
  accessToken = data.access_token;
  await SecureStore.setItemAsync(REFRESH_KEY, data.refresh_token, {
    keychainAccessible: SecureStore.WHEN_UNLOCKED_THIS_DEVICE_ONLY,
  });
}

async function raw(path: string, init: RequestInit = {}, auth = true): Promise<Response> {
  const headers: Record<string, string> = { Accept: 'application/json', ...(init.headers as Record<string, string>) };
  if (init.body) headers['Content-Type'] = 'application/json';
  if (auth && accessToken) headers.Authorization = `Bearer ${accessToken}`;
  return fetch(`${API_URL}${path}`, { ...init, headers });
}

async function detail(res: Response): Promise<string> {
  try {
    const body = await res.json();
    return typeof body.detail === 'string' ? body.detail : `HTTP ${res.status}`;
  } catch {
    return `HTTP ${res.status}`;
  }
}

/** Échange le jeton de rafraîchissement contre une nouvelle paire (une seule requête à la fois). */
export async function refresh(): Promise<boolean> {
  if (!refreshing) {
    refreshing = (async () => {
      const token = await SecureStore.getItemAsync(REFRESH_KEY);
      if (!token) return false;
      const res = await raw('/api/auth/refresh', { method: 'POST', body: JSON.stringify({ refresh_token: token }) }, false);
      if (!res.ok) {
        await SecureStore.deleteItemAsync(REFRESH_KEY);
        accessToken = null;
        return false;
      }
      await saveTokens(await res.json());
      return true;
    })().finally(() => {
      refreshing = null;
    });
  }
  return refreshing;
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  let res = await raw(path, init);
  if (res.status === 401 && (await refresh())) {
    res = await raw(path, init);
  }
  if (res.status === 401) {
    onLoggedOut?.();
    throw new ApiError(401, await detail(res));
  }
  if (!res.ok) throw new ApiError(res.status, await detail(res));
  return (await res.json()) as T;
}

export async function login(email: string, password: string, totpCode: string, device: string) {
  const res = await raw(
    '/api/auth/token',
    { method: 'POST', body: JSON.stringify({ email, password, totp_code: totpCode, device }) },
    false,
  );
  if (!res.ok) throw new ApiError(res.status, await detail(res));
  await saveTokens(await res.json());
}

export async function logout() {
  const token = await SecureStore.getItemAsync(REFRESH_KEY);
  accessToken = null;
  await SecureStore.deleteItemAsync(REFRESH_KEY);
  if (token) {
    await raw('/api/auth/logout', { method: 'POST', body: JSON.stringify({ refresh_token: token }) }, false).catch(() => undefined);
  }
}

export const api = {
  me: () => request<Me>('/api/me'),
  matches: () => request<Tender[]>('/api/matches'),
  tender: (id: number) => request<Tender>(`/api/tenders/${id}`),
  setStatus: (matchId: number, status: NonNullable<Tender['status']>) =>
    request<{ ok: boolean }>(`/api/matches/${matchId}?status=${status}`, { method: 'PATCH' }),
  registerDevice: (token: string, platform: string) =>
    request<{ ok: boolean }>('/api/devices', { method: 'POST', body: JSON.stringify({ token, platform }) }),
};
