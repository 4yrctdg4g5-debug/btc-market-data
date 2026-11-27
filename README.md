# btc-market-data

Données de marché BTC publiques, mises à jour toutes les 10 minutes par un collecteur local, pour être lues
depuis n'importe où (par exemple `https://raw.githubusercontent.com/4yrctdg4g5-debug/btc-market-data/main/market.json`).

**Données de marché publiques, aucune donnée personnelle.** Tout provient d'API publiques (Binance, Hyperliquid,
Coinalyze, alternative.me, mempool.space, Yahoo Finance / CNBC). Mesures et classements à seuils figés, aucun
conseil ni jugement.

## Fichiers

| Fichier | Rôle |
|---|---|
| `status.json` | `published_at` (heure de la publication), `snapshot_at` (heure du snapshot publié) et `bias_skipped` (fichiers de `bias/` non publiés à cette passe, normalement vide). Lire en premier pour vérifier la fraîcheur : un `published_at` vieux de plus de 10-15 min signifie que le collecteur ne publie plus. |
| `market.json` | Snapshot de la dernière passe : prix (Binance spot, mark Hyperliquid), variations, volume et CVD, dérivés (open interest, funding, long/short), liquidations, `liquidity` (recalculé toutes les 30 min, agrégats seulement : prix de liquidation réels des plus gros comptes Hyperliquid avec leur couverture, modèle sur l'open interest Binance, histogramme par tranches de 250 $ à ±5 % du prix pour ces deux couches, ordres posés dans les carnets Binance futures (±0,2 % seulement : bandes null, murs proches), Binance spot (±2 %) et Hyperliquid ; trois couches jamais additionnées ; `pockets` et `ladder_text` : échelle de liquidité déterministe, poches et texte prêt à afficher), niveaux (pivots, moyennes mobiles, profil de volume 90 j, extrêmes), RSI, `level_reads` (tests de niveaux classés), `levels_zones` (niveaux fusionnés en zones, descriptif), positioning 4 h / 24 h, sentiment, mining, marchés US (ES, NQ, VIX, DXY, 10 ans), 24 dernières bougies 1h, `chart_7d` (clôtures des 168 dernières bougies 1h et plus haut / plus bas de chaque jour), `errors`. Le bloc `conventions` du fichier détaille chaque champ. |
| `hourly.csv` | Une ligne par bougie 1h **clôturée** de Binance BTCUSDT spot (environ 300 jours glissants) ; la bougie en cours n'y est jamais. Colonnes : `open_paris`, `open_ms` (ouverture, ms Unix), `open`, `high`, `low`, `close`, `volume_btc`, `volume_usdt`, `taker_buy_btc` (achat agressif). Réécrit à chaque nouvelle bougie clôturée. |
| `daily.csv` | Une ligne par jour de Paris terminé : OHLC, `volume_usdt`, `rvol`, `cvd_btc`, OI de fin de journée, funding moyen, part de comptes long, Fear & Greed, hashrate, difficulté, quadrant prix/OI sur 24 h, heure du snapshot de référence. |
| `level_events.csv` | Classements définitifs des tests de niveaux (une ligne par test : niveau, natures, sens, classe, RVOL, CVD, variation d'OI, etc.). |
| `history/AAAA-MM-JJ.json` | Dernier snapshot `market.json` de chaque jour de Paris, archivé à minuit. |
| `bias/` | Notation des biais du matin, v1 : `PREREG.md` (pré-enregistrement, figé), `IMPLEMENTATION_NOTES.md` (détails d'exécution), `setups.jsonl` (un setup par jour, ajouté sans jamais être réécrit), `record_setup.py` (vérifie un setup, `--check`), `score.py` (notation, `--json`), `scores.json` s'il existe. Scripts autonomes, bibliothèque standard : `python3 score.py --json --setups setups.jsonl --candles hourly.csv`. |

## Conventions

- **Heure** : tous les horodatages sont en ISO 8601, fuseau **Europe/Paris** ; les agrégats journaliers portent sur
  les jours de Paris (minuit à minuit). `open_ms` reste en millisecondes Unix (UTC).
- **Pourcentages** : les champs `*_pct` sont en % (1.5 = 1,5 %).
- **Open interest** : **Binance seul** (perp BTCUSDT USDT-M), en BTC et en USD. L'OI Hyperliquid est donné à part dans
  `derivatives.hyperliquid`, jamais additionné.
- **Funding** : Binance, **en % par période de 8 h** (0.01 = 0,01 % par 8 h) ; les moyennes sont pondérées par le temps.
- **RVOL** : **rapport** (pas un écart en %) entre le volume et la moyenne des 20 précédents : pour une bougie 1h, la
  moyenne des 20 mêmes heures de Paris des 20 derniers jours ; pour un jour, la moyenne des 20 jours précédents.
  1.0 = normal, 2.0 = double, 0.5 = moitié.
- **Delta / CVD** : `delta_btc = 2 × achat agressif − volume`, en BTC (positif = achats agressifs dominants).
- **`null`** : valeur indisponible à cette passe ; la cause est dans `errors` de `market.json`.
- `levels_near` peut compter moins de 3 niveaux de chaque côté du prix.
