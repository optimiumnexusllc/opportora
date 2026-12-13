type Lang = 'fr' | 'en';

const STRINGS = {
  login: ['Connexion', 'Log in'],
  email: ['E-mail', 'E-mail'],
  password: ['Mot de passe', 'Password'],
  totp: ['Code de double authentification (si activée)', 'Two-factor code (if enabled)'],
  signIn: ['Se connecter', 'Log in'],
  noAccount: ["Pas encore de compte ? Créez-le sur le site.", 'No account yet? Create one on the website.'],
  tenders: ["Appels d'offres", 'Tenders'],
  empty: ["Aucun appel d'offres pour le moment. La veille tourne chaque matin.", 'No tenders yet. Monitoring runs every morning.'],
  deadline: ['Date limite', 'Deadline'],
  amount: ['Montant', 'Amount'],
  relevance: ['Pertinence', 'Relevance'],
  summary: ['Résumé', 'Summary'],
  checklist: ['Pièces à fournir', 'Documents to submit'],
  original: ["Voir l'avis original", 'See the original notice'],
  follow: ['Suivre', 'Follow'],
  applied: ["J'ai déposé mon offre", 'I submitted a bid'],
  dismiss: ['Pas pour moi', 'Not for me'],
  openIntl: ['Ouvert aux étrangers', 'Open to foreign bidders'],
  account: ['Mon compte', 'My account'],
  plan: ['Formule', 'Plan'],
  until: ["jusqu'au", 'until'],
  manageWeb: ['Gérer le profil, la sécurité et l\'abonnement sur le site', 'Manage profile, security and billing on the website'],
  logout: ['Se déconnecter', 'Log out'],
  error: ['Une erreur est survenue', 'Something went wrong'],
  retry: ['Réessayer', 'Retry'],
  relevanceOf: ['Pertinence {n} sur 100', 'Relevance {n} out of 100'],
  actionFailed: ["L'action n'a pas pu être enregistrée. Vérifiez la connexion et réessayez.", 'The action could not be saved. Check your connection and try again.'],
  done: ['fait', 'done'],
} satisfies Record<string, [string, string]>;

let current: Lang = 'fr';

export function setLang(lang: string | undefined) {
  current = lang === 'en' ? 'en' : 'fr';
}

export function t(key: keyof typeof STRINGS, vars: Record<string, string | number> = {}): string {
  return STRINGS[key][current === 'en' ? 1 : 0].replace(/\{(\w+)\}/g, (_, k: string) => String(vars[k] ?? ''));
}
