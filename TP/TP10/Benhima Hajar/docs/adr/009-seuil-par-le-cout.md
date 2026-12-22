# ADR 009 : le seuil d'alerte choisi par le coût

Date : 22/12/2026 · Auteurs : Benhima Hajar, Ouafri Manal, Moufti Firdaous

## Contexte
Le seuil 0,3 avait été choisi à l'œil au TP7. Le chef d'atelier veut moins de pannes imprévues et savoir ce que coûtent les erreurs. Une panne ratée coûte 10 000 DH, une fausse alerte 1 500 DH : les deux erreurs ne pèsent pas pareil.

## Options étudiées
Mesures sur les 1 000 relevés de test (136 pannes) :

| Option | Seuil | Rappel | Précision | Pannes ratées | Fausses alertes | Coût (DH) |
|---|---|---|---|---|---|---|
| Seuil actuel | 0,30 | 0,750 | 0,622 | 34 | 62 | 433 000 |
| Meilleur F1 | 0,35 | 0,721 | 0,649 | 38 | 53 | 459 500 |
| Le moins cher | 0,15 | 0,875 | 0,500 | 17 | 119 | 348 500 |

1. 0,30 : moins d'alertes, mais un quart des pannes passent.
2. 0,35 (meilleur F1) : le F1 traite les deux erreurs pareil, donc il rate encore plus de pannes ; c'est le plus cher des trois.
3. 0,15 : deux fois plus de fausses alertes, mais deux fois moins de pannes ratées.

## Décision
Seuil 0,15. C'est le moins cher pour l'atelier, et il est proche du seuil théorique 1 500 / (1 500 + 10 000) = 0,13. Il est mis par défaut dans `maintai/config.py` (MAINTAI_THRESHOLD).

## Conséquences
- Pour 1 000 relevés : 238 alertes au lieu de 164, dont 119 vraies pannes ; 17 pannes ratées au lieu de 34.
- Économie d'environ 84 500 DH par rapport au seuil 0,3 (−20 %).
- Une alerte sur deux est fausse : il faut que l'équipe accepte ces contrôles en plus.
- Si les coûts changent, relancer `python -m maintai.evaluation --cout-panne ... --cout-alerte ...` et mettre à jour cet ADR.
- Le test `test_qualite_minimale_au_seuil_choisi` bloque la CI si le rappel passe sous 0,85.
