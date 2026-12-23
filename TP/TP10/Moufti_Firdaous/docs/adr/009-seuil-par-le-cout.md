# ADR 009 : le seuil d'alerte choisi par le coût

Date : 22/12/2026 · Auteurs : Moufti Firdaous

## Contexte
Le chef d'atelier trouve qu'il y a trop de pannes imprévues. Le seuil actuel (0,3) a été choisi à l'œil :
il laisse passer 34 pannes sur 136 dans le jeu de test. Les deux erreurs n'ont pas le même prix. Hypothèses
données par le sujet : une panne ratée coûte 10 000 DH, une fausse alerte 1 500 DH.

## Mesures
`python -m maintai.evaluation`, sur les 1 000 relevés du jeu de test (136 pannes), seuils de 0,05 à 0,95.

| Seuil | Rappel | Précision | F1 | Alertes | Fausses alertes | Pannes ratées | Coût (DH) |
|---|---|---|---|---|---|---|---|
| 0,30 (avant) | 0,750 | 0,622 | 0,680 | 164 | 62 | 34 | 433 000 |
| 0,35 (meilleur F1) | 0,721 | 0,649 | 0,683 | 151 | 53 | 38 | 459 500 |
| 0,15 (le moins cher) | 0,875 | 0,500 | 0,636 | 238 | 119 | 17 | 348 500 |

Seuil théorique : 1 500 / (1 500 + 10 000) = 0,130, proche du seuil mesuré.

## Options étudiées
1. Garder 0,3 : rien à changer, moins d'alertes ; mais une panne sur quatre est ratée.
2. Prendre 0,35, le meilleur F1 : le meilleur équilibre entre rappel et précision ; mais le F1 compte les deux
   erreurs comme si elles coûtaient pareil, et c'est la plus chère des trois options.
3. Prendre 0,15, le moins cher : deux fois moins de pannes ratées qu'à 0,3 ; mais une alerte sur deux est fausse.

## Décision
Le seuil par défaut passe à 0,15 (`MAINTAI_THRESHOLD` dans `maintai/config.py`), car il coûte le moins cher avec
les prix retenus : 84 500 DH de moins qu'à 0,3 pour 1 000 relevés, soit environ 20 %.

## Conséquences
- Pour 1 000 relevés, l'atelier reçoit 238 alertes au lieu de 164, dont 119 fausses au lieu de 62.
- Les pannes ratées passent de 34 à 17 : le modèle n'évite pas toutes les pannes imprévues.
- L'exactitude baisse de 0,904 à 0,864, comme la méthode « jamais de panne » : ce n'est pas la mesure à suivre ici.
- À surveiller : si l'atelier ignore les alertes parce que la moitié est fausse, le gain disparaît.
- Le seuil est à recalculer quand les coûts, les données ou le modèle changent. Il a été choisi sur le jeu de
  test, donc le coût annoncé est sans doute un peu optimiste.
