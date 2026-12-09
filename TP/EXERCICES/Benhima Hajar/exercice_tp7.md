# Exercices TP7 · Intégrer, déployer, surveiller

Benhima Hajar · G22

---

## Exercice 1 · La CI en panne

**(a) Les quatre variantes**

| Variante | Ligne fausse | Ce que montre Actions | Test qui échoue |
|---|---|---|---|
| A | `working-directory: TP/tp7` (minuscule) | la 1re étape `run` (pip install) échoue : dossier introuvable, Linux fait la différence entre majuscules et minuscules | `test_workflow_works_in_the_project_folder` |
| B | `needs: test` a disparu du job `image` | les deux jobs partent en même temps ; l'image est construite même si les tests sont rouges | `test_image_is_built_only_after_green_tests` |
| C | `if: startsWith(github.ref, 'refs/heads/v')` au lieu de `refs/tags/v` | sur une PR rien de spécial ; sur un tag, « Publier l'image » est skipped, aucune image | `test_image_is_published_only_for_version_tags_without_a_written_password` |
| D | une tabulation avant `- run: python -m pytest` | le run s'arrête tout de suite : « Invalid workflow file », aucun job ne démarre | 5 tests : le YAML ne se lit plus |

**(b) `python -m pytest tests/test_ci.py`**

```
ci_A : 1 failed, 5 passed   AssertionError: assert 'TP/tp7' == 'TP/TP7'
ci_B : 1 failed, 5 passed   KeyError: 'needs'
ci_C : 1 failed, 5 passed   (test_image_is_published_only_for_version_tags...)
ci_D : 5 failed, 1 passed   yaml.scanner.ScannerError: while scanning for the next token
```

Comme prévu. Pour D, je pensais à un seul test rouge, mais tous ceux qui lisent `ci.yml` tombent ; seul le test sur `deploy/compose.yaml` passe.
Je n'ai pas poussé de variante.

**(c)** B et C laissent une PR d'apparence normale : tout est vert, et la publication est de toute façon skipped sur une PR.
Le jour d'un tag, la plus dangereuse est **B** : elle publie l'image même si les tests sont rouges, donc une version cassée peut partir en production. Avec C, il n'y a juste pas d'image : on s'en rend compte au déploiement (`docker pull` échoue), c'est gênant mais pas dangereux.

---

## Exercice 2 · Combien de relevés chauds pour l'alarme ?

**(a) Formule.** 50 normaux (moyenne ≈ 59,8) + k chauds (≈ 74,8). La moyenne monte de 15·k/(50+k) °C, donc :

écart(k) = 15·k / (50+k) / 10 = 1,5·k / (50+k)

Alarme si écart > 0,5 → 1,5k > 25 + 0,5k → k > 25 → **k = 26**.

**(b) Mesure** (journal vidé avant chaque essai) :

```
50 normaux + 26 chauds : temperature_c  écart 0.52  DÉRIVE
50 normaux + 25 chauds : temperature_c  écart 0.49  ok
```

La formule tombe juste.

**(c)** L'écart entre formule et mesure vient des vrais échantillons : les 50 normaux ont une moyenne de 59,64 (pas 59,8) et les chauds (seed 2) 75,21 (pas 74,8). Ce sont des tirages au hasard, les moyennes ne tombent jamais pile.

Avec 500 normaux : formule 1,5k/(500+k) > 0,5 → k > 250 → 251. Mesuré :

```
500 + 251 chauds : écart 0.49  ok
500 + 257 chauds : écart 0.50  ok      (0,500)
500 + 258 chauds : écart 0.50  DÉRIVE  (0,502)
```

Il faut donc 258 relevés chauds. Conclusion : plus le journal est long, plus l'alarme arrive tard. Une moyenne sur tout le journal noie les nouveaux relevés, il faut regarder une fenêtre récente.

---

## Exercice 3 · Une fenêtre récente

Code ajouté dans `drift.py` :

```python
p.add_argument("--last", type=int, default=None, help="ne garder que les N derniers relevés")
...
if args.last:
    current = current.tail(args.last)
```

Test ajouté (`test_drift_on_the_last_readings_only`) : 200 normaux + 40 chauds → code 0 sans l'option, code 1 avec `--last 40`. `pytest` : 52 passed.

**(a) Prédiction** : tout le journal < `--last 100` < `--last 50` < `--last 30`. Plus la fenêtre est petite, plus elle ne contient que des chauds.

**(b) Mesure** (200 normaux + 40 chauds) :

