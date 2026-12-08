# Compte rendu · TP8, partie 1 : un LLM dans MaintAI, et la recherche par le sens

**Groupe :** G22  ·  **Membres :** Benhima Hajar  ·  **Date :** 8 Dec 2026 5:00PM

> Remplissez chaque partie dans ce fichier, puis rendez-le avec la pull request du TP8.
> Collez les sorties du terminal entre les lignes ``` (trois accents graves).
> Quand une partie demande une **prédiction**, écrivez-la **avant** d'exécuter, et ne la corrigez pas ensuite.

---

## 1. Mise en place (dans `TP/TP8`)

Sortie de `ollama list` (les deux modèles) :

```
NAME                       ID              SIZE      MODIFIED
qwen3-embedding:0.6b       ac6da0dfba84    639 MB    Less than a second ago
qwen2.5:1.5b               65ec06548149    986 MB    2 minutes ago
```

Dernière ligne de `python -m pytest` avant d'écrire le moindre code :

```
16 failed, 57 passed, 4 warnings in 28.71s
```

Après le sprint 1 : `tests/test_llm.py` → `10 passed` ; `python -m pytest` → `8 failed, 65 passed` (les 8 de `test_rag.py`, sprint 2).

## 2. Sprint 1 : du message du technicien à un incident vérifié

**Prédiction.** Sur les 5 messages de `messages.txt`, combien de réponses du LLM seront valides **sans** le schéma imposé ? Et avec ?

Sans : 2 ou 3 sur 5  ·  Avec : 5 sur 5

Pourquoi : sans schéma, le modèle peut ajouter du texte ou changer le nom des champs. Avec le schéma, il ne peut écrire que le format demandé.

Résultat mesuré : sans, **0 sur 5** · avec, **5 sur 5**. Sans schéma, le modèle répond toujours avec des ```json autour du JSON, et il écrit `symptom` / `urgency` en anglais.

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
    for _ in range(2):                          # au plus deux essais
        brut = llm(consigne)
        try:
            return Incident.model_validate_json(brut)   # lit ET vérifie
        except ValidationError as err:
            # seconde chance : on renvoie au LLM sa réponse et la première erreur
            consigne += (
                f"\n\nRéponse invalide : {brut}\n"
                f"Erreur : {err.errors()[0]['msg']}\n"
                "Corrige et réponds uniquement avec le JSON."
            )
    raise ValueError("Le LLM n'a pas produit de JSON valide")
```

Sortie de `python -m maintai.llm "..."` pour deux messages, et le temps de réponse :

```
$ python -m maintai.llm "la presse 3 chauffe, 85 °C, et vibre fort depuis ce matin"
{"machine": "la presse 3", "symptome": "vibration", "urgence": 3, "temperature_c": 85.0}
real 7.26   (1re réponse : le modèle se charge en mémoire)

$ python -m maintai.llm "Compresseur C2 : bruit métallique au démarrage, rien d'urgent"
{"machine": "Compresseur C2", "symptome": "bruit", "urgence": 1, "temperature_c": null}
real 2.49

$ python -m maintai.llm "fuite d'huile sous le tour T1, la flaque grandit, j'ai arrêté la machine"
{"machine": "tour T1", "symptome": "fuite", "urgence": 2, "temperature_c": null}
real 2.22

$ python -m maintai.llm "convoyeur 4 à l'arrêt complet, la ligne est bloquée"
{"machine": "Convoyeur 4", "symptome": "arret", "urgence": 3, "temperature_c": null}
real 2.40

