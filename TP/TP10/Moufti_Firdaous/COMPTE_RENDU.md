# Compte rendu · TP10 : MaintAI 1.0, mesuré, expliqué, documenté

**Groupe :** 5IADAG2  ·  **Membres :** Moufti Firdaous  ·  **Date :** 22/12/2026 18:00

> Remplissez chaque partie dans ce fichier, puis rendez-le avec la pull request du TP10.
> Collez les sorties du terminal entre les lignes ``` (trois accents graves).
> Quand une partie demande une **prédiction**, écrivez-la **avant** d'exécuter, et ne la corrigez pas ensuite.

---

## 1. Mise en place (dans `TP/TP10`)

Dernière ligne de `python -m pytest` avant d'écrire le moindre code :

```
27 failed, 106 passed
```

## 2. Sprint 1 : mesurer, puis choisir le seuil par le coût

**Prédiction.** Avec une panne ratée à 10 000 DH et une fausse alerte à 1 500 DH, le seuil le moins cher sera-t-il plus haut ou plus bas que 0,3 ? Pourquoi ?

Plus bas que 0,3. Une panne ratée coûte presque 7 fois plus cher qu'une fausse alerte : il faut donc rater le moins de pannes possible, quitte à avoir plus de fausses alertes. Pour alerter plus souvent, il faut baisser le seuil.

*(Raisonnement rédigé après avoir vu le résultat.)*

Vos fonctions `matrice_confusion`, `metriques`, `cout`, `meilleur_seuil` et `seuil_theorique` :

```python
def matrice_confusion(y_vrai, proba, seuil: float) -> dict:
    """Les quatre cases : vrais positifs, faux positifs, faux négatifs, vrais négatifs."""
    m = {"vp": 0, "fp": 0, "fn": 0, "vn": 0}
    for y, p in zip(y_vrai, proba):
        alerte = p >= seuil
        if alerte and y == 1:
            m["vp"] += 1
        elif alerte:
            m["fp"] += 1
        elif y == 1:
            m["fn"] += 1
        else:
            m["vn"] += 1
    return m


def metriques(m: dict) -> dict:
    """Rappel, précision et F1 à partir de la matrice ; 0 quand la division est impossible."""
    vp, fp, fn = m["vp"], m["fp"], m["fn"]
    rappel = vp / (vp + fn) if vp + fn else 0.0
    precision = vp / (vp + fp) if vp + fp else 0.0
    f1 = 2 * rappel * precision / (rappel + precision) if rappel + precision else 0.0
    # On arrondit à la fin seulement, pour que le F1 soit calculé sur les valeurs exactes
    return {"rappel": round(rappel, 3), "precision": round(precision, 3), "f1": round(f1, 3)}


def cout(m: dict, cout_panne: float, cout_alerte: float) -> float:
    """Une panne ratée coûte cout_panne ; une fausse alerte coûte cout_alerte."""
    return m["fn"] * cout_panne + m["fp"] * cout_alerte


def meilleur_seuil(lignes: list[dict]) -> dict:
    """Le seuil de plus faible coût ; à coût égal, le plus haut (moins d'alertes)."""
    # La clé est un tuple : d'abord le coût, puis -seuil pour préférer le seuil le plus haut à coût égal
    return min(lignes, key=lambda ligne: (ligne["cout"], -ligne["seuil"]))


def seuil_theorique(cout_panne: float, cout_alerte: float) -> float:
    """Le seuil qui minimise le coût si les probabilités du modèle sont justes (bien calibrées)."""
    # p × cout_panne > (1 - p) × cout_alerte  <=>  p > cout_alerte / (cout_alerte + cout_panne)
    return cout_alerte / (cout_alerte + cout_panne)
```

Sortie de `python -m maintai.evaluation` :

```
 seuil   VP   FP   FN   VN  rappel précision     F1   coût (DH)
  0.05  132  229    4  635   0.971     0.366  0.531     383,500
  0.10  125  163   11  701   0.919     0.434  0.590     354,500
  0.15  119  119   17  745   0.875     0.500  0.636     348,500  <- le moins cher
  0.20  114   96   22  768   0.838     0.543  0.659     364,000
  0.25  108   78   28  786   0.794     0.581  0.671     397,000
  0.30  102   62   34  802   0.750     0.622  0.680     433,000
  0.35   98   53   38  811   0.721     0.649  0.683     459,500
  0.40   93   47   43  817   0.684     0.664  0.674     500,500
  0.45   87   37   49  827   0.640     0.702  0.669     545,500
  0.50   78   28   58  836   0.574     0.736  0.645     622,000
  0.55   72   22   64  842   0.529     0.766  0.626     673,000
  0.60   65   18   71  846   0.478     0.783  0.594     737,000
  0.65   62   15   74  849   0.456     0.805  0.582     762,500
  0.70   55   10   81  854   0.404     0.846  0.547     825,000
  0.75   49    5   87  859   0.360     0.907  0.516     877,500
  0.80   37    4   99  860   0.272     0.902  0.418     996,000
  0.85   33    2  103  862   0.243     0.943  0.386   1,033,000
  0.90   22    1  114  863   0.162     0.957  0.277   1,141,500
  0.95   13    0  123  864   0.096     1.000  0.174   1,230,000
