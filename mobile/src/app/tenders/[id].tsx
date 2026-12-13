import { router, Stack, useLocalSearchParams } from 'expo-router';
import * as WebBrowser from 'expo-web-browser';
import { useEffect, useMemo, useState } from 'react';
import { ActivityIndicator, Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';

import { api, type Tender } from '../../lib/api';
import { date, money } from '../../lib/format';
import { t } from '../../lib/i18n';
import { useTheme, type Palette } from '../../lib/theme';

function useStyles() {
  const { colors } = useTheme();
  return { colors, s: useMemo(() => styles(colors), [colors]) };
}

export default function TenderDetail() {
  const { colors, s } = useStyles();
  const { id } = useLocalSearchParams<{ id: string }>();
  const [tender, setTender] = useState<Tender | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  useEffect(() => {
    let alive = true; // écran quitté avant la réponse : rien n'est mis à jour
    api.tender(Number(id))
      .then((data) => { if (alive) setTender(data); })
      .catch((e: unknown) => { if (alive) setError(e instanceof Error ? e.message : t('error')); });
    return () => { alive = false; };
  }, [id]);

  const setStatus = async (status: 'saved' | 'applied' | 'dismissed') => {
    if (!tender?.match_id || busy) return; // un seul envoi à la fois (double appui)
    setBusy(true);
    setActionError(null);
    try {
      await api.setStatus(tender.match_id, status);
      if (status === 'dismissed') router.back();
      else setTender({ ...tender, status });
    } catch {
      setActionError(t('actionFailed'));
    } finally {
      setBusy(false);
    }
  };

  if (error) return <Text style={s.empty}>{error}</Text>;
  if (!tender) return <ActivityIndicator style={{ marginTop: 40 }} color={colors.primary} />;

  return (
    <ScrollView contentContainerStyle={{ padding: 16, paddingBottom: 40 }}>
      <Stack.Screen options={{ title: tender.reference || t('tenders') }} />
      <Text style={s.h1}>{tender.title}</Text>
      <Text style={s.meta}>{tender.country} · {tender.zone}{tender.buyer ? ` · ${tender.buyer}` : ''}</Text>
      <View style={s.row} accessibilityRole="summary">
        <Kpi label={t('deadline')} value={date(tender.deadline)} />
        <Kpi label={t('amount')} value={money(tender.amount, tender.currency)} />
        <Kpi label={t('relevance')} value={`${Math.round(tender.score ?? 0)}/100`} />
      </View>
      <View style={s.card}>
        <Text style={s.h2}>{t('summary')}</Text>
        <Text style={s.body}>{tender.summary}</Text>
        {tender.url.startsWith('https://') ? (
          <Pressable onPress={() => WebBrowser.openBrowserAsync(tender.url)} accessibilityRole="link" hitSlop={8}>
            <Text style={s.link}>{t('original')} →</Text>
          </Pressable>
        ) : null}
      </View>
      <View style={s.card}>
        <Text style={s.h2}>{t('checklist')}</Text>
        {tender.checklist.map((item, i) => (
          <Text key={i} style={s.body}>{i + 1}. {item}</Text>
        ))}
      </View>
      {tender.match_id ? (
        <View style={{ gap: 8 }}>
          {actionError ? <Text style={s.error} accessibilityRole="alert" accessibilityLiveRegion="polite">{actionError}</Text> : null}
          <Btn label={t('follow')} onPress={() => setStatus('saved')} active={tender.status === 'saved'} busy={busy} />
          <Btn label={t('applied')} onPress={() => setStatus('applied')} active={tender.status === 'applied'} busy={busy} gold />
          <Btn label={t('dismiss')} onPress={() => setStatus('dismissed')} busy={busy} ghost />
        </View>
      ) : null}
    </ScrollView>
  );
}

function Kpi({ label, value }: { label: string; value: string }) {
  const { s } = useStyles();
  return (
    <View style={s.kpi} accessible accessibilityLabel={`${label} : ${value}`}>
      <Text style={s.meta}>{label}</Text>
      <Text style={s.kpiValue}>{value}</Text>
    </View>
  );
}

function Btn({ label, onPress, gold, ghost, active, busy }: { label: string; onPress: () => void; gold?: boolean; ghost?: boolean; active?: boolean; busy?: boolean }) {
  const { colors, s } = useStyles();
  const bg = ghost ? 'transparent' : gold ? colors.accentStrong : colors.primary;
  return (
    <Pressable onPress={onPress} disabled={busy}
      accessibilityRole="button" accessibilityLabel={active ? `${label}, ${t('done')}` : label}
      accessibilityState={{ selected: !!active, disabled: !!busy, busy: !!busy }}
      style={[s.btn, { backgroundColor: bg, borderWidth: ghost ? 1.5 : 0, opacity: active || busy ? 0.6 : 1 }]}>
      <Text style={[s.btnText, { color: ghost ? colors.primary : gold ? colors.onAccentStrong : colors.onPrimary }]}>{active ? `✓ ${label}` : label}</Text>
    </Pressable>
  );
}

const styles = (colors: Palette) => StyleSheet.create({
  h1: { fontSize: 20, fontWeight: '700', color: colors.ink, marginBottom: 6 },
  h2: { fontSize: 16, fontWeight: '700', color: colors.ink, marginBottom: 8 },
  meta: { color: colors.muted, fontSize: 13 },
  body: { color: colors.ink, fontSize: 15, lineHeight: 22, marginBottom: 4 },
  row: { flexDirection: 'row', gap: 8, marginVertical: 12 },
  kpi: { flex: 1, backgroundColor: colors.card, borderColor: colors.line, borderWidth: 1, borderRadius: colors.radius + 2, padding: 10 },
  kpiValue: { fontSize: 15, fontWeight: '800', color: colors.ink, marginTop: 2 },
  card: { backgroundColor: colors.card, borderColor: colors.line, borderWidth: 1, borderRadius: colors.radius + 2, padding: 14, marginBottom: 12 },
  link: { color: colors.primary, fontWeight: '700', marginTop: 8 },
  btn: { borderRadius: colors.radius, padding: 14, alignItems: 'center', borderColor: colors.primary },
  btnText: { color: '#fff', fontWeight: '700' },
  empty: { textAlign: 'center', color: colors.muted, marginTop: 40 },
  error: { color: colors.danger, backgroundColor: colors.dangerSoft, padding: 10, borderRadius: colors.radius, fontSize: 14 },
});
