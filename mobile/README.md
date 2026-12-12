# Application mobile SikaTenders (Android et iOS)

Application Expo (React Native, SDK 58, Expo Router) : connexion avec double authentification,
liste des appels d'offres, fiche détaillée (résumé, check-list, lien vers l'avis), suivi des candidatures,
notifications push à chaque nouvelle alerte.

## Sécurité
- HTTPS obligatoire en production (refus au démarrage sinon).
- Jeton d'accès de 15 minutes gardé en mémoire ; jeton de rafraîchissement dans le trousseau chiffré du téléphone
  (Keychain iOS / Keystore Android, accessible seulement quand l'appareil est déverrouillé, jamais sauvegardé).
- Rotation du jeton à chaque usage ; si un jeton volé est réutilisé, le serveur ferme toutes les sessions.
- Aucune autorisation Android superflue (stockage, micro, superposition bloqués).

## Développement
```bash
npm install
npm run typecheck
EXPO_PUBLIC_API_URL=http://192.168.1.10:8000 npx expo start   # serveur local
```

## Publication (EAS, sans Mac ni Android Studio)
1. `npx eas-cli@latest login` puis `npx eas-cli@latest init` : renseigne `extra.eas.projectId` dans `app.json`
   (indispensable pour les notifications push).
2. Remplacez les icônes de `assets/` par celles de la marque.
3. `npm run build:android` (fichier .aab pour Google Play) et `npm run build:ios` (pour l'App Store).
4. `npx eas-cli@latest submit -p android` / `-p ios` (comptes Google Play Console et Apple Developer requis).

Le workflow GitHub `mobile.yml` vérifie le code à chaque modification et lance les builds EAS
quand le secret `EXPO_TOKEN` est configuré.
