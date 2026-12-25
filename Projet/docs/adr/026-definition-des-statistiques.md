# ADR 026 : Définition des statistiques, partagées par le dashboard et le Data Assistant

Date : 25/12/2026 · Auteur : Moufti Firdaous

## Contexte
Le CDC (§6) demande un dashboard avec le nombre de personnes détectées, conformes et non conformes, le taux de conformité, les EPI les plus manquants et l'historique des alertes, filtrable par date, zone et type d'EPI. Le Data Assistant doit répondre aux mêmes questions. Deux sources existent : les **résumés de session** (comptes de personnes, sans détail par EPI) et les **alertes** (un EPI par alerte, validées ou non par le HSE).

## Options étudiées

| Question | Options | Choix et raison |
|---|---|---|
| Où calculer | (a) dans chaque route et dans le Data Assistant · (b) **un module unique de requêtes en lecture seule** | (b) : le dashboard et le Data Assistant donnent toujours les mêmes chiffres |
| Taux de conformité | (a) conformes ÷ personnes · (b) **conformes ÷ (conformes + non conformes)** | (b) : les incertains sont comptés à part (CDC §6), ils ne faussent pas le taux |
| Filtre EPI | (a) appliqué partout · (b) **appliqué aux indicateurs issus des alertes** | (b) : les résumés ne détaillent pas les EPI ; (a) donnerait un chiffre faux |
| Indicateur par EPI | (a) nombre d'alertes · (b) **personnes différentes avec une alerte validée ÷ personnes analysées dans les zones où l'EPI est obligatoire** | (b) : une personne sans casque ni gilet compte une fois par EPI ; l'entrepôt n'est pas compté pour le casque |
| Personne avec plusieurs EPI manquants | (a) fusionner ses alertes en une seule · (b) **garder une alerte par EPI et compter aussi les personnes** | (b) : le HSE valide chaque EPI séparément (C2) ; le dashboard affiche « 4 alertes validées, concernant 3 personnes » et la page Alertes les regroupe à l'écran |
| Alertes comptées | (a) toutes · (b) **validées (confirmées + corrigées), en attente à part, rejetées exclues** | (b) : les alertes automatiques restent distinctes des alertes vérifiées (CDC §9) |
| Journées | (a) UTC · (b) **fuseau de l'utilisateur** (`SAFETY_TIMEZONE`, défaut Africa/Casablanca), calculé **en Python avec le paquet `tzdata`** | (b) : une alerte à 23 h 30 UTC appartient au lendemain dans un fuseau UTC+1. Les règles changent : le Maroc est revenu à UTC+0 le 20/09/2026 (décret 2.26.530) ; PostgreSQL 16.2 et certains systèmes ont encore l'ancienne règle, `tzdata>=2026.6` a la nouvelle et garde l'historique (UTC+1 avant cette date) |

Mesures (Intel i5-10300H, PostgreSQL 16) : dashboard complet (7 indicateurs) sur **2 000 sessions et 10 000 alertes** : **57 ms** en médiane, **17 ms** avec filtres (30 jours, une zone, un EPI). Regrouper les journées en Python plutôt que dans PostgreSQL coûte environ 25 ms sur 10 000 alertes, accepté pour des journées justes.

## Décision
`src/business/stats.py` regroupe des fonctions en lecture seule : `people_summary`, `alert_counts`, `missing_ppe`, `ppe_non_compliance`, `false_alerts`, `alerts_per_day`, `per_zone` et `dashboard`. La route `GET /api/stats` (réservée au HSE) renvoie `dashboard` ; le Data Assistant appellera ces mêmes fonctions comme requêtes prédéfinies. La réponse indique les indicateurs concernés par le filtre EPI (`ppe_filter_applies_to`). Les règles sont détaillées dans `docs/database.md`.

## Conséquences
- Chiffres identiques entre le dashboard et le Data Assistant ; aucune requête libre sur la base.
- Avec un filtre EPI, le dashboard remplace les cartes de personnes et le taux de conformité global par ceux de l'EPI choisi (`ppe_non_compliance` : personnes soumises à l'EPI, personnes sans l'EPI, taux), et masque le taux de conformité du tableau des zones : tous les chiffres affichés concernent alors cet EPI.
- Les taux par EPI reposent sur les alertes : une non-conformité trop courte pour déclencher une alerte (moins de `persistence_s`) n'est pas comptée. C'est cohérent avec l'objectif (les non-conformités confirmées) et noté dans les limites.
- `n_persons` reste une estimation (identifiants temporaires du tracking, C2) : un changement d'identifiant peut gonfler le nombre de personnes.
- Les fausses alertes par motif (dernière décision de rejet) alimentent l'analyse des erreurs du modèle et le réglage des seuils de zone.
- Testé sur un jeu de données calculé à la main (8 alertes, 4 sessions ; journées au Maroc avant et après le 20/09/2026, et à Paris) : `tests/test_business_stats.py`.
