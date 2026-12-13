/**
 * Thème de l'application, piloté par la marque (marque blanche).
 * 1. Couleurs de la marque fixées à la compilation (app.config.ts, variables OPP_*) : premier affichage immédiat.
 * 2. Puis configuration publique servie par /api/brand : un changement de couleurs dans la console
 *    s'applique sans republier l'application. Gardée en cache pour un démarrage hors ligne.
 */
import Constants from 'expo-constants';
import * as SecureStore from 'expo-secure-store';
import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';

import { API_URL } from './api';

export type Palette = {
  ink: string; muted: string; paper: string; card: string; line: string; fieldBorder: string;
  primary: string; primarySoft: string; onPrimary: string;
  accent: string; accentSoft: string; accentStrong: string; onAccentStrong: string;
  danger: string; dangerSoft: string; radius: number;
};

type BrandColors = { ink: string; paper: string; surface: string; primary: string; accent: string; danger: string; on_primary?: string };
export type Brand = { slug: string; name: string; tagline: string; logo_accent: string; logo_url: string | null; colors: BrandColors; radius: number; support_email: string };

const CACHE_KEY = 'opportora.brand';
const HEX = /^#[0-9a-fA-F]{6}$/;

const FALLBACK: Brand = {
  slug: 'opportora', name: 'Opportora', tagline: '', logo_accent: 'or', logo_url: null, radius: 6,
  support_email: 'support@opportora.com',
  colors: { ink: '#14213D', paper: '#F6F7F9', surface: '#FFFFFF', primary: '#0F6E5C', accent: '#B07F12', danger: '#B42318' },
};

function mix(a: string, b: string, weight: number): string {
  const pa = [1, 3, 5].map((i) => parseInt(a.slice(i, i + 2), 16));
  const pb = [1, 3, 5].map((i) => parseInt(b.slice(i, i + 2), 16));
  return '#' + pa.map((v, i) => Math.round(v * weight + pb[i] * (1 - weight)).toString(16).padStart(2, '0')).join('');
}

function luminance(hex: string): number {
  const c = [1, 3, 5].map((i) => {
    const v = parseInt(hex.slice(i, i + 2), 16) / 255;
    return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
}

function readableOn(bg: string, ink: string): string {
  const l = luminance(bg);
  return 1.05 / (l + 0.05) >= (l + 0.05) / (luminance(ink) + 0.05) ? '#FFFFFF' : ink;
}

function sanitize(input: unknown): Brand | null {
  const b = input as Partial<Brand> | null;
  if (!b || typeof b.name !== 'string' || !b.colors) return null;
  const colors = { ...FALLBACK.colors };
  for (const k of Object.keys(colors) as (keyof BrandColors)[]) {
    const v = (b.colors as BrandColors)[k];
    if (typeof v === 'string' && HEX.test(v)) colors[k] = v;
  }
  return { ...FALLBACK, ...b, colors, radius: typeof b.radius === 'number' ? Math.min(20, Math.max(0, b.radius)) : FALLBACK.radius };
}

export function paletteOf(brand: Brand): Palette {
  const c = brand.colors;
  return {
    ink: c.ink, paper: c.paper, card: c.surface, muted: mix(c.ink, c.surface, 0.66), line: mix(c.ink, c.surface, 0.14),
    fieldBorder: mix(c.ink, c.surface, 0.55), // contour des champs : 3:1 au moins (WCAG 1.4.11)
    primary: c.primary, primarySoft: mix(c.primary, c.surface, 0.1), onPrimary: readableOn(c.primary, c.ink),
    accent: c.accent, accentSoft: mix(c.accent, c.surface, 0.14),
    // or assombri pour les boutons : texte lisible à 4,5:1 au moins (WCAG 1.4.3)
    accentStrong: mix(c.accent, c.ink, 0.7), onAccentStrong: readableOn(mix(c.accent, c.ink, 0.7), c.ink),
    danger: c.danger, dangerSoft: mix(c.danger, c.surface, 0.1),
    radius: brand.radius,
  };
}

function buildBrand(): Brand {
  const extra = (Constants.expoConfig?.extra as { brand?: unknown } | undefined)?.brand;
  return sanitize(extra) ?? FALLBACK;
}

type ThemeValue = { brand: Brand; colors: Palette; logoParts: [string, string, string] };
const ThemeContext = createContext<ThemeValue | null>(null);

export function ThemeProvider({ children }: { children: ReactNode }) {
  const [brand, setBrand] = useState<Brand>(buildBrand);

  useEffect(() => {
    let alive = true;
    SecureStore.getItemAsync(CACHE_KEY).then((raw) => {
      const cached = raw ? sanitize(JSON.parse(raw)) : null;
      if (alive && cached) setBrand(cached);
    }).catch(() => undefined);
    fetch(`${API_URL}/api/brand`, { headers: { Accept: 'application/json' } })
      .then((r) => (r.ok ? r.json() : null))
      .then((data) => {
        const fresh = sanitize(data);
        if (alive && fresh) {
          setBrand(fresh);
          SecureStore.setItemAsync(CACHE_KEY, JSON.stringify(fresh)).catch(() => undefined);
        }
      })
      .catch(() => undefined); // hors ligne : la marque compilée ou en cache reste affichée
    return () => { alive = false; };
  }, []);

  const value = useMemo<ThemeValue>(() => {
    const accent = brand.logo_accent;
    const i = accent ? brand.name.toLowerCase().indexOf(accent.toLowerCase()) : -1;
    const parts: [string, string, string] = i < 0 ? [brand.name, '', '']
      : [brand.name.slice(0, i), brand.name.slice(i, i + accent.length), brand.name.slice(i + accent.length)];
    return { brand, colors: paletteOf(brand), logoParts: parts };
  }, [brand]);

  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>;
}

export function useTheme(): ThemeValue {
  const v = useContext(ThemeContext);
  if (!v) throw new Error('useTheme doit être utilisé dans ThemeProvider');
  return v;
}
