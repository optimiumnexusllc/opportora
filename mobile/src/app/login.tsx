import { router } from 'expo-router';
import { useMemo, useState } from 'react';
import { Image, KeyboardAvoidingView, Platform, Pressable, StyleSheet, Text, TextInput, View } from 'react-native';

import { API_URL } from '../lib/api';
import { useAuth } from '../lib/auth';
import { t } from '../lib/i18n';
import { useTheme, type Palette } from '../lib/theme';

export default function Login() {
  const { signIn } = useAuth();
  const { colors, brand, logoParts } = useTheme();
  const s = useMemo(() => styles(colors), [colors]);
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [totp, setTotp] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async () => {
    setBusy(true);
    setError(null);
    try {
      await signIn(email, password, totp);
      setPassword('');
      router.replace('/tenders');
    } catch (e) {
      setError(e instanceof Error ? e.message : t('error'));
    } finally {
      setBusy(false);
    }
  };

  return (
    <KeyboardAvoidingView style={s.wrap} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
      {brand.logo_url ? (
        <Image source={{ uri: brand.logo_url.startsWith('http') ? brand.logo_url : `${API_URL}${brand.logo_url}` }}
          style={s.logo} resizeMode="contain" accessibilityLabel={brand.name} />
      ) : (
        <Text style={s.brand} accessibilityRole="header">
          {logoParts[0]}<Text style={{ color: colors.accent }}>{logoParts[1]}</Text>{logoParts[2]}
        </Text>
      )}
      {brand.tagline ? <Text style={s.tagline}>{brand.tagline}</Text> : null}
      <View style={s.card}>
        <Text style={s.title}>{t('login')}</Text>
        {error ? <Text style={s.error} accessibilityRole="alert" accessibilityLiveRegion="assertive">{error}</Text> : null}
        <Text style={s.label}>{t('email')}</Text>
        <TextInput style={s.input} value={email} onChangeText={setEmail} autoCapitalize="none" autoComplete="email"
          keyboardType="email-address" textContentType="username" accessibilityLabel={t('email')} />
        <Text style={s.label}>{t('password')}</Text>
        <TextInput style={s.input} value={password} onChangeText={setPassword} secureTextEntry
          autoComplete="current-password" textContentType="password" accessibilityLabel={t('password')} />
        <Text style={s.label}>{t('totp')}</Text>
        <TextInput style={s.input} value={totp} onChangeText={setTotp} keyboardType="number-pad" maxLength={6}
          autoComplete="one-time-code" textContentType="oneTimeCode" accessibilityLabel={t('totp')} />
        <Pressable style={[s.btn, busy && { opacity: 0.6 }]} onPress={submit} disabled={busy || !email || !password}
          accessibilityRole="button" accessibilityState={{ disabled: busy || !email || !password, busy }}>
          <Text style={s.btnText}>{t('signIn')}</Text>
        </Pressable>
        <Text style={s.muted}>{t('noAccount')}</Text>
      </View>
    </KeyboardAvoidingView>
  );
}

const styles = (c: Palette) => StyleSheet.create({
  wrap: { flex: 1, justifyContent: 'center', padding: 20, backgroundColor: c.paper },
  brand: { fontSize: 32, fontWeight: '800', letterSpacing: -0.6, textAlign: 'center', color: c.ink },
  logo: { height: 48, width: '70%', alignSelf: 'center' },
  tagline: { textAlign: 'center', color: c.muted, marginTop: 6 },
  card: { backgroundColor: c.card, borderRadius: c.radius + 2, borderWidth: 1, borderColor: c.line, padding: 20, marginTop: 24 },
  title: { fontSize: 22, fontWeight: '700', marginBottom: 12, color: c.ink },
  label: { fontWeight: '600', marginTop: 10, marginBottom: 4, color: c.ink },
  input: { borderWidth: 1, borderColor: c.fieldBorder, borderRadius: c.radius, padding: 12, fontSize: 16, backgroundColor: c.card, color: c.ink },
  btn: { backgroundColor: c.primary, borderRadius: c.radius, padding: 14, alignItems: 'center', marginTop: 18 },
  btnText: { color: c.onPrimary, fontWeight: '700', fontSize: 16 },
  error: { backgroundColor: c.dangerSoft, color: c.danger, padding: 10, borderRadius: c.radius, marginBottom: 6 },
  muted: { color: c.muted, marginTop: 14, textAlign: 'center' },
});
