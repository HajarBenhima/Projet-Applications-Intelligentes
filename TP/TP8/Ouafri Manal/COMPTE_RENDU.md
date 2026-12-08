# Compte rendu · TP8, partie 1 : un LLM dans MaintAI, et la recherche par le sens

**Groupe :** …  ·  **Membres :** …  ·  **Date :** …

> Remplissez chaque partie dans ce fichier, puis rendez-le avec la pull request du TP8.
> Collez les sorties du terminal entre les lignes ``` (trois accents graves).
> Quand une partie demande une **prédiction**, écrivez-la **avant** d'exécuter, et ne la corrigez pas ensuite.

---

## 1. Mise en place (dans `TP/TP8`)

Sortie de `ollama list` (les deux modèles) :

```
NAME                    ID              SIZE      MODIFIED
qwen3-embedding:0.6b    ac6da0dfba84    639 MB    31 seconds ago
qwen2.5:1.5b            65ec06548149    986 MB    5 minutes ago
bge-m3:latest           790764642607    1.2 GB    12 days ago
qwen2.5vl-8k:latest     c93438361643    3.2 GB    12 days ago
qwen2.5-16k:latest      2a42d04ce261    4.7 GB    12 days ago
qwen2.5vl:3b            fb90415cde1e    3.2 GB    12 days ago
qwen2.5:7b              845dbda0ea48    4.7 GB    12 days ago
llama3:latest           365c0bd3c000    4.7 GB    8 months ago
```

Dernière ligne de `python -m pytest` avant d'écrire le moindre code :

```
======== 16 failed, 57 passed, 4 warnings in 57.33s ========
```

## 2. Sprint 1 : du message du technicien à un incident vérifié

**Prédiction.** Sur les 5 messages de `messages.txt`, combien de réponses du LLM seront valides **sans** le schéma imposé ? Et avec ?

Sans : ?  ·  Avec : ?

Votre classe `Incident` et votre fonction `extraire_incident` :

```python
class Incident(BaseModel):
    """Le formulaire que le LLM doit remplir."""

    machine: str
    symptome: Literal["surchauffe", "vibration", "bruit", "fuite", "arret", "autre"]
    urgence: int = Field(ge=1, le=3)
    temperature_c: float | None = Field(default=None, ge=-20, le=150)


def extraire_incident(message: str, llm: LLM) -> Incident:
    """Demande au LLM de remplir le formulaire ; vérifie ; renvoie l'erreur une fois ; abandonne."""
    consigne = (
        "Extrais l'incident de ce message de technicien. Réponds uniquement en JSON "
        f"avec les champs machine, symptome, urgence (1 à 3), temperature_c.\n\n{message}"
    )
    for _ in range(2):
        brut = llm(consigne)
        try:
            return Incident.model_validate_json(brut)
        except ValidationError as err:
            consigne += f"\n\nRéponse invalide : {err.errors()[0]['msg']}. Corrige et réponds en JSON."
    raise ValueError("Le LLM n'a pas produit de JSON valide")
