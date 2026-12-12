export function money(amount: number | null, currency: string): string {
  if (!amount) return '—';
  const label = currency === 'XOF' || currency === 'XAF' ? 'FCFA' : currency;
  return `${Math.round(amount).toLocaleString('fr-FR').replace(/ |,/g, ' ')} ${label}`;
}

export function date(value: string | null): string {
  if (!value) return '—';
  const d = new Date(value);
  return `${String(d.getUTCDate()).padStart(2, '0')}/${String(d.getUTCMonth() + 1).padStart(2, '0')}/${d.getUTCFullYear()}`;
}
