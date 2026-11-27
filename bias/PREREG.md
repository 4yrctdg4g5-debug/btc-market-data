# Notation des biais du matin — v1 (pré-enregistrement)

**Statut : validé par Simon le 27/11/2026 à 16h46.** Copié tel quel dans `hyperliquid-bot/research/bias_scoring/PREREG.md`, commité et publié sur le dépôt public `btc-market-data` (`bias/`) **avant le premier récap noté**. Ensuite, aucune modification. Tout changement de règle = v2, avec un nouveau départ ; l'échantillon v1 est alors figé et analysé tel quel.

## 0. Ce qui a été vu avant ce document

- Les récaps publiés depuis le 02/11/2026 dans le Market Daily Brief (biais, raisons, scénarios en texte libre), les notations hebdomadaires « juste / plat / faux à ±1 % », et le bilan provisoire de novembre (chiffres macro « plats » à 24 h, −8 à −12 % à 7 jours).
- Les scénarios de novembre ne sont pas structurés (texte libre) : **aucune notation v1 n'a été calculée sur quelque donnée que ce soit**.
- Le BTC a baissé en novembre 2026 : une période baissière en début d'échantillon favorise mécaniquement les biais baissiers, d'où la comparaison au miroir (§5), qui neutralise le sens du marché.

## 1. La question

Le **sens** du biais du matin apporte-t-il quelque chose, à l'horizon réel des positions de Simon (plusieurs jours), par rapport à une pièce jetée avec les mêmes niveaux ? Ce test juge les scénarios publiés, pas les trades de Simon : le « R » est ici un R de scénario (distance à l'invalidation), sans rapport avec la mise de ses comptes.

## 2. Ce qui est enregistré chaque matin

Chaque récap dont le biais est haussier ou baissier publie un objet `setup` pour son **scénario dominant** (celui qui va dans le sens du biais) :

```json
{
  "version": "v1",
  "published_at": "2026-11-30T09:14:00+01:00",
  "direction": "haussier",
  "confidence": "moyenne",
  "activation": {"type": "breakout", "level": 61500},
  "target1": 63200,
  "target2": 64800,
  "invalidation": 59800,
  "horizon_h": 168,
  "levels_source": "levels_near du snapshot 09:10",
  "secondary": {"direction": "baissier", "activation": {"type": "breakout", "level": 59800}, "target1": 58200, "target2": null, "invalidation": 61200}
}
```

- **Trois types d'activation** :
  - `breakout` : niveau du côté de la cible (au-dessus du prix pour un haussier). Déclenché à la **première clôture 1 h au-delà** du niveau.
  - `pullback` : niveau du côté opposé, entre le prix et l'invalidation (sous le prix pour un haussier). Déclenché au **premier contact** (mèche) avec le niveau.
  - `immediate` : actif dès la publication, sans niveau.
