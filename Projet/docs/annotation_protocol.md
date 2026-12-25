# Protocole d'annotation du jeu de test

> Tâche commune · proposé par Hajar le 10 décembre 2026, à valider au checkpoint du samedi 12.
> Sert à mesurer le **Recall des non-conformités** (métrique principale du CDC) pour la baseline et pour l'approche améliorée, sur le **même** jeu de test.

## 1. Ce qu'on annote : la situation individuelle

Une **situation individuelle** = **une personne** observée :
- dans une **image fixe**, ou
- suivie pendant une **séquence vidéo continue** (de son entrée à sa sortie du champ, ou un extrait choisi).

Les frames d'une même séquence ne comptent **pas** séparément : une personne suivie 20 secondes = **une** situation.

Si l'état d'une personne change dans une vidéo (elle enlève son casque), on découpe en **deux situations** avec deux intervalles de temps.

## 2. Objectif et répartition

| | Hajar | Manal | Firdaous | Total |
|---|---|---|---|---|
| Situations | 34 | 33 | 33 | **100** |
| dont non conformes (zone chantier) | 14 | 13 | 13 | **40** |

Chacune vise aussi la diversité suivante dans sa part :

| Cas | Minimum par membre |
|---|---|
| Casque + gilet portés | 8 |
| Sans casque (gilet porté) | 5 |
| Sans gilet (casque porté) | 5 |
| Ni casque ni gilet | 3 |
| Personne de dos ou de profil | 4 |
| Personne partiellement cachée ou coupée par le cadre | 3 |
| Image ou vidéo avec au moins 2 personnes | 3 |
| Faux EPI : casquette, bonnet, veste jaune non réfléchissante… | 2 |

Au moins **un tiers** des situations en vidéo, pour tester le suivi et la persistance.

## 3. Prise de vue et confidentialité

- **Accord écrit** de chaque personne filmée avant la prise de vue (formulaire signé, gardé hors du dépôt).
- **Jamais** de photos ni de vidéos dans Git. Les fichiers sont dans `data/test_set/<membre>/` (ignoré par Git) et partagés entre nous par un Drive privé.
- Pas de nom, pas de visage recadré, pas de badge lisible dans les annotations.
- Vidéos courtes (10 à 60 s), en MP4 ; images en JPG.
- Varier le lieu, l'éclairage et la distance (personne entière visible, de 2 à 10 m environ).

Nom des fichiers : `<membre>_<numéro>.jpg|mp4`, par exemple `hajar_007.mp4` (membre en minuscules : `hajar`, `manal`, `firdaous`).

## 4. Ce qu'on note pour chaque EPI

Pour chaque situation, et pour **chaque EPI** (`helmet`, `vest`), une seule valeur :

