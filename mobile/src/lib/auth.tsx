import * as Device from 'expo-device';
import { createContext, type ReactNode, useCallback, useContext, useEffect, useMemo, useState } from 'react';

import { api, login as apiLogin, logout as apiLogout, type Me, refresh, setLoggedOutHandler } from './api';
import { setLang } from './i18n';
import { registerForPush } from './push';

type AuthState = {
  ready: boolean;
  me: Me | null;
  signIn: (email: string, password: string, totp: string) => Promise<void>;
  signOut: () => Promise<void>;
};

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [ready, setReady] = useState(false);
  const [me, setMe] = useState<Me | null>(null);

  const load = useCallback(async () => {
    const profile = await api.me();
    setLang(profile.company.language);
    setMe(profile);
    registerForPush().catch(() => undefined);
  }, []);

  useEffect(() => {
    setLoggedOutHandler(() => setMe(null));
    (async () => {
      try {
        if (await refresh()) await load();
      } catch {
        setMe(null);
      } finally {
        setReady(true);
      }
    })();
  }, [load]);

  const value = useMemo<AuthState>(
    () => ({
      ready,
      me,
      signIn: async (email, password, totp) => {
        await apiLogin(email.trim(), password, totp.trim(), Device.modelName ?? 'mobile');
        await load();
      },
      signOut: async () => {
        await apiLogout();
        setMe(null);
      },
    }),
    [ready, me, load],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth doit être utilisé dans AuthProvider');
  return ctx;
}
