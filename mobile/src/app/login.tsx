import { router } from 'expo-router';
import { useState } from 'react';
import { KeyboardAvoidingView, Platform, Pressable, StyleSheet, Text, TextInput, View } from 'react-native';

import { useAuth } from '../lib/auth';
import { t } from '../lib/i18n';
import { colors } from '../lib/theme';

export default function Login() {
  const { signIn } = useAuth();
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
      <Text style={s.brand}>
        Sika<Text style={{ color: colors.gold }}>Tenders</Text>
      </Text>
      <View style={s.card}>
        <Text style={s.title}>{t('login')}</Text>
        {error ? <Text style={s.error}>{error}</Text> : null}
        <Text style={s.label}>{t('email')}</Text>
        <TextInput style={s.input} value={email} onChangeText={setEmail} autoCapitalize="none" autoComplete="email"
          keyboardType="email-address" textContentType="username" />
        <Text style={s.label}>{t('password')}</Text>
        <TextInput style={s.input} value={password} onChangeText={setPassword} secureTextEntry
          autoComplete="current-password" textContentType="password" />
        <Text style={s.label}>{t('totp')}</Text>
        <TextInput style={s.input} value={totp} onChangeText={setTotp} keyboardType="number-pad" maxLength={6}
          autoComplete="one-time-code" textContentType="oneTimeCode" />
        <Pressable style={[s.btn, busy && { opacity: 0.6 }]} onPress={submit} disabled={busy || !email || !password}>
          <Text style={s.btnText}>{t('signIn')}</Text>
        </Pressable>
        <Text style={s.muted}>{t('noAccount')}</Text>
      </View>
    </KeyboardAvoidingView>
  );
}

const s = StyleSheet.create({
  wrap: { flex: 1, justifyContent: 'center', padding: 20, backgroundColor: colors.paper },
  brand: { fontSize: 32, fontWeight: '700', textAlign: 'center', marginBottom: 24, color: colors.ink, fontFamily: Platform.select({ ios: 'Georgia', default: 'serif' }) },
  card: { backgroundColor: colors.card, borderRadius: 12, borderWidth: 1, borderColor: colors.line, padding: 20 },
  title: { fontSize: 22, fontWeight: '700', marginBottom: 12, color: colors.ink },
  label: { fontWeight: '600', marginTop: 10, marginBottom: 4, color: colors.ink },
  input: { borderWidth: 1, borderColor: colors.line, borderRadius: 8, padding: 12, fontSize: 16, backgroundColor: '#fff' },
  btn: { backgroundColor: colors.green, borderRadius: 8, padding: 14, alignItems: 'center', marginTop: 18 },
  btnText: { color: '#fff', fontWeight: '700', fontSize: 16 },
  error: { backgroundColor: '#F8E3DF', color: colors.red, padding: 10, borderRadius: 8, marginBottom: 6 },
  muted: { color: colors.muted, marginTop: 14, textAlign: 'center' },
});
