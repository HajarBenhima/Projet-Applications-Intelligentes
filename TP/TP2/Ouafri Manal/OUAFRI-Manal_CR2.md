# Compte rendu · TP2 : tester, sécuriser et appeler l'API MaintAI

**Groupe :** G22  ·  **Membres :** Ouafri Manal

---

## 1. Activité 1 : casser son API (dans `TP/TP1`)

| Requête | Ce qui ne va pas | Code prévu | Code obtenu |
|---|---|---|---|
| 1 | champ manquant (sans `load_pct`) | 422 | 422 |
| 2 | valeur absurde (`load_pct: 250`) | 422 | 422 |
| 3 | texte au lieu d'un nombre (`temperature_c: "chaud"`) | 422 | 422 |
| 4 | champ en trop (`humidite_pct: 40`) | 422 | 422 |
| 5 | mauvaise route (`POST /v1/predire`) | 404 | 404 |

Une de vos prévisions était-elle fausse ? Laquelle, et pourquoi ?

Non, les cinq étaient justes. À noter : `"temperature_c": "72"` (nombre entre guillemets) est accepté (200), car Pydantic convertit une chaîne numérique.

Dernière ligne de `python -m pytest` avec `tests/test_casser.py` (dans `TP/TP1`) :

```
18 passed, 1 warning in 5.69s
```

À quoi sert `@pytest.mark.parametrize` ? Combien de tests pytest compte-t-il pour votre fonction, et pourquoi ?

Il lance la même fonction une fois par cas de la liste. pytest compte 5 tests, un par ligne de `CAS_REFUSES`.

## 2. ruff

Sortie de `ruff check .` dans `TP/TP1` :

```
maintai\train.py:58:36: UP017 [*] Use `datetime.UTC` alias
Found 1 error.
[*] 1 fixable with `--fix`.
```

Quelle différence entre `ruff check .` et `python -m pytest` ? Que vérifie chacun ?

ruff lit le code sans l'exécuter et vérifie qu'il est bien écrit (imports inutiles, style). pytest exécute le code et vérifie qu'il fait ce qu'on attend.

## 3. Mise en place du TP2 (dans `TP/TP2`)

Dernière ligne de `python -m pytest` juste après la mise en place :

```
2 failed, 16 passed, 1 warning in 4.47s
```

Quels sont les deux tests qui échouent, et que reçoivent-ils au lieu de 401 ?

`test_missing_key_is_rejected` et `test_wrong_key_is_rejected`. Ils reçoivent 200 : l'API n'est pas encore protégée.

## 4. La clé API (sprint 1)

Votre fonction `require_api_key()` (`maintai/api/security.py`) :

```python
def require_api_key(x_api_key: str | None = Header(default=None)) -> None:
    """Refuse la requête si la clé est absente ou fausse."""
    expected = get_settings().api_key
    if expected is None:
        # Erreur de configuration du serveur, pas du client
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="La clé API du serveur n'est pas configurée (MAINTAI_API_KEY)",
        )
    if x_api_key is None or not secrets.compare_digest(
        x_api_key.encode("utf-8"), expected.encode("utf-8")
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Clé API absente ou invalide",
        )
```

Votre ligne `router = ...` dans `maintai/api/main.py` :

```python
router = APIRouter(prefix="/v1", dependencies=[Depends(require_api_key)])
```

Après avoir écrit `security.py` seul (sans toucher au router), combien de tests échouent ? Pourquoi ?

Toujours 2 : la fonction existe mais rien ne l'appelle.

Dernière ligne de `python -m pytest` à la fin du sprint 1 :

```
18 passed, 1 warning in 3.49s
```

| Requête | Code obtenu | Réponse (le corps JSON) |
|---|---|---|
| `GET /health`, sans clé | 200 | `{"status":"ok","model_loaded":true}` |
| `POST /v1/predict`, relevé normal, sans clé | 401 | `{"detail":"Clé API absente ou invalide"}` |
| `POST /v1/predict`, relevé normal, fausse clé | 401 | `{"detail":"Clé API absente ou invalide"}` |
| `POST /v1/predict`, relevé normal, bonne clé | 200 | `{"failure_probability":0.9553,"alert":true,"threshold":0.3,"model_version":"2026-11-29T16:35:10Z"}` |
| `POST /v1/predict`, 500 °C, sans clé | 401 | `{"detail":"Clé API absente ou invalide"}` |
| `POST /v1/predict`, 500 °C, bonne clé | 422 | `{"detail":[{"type":"less_than_equal","loc":["body","temperature_c"],"msg":"Input should be less than or equal to 150",...}]}` |

500 °C sans clé et 500 °C avec la clé ne donnent pas le même code. Pourquoi ?

