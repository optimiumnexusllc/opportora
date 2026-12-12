/**
 * Configuration Expo par marque (marque blanche) : une même base de code, une application par marque.
 * Les valeurs par défaut viennent de app.json ; chaque profil EAS peut les surcharger avec des variables :
 *   OPP_APP_NAME, OPP_APP_SLUG, OPP_BUNDLE_ID, OPP_SCHEME, OPP_API_URL, OPP_BRAND_SLUG,
 *   OPP_COLOR_PRIMARY, OPP_COLOR_ACCENT, OPP_COLOR_INK, OPP_COLOR_PAPER, OPP_LOGO_ACCENT, OPP_EAS_PROJECT_ID
 * Les couleurs servent au premier affichage ; l'application lit ensuite /api/brand sur le domaine de la marque.
 */
import type { ConfigContext, ExpoConfig } from 'expo/config';

const env = (key: string): string | undefined => {
  const v = process.env[key];
  return v && v.trim() ? v.trim() : undefined;
};
const hex = (key: string, fallback: string): string => {
  const v = env(key);
  return v && /^#[0-9a-fA-F]{6}$/.test(v) ? v : fallback;
};

export default ({ config }: ConfigContext): ExpoConfig => {
  const name = env('OPP_APP_NAME') ?? config.name ?? 'Opportora';
  const bundle = env('OPP_BUNDLE_ID') ?? 'com.opportora.app';
  const apiUrl = env('OPP_API_URL') ?? (config.extra?.apiUrl as string) ?? 'https://opportora.com';
  const primary = hex('OPP_COLOR_PRIMARY', '#0F6E5C');
  const paper = hex('OPP_COLOR_PAPER', '#F6F7F9');
  const plugins = (config.plugins ?? []).map((p) =>
    Array.isArray(p) && p[0] === 'expo-notifications' ? ['expo-notifications', { ...(p[1] as object), color: primary }] : p,
  ) as ExpoConfig['plugins'];

  return {
    ...config,
    name,
    slug: env('OPP_APP_SLUG') ?? config.slug ?? 'opportora',
    scheme: env('OPP_SCHEME') ?? (config.scheme as string) ?? 'opportora',
    ios: { ...config.ios, bundleIdentifier: bundle },
    android: {
      ...config.android,
      package: bundle,
      adaptiveIcon: { ...config.android?.adaptiveIcon, backgroundColor: paper },
    },
    plugins,
    extra: {
      ...config.extra,
      apiUrl,
      brand: {
        slug: env('OPP_BRAND_SLUG') ?? 'opportora',
        name,
        tagline: '',
        logo_accent: env('OPP_LOGO_ACCENT') ?? (name === 'Opportora' ? 'or' : ''),
        logo_url: null,
        radius: 6,
        support_email: '',
        colors: {
          ink: hex('OPP_COLOR_INK', '#14213D'), paper, surface: '#FFFFFF', primary,
          accent: hex('OPP_COLOR_ACCENT', '#B07F12'), danger: '#B42318',
        },
      },
      eas: { ...(config.extra?.eas as object), projectId: env('OPP_EAS_PROJECT_ID') ?? (config.extra?.eas as { projectId?: string })?.projectId ?? '' },
    },
  };
};
