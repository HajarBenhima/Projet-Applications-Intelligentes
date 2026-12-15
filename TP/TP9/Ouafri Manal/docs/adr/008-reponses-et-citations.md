# ADR 008 : réponses et citations de l'assistant

Date : 15/12/2026 · Auteurs : OUAFRI Manal

## Contexte
L'assistant de MaintAI répond aux techniciens à partir des documents de l'atelier. Une réponse inventée
ou non vérifiable peut conduire à une mauvaise intervention : chaque réponse doit donc citer ses sources,
et l'assistant doit savoir dire « je ne sais pas ».

## Options étudiées
Mesures avec `qwen2.5:1.5b` et `qwen3-embedding:0.6b`, morceaux de 150 mots (ADR 007).

1. **k = 1** : consigne courte, mais hit@1 = 10/15 seulement ; le bon passage manque souvent.
2. **k = 3** : hit@3 = 13/15 ; environ 450 mots ajoutés à la consigne, réponse en 7 à 13 s.
3. **Sans seuil de score** : le LLM reçoit toujours des documents, même pour « la capitale du Maroc »,
   et risque d'inventer.
4. **Seuil `SCORE_MIN = 0.35`** : les questions sans rapport (capitale, directeur, batterie) n'atteignent
   pas le seuil, le LLM n'est même pas appelé (3 à 4 s).
5. **Citations libres** (le LLM écrit ce qu'il veut) contre **citations vérifiées** (on ne garde que les noms
   de fichiers réellement donnés au LLM).

## Décision
- **k = 3** morceaux, **seuil `SCORE_MIN = 0.35`** (cosinus).
- **Format des citations** : le JSON `{"reponse": ..., "sources": [...]}` imposé à Ollama, `sources` obligatoire ;
  une source = le nom du fichier (ex. `procedure_vibration.md`), sans doublon, et seulement si ce fichier
  faisait partie des morceaux donnés au LLM.
- **Rien de pertinent** : l'assistant répond exactement « Je ne trouve pas la réponse dans les documents. »,
  sans source. C'est le cas si aucun morceau ne passe le seuil, si le JSON est invalide, si aucune source
  citée n'est vérifiable, ou si le LLM répond lui-même qu'il ne trouve pas.

Mesure : 5/5 questions hors corpus donnent « Je ne trouve pas ».

## Conséquences
- Les réponses sont traçables : le technicien peut ouvrir le document cité.
- Une citation vérifiée ne garantit pas une réponse fidèle (ex. chiffons huileux : bon fichier, phrases mélangées).
- Le seuil 0.35 dépend du modèle d'embedding : à remesurer si on change de modèle.
- Les 2 questions ratées à hit@3 (ADR 007) restent ratées : à surveiller quand le corpus grandit.
