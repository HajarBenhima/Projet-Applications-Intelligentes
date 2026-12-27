# ADR 014 : association EPI/personne par régions du corps, et taille minimale mesurée en pixels du modèle

Date : 07/12/2026 · Auteur : Ouafri Manal

## Contexte
Le modèle détecte des casques et des gilets, pas « la personne 2 sans casque ». Il faut rattacher chaque EPI à une personne, et savoir quand la tête ou le torse sont trop mal vus pour juger. Le CDC (§4, étapes 3 et 4) impose des règles géométriques (chevauchement et position sur le corps, cas ambigus incertains) et ne déclare non conforme que si la région du corps est visible : restait à fixer ces règles et leurs seuils.

## Options étudiées
| Option | Problème |
|---|---|
| Chevauchement simple (IoU) entre EPI et personne | Un casque tenu à la main ou posé sur une table est compté comme porté |
| Modèle qui détecte directement « personne sans casque » | Pas de jeu de données annoté ainsi ; ne dit pas si la tête est visible |
| **Régions attendues** ✅ : tête de −0,15 à 0,30 de la hauteur, torse de 0,15 à 0,75, largeur +10 % ; centre de l'EPI dans la région et ≥ 50 % de sa boîte | Règle géométrique, testable sur des boîtes synthétiques |

Taille minimale d'une personne pour juger ses EPI : 64 px.

| Mesure de la taille | Vue aérienne Construction-PPE (2048 px) : 7 ouvriers équipés, 85 à 180 px réels |
|---|---|
| En pixels de l'image d'origine | 3 ouvriers **non conformes à tort** (27 à 56 px pour le modèle : EPI non détectés) |
| **En pixels de l'image vue par le modèle** ✅ | Ces ouvriers passent en **incertain** |

## Décision
Association par régions (`src/vision/association.py`). Cas ambigus (deux personnes à moins de 0,15 d'écart de score) : l'EPI n'est attribué à personne et les deux personnes passent en « incertain ». Personne recouverte à 40 % ou plus : masquée. Taille minimale de 64 px mesurée après la réduction du modèle (640 / plus grand côté).

## Conséquences
- Sur 20 images de Construction-PPE, zone chantier : 20 non conformes avant la correction de taille, 10 après ; les cas contrôlés à l'œil restent justes (casque porté bien rattaché, gilet absent signalé, `docs/vision.md` § 4 bis).
- Beaucoup d'incertains sur les vues larges : voulu (pas d'alerte injustifiée), mais à expliquer au responsable HSE.
- Les règles ne compensent pas un EPI non détecté par le modèle (casque vert, casque noir de dos) : ces erreurs restent côté modèle.
