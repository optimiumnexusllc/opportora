"""Textes de l'interface en français et en anglais (les deux langues d'affaires les plus répandues en Afrique)."""
LANGS = ("fr", "en")

STRINGS: dict[str, tuple[str, str]] = {
    "tagline": ("Veille des marchés publics en Afrique", "Public tender monitoring across Africa"),
    "nav_tenders": ("Mes appels d'offres", "My tenders"),
    "nav_profile": ("Profil de veille", "Alert profile"),
    "nav_billing": ("Abonnement", "Subscription"),
    "nav_logout": ("Sortir", "Log out"),
    "nav_pricing": ("Tarifs", "Pricing"),
    "nav_login": ("Connexion", "Log in"),
    "cta_trial": ("Essai gratuit", "Free trial"),
    "hero_title": ("Chaque matin, les appels d'offres d'Afrique faits pour votre entreprise.",
                   "Every morning, the African tenders that fit your business."),
    "hero_text": ("{app} lit chaque jour les portails officiels des marchés publics africains, ceux des communautés "
                  "régionales et des bailleurs (Banque mondiale, BAD, ONU…), pour couvrir les 54 pays du continent. Vous recevez seulement les avis qui "
                  "correspondent à votre métier, avec un résumé clair et la liste des pièces à fournir.",
                  "{app} reads Africa's official procurement portals every day, plus regional bodies and donors "
                  "(World Bank, AfDB, UN…), to cover all 54 countries on the continent. You only receive the notices that match your business, "
                  "with a clear summary and the list of documents to submit."),
    "cta_try": ("Essayer {days} jours gratuitement", "Try free for {days} days"),
    "how": ("Comment ça marche", "How it works"),
    "how1_t": ("1. Lecture des portails", "1. Portals are read"),
    "how1": ("Des agents de navigation parcourent chaque jour plus de 70 portails nationaux et internationaux, même lents ou complexes, et lisent les API officielles quand elles existent.",
             "Browsing agents visit 70+ national and international portals every day, even slow or complex ones, and use official APIs where available."),
    "how2_t": ("2. Analyse de chaque avis", "2. Every notice is analysed"),
    "how2": ("Un agent d'analyse lit l'avis et le dossier d'appel d'offres, en tire l'objet, l'acheteur, le montant, la date limite et la check-list des pièces.",
             "An analysis agent reads the notice and tender documents and extracts subject, buyer, amount, deadline and the document checklist."),
    "how3_t": ("3. Envoi ciblé", "3. Targeted alerts"),
    "how3": ("Seuls les avis qui correspondent à vos secteurs, vos pays et votre capacité vous parviennent, par e-mail, WhatsApp ou Telegram.",
             "Only notices matching your sectors, countries and capacity reach you, by e-mail, WhatsApp or Telegram."),
    "pricing_title": ("Tarifs mensuels par entreprise", "Monthly pricing per company"),
    "per_month": ("/ mois", "/ month"),
    "start": ("Commencer", "Get started"),
    "pay_note": ("Paiement par Mobile Money (Orange, MTN, Moov, Wave, M-Pesa…) ou carte bancaire. Sans engagement.",
                 "Pay by mobile money (Orange, MTN, Moov, Wave, M-Pesa…) or card. Cancel anytime."),
    "signup_title": ("Créer le compte de votre entreprise", "Create your company account"),
    "company_name": ("Raison sociale", "Company name"),
    "hq_country": ("Pays du siège", "Head office country"),
    "your_sectors": ("Vos secteurs", "Your sectors"),
    "keywords_hint": ("Mots-clés (séparés par des virgules)", "Keywords (comma-separated)"),
    "keywords_ph": ("ex. groupe électrogène, câblage réseau, fournitures scolaires", "e.g. generator, network cabling, school supplies"),
    "your_name": ("Votre nom", "Your name"),
    "email": ("E-mail", "E-mail"),
    "password8": ("Mot de passe (8 caractères minimum)", "Password (8 characters minimum)"),
    "password": ("Mot de passe", "Password"),
    "language": ("Langue", "Language"),
    "start_trial": ("Démarrer l'essai gratuit", "Start free trial"),
    "login_title": ("Connexion", "Log in"),
    "login_btn": ("Se connecter", "Log in"),
    "no_account": ("Pas encore de compte ?", "No account yet?"),
    "bad_login": ("E-mail ou mot de passe incorrect", "Wrong e-mail or password"),
    "tenders_for": ("Appels d'offres pour", "Tenders for"),
    "expired": ("Votre abonnement a expiré : la veille est suspendue.", "Your subscription has expired: monitoring is paused."),
    "renew": ("Renouveler", "Renew"),
    "trial_until": ("Essai gratuit jusqu'au", "Free trial until"),
    "choose_plan": ("Choisir une formule", "Choose a plan"),
    "fill_profile": ("Indiquez vos secteurs et mots-clés pour recevoir des avis :", "Add your sectors and keywords to receive notices:"),
    "complete_profile": ("compléter le profil", "complete your profile"),
    "deadline": ("limite", "deadline"),
    "relevance": ("pertinence", "relevance"),
    "followed": ("suivi", "followed"),
    "applied": ("offre déposée", "bid submitted"),
    "none_yet": ("Aucun appel d'offres pour le moment. La veille tourne chaque matin ; les avis qui vous correspondent apparaîtront ici et dans votre boîte e-mail.",
                 "No tenders yet. Monitoring runs every morning; matching notices will appear here and in your inbox."),
    "back": ("← Retour", "← Back"),
    "ref": ("Réf.", "Ref."),
    "deadline_full": ("Date limite", "Deadline"),
    "to_check": ("à vérifier", "to be confirmed"),
    "amount": ("Montant", "Amount"),
    "not_stated": ("non indiqué", "not stated"),
    "relevance_full": ("Pertinence", "Relevance"),
    "summary": ("Résumé", "Summary"),
    "see_original": ("Voir l'avis original", "See the original notice"),
    "checklist": ("Check-list des pièces à fournir", "Documents to submit"),
    "checklist_note": ("Liste établie à partir de l'avis. Le dossier officiel fait foi.",
                       "List drawn from the notice. The official tender document prevails."),
    "follow": ("Suivre cet appel d'offres", "Follow this tender"),
    "i_applied": ("J'ai déposé mon offre", "I submitted a bid"),
    "not_for_me": ("Pas pour moi", "Not for me"),
    "profile_saved": ("Profil enregistré. Il s'applique dès la prochaine veille.", "Profile saved. It applies from the next run."),
    "sectors": ("Secteurs", "Sectors"),
    "countries_watched": ("Pays surveillés", "Countries monitored"),
    "keywords": ("Mots-clés recherchés", "Keywords"),
    "excluded": ("Mots-clés à exclure", "Excluded keywords"),
    "min_amount": ("Montant minimum", "Minimum amount"),
    "max_amount": ("Montant maximum", "Maximum amount"),
    "where_alerts": ("Où recevoir les alertes", "Where to receive alerts"),
    "save": ("Enregistrer", "Save"),
    "current_plan": ("Formule actuelle", "Current plan"),
    "trial": ("essai gratuit", "free trial"),
    "valid_until": ("valable jusqu'au", "valid until"),
    "expired_since": ("expirée depuis le", "expired on"),
    "pay_month": ("Payer 1 mois", "Pay 1 month"),
    "history": ("Historique", "History"),
    "date": ("Date", "Date"),
    "plan": ("Formule", "Plan"),
    "status": ("Statut", "Status"),
    "footer": ("Veille des marchés publics pour les PME africaines. Les avis sont repris des portails officiels ; vérifiez toujours le dossier original avant de soumettre.",
               "Public tender monitoring for African SMEs. Notices come from official portals; always check the original tender document before bidding."),
    "email_hello": ("Bonjour {name},<br>voici les <strong>{n}</strong> appel(s) d'offres publiés qui correspondent à votre profil.",
                    "Hello {name},<br>here are the <strong>{n}</strong> newly published tender(s) matching your profile."),
    "email_docs": ("Pièces à préparer", "Documents to prepare"),
    "email_more": ("… et {n} autres dans votre espace.", "… and {n} more in your account."),
    "email_footer": ("Le dossier officiel fait foi. Modifier mes critères :", "The official tender document prevails. Change my criteria:"),
    "email_subject": ("{app} : {n} nouvel(s) appel(s) d'offres pour vous", "{app}: {n} new tender(s) for you"),
    "all_regions": ("Toutes les régions", "All regions"),
}