```

Sortie de `python -m maintai.llm "..."` pour les cinq messages, et le temps de réponse :

```
{"machine": "la presse 3", "symptome": "vibration", "urgence": 3, "temperature_c": 85.0}
{"machine": "Compresseur C2", "symptome": "bruit", "urgence": 1, "temperature_c": null}
{"machine": "T1", "symptome": "fuite", "urgence": 2, "temperature_c": null}
{"machine": "Convoyeur 4", "symptome": "arret", "urgence": 3, "temperature_c": null}
{"machine": "Pompe P7", "symptome": "autre", "urgence": 2, "temperature_c": 62.0}
```

Temps mesuré pour le message 1 : 11,7 s | Temps mesuré pour le message 2 : 4,7 s. Les cinq réponses sont valides du premier coup avec le schéma imposé.

Un incident **valide mais faux** que vous avez obtenu : le message, la réponse, et ce qui est faux.

Message 5 : « pompe P7 un peu chaude (62 degrés) mais tourne normalement ». Le LLM a répondu `symptome: autre` et `urgence: 2`. Pydantic accepte, car « autre » fait partie des valeurs autorisées et 2 est bien entre 1 et 3. Pourtant la réponse est fausse : le symptôme est une surchauffe légère, et l'urgence devrait être 1 puisque la pompe tourne normalement. Pydantic vérifie la forme de la réponse, pas son sens.

On note aussi une autre limite, qui vient du formulaire et non du modèle. Pour le message 1, la presse chauffe *et* vibre, mais le champ `symptome` n'accepte qu'une seule valeur : le modèle a gardé « vibration » et perdu la surchauffe. Enfin, les noms de machines ne sont pas homogènes (« la presse 3 », « T1 » au lieu de « tour T1 ») : il serait difficile de regrouper les incidents par machine.

## 3. Sprint 2 : chercher par le sens

**Prédiction.** Avec des morceaux de 30 mots, puis de 150 mots : lequel aura le meilleur hit@3 ? le meilleur hit@1 ? Pourquoi ?

Je pense que 150 mots aura le meilleur hit@3, parce que des morceaux plus longs gardent leur contexte (titre du document, nom de la machine) et contiennent plus souvent la réponse. Pour hit@1, j'hésite : 30 mots pourrait être meilleur, car un petit morceau est plus précis, mais il risque de perdre le contexte.

Vos fonctions `decouper` et `chercher` :

```python
    mots = texte.split()
    pas = taille - chevauchement
    morceaux = []
    for debut in range(0, len(mots), pas):
        morceaux.append(" ".join(mots[debut:debut + taille]))
        if debut + taille >= len(mots):
            break
    return morceaux

    q = normaliser(embed([question]))[0]
    scores = index.vecteurs @ q
    meilleurs = np.argsort(scores)[::-1][:k]
    return [{"source": index.morceaux[i]["source"], "texte": index.morceaux[i]["texte"],
             "score": round(float(scores[i]), 3)} for i in meilleurs]
```

Sorties de `python -m maintai.rag.index` et `python -m maintai.rag.evaluate` (et `-k 1`) pour vos deux tailles :

```
55 morceaux de 60 mots (chevauchement 15), vecteurs de 1024 nombres, 4 s -> C:\Projects\TP7\index

hit@3 = 0.87 (13/15 questions)                                                         
  ratée : Le moteur de la presse est brûlant, faut-il l'arrêter ?
  ratée : Tous les combien faut-il vidanger l'huile de la presse hydraulique ?
  
hit@1 = 0.60 (9/15 questions)
  ratée : Que faire si la vibration dépasse 15 mm/s ?
  ratée : Le moteur de la presse est brûlant, faut-il l'arrêter ?
  ratée : Tous les combien faut-il vidanger l'huile de la presse hydraulique ?
  ratée : Le compresseur fait un bruit de métal quand il démarre, d'où ça vient ?
  ratée : La bande transporteuse ne bouge plus, que vérifier en premier ?
  ratée : Quelles sont les étapes pour mettre une machine en sécurité avant de la réparer ?

```

| Taille, chevauchement | Morceaux | Durée de l'index (s) | hit@1 | hit@3 |
|---|---|---|---|---|
| 30 mots (chevauchement 10) | 118 morceaux | 6 s | 0.53 (8/15) | 0.73 (0.73) |
| 150 mots (chevauchement 30) | 22 morceaux | 4 s | 0.67 (10/15) | 0.87 (13/15) |

Une question ratée : quel morceau la recherche a-t-elle rendu à la place, et pourquoi selon vous ?

Question ratée (30 mots) : « Tous les combien faut-il vidanger l'huile de la presse hydraulique ? ». La recherche a rendu un morceau du registre de maintenance (« presse 1, vidange complète… ») au lieu de la notice de la presse. Le morceau découpé « 4 000 heures : vidange » a perdu le titre de la notice, donc il ne mentionne plus la presse hydraulique. Le registre contient les mêmes mots que la question et paraît donc plus proche.

## 4. Décision : l'ADR 007 « taille des morceaux »

Copiez `docs/adr/000-modele.md` en `docs/adr/007-taille-des-morceaux.md` et remplissez-le avec **vos** mesures.

## 5. Questions de compréhension

1. Le LLM en paramètre : dans les tests, on peut le remplacer par un faux LLM. Sans ça, la CI de GitHub essaierait d'appeler Ollama, qui n'est pas installé là-bas, et les tests échoueraient.
2. Le test de la seconde chance : non. Ce test prouve que notre code renvoie l'erreur au LLM. Il ne prouve pas que le vrai modèle saura corriger, puisque c'est un faux LLM qui répond.
3. Le même modèle d'embedding : chaque modèle range les sens dans son propre espace de nombres. Des vecteurs venant de deux modèles différents ne sont pas comparables.
4. Un score de 0,40 : non, c'est faible. Une phrase sans rapport donne déjà environ 0,38.