- **Contraintes, vérifiées avant publication** (pour un haussier ; l'inverse pour un baissier) : invalidation < entrée prévue < cible 1 < cible 2 (si elle existe) ; distance entrée prévue → invalidation ≥ 0,5 % du prix ; distance entrée prévue → cible 1 ≥ 0,5 % du prix. Entrée prévue = le niveau d'activation (`breakout`, `pullback`) ou le prix de publication (`immediate`).
- Les niveaux viennent de `levels_near` et des niveaux du collecteur (nature citée dans le texte du récap), jamais d'un pourcentage arbitraire.
- **Biais neutre** : pas de `setup`. **Biais haussier ou baissier sans `setup` valide** : compté « non déclenché » (0 R), pour qu'aucun jour ne puisse être retiré de l'échantillon.
- **Immuable** : le `setup` est écrit une seule fois par jour. Un nouveau passage du récap le même jour (test, relance) conserve le `setup` existant. Archivé dans `research/bias_scoring/setups.jsonl` sur le Mac (une ligne par jour, jamais modifiée) et publié sur `btc-market-data` (`bias/setups.jsonl`) à la passe suivante du collecteur : l'historique Git date l'enregistrement. Une ligne ajoutée après coup depuis l'artefact (passage du Mac manqué) porte `"late": true`.

## 3. Données

- Bougies 1 h BTCUSDT spot Binance clôturées (`hourly.csv` du dépôt de données, identique à `data/market/klines_1h.json`), heures de Paris.
- **Prix de publication P** = clôture de la dernière bougie 1 h complète avant `published_at`.
- Heure manquante dans la fenêtre : nouveau téléchargement ; si impossible, le setup est « non notable », exclu et compté à part.

## 4. Règles de notation (constantes figées)

| Constante | Valeur |
|---|---|
| Fenêtre | de la première bougie 1 h complète après `published_at` à `published_at` + 168 h |
| Activation `breakout` | première clôture 1 h au-delà du niveau ; entrée = cette clôture |
| Activation `pullback` | premier contact (mèche) avec le niveau ; entrée = le niveau |
| Activation `immediate` | entrée = ouverture de la première bougie de la fenêtre |
| Cible et invalidation | jugées sur les mèches (haut / bas), à partir de la bougie qui suit l'activation (`immediate` : dès la première bougie) |
| Cible et invalidation dans la même bougie | invalidé (règle prudente) |

Issues, avec le R de scénario (pour un haussier ; l'inverse pour un baissier) :

| Issue | Condition | R |
|---|---|---|
| tenu | activé, puis cible 1 touchée avant l'invalidation | (cible 1 − entrée) ÷ (entrée − invalidation) |
| invalidé | activé, puis invalidation touchée avant la cible 1 | −1 |
| non résolu | activé, ni cible 1 ni invalidation à la fin de la fenêtre | (dernière clôture − entrée) ÷ (entrée − invalidation) |
| invalidé sans activation | invalidation touchée avant l'activation | 0 |
| non déclenché | ni activation ni invalidation dans la fenêtre, ou pas de setup valide | 0 |

Pas de frais : on mesure la qualité du scénario, pas un trade. Cible 2 : notée à part, à titre descriptif (atteinte ou non après la cible 1).

## 5. Références (mêmes distances, mêmes fenêtres)

- **Miroir** : pour chaque setup, la version de sens opposé, symétrique autour de P (chaque niveau L devient 2P − L, même type d'activation), notée avec les mêmes règles. R_miroir.
- **Pile ou face** : (R_publié + R_miroir) ÷ 2, l'espérance d'un sens tiré au hasard avec les mêmes niveaux.
- **Momentum 7 jours** : version haussière si P est au-dessus de la clôture 168 h plus tôt, baissière sinon (R_publié ou R_miroir selon le cas).
- **Toujours haussier** : version haussière chaque jour.

## 6. Test principal et décision

- **Hypothèse** : la moyenne de D = R_publié − R_miroir est positive (le sens publié bat son contraire, à niveaux identiques).
- **Test** : bootstrap par blocs de 7 setups consécutifs (les fenêtres de 7 jours se chevauchent), 10 000 tirages, graine 20261127, unilatéral. Enregistré comme **T54** dans `research/out/tests_log.csv`, famille à part avec un seul test principal (Holm global rapporté pour information).
- **Verdicts** (un seul, à la date de décision) :
  - **validé** : p < 0,05 **et** moyenne de R_publié > 0 ;
  - **pire que le hasard** : la borne haute de l'intervalle de confiance à 90 % de la moyenne de D est sous 0 ;
  - **non concluant** : tous les autres cas.
- Conditions secondaires, sans test, publiées à côté : R_publié moyen comparé au momentum 7 jours et à « toujours haussier ».
- **Date de décision** : le samedi 30/01/2027 au plus tôt, et seulement quand 60 setups non neutres ont leur fenêtre écoulée ; sinon le premier samedi où c'est le cas. Analyse forcée le samedi 27/03/2027 avec l'échantillon atteint.
- **Ce que le test ne dira pas** : avec des fenêtres qui se chevauchent, 60 setups valent bien moins que 60 observations indépendantes. Seul un écart important sera détectable. « Non concluant » est l'issue la plus probable et voudra dire « pas prouvé avec cet échantillon », pas « inutile ».

## 7. Analyses descriptives (jamais décisionnelles)

Répartition des issues ; taux d'activation ; taux de réussite des setups activés ; R moyen par niveau de confiance, par sens et par type d'activation ; cible 2 ; scénario secondaire (mêmes règles) ; fréquence des biais neutres et médiane du |rendement à 168 h| les jours neutres contre les autres ; accord avec la notation ±1 % existante.

## 8. Calendrier et discipline

- **Départ** : le premier récap publié après le commit de ce document.
- **Chaque samedi** : le brief de la semaine publie les issues des setups dont la fenêtre s'est terminée et les cumuls descriptifs, **sans p-valeur**.
- Avant la date de décision : aucune modification des règles ni de la façon d'écrire les setups à cause des résultats intermédiaires. La notation « ±1 % » continue en parallèle, inchangée.

## 9. Mise en œuvre

- **Claude Code, sur le Mac** : `research/bias_scoring/PREREG.md` (ce document), `record_setup.py` (vérifie les contraintes du §2 et ajoute la ligne du jour, refuse de réécrire une date), `score.py` (bibliothèque standard, règles §3 à §6, tests unitaires), `setups.jsonl` vide, publication de `bias/` sur `btc-market-data`, commit.
- **Récap quotidien** (prompt de la tâche et skill `btc-daily-brief`) : écrire `setup` en respectant les contraintes du §2, l'enregistrer avec `record_setup.py` (une ligne par jour, biais neutres compris), ne jamais réécrire un `setup` existant.
- **Samedi** (skill `btc-weekly-brief`) : ajouter les lignes manquantes depuis l'artefact (`late`), lancer `score.py`, publier les issues de la semaine dans `weekly`.
- **Page** : affichage du `setup` dans l'étape Matin, avec la refonte de la phase 5.
