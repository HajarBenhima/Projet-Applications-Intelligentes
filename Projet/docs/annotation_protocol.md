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

## 8. Calendrier

| Date | Étape |
|---|---|
| Sam 12 déc | Protocole validé |
| 13 → 17 déc | Prises de vue (accords signés avant) |
| 14 → 20 déc | Annotation de sa part |
| 20 déc | Contrôle croisé |
| **Avant le 21 déc** | Jeu de test figé : plus aucune modification après la première évaluation |

Si l'objectif de 100 situations n'est pas atteint le 20, on réduit et on note le nombre réel dans le rapport (le CDC le prévoit : « à adapter aux données disponibles »).