| Fenêtre | Écart temperature_c |
|---|---|
| tout (240) | 0,21 ok |
| `--last 100` | 0,59 DÉRIVE |
| `--last 50` | 1,19 DÉRIVE |
| `--last 30` | 1,53 DÉRIVE |

L'ordre est le bon. Avec `--last 30`, il n'y a que des chauds : on retrouve à peu près 1,5.

**(c)** Un relevé par minute : je prendrais **N = 60** (la dernière heure).
- Pour une petite fenêtre : l'alarme arrive vite après le début du problème.
- Pour une grande fenêtre : la moyenne bouge moins avec le bruit, donc moins de fausses alertes (et il faut au moins 30 relevés pour juger).

---

## Exercice 4 · Quelle version tourne ?

Code : `version: str` dans `HealthOut`, et `version=__version__` dans `health()`.

**(a)** C'est `test_health` qui échoue, parce qu'il compare tout le dictionnaire :

```
FAILED tests/test_api.py::test_health
AssertionError: assert {'status': 'o...ion': '0.5.1'} == {'status': 'o...loaded': True}
1 failed, 51 passed
```

Après le retour à v0.5.0, `/health` répond `{"status":"ok","model_loaded":true}`, sans `version` : c'est l'ancien code qui tourne.

**(b)** En local, `/health` donne `{"status":"ok","model_loaded":true,"version":"0.5.1"}` et les tests repassent (52 passed) après avoir changé le test.
Je n'ai pas publié v0.5.2 (pas de push pour cet exercice). La mise à jour et le retour arrière ont été faits au TP avec v0.5.1 → v0.5.0 (87,8 s puis 4,9 s).

**(c)** Il fallait changer le test. Ajouter un champ ne casse personne, un client ignore ce qu'il ne lit pas ; le test était juste trop strict.
Renommer `status` serait différent. Dans notre code, ni le client web (TP2) ni Streamlit (TP3) ne lisent `/health`, donc aucun ne casserait. Par contre, tout script qui fait `r.json()["status"]` (un contrôle de santé, `MaintaiClient.health()` utilisé ailleurs) casserait.

---

## Exercice 5 · Un test de fumée pour l'image

**(a)** Deux erreurs qui laissent les 50 tests verts mais l'image en panne :
1. une mauvaise commande dans le `CMD` du Dockerfile (`maintai.main:app`) ;
2. une bibliothèque oubliée dans `requirements-docker.txt` : les tests utilisent `requirements.txt`, donc ils passent, mais le conteneur plante au démarrage.

**(b)** Étape ajoutée dans le job `image`, après `docker build` :

```yaml
      - uses: actions/download-artifact@v8
        with:
          name: maintai-modele
          path: TP/TP7
      - name: Test de fumée
        run: |
          docker run -d --name smoke -p 8000:8000 -e MAINTAI_API_KEY=smoke \
            -v "$PWD/models:/app/models:ro" -v "$PWD/data:/app/data:ro" maintai:ci
          for i in $(seq 1 30); do curl -sf localhost:8000/health && break; sleep 1; done
          curl -s localhost:8000/health | grep '"model_loaded":true'
          curl -sf -X POST localhost:8000/v1/predict -H "X-API-Key: smoke" \
            -H "Content-Type: application/json" \
            -d '{"temperature_c":72.5,"vibration_mm_s":6.1,"load_pct":85,"runtime_hours":15000}'
```

Avec `maintai.main:app` dans le Dockerfile, en local :

```
python -m pytest : 52 passed
```

pytest ne voit rien. Je n'ai pas poussé ; sur GitHub, le test de fumée devrait échouer à l'attente de `/health`, parce que uvicorn ne trouve pas le module.

**(c)** pytest ne lit le Dockerfile que comme du texte (il vérifie `0.0.0.0` et `8000`), il ne construit ni ne lance l'image.
L'étape coûte environ 30 s à 1 min par run, plus le téléchargement du modèle. Ça vaut la peine : c'est le seul endroit où l'on vérifie que l'image qu'on va publier démarre vraiment.

---

## Exercice 6 · La requête la plus lente

Code : `max_ms` dans `RequestStats`, mis à jour dans `record()`, et `"max_latency_ms"` dans `summary()`.
Test : 2 ; 3 ; 40 ; 2,5 ms → moyenne 11,9, max 40. `pytest` : 52 passed.

**(a) Prédiction** : non, le max sera bien plus grand que la moyenne. La plus lente sera la première requête, le temps que tout se mette en route.

