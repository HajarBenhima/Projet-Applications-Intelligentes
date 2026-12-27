# Data Assistant (Firdaous)

Questions en langage naturel sur les résultats enregistrés (CDC §4). Choix et mesures : ADR 024. Définition des chiffres : `docs/database.md` et ADR 026.

## Route

`POST /api/assistant/data` (responsable HSE ; connexion par cookie, voir `docs/auth.md`)

```json
{"question": "Combien de personnes ne portent pas de casque au chantier ?"}
```

Réponse (200) :

```json
{
  "question": "Combien de personnes ne portent pas de casque au chantier ?",
  "answer": "Sur l'ensemble des analyses de la zone Chantier, 1 personne a été confirmée sans casque sur 9 personnes analysées (11 %) ; 1 autre alerte casque attend la validation du responsable HSE.",
  "understood": true,
  "out_of_scope": false,
  "intent": "ppe_persons",
  "intent_label": "personnes sans un EPI",
  "understood_by": "rules",
  "phrased_by": "llm",
  "fallback_reason": null,
  "filters": {"period": "all", "period_label": "toutes les données", "start": null, "end": null,
              "zone_id": "chantier", "zone_name": "Chantier - gros oeuvre", "ppe": "helmet"},
  "data": {"ppe": [{"ppe": "helmet", "persons_with_alert": 1, "persons_analysed": 9,
                    "non_compliance_rate": 0.1111, "pending": 1}]}
}
```

| Champ | Signification |
|---|---|
| `understood` | Faux : question non comprise, la réponse propose des exemples |
| `out_of_scope` | Vrai : question sur les règles de sécurité, à poser à l'onglet Documents (`/api/assistant/knowledge`) |
| `understood_by` | `rules` (mots-clés) ou `llm` (secours, choix vérifié dans la liste fermée) |
| `phrased_by` | `llm`, ou `template` : phrase modèle calculée par le code |
| `fallback_reason` | Pourquoi la phrase modèle a été utilisée : LLM indisponible, nombre absent des données |
| `filters`, `data` | Requête et filtres compris, résultat brut (pour un petit tableau dans la page) |

Erreurs : `401` non connecté, `403` compte administrateur, `422` question vide ou de plus de 500 caractères, `503` base arrêtée. Temps de réponse : quelques secondes à ~40 s avec le LLM local selon le PC (12 s mesurées pour une question inhabituelle, modèle chargé ; 112 s si le modèle doit d'abord être chargé), < 100 ms sans LLM ; la page affiche un compteur pendant l'attente, puis le temps de réponse ou sans données.

## Questions comprises

| Requête | Exemples |
|---|---|
| Bilan | « Donne-moi le bilan d'hier », « Summary of this week » |
| Personnes | « Combien de personnes non conformes ? », « How many workers are non-compliant? » |
| Taux de conformité | « Quel est le taux de conformité ce mois-ci ? », « What is the compliance rate? » |
| Personnes sans un EPI | « Combien de personnes ne portent pas de casque au chantier ? », « How many people without a vest today? » |
| EPI les plus manquants | « Quel EPI manque le plus ? », « Which PPE is missing the most? » |
| Alertes | « Combien d'alertes casque la semaine dernière ? » |
| Alertes en attente | « Combien d'alertes sont en attente ? » |
| Fausses alertes | « Combien de fausses alertes ? » (taux et motifs) |
| Comparaison des zones | « Quelle zone est la moins conforme ? », « Compare le chantier et l'entrepôt » |
| Évolution | « Évolution des alertes sur les 30 derniers jours » |

**Filtres reconnus** : zone (nom ou identifiant, lus dans la base), EPI (casque/helmet, gilet/vest), période (aujourd'hui, hier, cette semaine, la semaine dernière, ce mois-ci, le mois dernier, les N derniers jours, une date `21/12` ou `21/12/2026`), en journées du fuseau `SAFETY_TIMEZONE`. Sans période : toutes les données, et la réponse le précise.

## Règles de réponse

- Les chiffres viennent des requêtes de `src/business/stats.py`, les mêmes que le dashboard.
- Les alertes en attente ne sont jamais présentées comme des non-conformités confirmées (CDC §9).
- Sans données : « Aucune session d'analyse terminée (…) », sans appeler le LLM.
- En mode `SAFETY_LLM=fake` (défaut, développement), la phrase modèle est toujours utilisée.