SECTORS = {
    "informatique": ("Informatique & télécoms", "IT & telecoms"),
    "btp": ("BTP & travaux", "Construction & works"),
    "fournitures_bureau": ("Fournitures & mobilier", "Supplies & furniture"),
    "sante": ("Santé & médical", "Health & medical"),
    "energie": ("Énergie & solaire", "Energy & solar"),
    "transport_vehicules": ("Transport & véhicules", "Transport & vehicles"),
    "conseil_etudes": ("Conseil, études & formation", "Consulting, studies & training"),
    "nettoyage_securite": ("Nettoyage & sécurité", "Cleaning & security"),
    "agriculture": ("Agriculture & élevage", "Agriculture & livestock"),
    "communication_evenementiel": ("Communication & événementiel", "Communication & events"),
    "eau_environnement": ("Eau, assainissement & environnement", "Water, sanitation & environment"),
    "education": ("Éducation", "Education"),
}


def translator(lang: str):
    i = 1 if lang == "en" else 0

    def t(key: str, **kw) -> str:
        pair = STRINGS.get(key)
        text = pair[i] if pair else key
        return text.format(**kw) if kw else text

    return t


def sector_label(code: str, lang: str) -> str:
    pair = SECTORS.get(code)
    return pair[1 if lang == "en" else 0] if pair else code
