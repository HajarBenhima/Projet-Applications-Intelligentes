# ADR 016 : une alerte = une absence qui persiste, et une règle à part pour les images fixes

Date : 07/12/2026 · Auteur : Ouafri Manal

## Contexte
Une détection manquée sur une seule image ne doit pas créer d'alerte, et une même infraction ne doit donner qu'**une** alerte (CDC §4). Le délai entre l'infraction et l'alerte doit rester sous 3 s. Une image fixe n'a pas de durée.

## Options étudiées
| Option | Problème |
|---|---|
| Alerte dès la première image non conforme | Une détection qui clignote donne des alertes à tort |
| N images consécutives sans l'EPI | Une seule image où l'EPI réapparaît par erreur remet le compteur à zéro |
| **Part des images sur une fenêtre de temps** ✅ | Tolère le clignotement ; fenêtre en secondes, donc indépendante de la cadence |

## Décision
Vidéo et webcam (`src/vision/temporal.py`), pour chaque couple (personne, EPI) :
- fenêtre de `persistence_s` (zone : 2 s en chantier, 3 s en entrepôt) ;
- l'EPI doit manquer sur **≥ 80 %** des images de la fenêtre, avec au moins **3** images ;
- les images « incertaines » ne comptent **pas** comme manquantes ;
- une seule alerte par couple ; une nouvelle seulement si l'EPI a été remis puis retiré, et au moins `cooldown_s` après (ADR 018).

Image fixe : pas de persistance possible, donc confiance de la personne exigée ≥ `conf_threshold` + 0,10 (0,50 en chantier). En dessous, la personne devient incertaine et aucune alerte n'est créée.

## Conséquences
- Vidéo de 5 s, 4 piétons sans EPI : exactement 8 alertes (4 × 2 EPI), toutes à 2,0 s, aucune répétition.
- Webcam, session de 5 min : première alerte reçue 2,1 à 2,2 s après le début de l'absence, sous l'objectif de 3 s.
- Une personne souvent incertaine est signalée tard (22 s pour une personne en partie cachée) : choix assumé (ADR 015).