**(b)** `simulate --n 100`, puis `/stats` :

```
{"requests":100,"errors":0,"mean_latency_ms":3.4,"max_latency_ms":9.5,"by_status":{"200":100}}
```

Dans le journal, la 1re ligne est bien `POST /v1/predict 200 9.5 ms` : c'est elle, la plus lente.

**(c)** C'est le maximum qui montre « parfois c'est lent » ; la moyenne lisse tout.
On préfère souvent le p95 : le max ne dépend que d'une seule requête (un hasard), alors que le p95 dit que 95 % des requêtes sont plus rapides que ce temps.
Pour le calculer, il faut garder toutes les durées (ou les N dernières), pas seulement la somme comme aujourd'hui.

---

## Exercice 7 · Préproduction, puis production

Pas fait en vrai (il faut trois PC). Réponses :

**(a)** Deux problèmes que la préproduction révèle et pas la CI :
- l'image ne marche pas sur une vraie machine : `.env` incomplet, modèle pas à côté de `compose.yaml`, port déjà pris (ça m'est arrivé : 8000 occupé, j'ai dû passer en 8080) ;
- le réseau : pare-feu, mauvaise IP, les autres PC n'arrivent pas à joindre l'API.

**(b)** Quatre critères mesurables :

| Commande | Résultat attendu |
|---|---|
| `curl http://<IP>:8000/health` | `{"status":"ok","model_loaded":true}` |
| titre de `http://<IP>:8000/docs` | la nouvelle version |
| `simulate --url http://<IP>:8000 --key ... --n 50` | 50 relevés envoyés, aucune erreur |
| `curl http://<IP>:8000/stats` | `errors: 0` et `mean_latency_ms` < 50 |

Si les quatre passent, on met la version en production. Sinon, on garde v0.5.0.

**(c)** Non, la production n'est pas interrompue : la préproduction est sur un autre PC. Si le passage en production devenait automatique, ce serait du **déploiement continu** (continuous deployment). Aujourd'hui, on fait de la livraison continue : l'image est prête, mais un humain décide.

---

## Exercice 8 · Enquête sur un incident

`incident.jsonl` : 300 relevés, du 24/11 6h au 25/11 6h55.

**(a)** Trois explications possibles, et le chiffre qui confirmerait chacune :
1. la machine s'use → vibration **et** température qui montent petit à petit ;
2. le capteur de vibration est en panne ou mal fixé → une seule variable change d'un coup, les autres restent pareilles ;
3. la machine travaille plus la nuit → `load_pct` plus haut la nuit.

**(b)** `drift` :

```
tout le journal : vibration_mm_s  écart 0.66  DÉRIVE   (temperature 0.04 ok)
--last 100      : vibration_mm_s  écart 1.60  DÉRIVE
--last 50       : vibration_mm_s  écart 1.75  DÉRIVE
```

Moyennes heure par heure (`resample("1h", on="time")`), extrait :

| Heure | temp. | vibration | charge | part d'alertes |
|---|---|---|---|---|
| 06h | 61,8 | 2,69 | 55,8 | 17 % |
| 14h | 58,7 | 2,61 | 52,6 | 8 % |
| 19h | 63,8 | 3,73 | 55,6 | 17 % |
| 20h | 60,3 | 4,08 | 67,5 | 33 % |
| 21h | 56,4 | 6,59 | 66,0 | 50 % |
| 00h | 57,5 | 5,56 | 68,9 | 33 % |
| 04h | 58,5 | 7,05 | 55,4 | 67 % |
| 06h (25/11) | 57,1 | 7,62 | 65,5 | 67 % |

Avant 20h30 : vibration 3,0 mm/s, 16 % d'alertes. Après : 6,3 mm/s, 51 % d'alertes. La température reste à 60 °C.

**(c)** Plutôt le **capteur**.
- La forme : la vibration double d'un coup entre 20h et 21h, puis reste au même niveau. Une usure monterait lentement, sur des jours.
- Les autres capteurs : température et charge ne bougent pas. Une machine qui s'use vraiment chaufferait aussi.

**Note pour la maintenance :**
> Depuis le 24/11 vers 20h30, la vibration de la machine est passée de 3 à 6,3 mm/s d'un coup.
> La température et la charge sont restées normales.
> C'est ce qui a fait passer les alertes de 16 % à 51 % cette nuit.
> On pense à un capteur de vibration déréglé ou mal fixé : merci de le vérifier avant d'arrêter la machine.
> Si le capteur est bon, il faudra contrôler les roulements.
