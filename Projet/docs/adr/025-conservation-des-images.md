# ADR 025 : Images justificatives : conservation d'un an, conservation pour incident, accès protégé

Date : 24/12/2026 · Auteur : Moufti Firdaous

## Contexte
Chaque alerte produit une image justificative : la photo d'un travailleur, donc une donnée personnelle. Le CDC (§9) exige un **accès restreint**, une **durée de conservation définie** et une **possibilité de suppression**. L'équipe veut aussi pouvoir garder une preuve en cas d'accident ou d'enquête.

## Options étudiées

| Option | Preuve en cas d'incident | Respect de la vie privée | Conforme au CDC |
|---|---|---|---|
| Conservation illimitée | oui | non : centaines de photos gardées sans raison | non (pas de durée définie) |
| 30 jours (pratique de la CNIL : « en principe » un mois au plus) | seulement si l'incident est connu dans le mois | oui | oui |
| **1 an par défaut + conservation pour incident** | **oui**, sans limite pour les images utiles | durée longue, à justifier | **oui** |

Références : la CNIL (France) recommande en principe au plus un mois pour la vidéosurveillance au travail, et permet de conserver les images utiles pendant la durée d'une procédure ; la CNPD (Luxembourg) retient 8 jours, 30 à titre exceptionnel ; au Maroc, la CNDP soumet la vidéosurveillance à autorisation (aucune durée générale trouvée pour les lieux de travail).

Mesure (Intel i5-10300H) : la purge de **1 000 images** (80 Ko chacune) prend **0,81 s**.

## Décision
- **Durée par défaut : 365 jours**, réglable (`SAFETY_EVIDENCE_RETENTION_DAYS`). Justification retenue par l'équipe : des déclarations d'accident du travail, de maladie professionnelle ou des contrôles de l'inspection du travail peuvent arriver plusieurs mois après les faits, et le bilan HSE est annuel.
- **Conservation pour incident** : le responsable HSE peut exclure une image de la purge, avec un **motif obligatoire** ; l'auteur et la date sont enregistrés, et la levée de la conservation est datée. La base refuse la suppression d'une image conservée (contrainte `no_delete_while_held`).
- **Purge** : `python -m src.business.purge_evidence` supprime les images plus anciennes que la durée, sauf celles conservées. **Suppression manuelle** possible par le HSE. Dans les deux cas, seule l'image disparaît : l'alerte et son historique restent.
- **Accès** : image servie uniquement par `GET /api/alerts/{id}/evidence`, réservée au rôle `hse`, sans cache navigateur, et **seulement si le fichier est dans le dossier des images** (`SAFETY_EVIDENCE_DIR`) : un chemin modifié en base (`../.env`, chemin absolu, fichier non JPEG) est refusé (protection contre la traversée de répertoire).

## Conséquences
- Les preuves utiles sont gardées aussi longtemps que nécessaire, de façon tracée.
- **Limite assumée** : 365 jours dépasse la pratique recommandée par la CNIL (un mois). Pour un déploiement réel, cette durée devrait être justifiée dans la demande d'autorisation à la CNDP, ou ramenée à 30 jours (une seule variable à changer).
- La purge doit être lancée régulièrement (Planificateur de tâches, cron) ; sans elle, les images s'accumulent.
- Testé : conservation, levée, refus de suppression, purge selon la durée, chemins hors du dossier refusés, fichier extérieur jamais supprimé (`tests/test_business_alerts.py`).
