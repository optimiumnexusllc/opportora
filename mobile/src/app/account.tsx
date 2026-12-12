import { router, Stack } from 'expo-router';
import * as WebBrowser from 'expo-web-browser';
import { useMemo } from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import { API_URL } from '../lib/api';
import { useAuth } from '../lib/auth';
import { date } from '../lib/format';
import { t } from '../lib/i18n';
import { useTheme, type Palette } from '../lib/theme';

export default function Account() {
  const { me, signOut } = useAuth();
  const { colors, brand } = useTheme();
  const s = useMemo(() => styles(colors), [colors]);
  if (!me) return null;
  return (
    <View style={{ padding: 16, gap: 12 }}>
      <Stack.Screen options={{ title: t('account') }} />
      <View style={s.card}>
        <Text style={s.h1}>{me.company.name}</Text>
        <Text style={s.meta}>{me.user.email} — {me.company.country}</Text>
        {me.subscription ? (
          <Text style={s.body}>
            {t('plan')} : {me.subscription.plan} ({me.subscription.status}) {t('until')} {date(me.subscription.until)}
          </Text>
        ) : null}
      </View>
      <Pressable style={s.btnGhost} onPress={() => WebBrowser.openBrowserAsync(`${API_URL}/app/profil`)} accessibilityRole="link">
        <Text style={{ color: colors.primary, fontWeight: '700', textAlign: 'center' }}>{t('manageWeb')}</Text>
      </Pressable>
      <Pressable
        style={s.btn}
        accessibilityRole="button"
        onPress={async () => {
          await signOut();
          router.replace('/login');
        }}
      >
        <Text style={{ color: colors.danger, fontWeight: '700' }}>{t('logout')}</Text>
      </Pressable>
      {brand.support_email ? <Text style={[s.meta, { textAlign: 'center' }]}>{brand.support_email}</Text> : null}
    </View>
  );
}

const styles = (c: Palette) => StyleSheet.create({
  card: { backgroundColor: c.card, borderColor: c.line, borderWidth: 1, borderRadius: c.radius + 2, padding: 16 },
  h1: { fontSize: 20, fontWeight: '700', color: c.ink },
  meta: { color: c.muted, marginTop: 4 },
  body: { color: c.ink, marginTop: 10 },
  btn: { borderColor: c.danger, borderWidth: 1.5, borderRadius: c.radius, padding: 14, alignItems: 'center' },
  btnGhost: { borderColor: c.line, borderWidth: 1.5, borderRadius: c.radius, padding: 14, backgroundColor: c.card },
});
