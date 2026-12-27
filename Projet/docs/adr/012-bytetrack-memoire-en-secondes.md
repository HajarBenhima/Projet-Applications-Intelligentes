# ADR 012 : ByteTrack, avec une mémoire de 6 s quelle que soit la cadence

Date : 07/12/2026 · Auteur : Ouafri Manal

## Contexte
Une alerte doit être émise **une seule fois par personne et par EPI** (CDC §4). Il faut donc suivre chaque personne d'une image à l'autre avec un identifiant temporaire. Le CDC (§4, étape 2) impose ByteTrack et exclut toute réidentification (§9 : aucune identification des travailleurs). La décision porte donc sur le **réglage** de ByteTrack.

## Options étudiées
| Option | Mesure ou problème |
|---|---|
| Pas de suivi (état image par image) | Impossible de savoir si deux alertes concernent la même personne : une alerte à chaque image |
| Suivi avec apparence (réidentification) | Exclu par le CDC (aucune identification) ; modèle en plus à faire tourner |
| **ByteTrack**, réglages par défaut (mémoire de 30 images) | Webcam à ≈ 20 img/s avec OpenVINO : 30 images = 1,5 s seulement. Session de 2 min, une seule personne qui bouge : **9 identifiants** créés |
| **ByteTrack, mémoire de 6 s** ✅ | Mémoire réglée à `6 s × cadence mesurée` (`max_frames_lost`) : identifiants stables tant que la personne reste dans le champ |

## Décision
ByteTrack (intégré à Ultralytics), position et mouvement seulement, avec une mémoire exprimée en secondes. Les identifiants bruts sont renumérotés dans l'ordre d'apparition (Person 1, 2, 3…) et remis à zéro à chaque session.

## Conséquences
- Session webcam de 5 min (27 déc.) : la personne garde son numéro pendant 180 s, malgré trois sorties courtes du champ.
- Une personne absente plus de 6 s revient avec un nouveau numéro : les comptes de personnes sont des **estimations** (indiqué dans le résumé C2).
- Les pertes de piste au bord de l'image ne sont pas réglées par la mémoire seule : voir ADR 013.
