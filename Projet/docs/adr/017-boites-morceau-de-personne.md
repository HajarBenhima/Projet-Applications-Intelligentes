# ADR 017 : écarter les boîtes « morceau de personne » avant le suivi

Date : 27/12/2026 · Auteur : Ouafri Manal

## Contexte
Session webcam de 5 min du 27 décembre (`tools/live_perf.py`) : la personne a changé de numéro (1 → 3) **sans sortir du champ**, avec 2 alertes en double. Le relevé image par image d'une session de 90 s a montré la cause probable : très près de la webcam, le détecteur renvoie, en plus de la boîte de la personne (`[94, 0, 640, 473]`), une boîte sur la moitié droite de son corps (`[415, 4, 638, 474]`), de même hauteur et entièrement contenue dans la première. ByteTrack en fait une deuxième personne ; si la vraie piste se perd, c'est elle qui reste.

## Options étudiées
| Option | Mesure ou problème |
|---|---|
| Élimination classique des doublons (NMS, IoU ≥ 0,7) | Ne voit rien : l'IoU des deux boîtes n'est que de **0,40** |
| Baisser le seuil de NMS | Supprimerait aussi de vraies personnes proches qui se chevauchent |
| **Filtre « contenue, même hauteur, plus étroite »** ✅ | Boîte contenue à ≥ 95 % dans une autre, d'au moins 85 % de sa hauteur et d'au plus 80 % de sa largeur |

## Décision
Ces boîtes sont écartées avant la numérotation (`drop_part_boxes`, `src/vision/tracker.py`). Si la grande boîte se perd, le morceau restant est recollé au même numéro (ADR 013).

## Conséquences
- Nouvelle session de 5 min avec le filtre : la personne garde son numéro pendant 180 s.
- Une vraie personne debout derrière une autre reste comptée : elle est nettement moins haute que la personne au premier plan (test `test_tracker_keeps_a_real_person_standing_behind`).
- Limite : une personne derrière une autre, à la même distance de la caméra et presque entièrement cachée, pourrait être écartée. Non observé.
