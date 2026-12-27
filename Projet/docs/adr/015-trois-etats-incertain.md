# ADR 015 : trois états, et « incertain » plutôt que « non conforme » dans le doute

Date : 07/12/2026 · Auteur : Ouafri Manal

## Contexte
Le CDC (§3) donne la priorité à la réduction des faux négatifs (un risque inaperçu), **sans multiplier les alertes injustifiées** (un travailleur mis en cause à tort). Il précise qu'un équipement non détecté n'est pas automatiquement absent : masqué, hors champ ou mal visible, la personne est « incertaine », sans alerte (§3, §4). Un EPI peut donc être absent, ou simplement mal vu.

## Options étudiées
| Option | Problème |
|---|---|
| Deux états (conforme / non conforme) | Un casque mal vu (confiance faible, tête coupée, personne masquée) devient une alerte |
| **Trois états** ✅ : conforme, non conforme, incertain | L'incertain doit être expliqué (`reason`) et compté à part |

## Décision
Pour chaque EPI obligatoire de la zone (`src/vision/compliance.py`) :
1. EPI associé avec une confiance ≥ `conf_threshold` de la zone → détecté ;
2. région non visible, personne trop petite ou masquée, EPI ambigu, EPI ou personne peu sûrs → **incertain** ;
3. sinon → manquant.

La personne est non conforme si un EPI manque, sinon incertaine si un EPI est incertain, sinon conforme. Le motif est donné en clair dans `reason` (C2). Seul « manquant » peut mener à une alerte.

## Conséquences
- Une même image donne des résultats différents selon la zone : non conforme en `chantier` (casque et gilet), conforme en `entrepot` (gilet seul), vérifié sur images réelles et par les tests.
- Une vraie non-conformité mal vue devient incertaine au lieu d'être signalée : moins de rappel, en échange de moins de fausses alertes. C'est la règle du CDC. Pour respecter aussi sa priorité aux faux négatifs, « incertain » n'est utilisé que pour une cause précise (région non visible, personne trop petite ou masquée, EPI ambigu, confiance trop faible), jamais par défaut ; le taux d'incertains est mesuré dans l'évaluation de la conformité (`docs/compliance_eval.md`).
- Personne en partie cachée derrière une autre : 56 % de ses images sont incertaines, l'alerte arrive après 22 s au lieu de 2 s (session du 27 déc.).
