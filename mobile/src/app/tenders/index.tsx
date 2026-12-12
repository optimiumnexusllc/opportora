import { Link, Stack, useFocusEffect } from 'expo-router';
import { useCallback, useState } from 'react';
import { FlatList, Pressable, RefreshControl, StyleSheet, Text, View } from 'react-native';

import { api, type Tender } from '../../lib/api';
import { date, money } from '../../lib/format';
import { t } from '../../lib/i18n';
import { colors } from '../../lib/theme';

export default function Tenders() {
  const [items, setItems] = useState<Tender[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setItems((await api.matches()).filter((m) => m.status !== 'dismissed'));
    } catch (e) {
      setError(e instanceof Error ? e.message : t('error'));
    } finally {
      setLoading(false);
    }
  }, []);

  useFocusEffect(
    useCallback(() => {
      load();
    }, [load]),
  );

  return (
    <>
      <Stack.Screen
        options={{
          title: t('tenders'),
          headerRight: () => (
            <Link href="/account" style={{ color: colors.green, fontWeight: '700' }}>
              {t('account')}
            </Link>
          ),
        }}
      />
      <FlatList
        data={items}
        keyExtractor={(i) => String(i.id)}
        contentContainerStyle={{ padding: 14 }}
        refreshControl={<RefreshControl refreshing={loading} onRefresh={load} tintColor={colors.green} />}
        ListEmptyComponent={!loading ? <Text style={s.empty}>{error ?? t('empty')}</Text> : undefined}
        renderItem={({ item }) => (
          <Link href={{ pathname: '/tenders/[id]', params: { id: String(item.id) } }} asChild>
            <Pressable style={s.card}>
              <View style={{ flex: 1 }}>
                <Text style={s.title} numberOfLines={3}>{item.title}</Text>
                <Text style={s.meta}>
                  {item.country}
                  {item.buyer ? ` · ${item.buyer}` : ''}
                  {item.deadline ? ` · ${t('deadline')} ${date(item.deadline)}` : ''}
                </Text>
                {item.amount ? <Text style={s.meta}>{money(item.amount, item.currency)}</Text> : null}
                {item.international ? <Text style={s.pill}>{t('openIntl')}</Text> : null}
              </View>
              <Text style={s.score}>{Math.round(item.score ?? 0)}</Text>
            </Pressable>
          </Link>
        )}
      />
    </>
  );
}

const s = StyleSheet.create({
  card: { flexDirection: 'row', gap: 10, backgroundColor: colors.card, borderColor: colors.line, borderWidth: 1, borderRadius: 10, padding: 14, marginBottom: 10 },
  title: { fontSize: 16, fontWeight: '700', color: colors.green, marginBottom: 4 },
  meta: { color: colors.muted, fontSize: 13 },
  pill: { alignSelf: 'flex-start', marginTop: 6, backgroundColor: colors.greenSoft, color: colors.green, fontWeight: '700', fontSize: 12, paddingHorizontal: 8, paddingVertical: 2, borderRadius: 99, overflow: 'hidden' },
  score: { fontSize: 22, fontWeight: '800', color: colors.gold },
  empty: { textAlign: 'center', color: colors.muted, marginTop: 40, paddingHorizontal: 20 },
});