Seuil théorique : 0.130 ; seuil mesuré le moins cher : 0.15
Pour l'adopter : python -m maintai.train --threshold 0.15
```

| | Seuil 0,3 (avant) | Meilleur F1 | Le moins cher |
|---|---|---|---|
| seuil | 0,30 | 0,35 | 0,15 |
| rappel / précision | 0,750 / 0,622 | 0,721 / 0,649 | 0,875 / 0,500 |
| coût pour 1 000 relevés (DH) | 433 000 | 459 500 | 348 500 |

Pourquoi le seuil du meilleur F1 n'est-il pas le moins cher ?

Le F1 donne la même importance aux deux erreurs, alors qu'une panne ratée (10 000 DH) coûte presque 7 fois plus qu'une fausse alerte (1 500 DH). Il vaut donc mieux accepter plus de fausses alertes pour rater moins de pannes. En passant de 0,35 à 0,15, on ajoute 66 fausses alertes (+99 000 DH), mais on évite 21 pannes ratées (−210 000 DH) : le gain est de 111 000 DH pour 1 000 relevés. Le seuil théorique (0,130) confirme que le bon seuil est bas.

## 3. Sprint 2 : expliquer le modèle

**Prédiction.** Dans quel ordre les quatre variables compteront-elles ?

Vibration, puis température, puis charge, puis heures de fonctionnement. Dans la règle de `maintai/dataset.py`, les coefficients ne se comparent pas directement, car les variables n'ont pas la même échelle. On multiplie donc chaque coefficient par l'écart-type de sa variable :

| Variable | Coefficient × écart-type | Effet |
|---|---|---|
| `vibration_mm_s` | 0,6 × 2,1 | environ 1,3 |
| `temperature_c` | 0,08 × 10 | environ 0,8 |
| `load_pct` | 0,03 × 23 | environ 0,7 |
| `runtime_hours` | 0,00008 × 5 800 | environ 0,5 |

La température et la charge sont proches : leur ordre est le moins sûr.

Sortie de `python -m maintai.explain` :

```
Coefficients (effet d'un écart-type sur le logit) : {'temperature_c': 1.37, 'vibration_mm_s': 2.164, 'load_pct': 1.248, 'runtime_hours': 0.718}
Importance par permutation (baisse de l'average precision) : {'temperature_c': 0.171, 'vibration_mm_s': 0.519, 'load_pct': 0.162, 'runtime_hours': 0.055}
Relevé : {'temperature_c': 72.5, 'vibration_mm_s': 6.1, 'load_pct': 85.0, 'runtime_hours': 15000}
  base (relevé moyen) : -3.728
  vibration_mm_s   +3.125
  temperature_c    +1.733
  load_pct         +1.313
  runtime_hours    +0.619
  logit = +3.062  ->  probabilité 0.9553
  le modèle donne : 0.9553
```

L'ordre des variables (coefficients, puis permutation) est-il le même ? Est-il celui que vous attendiez en lisant `maintai/dataset.py` ?

Oui, l'ordre est le même avec les deux méthodes : vibration (2,164 ; 0,519), température (1,370 ; 0,171), charge (1,248 ; 0,162), heures de fonctionnement (0,718 ; 0,055). C'est aussi l'ordre prédit à partir de `maintai/dataset.py`. La vibration domine nettement. La température et la charge sont très proches, comme prévu : leur ordre pourrait changer avec d'autres données.

Vos fonctions `importance_globale`, `contributions` et la route `/v1/explain` :

```python
def importance_globale(model) -> dict:
    """Le coefficient de chaque variable standardisée : l'effet d'un écart-type sur le logit."""
    coefs = model.named_steps["clf"].coef_[0]
    return {f: round(float(c), 3) for f, c in zip(FEATURES, coefs)}


def contributions(model, releve: dict) -> dict:
    """Valeurs SHAP exactes d'un relevé, sur l'échelle du logit."""
    clf = model.named_steps["clf"]
    # 1. Le relevé standardisé, avec les colonnes dans l'ordre de l'entraînement
    z = model.named_steps["scale"].transform(pd.DataFrame([releve])[FEATURES])[0]
    # 2. La contribution d'une variable : son coefficient × sa valeur standardisée
    valeurs = {f: float(c * v) for f, c, v in zip(FEATURES, clf.coef_[0], z)}
    # 3. base + contributions = logit, puis la sigmoïde donne la probabilité
    base = float(clf.intercept_[0])
    logit = base + sum(valeurs.values())
    probabilite = 1 / (1 + math.exp(-logit))
    # 4. De la plus forte à la plus faible, en valeur absolue ; on arrondit seulement ici
    triees = sorted(valeurs.items(), key=lambda fv: abs(fv[1]), reverse=True)
    return {
        "base": round(base, 3),
        "contributions": {f: round(v, 3) for f, v in triees},
        "logit": round(logit, 3),
        "probabilite": round(probabilite, 4),
    }


@router.post("/explain", response_model=ExplicationOut)
def explain(reading: SensorReading) -> ExplicationOut:
    """TP10 : la probabilité, et ce que chaque variable y a contribué."""
    predictor = state.get("predictor")
    if predictor is None:
        raise HTTPException(
            status_code=503,
            detail="Modèle non chargé : lancez python -m maintai.train puis redémarrez l'API",
        )
    return ExplicationOut(**contributions(predictor.model, reading.model_dump()))
```

Un relevé de votre choix envoyé à `/v1/explain` (dans `/docs`), et ce que vous diriez au chef d'équipe en une phrase :

**Essai 1, dans `/docs`.**

```
Relevé envoyé :
{"temperature_c": 70, "vibration_mm_s": 7, "load_pct": 80, "runtime_hours": 12000}

Réponse (200) :
{
  "probabilite": 0.9522,
  "base": -3.728,
  "contributions": {
    "vibration_mm_s": 4.036,
    "temperature_c": 1.39,
    "load_pct": 1.047,
    "runtime_hours": 0.246
  }
}
```

Vérification : −3,728 + 4,036 + 1,390 + 1,047 + 0,246 = 2,991, soit une probabilité de 0,9522.

Au chef d'équipe : « Cette machine est signalée avec 95 % de risque de panne, surtout à cause de ses vibrations (7 mm/s) ; sa température (70 °C) et sa charge (80 %) aggravent le risque : commencez par contrôler les vibrations. »

**Essai 2, par un appel de test à l'API : un autre relevé.**

```
Relevé envoyé :
{"temperature_c": 78, "vibration_mm_s": 4.2, "load_pct": 90, "runtime_hours": 6000}

Réponse (200) :
{
  "probabilite": 0.7395,
  "base": -3.728,
  "contributions": {
    "temperature_c": 2.487,
    "load_pct": 1.58,
    "vibration_mm_s": 1.203,
    "runtime_hours": -0.498
  }
}
```

Vérification : −3,728 + 2,487 + 1,580 + 1,203 − 0,498 = 1,044, soit une probabilité de 0,7395, la même que `/v1/predict`.

Au chef d'équipe : « Cette machine est signalée avec 74 % de risque de panne, surtout parce qu'elle est chaude (78 °C) et très chargée (90 %) ; ses vibrations ajoutent au risque, son faible nombre d'heures le réduit un peu : commencez par contrôler l'échauffement et la charge. »

La vibration compte le plus en général, mais pour le relevé de l'essai 2 c'est la température : l'explication globale et l'explication locale ne répondent pas à la même question. Elles décrivent le calcul du modèle, pas la cause physique de la panne.

## 4. Sprint 3 : tester le comportement, documenter, livrer

Vos tests de `tests/test_comportement.py` :

```python
@pytest.mark.parametrize("variable", FEATURES)
def test_plus_d_usure_ne_fait_jamais_baisser_le_risque(model, variable):
    # Partir de NORMAL, augmenter seulement `variable` de HAUSSES[variable] : la probabilité doit monter.
    releve = {**NORMAL, variable: NORMAL[variable] + HAUSSES[variable]}
    assert proba(model, releve) > proba(model, NORMAL)


def test_l_ordre_des_champs_ne_change_rien(model):
    # Le même relevé, avec ses champs dans l'ordre inverse : la même probabilité (pytest.approx).
    inverse = dict(reversed(list(NORMAL.items())))
    assert list(inverse) != list(NORMAL)          # l'ordre a vraiment changé
    assert proba(model, inverse) == pytest.approx(proba(model, NORMAL))


def test_une_machine_tres_usee_declenche_une_alerte(model):
    # 85 °C, 9 mm/s, 95 % de charge, 19 000 h : la probabilité doit atteindre le seuil de get_settings().
    usee = {"temperature_c": 85.0, "vibration_mm_s": 9.0, "load_pct": 95.0, "runtime_hours": 19000}
    assert proba(model, usee) >= get_settings().threshold
```

Classez les fichiers de `tests/` par niveau (un fichier peut apparaître deux fois) :

| Niveau | Fichiers |
|---|---|
| données (colonnes attendues, fichier refusé, découpage stratifié) | `test_data.py`, `test_monitoring.py` (dérive) |
| modèle (meilleur que la baseline, qualité minimale, direction, invariance, explications) | `test_train.py`, `test_evaluation.py`, `test_comportement.py`, `test_explain.py`, `test_tracking.py` |
| API (une requête HTTP, son code et sa réponse : 200, 401, 403, 422, 503) | `test_api.py`, `test_security.py`, `test_assistant_api.py`, `test_explain_api.py`, `test_monitoring.py` (journal, compteurs) |
| client et interface (le client Python, l'application Streamlit) | `test_client.py`, `test_cli.py`, `test_ui.py` |
| RAG et LLM (recherche, réponses citées, injections, avec un faux LLM) | `test_rag.py`, `test_answer.py`, `test_securite_rag.py`, `test_llm.py`, `test_assistant_api.py` |
| livraison (paquet, Docker, CI, fiche du modèle) | `test_package.py`, `test_docker.py`, `test_ci.py`, `test_model_card.py` |

La fiche `docs/model_card.md` est remplie (`tests/test_model_card.py` passe) : **oui**. La suite complète donne `133 passed`.

Le tag `v1.0.0` et l'image publiée sur `ghcr.io` (lien) :

…

## 5. Décision : l'ADR 009 « le seuil par le coût »

Copiez `docs/adr/000-modele.md` en `docs/adr/009-seuil-par-le-cout.md`. Les coûts retenus, le seuil choisi, ce qu'il coûte et ce qu'il change pour l'atelier (nombre d'alertes, pannes encore ratées).

ADR écrit : `docs/adr/009-seuil-par-le-cout.md`.

- **Coûts retenus :** 10 000 DH pour une panne ratée, 1 500 DH pour une fausse alerte.
- **Seuil choisi :** 0,15, mis par défaut dans `maintai/config.py`.
- **Ce qu'il coûte :** 348 500 DH pour 1 000 relevés, contre 433 000 DH au seuil 0,3 (84 500 DH de moins, environ 20 %).
- **Ce qu'il change pour l'atelier :** 238 alertes au lieu de 164, dont 119 fausses au lieu de 62 ; 17 pannes encore ratées sur 136, au lieu de 34.

## 6. Questions de compréhension

1. Le modèle a une exactitude de 0,864, exactement comme la méthode qui ne prédit jamais de panne. Est-il inutile ?

   Non. Les pannes sont rares (13,6 %), donc ne jamais prédire de panne donne déjà 0,864, mais avec un rappel de 0 : les 136 pannes sont ratées, ce qui coûte 1 360 000 DH. Au seuil 0,15, le modèle en détecte 119 et le coût tombe à 348 500 DH. L'exactitude compte toutes les erreurs de la même façon et cache cette différence.

2. Un collègue propose le seuil 0,5 « parce que c'est le milieu ». Que lui répondez-vous, chiffres à l'appui ?

   0,5 ne serait le bon seuil que si les deux erreurs coûtaient le même prix. Ici, il rate 58 pannes sur 136 (rappel 0,574) et coûte 622 000 DH, contre 17 pannes ratées et 348 500 DH à 0,15. Le seuil se calcule à partir des coûts : 1 500 / (1 500 + 10 000) = 0,130.

3. Pour ce modèle, base + contributions = logit. Pourquoi ce calcul exact ne marcherait-il pas tel quel pour une forêt aléatoire ?

   La régression logistique additionne, pour chaque variable, un coefficient fixe × sa valeur standardisée. Une forêt aléatoire n'a ni coefficients ni intercept : elle fait la moyenne de nombreux arbres, où l'effet d'une variable dépend de seuils et des autres variables. Les valeurs SHAP existent aussi pour une forêt, mais il faut un autre algorithme, comme TreeSHAP.

4. Un test de comportement échoue après un nouvel entraînement, alors que tous les tests unitaires passent. Que s'est-il probablement passé ?

   Le code n'a pas changé, mais le modèle oui : il a probablement été réentraîné sur des données différentes ou abîmées (unité changée, étiquettes fausses, colonnes inversées, trop peu de pannes), ou avec un autre réglage. Les tests unitaires vérifient les fonctions, pas ce que le modèle a appris. Il ne faut pas livrer ce modèle : on compare d'abord les données et les runs MLflow (`data_md5`, paramètres), puis on corrige et on réentraîne.

## 7. Le rendu Git

Branche, commits, lien de la pull request, état de la CI (verte ?), tag :

…

## 8. Ce qui reste flou

…