$ python -m maintai.llm "pompe P7 un peu chaude (62 degrés) mais tourne normalement"
{"machine": "Pompe P7", "symptome": "autre", "urgence": 2, "temperature_c": 62.0}
real 2.55
```

Un incident **valide mais faux** que vous avez obtenu : le message, la réponse, et ce qui est faux.

- **Message :** « pompe P7 un peu chaude (62 degrés) mais tourne normalement »
- **Réponse :** `{"machine": "Pompe P7", "symptome": "autre", "urgence": 2, "temperature_c": 62.0}`
- **Ce qui est faux :** le JSON est valide, mais le sens est faux. La pompe chauffe, donc le symptôme devrait être `surchauffe` et pas `autre`. Elle tourne normalement, donc l'urgence devrait être 1 et pas 2.

Autre exemple : pour « la presse 3 chauffe, 85 °C, et vibre fort », le modèle garde seulement `vibration`. La surchauffe est perdue (un seul symptôme possible).

Pydantic vérifie la **forme** (type, valeurs permises), pas la **vérité**.

Mesure faite : **sans** schéma imposé, 0 réponse valide sur 5 (le modèle met le JSON dans ```json … ``` et invente des champs `symptom`, `urgency`). **Avec** le schéma : 5 sur 5.

## 3. Sprint 2 : chercher par le sens

**Prédiction.** Avec des morceaux de 30 mots, puis de 150 mots : lequel aura le meilleur hit@3 ? le meilleur hit@1 ? Pourquoi ?

- **hit@3 : 150 mots.** Un gros morceau contient plus de texte, donc plus de chances d'avoir la réponse dans les 3 premiers.
- **hit@1 : 30 mots.** Un petit morceau parle d'une seule idée, donc il ressemble plus à la question. Le premier résultat est plus précis.

Vos fonctions `decouper` et `chercher` :

```python
def decouper(texte: str, taille: int = 60, chevauchement: int = 15) -> list[str]:
    """Des morceaux de `taille` mots ; deux morceaux voisins partagent `chevauchement` mots."""
    if not 0 <= chevauchement < taille:
        raise ValueError("Il faut 0 <= chevauchement < taille")
    mots = texte.split()
    pas = taille - chevauchement                # un morceau commence tous les `pas` mots
    morceaux = []
    for debut in range(0, len(mots), pas):
        morceaux.append(" ".join(mots[debut:debut + taille]))
        if debut + taille >= len(mots):         # le dernier mot est pris : on s'arrête
            break
    return morceaux


def chercher(question: str, index: Index, embed: Embedder, k: int = 3) -> list[dict]:
    """Les k morceaux les plus proches de la question, du plus proche au moins proche."""
    q = normaliser(embed([question]))[0]        # le vecteur de la question, de longueur 1
    scores = index.vecteurs @ q                 # un cosinus par morceau, d'un coup
    meilleurs = np.argsort(scores)[::-1][:k]    # du plus grand au plus petit
    return [
        {**index.morceaux[i], "score": round(float(scores[i]), 3)}
        for i in meilleurs
    ]
```

`python -m pytest` : **73 passed**.

Sorties de `python -m maintai.rag.index` et `python -m maintai.rag.evaluate` (et `-k 1`) pour vos deux tailles :

```
=== 60 mots, chevauchement 15
$ python -m maintai.rag.index
55 morceaux de 60 mots (chevauchement 15), vecteurs de 1024 nombres, 35 s -> .../index
$ python -m maintai.rag.index --question "Que faire si la vibration dépasse 15 mm/s ?"
0.668  procedure_vibration.md           # Procédure : vibration anormale Cette procédure s'applique à toutes l...
0.636  procedure_vibration.md           et 15 mm/s, la machine reste en service mais une inspection est progra...
0.580  procedure_vibration.md           dans le registre de maintenance. La remise en service n'est autorisée ...
$ python -m maintai.rag.evaluate
hit@3 = 0.87 (13/15 questions)
$ python -m maintai.rag.evaluate -k 1
hit@1 = 0.53 (8/15 questions)

=== 30 mots, chevauchement 10
$ python -m maintai.rag.index --taille 30 --chevauchement 10
118 morceaux de 30 mots (chevauchement 10), vecteurs de 1024 nombres, 49 s -> .../index
$ python -m maintai.rag.evaluate
hit@3 = 0.80 (12/15 questions)
  ratée : Tous les combien faut-il vidanger l'huile de la presse hydraulique ?
  ratée : Pourquoi la presse 3 est-elle tombée en panne en 2024 ?
  ratée : Quelle pression doit-on avoir aux prises d'air de l'atelier ?
$ python -m maintai.rag.evaluate -k 1
hit@1 = 0.53 (8/15 questions)

