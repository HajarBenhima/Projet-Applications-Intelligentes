# ADR 018 : un EPI n'est considéré comme remis qu'après 10 s

Date : 27/12/2026 · Auteur : Ouafri Manal

## Contexte
Après une alerte, une nouvelle alerte pour la même personne et le même EPI n'est permise que si l'EPI a été remis puis retiré (ADR 016). Au départ, l'EPI était considéré comme remis dès qu'il était vu pendant la fenêtre de persistance (2 s). Session webcam de 5 min du 27 décembre, personne sans casque : les **mains posées sur la tête** ont été prises pour un casque pendant 2,6 s, 5 s puis 14 s. À chaque fois, une nouvelle alerte casque a suivi dès la fin du délai de 60 s : 3 alertes en double pour la même infraction.

## Options étudiées
Rejeu de la même session (état enregistré de chaque image) avec chaque règle :

| Durée pour considérer l'EPI remis | Alertes | Doublons |
|---|---|---|
| 2 s (ancienne règle) | 9 | 3 |
| **10 s** ✅ | 7 | 1 (mains gardées 14 s sur la tête) |
| Jamais (une seule alerte par session) | — | Une personne qui retire son casque une deuxième fois ne serait plus signalée : contraire au CDC |

## Décision
Après une alerte, l'EPI doit être vu sur ≥ 80 % des images pendant **10 s** pour être considéré comme remis (`REARM_S`, `src/vision/temporal.py`). Un casque vraiment remis reste sur la tête bien plus longtemps qu'un geste.

## Conséquences
- Moins d'alertes en double, sans perdre le cas « casque remis puis retiré à nouveau » (test `test_hands_on_head_seen_as_helmet_for_a_few_seconds_do_not_realert`).
- Le doublon restant (14 s) est une erreur du modèle EPI, signalée pour le modèle : des mains sur la tête sont détectées comme un casque.