La clé est vérifiée avant les données. Sans clé : 401 tout de suite. Avec la clé : la validation échoue ensuite, d'où 422.

Relancez uvicorn **sans** `--env-file .env` et envoyez un relevé avec votre clé. Quel code obtenez-vous, et pourquoi ce n'est pas 401 ?

500 (« La clé API du serveur n'est pas configurée »). Le serveur n'a pas de clé : c'est une erreur de configuration du serveur, pas du client.

## 5. La page web (sprint 2)

Votre code `fetch` (le contenu du `addEventListener` dans `web/index.html`) :

```javascript
const reading = Object.fromEntries(FEATURES.map(f => [f, Number(document.getElementById(f).value)]));
const url = document.getElementById("url").value.replace(/\/+$/, "");
const cle = document.getElementById("key").value;
show("", "Prédiction en cours…");
try {
  const resp = await fetch(`${url}/v1/predict`, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-API-Key": cle },
    body: JSON.stringify(reading),
  });
  const data = await resp.json();
  if (!resp.ok) {
    const detail = Array.isArray(data.detail)
      ? data.detail.map(d => `${d.loc.at(-1)} : ${d.msg}`).join(" ; ")
      : data.detail;
    show("err", `Erreur ${resp.status} : ${detail}`);
    return;
  }
  const pct = (data.failure_probability * 100).toFixed(1);
  if (data.alert) {
    show("alert", `ALERTE : probabilité de panne ${pct} % (seuil ${data.threshold * 100} %)`);
  } else {
    show("ok", `Pas d'alerte : probabilité de panne ${pct} % (seuil ${data.threshold * 100} %)`);
  }
} catch (e) {
  show("err", `API injoignable (arrêtée, ou origine refusée par CORS) : ${e.message}`);
}
```

| Essai | Ce qu'affiche la page |
|---|---|
| relevé normal, bonne clé | `ALERTE : probabilité de panne 94.8 % (seuil 30 %)` |
| 500 °C, bonne clé | `Erreur 422 : temperature_c : Input should be less than or equal to 150` |
| relevé normal, fausse clé | `Erreur 401 : Clé API absente ou invalide` |

**Expérience CORS.** Servez la page sur le port 5501. Que dit la page, et que dit la console (F12) ?

Page : `API injoignable (arrêtée, ou origine refusée par CORS) : Failed to fetch`.

Console :

```
Access to fetch at 'http://localhost:8000/v1/predict' from origin 'http://localhost:5501' has been
blocked by CORS policy: Response to preflight request doesn't pass access control check:
No 'Access-Control-Allow-Origin' header is present on the requested resource.
POST http://localhost:8000/v1/predict net::ERR_FAILED
```

Pourquoi `curl.exe` obtient-il une réponse alors que la page du port 5501 est bloquée ?

CORS est appliqué par le navigateur, pas par le serveur. curl n'est pas un navigateur, il ignore CORS.

## 6. Les tests de l'activité 1 dans le TP2

Copiez `test_casser.py` dans `TP/TP2/tests`. Sans `headers=HEADERS`, combien de tests échouent, et avec quel code ? Lequel des cinq cas passe quand même, et pourquoi ?

4 tests échouent : ils reçoivent 401 au lieu de 422. Le cas « mauvaise route » passe : la route n'existe pas, donc 404 avant toute vérification de clé.

Dernière ligne de `python -m pytest` avec `headers=HEADERS` :

```
23 passed, 1 warning in 3.69s
```

## 7. Questions de compréhension

1. Quelle différence entre 401 et 422 ? Et entre 401 et 403 ?
   401 : on ne sait pas qui appelle (clé absente ou fausse). 422 : les données sont invalides. 403 : on sait qui appelle, mais il n'a pas le droit.
2. Pourquoi la clé n'est-elle ni dans le code ni dans Git ? Que contiennent `.env` et `.env.example`, et lequel est commité ?
   Sur GitHub, elle serait visible et resterait dans l'historique. `.env` contient la vraie clé (non commité, dans `.gitignore`). `.env.example` contient une fausse valeur et est commité.
3. Pourquoi la clé voyage-t-elle dans un en-tête et pas dans l'URL ?
   Une URL est enregistrée partout (journaux du serveur, historique du navigateur), la clé fuirait.
4. Que fait `secrets.compare_digest` de plus qu'un simple `==` ?
   Il compare en temps constant. `==` s'arrête au premier caractère faux, et la durée révélerait combien de caractères sont justes.
5. Qu'est-ce qu'une « origine » ? `http://localhost:5500` et `http://localhost:8000` sont-elles la même origine ?
   Schéma + domaine + port. Non : le port est différent, ce sont deux origines différentes.
