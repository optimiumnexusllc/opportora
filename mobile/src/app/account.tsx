import { router, Stack } from 'expo-router';
import * as WebBrowser from 'expo-web-browser';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import { API_URL } from '../lib/api';
import { useAuth } from '../lib/auth';
import { date } from '../lib/format';
import { t } from '../lib/i18n';
import { colors } from '../lib/theme';

export default function Account() {
  const { me, signOut } = useAuth();
  if (!me) return null;
  return (
    <View style={{ padding: 16, gap: 12 }}>
      <Stack.Screen options={{ title: t('account') }} />
      <View style={s.card}>
        <Text style={s.h1}>{me.company.name}</Text>
        <Text style={s.meta}>{me.user.email} · {me.company.country}</Text>
        {me.subscription ? (
          <Text style={s.body}>
            {t('plan')} : {me.subscription.plan} ({me.subscription.status}) {t('until')} {date(me.subscription.until)}
          </Text>
        ) : null}
      </View>
      <Pressable style={s.btnGhost} onPress={() => WebBrowser.openBrowserAsync(`${API_URL}/app/profil`)}>
        <Text style={{ color: colors.green, fontWeight: '700', textAlign: 'center' }}>{t('manageWeb')}</Text>
      </Pressable>
      <Pressable
        style={s.btn}
        onPress={async () => {
          await signOut();
          router.replace('/login');
        }}
      >
        <Text style={{ color: '#fff', fontWeight: '700' }}>{t('logout')}</Text>
      </Pressable>
    </View>
  );
}

const s = StyleSheet.create({
  card: { backgroundColor: colors.card, borderColor: colors.line, borderWidth: 1, borderRadius: 10, padding: 16 },
  h1: { fontSize: 20, fontWeight: '700', color: colors.ink },
  meta: { color: colors.muted, marginTop: 4 },
  body: { color: colors.ink, marginTop: 10 },
  btn: { backgroundColor: colors.red, borderRadius: 8, padding: 14, alignItems: 'center' },
  btnGhost: { borderColor: colors.green, borderWidth: 1.5, borderRadius: 8, padding: 14 },
});