| Valeur | Signification |
|---|---|
| `worn` | L'EPI est porté correctement et on le voit |
| `absent` | La région du corps est **visible** et l'EPI n'y est pas (ou c'est un faux EPI) |
| `not_visible` | On ne peut pas savoir : tête ou torse caché, hors champ, trop flou, trop loin |

Règles :
- Casque tenu à la main ou posé au sol → `absent` (il n'est pas porté).
- Gilet ouvert mais porté → `worn`. Gilet noué à la taille → `absent`.
- **Gilet = vêtement haute visibilité** : fond fluo (jaune ou orange) **et** bandes réfléchissantes. Une veste de pompier, une combinaison ou une chemise sombre avec des bandes réfléchissantes est un vêtement de protection d'un autre métier, mais **pas** le gilet exigé sur un chantier → `absent`. (Règle fixée pendant la relecture du 23 décembre, voir §9.)
- En vidéo, on note l'état **dominant** sur l'intervalle. Si on hésite entre `absent` et `not_visible`, on choisit `not_visible`.
- **Annoter ce qu'un humain voit sur l'image, pas ce que le modèle détecte.** Ne jamais regarder les prédictions avant d'avoir annoté.

## 5. État de référence (calculé, pas saisi)

L'état de référence se **déduit** de l'état des EPI et des EPI obligatoires de la zone (C3), avec la même règle que le module de conformité :

- **non conforme** si au moins un EPI obligatoire est `absent` ;
- sinon **incertain** si au moins un EPI obligatoire est `not_visible` ;
- sinon **conforme**.

Exemple : casque `absent`, gilet `worn` → non conforme dans la zone `chantier` (casque et gilet), mais conforme dans la zone `entrepot` (gilet seul).

## 6. Fichier d'annotations

Un seul fichier CSV par membre : `evaluation/test_set/annotations_<membre>.csv` (dans Git, il ne contient aucune image).

| Colonne | Contenu |
|---|---|
| `situation_id` | `<membre>_<numéro>_<personne>`, ex. `hajar_007_p1` |
| `file` | nom du fichier image ou vidéo, ex. `hajar_007.mp4` |
| `source_type` | `image` ou `video` |
| `t_start_s`, `t_end_s` | intervalle en secondes (vidéo) ; vide pour une image |
| `t_ref_s` | instant de référence où la personne est bien visible (vidéo) ; vide pour une image |
| `x1`, `y1`, `x2`, `y2` | boîte de la personne en pixels, **sur l'image** ou **sur la frame à `t_ref_s`** |
| `helmet`, `vest` | `worn`, `absent` ou `not_visible` |
| `consent` | `yes` (accord écrit obtenu) |
| `notes` | facultatif : de dos, faux EPI, deux personnes proches… |

La boîte et `t_ref_s` servent à retrouver, dans les résultats du pipeline, la personne annotée : on prend le `track_id` dont la boîte à `t_ref_s` a un IoU ≥ 0,5 avec la boîte annotée. Une personne non retrouvée compte comme **manquée** (faux négatif si elle est non conforme).

Pour mesurer la boîte : n'importe quel outil qui donne les coordonnées en pixels (par ex. [makesense.ai](https://www.makesense.ai), export CSV) ; pour une vidéo, exporter d'abord la frame à `t_ref_s`.

Un modèle vide est fourni : `evaluation/test_set/annotations_template.csv`.

**Vérification avant chaque commit :**

```bash
python evaluation/check_annotations.py evaluation/test_set/annotations_hajar.csv --media data/test_set/hajar
```

Le script vérifie les colonnes, les valeurs, les intervalles, l'accord, l'existence des fichiers, puis affiche le nombre de situations par état de référence et par zone.

## 7. Contrôle croisé

- Chacune relit **10 situations** annotées par une autre (Hajar → Manal, Manal → Firdaous, Firdaous → Hajar) sans voir ses valeurs, puis on compare.
- Désaccords notés dans `notes` et tranchés à trois ; si on ne tranche pas, l'EPI concerné passe à `not_visible`.
- Taux d'accord à indiquer dans le rapport.
- **Outil :** `python evaluation/cross_check.py prepare <annotations>.csv --n 10` tire 10 situations et écrit `crosscheck_<source>.csv` sans valeurs ni notes ; la seconde personne l'annote avec `review_annotations.py` **sans ouvrir** le fichier de référence ni les images de relecture (qui montrent les valeurs proposées) ; `python evaluation/cross_check.py compare <annotations>.csv` donne l'accord et le kappa de Cohen par EPI et sur l'état de référence, et liste les désaccords (`evaluation/results/crosscheck_<source>.json`).
- SH17 : tirage fait le 23 déc. (seed 7, 10 situations : 6 non conformes, 4 conformes en zone chantier).

## 8. Calendrier

| Date | Étape |
|---|---|
| Sam 12 déc | Protocole validé |
| 13 → 17 déc | Prises de vue (accords signés avant) |
| 14 → 20 déc | Annotation de sa part |
| 20 déc | Contrôle croisé |
| **Avant le 21 déc** | Jeu de test figé : plus aucune modification après la première évaluation |

Si l'objectif de 100 situations n'est pas atteint le 20, on réduit et on note le nombre réel dans le rapport (le CDC le prévoit : « à adapter aux données disponibles »).

## 9. Sources publiques (proposé le 22 décembre)

Sans casques ni gilets pour filmer, une partie du jeu de test vient d'un **dataset public jamais utilisé à l'entraînement**. Le CDC demande un jeu de test **indépendant annoté au niveau de la personne**, pas des images filmées par nous.

**SH17** (Ahmad et al., 2024, *Journal of Safety Science and Resilience*) : photos Pexels de travailleurs, avec des boîtes `person`, `head`, `face`, `helmet`, `safety-vest`.

- **Indépendant :** ni notre modèle (Construction-PPE) ni la baseline (5 datasets Roboflow, voir sa fiche Hugging Face) n'ont été entraînés dessus. SH17 ne doit donc **jamais** être ajouté à l'entraînement par la suite. Risque résiduel : une même photo Pexels pourrait se trouver dans un des datasets Roboflow de la baseline ; impossible à exclure entièrement, à mentionner dans le rapport.
- **Autre domaine :** surtout des usines et des ateliers, alors que notre modèle a appris sur des chantiers. Le test est plus difficile, mais c'est une mesure honnête de la généralisation.
- **Licence :** SH17 en CC BY-NC-SA 4.0 (usage académique, citation obligatoire) ; images sous licence Pexels. Les personnes photographiées ont posé pour des photos publiées librement : la colonne `consent` vaut `public`. Les sources de chaque image sont listées dans `evaluation/test_set/sources_sh17.csv` (pour l'annexe du rapport).

**Préparation** (`python evaluation/prepare_sh17_test.py`) :

1. les annotations du miroir Hugging Face `fathansanum/SH-17-Dataset` donnent une **pré-annotation** par personne : casque `worn` s'il est sur la tête, `absent` si la tête ou le visage est visible sans casque ; gilet `worn` s'il est sur le torse, `absent` si la personne est vue presque en entier ; sinon `not_visible` ;
2. les **faux EPI** (casquette, bonnet, capuche ; vêtement jaune ou orange sans bandes) sont cherchés avec CLIP parmi les personnes sans casque ou sans gilet ;
3. un tirage équilibré par cas (seed 42) est fait une seule fois ; les images originales (non déformées) sont téléchargées depuis Pexels dans `data/test_set/sh17/`, et une copie avec la boîte et les valeurs proposées dans `data/test_set/sh17_review/`.

**Outil de relecture :** `python evaluation/review_annotations.py evaluation/test_set/annotations_sh17.csv --reviewer <prénom> [--from sh17_001 --to sh17_024]`. Il affiche chaque image avec la boîte, demande le casque puis le gilet au clavier (`w` porté, `a` absent, `n` non visible, Entrée = garder, `x` boîte douteuse, `b` retour, `q` quitter) et enregistre chaque ligne aussitôt, en retirant « à vérifier » et en notant `relu : <prénom>`.

**Relecture obligatoire :** chaque ligne de `annotations_sh17.csv` est marquée « à vérifier ». Ouvrir l'image de relecture, corriger `helmet` / `vest` si besoin selon les règles du §4 (faux EPI → `absent`), puis retirer « à vérifier » des notes. `check_annotations.py` refuse le fichier tant qu'une ligne n'est pas vérifiée. La relecture se partage entre nous trois ; le contrôle croisé (§7) s'applique aussi.

**Relecture du 23 décembre (Hajar) :** 70 situations sur 70. La pré-annotation était juste pour 122 valeurs sur 140 (87 %) ; 15 situations corrigées (4 casques, 14 gilets). Les erreurs viennent surtout des tenues à bandes réfléchissantes sans fond fluo (pompiers, combinaisons, tunnel), comptées `absent`, et des personnes penchées dont la tête n'était pas trouvée. Deux candidats « faux EPI » de CLIP étaient faux (tête nue prise pour une capuche, masque de soudure pris pour un vêtement orange) ; les vrais (bob en tissu, casque de moto, gilet de sauvetage) sont notés dans `notes`. Référence en zone chantier : **18 conformes, 48 non conformes, 4 incertains** (zone entrepôt : 33 / 33 / 4). Contrôle croisé fait (voir ci-dessous).

**Contrôle croisé du 23 décembre (Firdaous, à l'aveugle, 10 situations) :** accord casque 90 % (kappa 0,8), gilet 80 % (kappa 0,6), **état de référence en zone chantier 100 % (kappa 1,0)** ; en zone entrepôt 80 % (kappa 0,6). Deux désaccords, qui viennent de la **même hésitation** : un vêtement à bandes réfléchissantes sans fond fluo compte-t-il comme gilet ? La seconde annotatrice l'a signalé elle-même. La règle avait été fixée pendant la première relecture mais n'était pas encore écrite au §4 au moment du contrôle croisé : le désaccord vient donc du protocole, pas d'une erreur d'attention.
- `sh17_051_p1` (gilet) : veste de pompier sombre à bandes réfléchissantes.
- `sh17_038_p1` (gilet) : combinaison sombre avec une bande réfléchissante sur la manche. Sur cette image, le casque est aussi en désaccord (`absent` contre `worn`) alors que la personne encadrée porte un casque bleu bien visible ; sur une photo de quatre personnes, la boîte a probablement été mal repérée.

Décision : on garde `absent` pour les deux gilets. La zone chantier exige un gilet haute visibilité, et c'est ce que le modèle a appris à détecter ; une veste de pompier protège, mais pour un autre risque. La règle est maintenant écrite au §4. Aucune valeur de référence n'a été changée. Les chiffres sont dans `evaluation/results/crosscheck_sh17.json`. Leçons pour le rapport : une règle décidée pendant la relecture doit être écrite dans le protocole avant le contrôle croisé ; sur une image à plusieurs personnes, la boîte doit être bien visible. Limite : les tenues à bandes sans fond fluo (pompiers, mécaniciens) sont un cas ambigu, et un autre site pourrait les accepter.

**Règle retenue pendant la relecture :** un vêtement compte comme gilet seulement s'il a **à la fois un fond fluo et des bandes réfléchissantes** ; une veste jaune à bandes (livreur) compte, une tenue sombre à bandes (pompier) non.

**Vidéos :** SH17 ne contient que des images. Pour la part vidéo (suivi, persistance des alertes), des clips libres de droits (Pexels Videos, Pixabay) peuvent être annotés selon le §6, avec `consent` = `public` et la source notée dans un `sources_<source>.csv`.
