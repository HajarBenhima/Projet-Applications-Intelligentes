# ADR 024 : Data Assistant : règles d'abord, LLM en secours, chiffres jamais rédigés sans contrôle

Date : 25/12/2026 · Auteur : Moufti Firdaous

## Contexte
Le CDC (§4) demande un Data Assistant qui répond **en langage naturel** aux questions sur les résultats enregistrés, à partir de **requêtes prédéfinies en lecture seule**, et qui **dit quand aucune donnée ne correspond** ; le §6 exige qu'il réponde correctement à un jeu de questions de test. Le LLM retenu (C7, Hajar) est `qwen3.5:4b` servi par Ollama : **~30–40 s par appel sur CPU**, et un modèle de cette taille se trompe facilement sur les chiffres et les filtres.

## Options étudiées

**Comprendre la question**

| Option | Avantages | Inconvénients |
|---|---|---|
| (a) Le LLM écrit le SQL | Questions libres | Requête fausse ou dangereuse, contraire au CDC (« requêtes prédéfinies ») |
| (b) Le LLM choisit la requête dans une liste | Formulations libres | 2 appels par question (~70 s), erreurs de filtre invisibles, difficile à tester |
| (c) Règles seules (mots-clés FR et EN) | Instantané, reproductible, testable | Une formulation imprévue n'est pas comprise |
| **(d) Règles, puis LLM en secours sur la liste fermée** | Rapide et fiable pour les questions habituelles ; formulations libres possibles | Le secours coûte un appel de plus |

**Rédiger la réponse**

| Option | Inconvénient |
|---|---|
| Phrase du LLM sans contrôle | Peut inventer ou déformer un chiffre |
| Phrase modèle seule | Le CDC demande une réponse en langage naturel par le LLM |
| **Phrase du LLM, contrôlée** | La phrase est refusée si elle contient un nombre absent des faits ; la phrase modèle la remplace |

Mesures (Intel i5-10300H, PostgreSQL 16, 2 000 sessions et 10 000 alertes) : **analyse de la question 66 µs** ; **réponse complète sans LLM 9 ms** en médiane (36 ms au plus) ; avec le LLM, ~30–40 s par appel (mesure de C7).

**Mesure sur le PC de démonstration** (Intel i5-10300H, `qwen3.5:4b`, 27/12/2026), question inhabituelle « Les gars sans protection sur la tête ? » (deux appels : compréhension puis rédaction) : **112 s** au premier appel, modèle à charger en mémoire, puis **12 s** une fois le modèle chargé.

## Décision
**Option (d) et phrase contrôlée**, dans `src/business/data_assistant.py`, route `POST /api/assistant/data` (HSE) :
1. **Règles** : intention (10 requêtes : bilan, personnes, taux, personnes sans un EPI, EPI les plus manquants, alertes, alertes en attente, fausses alertes, comparaison des zones, évolution), zone (noms lus dans la base), EPI, période (aujourd'hui, hier, semaine, mois, N derniers jours, date) en journées locales. Questions sur les règles de sécurité → renvoi vers l'assistant documentaire (C5).
2. **Secours** : si aucune intention n'est reconnue, le LLM répond en JSON ; intention, zone, EPI et période sont **vérifiés contre la liste fermée**, sinon « je n'ai pas compris » avec des exemples.
3. **Requête** : fonctions de `stats.py` (ADR 026), les mêmes que le dashboard. Sans données : réponse directe, **sans appeler le LLM**.
4. **Phrase** : le LLM rédige à partir des seuls faits ; chaque nombre de sa phrase doit figurer dans les faits ou la question. Sinon, ou si le LLM ne répond pas, phrase modèle et motif dans `fallback_reason`.

La réponse renvoie aussi la requête utilisée, les filtres compris et les données, pour que le responsable HSE vérifie d'où vient le chiffre.

## Conséquences
- Chiffres toujours identiques au dashboard ; le LLM ne calcule rien, ne voit aucune image et ne décide pas de la conformité (C7).
- Questions habituelles : **un seul appel au LLM** (quelques secondes à ~35 s selon le PC ; 12 s mesurées pour une question qui en demande deux, modèle chargé) ; en mode `fake` ou si Ollama est arrêté, réponse en moins de 100 ms.
- 48 tests (`tests/test_business_data_assistant.py`) : 21 questions de test FR/EN comprises par les règles, questions sur les règles de sécurité, réponses vérifiées à la main, absence de données, date invalide, phrase du LLM acceptée ou refusée, LLM indisponible, choix du LLM hors liste refusé.
- **Limites** : le contrôle ne voit pas un chiffre écrit en lettres ni un mot faux (« confirmées » au lieu de « en attente ») ; une question qui combine deux demandes reçoit une seule réponse ; vocabulaire limité au français et à l'anglais (pas de darija). Le premier appel après le démarrage d'Ollama attend le chargement du modèle (112 s mesurées) : redémarrer l'API, qui précharge le modèle, et poser une question avant la démo (Ollama le garde 30 min en mémoire).
