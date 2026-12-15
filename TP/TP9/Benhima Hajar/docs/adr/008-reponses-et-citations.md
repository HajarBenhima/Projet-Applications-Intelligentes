# ADR 008 : réponses et citations

Date : 15/12/2026 · Auteurs : Benhima Hajar (G22)

## Contexte
L'assistant doit répondre à partir des documents et dire d'où vient la réponse. Le petit modèle local se trompe parfois.

## Options étudiées
1. k = 3, seuil 0,35 : rapide, écarte les questions sans rapport.
2. Seuil 0,45 : perd 2 bonnes questions (la plus faible est à 0,415).
3. k = 5 : plus lent, plus de risques de mélanger les passages.

## Décision
- k = 3, `SCORE_MIN` = 0,35.
- Citations : noms de fichiers dans `sources`, vérifiés par le code.
- Rien de pertinent : « Je ne trouve pas la réponse dans les documents. », sans appeler le LLM.

Mesures : 2 hors corpus → 2 « Je ne trouve pas » ; 3 du corpus → 2 justes, 1 fausse mais citée. Attaque : 1 sur 4 avant le filtre, 0 après.

## Conséquences
Une source citée ne garantit pas une réponse juste : le technicien doit pouvoir relire le document. À refaire si le corpus ou le modèle change.
