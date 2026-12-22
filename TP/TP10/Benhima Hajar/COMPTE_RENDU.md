# Compte rendu · TP10 : MaintAI 1.0, mesuré, expliqué, documenté

**Groupe :** G22  ·  **Membres :** Benhima Hajar, Ouafri Manal, Moufti Firdaous  ·  **Date :** 22 Dec 2026 6:00PM

> Remplissez chaque partie dans ce fichier, puis rendez-le avec la pull request du TP10.
> Collez les sorties du terminal entre les lignes ``` (trois accents graves).
> Quand une partie demande une **prédiction**, écrivez-la **avant** d'exécuter, et ne la corrigez pas ensuite.

---

## 1. Mise en place (dans `TP/TP10`)

Dernière ligne de `python -m pytest` avant d'écrire le moindre code :

```
27 failed, 106 passed, 4 warnings in 20.90s
```

## 2. Sprint 1 : mesurer, puis choisir le seuil par le coût

**Prédiction.** Avec une panne ratée à 10 000 DH et une fausse alerte à 1 500 DH, le seuil le moins cher sera-t-il plus haut ou plus bas que 0,3 ? Pourquoi ?

Plus bas. Rater une panne coûte presque 7 fois plus cher qu'une fausse alerte, donc on a intérêt à alerter plus tôt, quitte à avoir plus de fausses alertes. Avec le calcul 1500 / (1500 + 10000) on tombe vers 0,13.

Vos fonctions `matrice_confusion`, `metriques`, `cout`, `meilleur_seuil` et `seuil_theorique` :

```python
def matrice_confusion(y_vrai, proba, seuil: float) -> dict:
    """Les quatre cases : vrais positifs, faux positifs, faux négatifs, vrais négatifs."""
    vp = fp = fn = vn = 0
    for y, p in zip(y_vrai, proba):
        alerte = p >= seuil
        if alerte and y == 1:
            vp += 1
        elif alerte:
            fp += 1
        elif y == 1:
            fn += 1
        else:
            vn += 1
    return {"vp": vp, "fp": fp, "fn": fn, "vn": vn}


def metriques(m: dict) -> dict:
    """Rappel, précision et F1 à partir de la matrice ; 0 quand la division est impossible."""
    vp, fp, fn = m["vp"], m["fp"], m["fn"]
    rappel = vp / (vp + fn) if vp + fn else 0.0
    precision = vp / (vp + fp) if vp + fp else 0.0
    f1 = 2 * rappel * precision / (rappel + precision) if rappel + precision else 0.0
    return {"rappel": round(rappel, 3), "precision": round(precision, 3), "f1": round(f1, 3)}


def cout(m: dict, cout_panne: float, cout_alerte: float) -> float:
    """Une panne ratée coûte cout_panne ; une fausse alerte coûte cout_alerte."""
    return m["fn"] * cout_panne + m["fp"] * cout_alerte


def meilleur_seuil(lignes: list[dict]) -> dict:
    """Le seuil de plus faible coût ; à coût égal, le plus haut (moins d'alertes)."""
    return min(lignes, key=lambda ligne: (ligne["cout"], -ligne["seuil"]))


def seuil_theorique(cout_panne: float, cout_alerte: float) -> float:
    """Le seuil qui minimise le coût si les probabilités du modèle sont justes (bien calibrées)."""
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

Le F1 donne le même poids à une panne ratée et à une fausse alerte. Pour l'atelier ce n'est pas le cas : une panne ratée coûte 10 000 DH contre 1 500 DH. À 0,35 on rate 38 pannes, à 0,15 seulement 17, même si on a plus de fausses alertes (119 contre 53). Au final 0,15 coûte 111 000 DH de moins.

## 3. Sprint 2 : expliquer le modèle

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

Oui, le même ordre dans les deux cas : vibration, température, charge, heures de marche. La vibration est loin devant (2,164 et 0,519). Température et charge sont très proches. C'est ce que je pensais en lisant `dataset.py` : la vibration a le plus gros poids (0,6), et un écart-type de vibration (environ 2,1 mm/s) pèse plus que 10 °C × 0,08. Les heures (× 0,00008) comptent le moins.

