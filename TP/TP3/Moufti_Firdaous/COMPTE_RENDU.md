# Compte rendu · TP3 : une interface Streamlit pour MaintAI

**Groupe :** 5IADA-G2  ·  **Membre :** Firdaous Moufti  ·  **Date :** 10/11/2026

L’objectif du TP3 est de permettre à un technicien d’explorer les relevés des capteurs et d’estimer le risque de panne depuis une interface Streamlit. L’application utilise l’API FastAPI du TP2 pour effectuer les prédictions.

---

## 1. Mise en place (dans `TP/TP3`)

Dernière ligne de `python -m pytest` juste après la mise en place :

```
5 failed, 18 passed, 1 warning in 32.63s
```

Quels fichiers de tests échouent, et quelle erreur donnent-ils ?

Les trois tests de `tests/test_client.py` lèvent `NotImplementedError` car la méthode `predict` reste à écrire. Les deux tests de `tests/test_ui.py` lèvent `IndexError: list index out of range` car ils cherchent des indicateurs que la page n’affiche pas encore.

## 2. Lancer Streamlit

Lancez d'abord `streamlit run ui/app.py`. Que s'affiche-t-il dans le navigateur ?

Message attendu d’après le polycopié dans un environnement où MaintAI n’est pas installé comme package (lancement dans le navigateur non vérifié) :

```
ModuleNotFoundError: No module named 'maintai'
```

Lancez ensuite `python -m streamlit run ui/app.py`. Pourquoi cette commande fonctionne-t-elle et pas la première ?

Depuis la racine du projet, `python -m streamlit` ajoute le répertoire courant au chemin de recherche des modules. Python y trouve donc le dossier `maintai/`. Avec la commande directe, le lanceur Streamlit peut laisser cette racine hors du chemin de recherche.

## 3. Sprint 1 : l'onglet « Données »

Votre code de l'onglet « Données » (de `c1, c2, c3 = ...` jusqu'au nuage de points) :

```python
c1, c2, c3 = st.columns(3)
c1.metric("Relevés", len(df))
c2.metric("Taux de panne", f"{df.failure.mean():.1%}")
c3.metric("Température moyenne", f"{df.temperature_c.mean():.1f} °C")

variable = st.selectbox("Variable à analyser", FEATURES)
tranches = pd.cut(df[variable], bins=10)
taux = df.groupby(tranches, observed=True).failure.mean() * 100
taux.index = [round(i.mid, 2) for i in taux.index]
st.bar_chart(taux, x_label=variable, y_label="Taux de panne (%)")

points = df.assign(Panne=df.failure.map({0: "Non", 1: "Oui"}))
st.scatter_chart(
    points, x="temperature_c", y="vibration_mm_s", color="Panne",
    x_label="Température (°C)", y_label="Vibration (mm/s)",
)
```

| Indicateur | Valeur affichée |
|---|---|
| Relevés | 5000 |
| Taux de panne | 13.6% |
| Température moyenne | 59.8 °C |

Choisissez `vibration_mm_s` dans la liste. Comment évolue le taux de panne quand la vibration augmente ?

Le taux passe d’environ 2 % dans la première tranche (jusqu’à 2,24 mm/s) à 32 % entre 4,46 et 6,68 mm/s, puis à 66 % entre 6,68 et 8,90 mm/s. Les tranches les plus élevées atteignent 100 %, mais la dernière ne contient qu’un relevé. Dans le générateur synthétique, une hausse d’un écart type de vibration augmente le score de risque d’environ 1,27, contre 0,80 pour la température. La vibration pèse donc davantage à cette échelle.

Ajoutez un `print("relance")` en haut de `ui/app.py`, puis déplacez un curseur. Que voyez-vous dans le terminal, et qu'est-ce que cela montre sur le fonctionnement de Streamlit ?

Comportement attendu : `relance` apparaît au démarrage. Les curseurs se trouvent dans `st.form`, qui regroupe les changements jusqu’au clic sur **Prédire**. Le message réapparaît alors car Streamlit réexécute le script de haut en bas. Changer la variable hors du formulaire déclenche directement une relance.

À quoi sert `@st.cache_data` sur la fonction `charger` ?

Le décorateur conserve le résultat de la lecture du CSV entre les exécutions. Pour le même chemin et le même code, Streamlit réutilise les données en cache. Si on remplace le CSV au même emplacement, il peut être nécessaire de vider le cache.

## 4. Sprint 2 : l'onglet « Prédiction »

Votre méthode `predict` (`maintai/client.py`) :

```python
def predict(self, reading: dict) -> dict:
    """Envoie un relevé ; lève APIError si l'API refuse, httpx.HTTPError si elle est injoignable."""
    headers = {"X-API-Key": self.api_key} if self.api_key else {}
    r = self.http.post("/v1/predict", json=reading, headers=headers)
    if r.status_code != 200:
        raise APIError(r.status_code, r.json().get("detail"))
    return r.json()
```

Dernière ligne de `python -m pytest` à la fin du sprint 2 :

```
23 passed, 1 warning in 4.51s
```

Essais réalisés avec Streamlit AppTest et un serveur Uvicorn local temporaire, avec une clé de test et le modèle fourni :

| Essai | Ce qu'affiche Streamlit |
|---|---|
| valeurs par défaut, bonne clé | 95 % — ALERTE : risque de panne élevé. |
| valeurs par défaut, fausse clé | Erreur 401 : Clé API absente ou invalide |
| API arrêtée (Ctrl+C dans le terminal d'uvicorn) | API injoignable. Vérifiez l’URL et le démarrage du serveur. |

Le port 8501 n'est pas dans `MAINTAI_CORS_ORIGINS`, et pourtant la prédiction fonctionne. Pourquoi ?

Le navigateur échange avec Streamlit sur le port 8501. Le processus Python de Streamlit envoie ensuite la requête HTTP à FastAPI. Le navigateur applique CORS aux requêtes entre origines qu’il effectue lui-même. Cet appel entre serveurs échappe donc à ce contrôle. L’API vérifie toujours la clé.

## 5. Questions de compréhension

1. Dans la page web du TP2, qui envoie la requête à l'API ? Et dans Streamlit ?

   Au TP2, le navigateur exécute `fetch` en JavaScript. Au TP3, le serveur Streamlit appelle `MaintaiClient.predict` avec HTTPX.
2. Pourquoi les tests de `test_client.py` n'ont-ils pas besoin d'uvicorn ?

   Les tests injectent le `TestClient` de FastAPI via `http=client`. Il transmet la requête directement à l’application dans le même processus, sans ouvrir de port.
3. Page HTML + JavaScript (TP2) ou Streamlit (TP3) : laquelle choisiriez-vous pour une démonstration à un client ? Et pour l'application d'un technicien de maintenance ? Pourquoi ?

   Pour une démonstration, je choisirais Streamlit pour présenter rapidement les graphiques et le modèle. Pour un technicien sur le terrain, je choisirais HTML et JavaScript afin d’adapter les commandes à un écran tactile et de maîtriser la navigation entre machines.


