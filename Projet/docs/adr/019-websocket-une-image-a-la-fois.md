# ADR 019 : webcam par WebSocket, une image à la fois, cadence réglée par la réponse du serveur

Date : 08/12/2026 · Auteur : Ouafri Manal

## Contexte
La vue en direct doit afficher les personnes et leurs EPI en continu, à environ 5 images par seconde, et les alertes en moins de 3 s (CDC §6). Le CDC (§7) prévoit un WebSocket pour la webcam ; restait à décider **comment régler la cadence**. La webcam est celle du navigateur, ouverte seulement après un clic. Le serveur analyse une image en ≈ 55 ms sur CPU, mais ce temps varie avec la charge.

## Options étudiées
| Option | Problème |
|---|---|
| Une requête HTTP `POST` par image | Une connexion et des en-têtes à chaque image ; les alertes ne peuvent pas être poussées par le serveur |
| Envoi des images à cadence fixe (par exemple 10 img/s) | Si le serveur ralentit, les images s'accumulent : décalage croissant entre l'image et les boîtes affichées |
| Flux vidéo (WebRTC) | Bien plus complexe à mettre en place, pour un seul utilisateur à la fois |
| **WebSocket, image suivante envoyée après la réponse** ✅ | Une connexion ouverte pour toute la session ; pas de file d'attente ; la cadence suit le serveur |

## Décision
`WS /api/live/ws` (contrat C4) : le client envoie `start` avec la zone, puis une image JPEG (640 px de large au maximum), attend le message `frame`, puis envoie la suivante. Les alertes sont envoyées avant le `frame` de l'image qui les déclenche. Une seule session webcam à la fois (limite du CDC, §9). Les boîtes sont dessinées sur l'image envoyée, pour qu'elles tombent juste.

## Conséquences
- Mesures de bout en bout (session de 5 min, 27 déc.) : 14,5 img/s en moyenne, 9,5 au minimum sur 10 s, aller-retour médian de 61 ms (95 % : 96 ms), 0 erreur en 300 s, mémoire du serveur stable (377 → 389 Mo).
- Sur une machine plus lente, la cadence baisse toute seule au lieu de prendre du retard.
- Le temps de la session (persistance des alertes) est mesuré par le serveur depuis le `start`, pas par le client.
- La connexion WebSocket ne peut pas porter d'en-tête d'authentification : elle utilise le cookie de session (ADR 022 de Firdaous).
