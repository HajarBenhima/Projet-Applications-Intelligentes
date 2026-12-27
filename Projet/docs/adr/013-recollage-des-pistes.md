# ADR 013 : recoller une piste perdue par la position et la durée, sans réidentification

Date : 07/12/2026 · Auteur : Ouafri Manal

## Contexte
Test webcam du 7 décembre (`tools/track_demo.py`) : aucun changement d'identifiant tant que la personne bouge dans le cadre, mais **1 → 2 → 3 en 0,3 s en passant le bord de l'image**, puis 4 au retour 2 s plus tard. Chaque nouveau numéro repartait sans historique, et donnait **de nouvelles alertes pour la même personne**. ByteTrack ne retrouve une piste perdue que si la nouvelle boîte chevauche la position prédite.

## Options étudiées
| Option | Problème |
|---|---|
| Garder ByteTrack seul | Alertes en double à chaque passage près d'un bord |
| Réidentification par l'apparence (vêtements, visage) | Exclue par le CDC (aucune identification des personnes) |
| **Recollage par position et durée** ✅ | Règle simple et explicable ; risque d'erreur si une autre personne apparaît au même endroit juste après |

## Décision
Un nouvel identifiant qui apparaît à moins de **0,75 × la taille de la boîte** de l'endroit où une personne a été perdue, **depuis moins de 6 s**, reprend son numéro et donc son historique d'alertes (`src/vision/tracker.py`). Aucune caractéristique d'apparence n'est utilisée.

## Conséquences
- Plus de changement de numéro sur les sorties courtes du champ (session de 5 min du 27 déc. : même numéro pendant 180 s).
- **Limite :** une autre personne qui entre au même endroit dans les 6 s hérite du numéro ; une de ses alertes peut alors être retardée. Jugé rare, à surveiller sur des vidéos de chantier.