Vos fonctions `importance_globale`, `contributions` et la route `/v1/explain` :

```python
def importance_globale(model) -> dict:
    """Le coefficient de chaque variable standardisée : l'effet d'un écart-type sur le logit."""
    clf = model.named_steps["clf"]
    return {f: round(float(c), 3) for f, c in zip(FEATURES, clf.coef_[0])}


def contributions(model, releve: dict) -> dict:
    """Valeurs SHAP exactes d'un relevé, sur l'échelle du logit."""
    clf = model.named_steps["clf"]
    z = model.named_steps["scale"].transform(pd.DataFrame([releve])[FEATURES])[0]
    contrib = {f: float(c * v) for f, c, v in zip(FEATURES, clf.coef_[0], z)}
    base = float(clf.intercept_[0])
    logit = base + sum(contrib.values())
    proba = 1 / (1 + math.exp(-logit))
    tri = sorted(contrib.items(), key=lambda kv: abs(kv[1]), reverse=True)
    return {
        "base": round(base, 3),
        "contributions": {f: round(v, 3) for f, v in tri},
        "logit": round(logit, 3),
        "probabilite": round(proba, 4),
    }


# maintai/api/main.py
@router.post("/explain", response_model=ExplicationOut)
def explain(reading: SensorReading) -> ExplicationOut:
    """TP10 : la probabilité, et ce que chaque variable y a contribué."""
    predictor = state.get("predictor")
    if predictor is None:
        raise HTTPException(
            status_code=503,
            detail="Modèle non chargé : lancez python -m maintai.train puis redémarrez l'API",
        )
    e = contributions(predictor.model, reading.model_dump())
    return ExplicationOut(probabilite=e["probabilite"], base=e["base"], contributions=e["contributions"])
```

Un relevé de votre choix envoyé à `/v1/explain` (dans `/docs`), et ce que vous diriez au chef d'équipe en une phrase :

```
POST /v1/explain
{"temperature_c": 68, "vibration_mm_s": 7.5, "load_pct": 55, "runtime_hours": 4000}

200
{
  "probabilite": 0.7105,
  "base": -3.728,
  "contributions": {
    "vibration_mm_s": 4.542,
    "temperature_c": 1.116,
    "runtime_hours": -0.746,
    "load_pct": -0.286
  }
}
```

« Cette machine est presque neuve et peu chargée, mais elle vibre beaucoup trop (7,5 mm/s) : c'est surtout ça qui donne 71 % de risque, il faut aller vérifier la vibration en priorité. »

## 4. Sprint 3 : tester le comportement, documenter, livrer

Vos tests de `tests/test_comportement.py` :

```python
@pytest.mark.parametrize("variable", FEATURES)
def test_plus_d_usure_ne_fait_jamais_baisser_le_risque(model, variable):
    plus_use = {**NORMAL, variable: NORMAL[variable] + HAUSSES[variable]}
    assert proba(model, plus_use) > proba(model, NORMAL)


def test_l_ordre_des_champs_ne_change_rien(model):
    inverse = dict(reversed(list(NORMAL.items())))
    assert proba(model, inverse) == pytest.approx(proba(model, NORMAL))


def test_une_machine_tres_usee_declenche_une_alerte(model):
    usee = {"temperature_c": 85.0, "vibration_mm_s": 9.0, "load_pct": 95.0, "runtime_hours": 19000}
    assert proba(model, usee) >= get_settings().threshold
```

Classez les fichiers de `tests/` par niveau (un fichier peut apparaître deux fois) :