=== 150 mots, chevauchement 30
$ python -m maintai.rag.index --taille 150 --chevauchement 30
22 morceaux de 150 mots (chevauchement 30), vecteurs de 1024 nombres, 23 s -> .../index
$ python -m maintai.rag.evaluate
hit@3 = 0.87 (13/15 questions)
  ratée : Où faut-il jeter les chiffons pleins d'huile ?
  ratée : Quand a-t-on changé la courroie du compresseur C1 ?
$ python -m maintai.rag.evaluate -k 1
hit@1 = 0.67 (10/15 questions)
```

| Taille, chevauchement | Morceaux | Durée de l'index (s) | hit@1 | hit@3 |
|---|---|---|---|---|
| 30 mots, 10 | 118 | 49 | 0,53 (8/15) | 0,80 (12/15) |
| 60 mots, 15 | 55 | 35 | 0,53 (8/15) | 0,87 (13/15) |
| 150 mots, 30 | 22 | 23 | 0,67 (10/15) | 0,87 (13/15) |

Une question ratée : quel morceau la recherche a-t-elle rendu à la place, et pourquoi selon vous ?

- **Question :** « Tous les combien faut-il vidanger l'huile de la presse hydraulique ? » (réponse attendue : « 4 000 heures », dans `notice_presse_hydraulique.md`).
- **Rendu à la place (60 mots) :** le **bon document** arrive en 1er (score 0,569), mais c'est le **début** de la notice (« Description… »). La phrase « Toutes les 4 000 heures : vidange » est dans le morceau suivant.
- **Pourquoi :** la question parle de « presse hydraulique », comme le titre de la notice. Le morceau du titre ressemble donc plus à la question que le morceau de l'entretien. Avec 150 mots, le titre et l'entretien sont dans le même morceau : la question est trouvée.

Bilan de ma prédiction : juste pour hit@3 (150 mots est le meilleur, à égalité avec 60). Fausse pour hit@1 : 30 mots n'est pas meilleur. Les petits morceaux coupent les idées en deux.

## 4. Décision : l'ADR 007 « taille des morceaux »

Copiez `docs/adr/000-modele.md` en `docs/adr/007-taille-des-morceaux.md` et remplissez-le avec **vos** mesures.

## 5. Questions de compréhension

1. Pourquoi `extraire_incident` reçoit-elle le LLM en paramètre ? Que se passerait-il dans la CI de GitHub sinon ?
   **Réponse :** pour pouvoir le remplacer. Dans les tests, on donne un **faux LLM** : pas besoin d'Ollama, c'est rapide et la réponse est toujours la même. Sinon, la CI de GitHub essaierait d'appeler Ollama, qui n'existe pas là-bas : erreur de connexion, et la CI devient **rouge**.
2. Votre test `test_une_reponse_invalide_est_renvoyee_une_fois_avec_l_erreur` passe. Prouve-t-il que le vrai modèle corrige ses erreurs ?
   **Réponse :** non. Il prouve seulement que **notre code** renvoie l'erreur au LLM et réessaie une fois. C'est le faux LLM qui donne la bonne réponse au 2e essai, parce qu'on l'a écrit ainsi. Le vrai modèle peut refaire la même erreur.
3. Pourquoi faut-il le même modèle d'embedding pour l'index et pour les questions ?
   **Réponse :** chaque modèle range le sens à sa façon dans ses nombres. Deux modèles différents donnent des vecteurs qu'on ne peut pas comparer, et parfois de tailles différentes (1024 nombres pour `qwen3-embedding`, 768 pour `nomic-embed-text`). Le cosinus n'aurait plus de sens, et la recherche rendrait n'importe quoi. Si on change de modèle, il faut reconstruire l'index.
4. Un score de 0,40 entre une question et un morceau : est-ce une bonne correspondance ?
   **Réponse :** non, c'est faible. Une phrase sans rapport donne déjà environ 0,38 (polycopié). Dans mes essais, les bons morceaux sont vers 0,57 à 0,67. Par exemple, pour les chiffons, le 1er résultat avait seulement 0,434, et la question était ratée. Le score sert surtout à **classer** les morceaux entre eux, pas à dire « c'est juste ».

## 6. Le rendu Git

Branche, commits, lien de la pull request, état de la CI (verte ?) :

…

## 7. Ce qui reste flou

…
