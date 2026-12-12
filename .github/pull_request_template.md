## Objet
<!-- Ce que change cette demande, et pourquoi -->

## Vérifications
- [ ] Les tests passent (`make test`) et le lint aussi (`make lint`)
- [ ] Migration Alembic ajoutée si les modèles changent (`make migration m="..."`), avec valeurs par défaut sûres
- [ ] Aucun secret, aucune donnée client dans le code ou les journaux
- [ ] Impact sécurité examiné (authentification, droits, données d'une autre entreprise, CSRF)
- [ ] Textes ajoutés en français et en anglais (`app/i18n.py`)