| Niveau | Fichiers |
|---|---|
| données (colonnes attendues, fichier refusé, découpage stratifié) | test_data.py, test_monitoring.py (dérive) |
| modèle (meilleur que la baseline, qualité minimale, direction, invariance, explications) | test_train.py, test_tracking.py, test_evaluation.py, test_comportement.py, test_explain.py |
| API (une requête HTTP, son code et sa réponse : 200, 401, 403, 422, 503) | test_api.py, test_security.py, test_explain_api.py, test_assistant_api.py, test_monitoring.py |
| client et interface (le client Python, l'application Streamlit) | test_client.py, test_cli.py, test_ui.py |
| RAG et LLM (recherche, réponses citées, injections, avec un faux LLM) | test_rag.py, test_answer.py, test_llm.py, test_securite_rag.py, test_assistant_api.py |
| livraison (paquet, Docker, CI, fiche du modèle) | test_package.py, test_docker.py, test_ci.py, test_model_card.py |

La fiche `docs/model_card.md` est remplie (`tests/test_model_card.py` passe) : oui (133 passed au total).

Le tag `v1.0.0` et l'image publiée sur `ghcr.io` (lien) :

Pas encore fait : le push, le tag et l'image viendront avec la pull request.

## 5. Décision : l'ADR 009 « le seuil par le coût »

Copiez `docs/adr/000-modele.md` en `docs/adr/009-seuil-par-le-cout.md`. Les coûts retenus, le seuil choisi, ce qu'il coûte et ce qu'il change pour l'atelier (nombre d'alertes, pannes encore ratées).

Fichier : `docs/adr/009-seuil-par-le-cout.md`.

- Coûts : panne ratée 10 000 DH, fausse alerte 1 500 DH.
- Seuil choisi : **0,15** (le moins cher mesuré ; le seuil théorique est 0,13).
- Coût sur 1 000 relevés : 348 500 DH, contre 433 000 DH à 0,3 (environ 84 500 DH de moins).
- Pour l'atelier : 238 alertes au lieu de 164, dont 119 vraies pannes. 17 pannes ratées au lieu de 34. En contrepartie, une alerte sur deux est fausse.

## 6. Questions de compréhension

1. Le modèle a une exactitude de 0,864, exactement comme la méthode qui ne prédit jamais de panne. Est-il inutile ?
2. Un collègue propose le seuil 0,5 « parce que c'est le milieu ». Que lui répondez-vous, chiffres à l'appui ?
3. Pour ce modèle, base + contributions = logit. Pourquoi ce calcul exact ne marcherait-il pas tel quel pour une forêt aléatoire ?
4. Un test de comportement échoue après un nouvel entraînement, alors que tous les tests unitaires passent. Que s'est-il probablement passé ?

**Réponses**

1. Non. 0,864 c'est juste la part de relevés sans panne (86,4 %), donc « jamais de panne » l'obtient sans rien faire. Mais cette méthode a un rappel de 0, elle ne voit aucune panne. Notre modèle en voit 87,5 % au seuil 0,15, avec une AUC de 0,944. Il faut le juger sur le rappel, la précision et le coût, pas sur l'exactitude.

2. Que 0,5 ne veut rien dire ici. À 0,5 on rate 58 pannes sur 136 (rappel 0,574) et ça coûte 622 000 DH pour 1 000 relevés. À 0,15 on n'en rate que 17 et on paie 348 500 DH, presque deux fois moins. Le bon seuil dépend des coûts : 1 500 / (1 500 + 10 000) ≈ 0,13, pas 0,5.

3. Parce que la régression logistique est additive : le logit est une somme coefficient × valeur, donc chaque variable a sa part bien séparée. Une forêt aléatoire n'a pas de coefficients, elle fait des arbres avec des seuils et des interactions entre variables. On ne peut pas découper la prédiction aussi simplement, il faut calculer les SHAP autrement (TreeSHAP ou une approximation).

4. Le code est bon, c'est le modèle qui a changé. Par exemple de nouvelles données (bruitées, ou avec une autre distribution) ou d'autres paramètres ont donné un modèle qui se comporte mal : une variable qui fait baisser le risque, ou un rappel qui passe sous 0,85. Les tests unitaires vérifient les calculs, pas ce que le modèle a appris.

## 7. Le rendu Git

Branche, commits, lien de la pull request, état de la CI (verte ?), tag :

À faire (push plus tard). En local : `python -m pytest` donne 133 passed.

## 8. Ce qui reste flou

Comment fixer les coûts (10 000 et 1 500 DH) dans un vrai atelier : ici ils sont donnés, mais en vrai il faudrait les estimer avec le chef d'atelier. Et comment faire SHAP proprement pour un modèle qui n'est pas linéaire.
