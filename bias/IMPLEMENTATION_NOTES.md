# Notation des biais v1 — notes de mise en œuvre

Ce fichier complète `PREREG.md` sans le modifier. Les règles des §3 à §8 (données, notation, références, test, décision, calendrier) sont inchangées.

## 27/11/2026, 17h25 — archive et exécution dans le cloud

- Constat : depuis le 22/11/2026, les passages programmés du récap n'ont plus accès au dossier du Mac (device_bash sans dossier monté), alors que la lecture de fichiers par d'autres outils fonctionne. Les étapes « record_setup.py sur le Mac » et « score.py sur le Mac » du §9 ne peuvent donc pas être garanties.
- Archive de référence : le bloc JSON `setup-archive` de l'artefact « Market Daily Brief » (une ligne par date, ajoutée par édition ciblée, jamais modifiée, supprimée ni tronquée). Les versions successives de l'artefact datent chaque ajout.
- `research/bias_scoring/setups.jsonl` sur le Mac (publié dans `bias/` de `btc-market-data`) reste une copie, écrite seulement quand le dossier du Mac est monté. En cas d'écart, l'archive de l'artefact fait foi.
- `record_setup.py` et `score.py` sont publiés sur `btc-market-data/bias/` et s'exécutent aussi dans le cloud : `--check` (vérification sans écriture), `--setups <fichier>`, `--candles <hourly.csv>`. Bougies identiques : `hourly.csv` est généré depuis `data/market/klines_1h.json`.
- Champ ajouté à chaque enregistrement : `validated` (true si `record_setup.py --check` a accepté le setup avant publication). Un setup invalide reste noté selon le §2 (biais orienté sans setup valide = non déclenché, 0 R).

## 27/11/2026, 17h40 — détails d'exécution (avant le premier setup)

Ces points précisent le PREREG (commité le 27/11/2026 à 17:38, heure de Paris) sans le changer. Ils s'appliquent dès le départ, fixé au **28/11/2026** (`START_DATE` de `record_setup.py` et `score.py`).

- **Bougie complète** : `open_ms` + 1 h ≤ instant considéré. **P** = clôture de la dernière bougie complète avant `published_at`. **Fenêtre** = bougies d'ouverture ≥ `published_at` et de fin ≤ `published_at` + 168 h.
- **breakout** : l'activation a lieu à la clôture. Une invalidation touchée dans la bougie d'activation l'a donc été avant : « invalidé sans activation » (0 R).
- **pullback** : l'invalidation est de l'autre côté du niveau, donc toute touche dans la bougie d'activation vient après le contact. Conformément au §4, cible et invalidation sont jugées à partir de la bougie suivante.
- **immediate** : entrée = ouverture de la première bougie de la fenêtre ; cible et invalidation jugées dès cette bougie ; les deux dans la même bougie : invalidé.
- **Validité** : `score.py` revérifie les contraintes du §2 avec ce P. Un setup orienté qui ne les respecte pas, ou qui vaut null, est « non déclenché » (0 R, miroir 0 R), quel que soit le champ `validated`. Les biais neutres sont exclus de l'échantillon et comptés à part. Les lignes `late: true` sont incluses.
- **Bootstrap T54** : D trié par date ; blocs mobiles de 7 setups consécutifs, non circulaires, tirés avec remise, concaténés puis tronqués à n ; 10 000 tirages, `random.Random(20261127)`. p unilatérale = part des moyennes bootstrap de (D − moyenne de D) ≥ moyenne observée. IC 90 % = percentiles 5 et 95 des moyennes bootstrap de D non centré.
- **T54** est réservé, dans une famille Holm à part. Aucune ligne n'est ajoutée à `research/out/tests_log.csv` avant la date de décision ; c'est `score.py --decision` qui l'écrit, au format du journal (`run,test,famille_holm,description,statistique,p_brute`).

## 27/11/2026, 18h — choix d'écriture de `score.py` (avant le premier setup)

- **Setup null** (biais orienté sans setup) : sa fenêtre part de `recorded_at`, faute de `published_at` (à défaut : le jour à 09:00, heure de Paris). Il est noté « non déclenché » une fois cette fenêtre écoulée, comme les autres, pour la règle des 60 setups.
- **Momentum 7 jours** : clôture de la bougie ouverte 168 h avant celle qui donne P. Égalité : version baissière (« haussière si P est au-dessus, baissière sinon »).
- **immediate** ouvert au-delà de l'invalidation (le prix a bougé entre P et la première bougie de la fenêtre) : invalidé, −1 R.
- **Cible 2** : touchée ou non, de la bougie de la cible 1 à la fin de la fenêtre.
- **IC 90 %** : percentiles par interpolation linéaire entre rangs. Ligne T54 : `famille_holm` = `bias_v1`.
