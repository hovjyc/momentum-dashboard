# Momentum Dashboard

Momentum Dashboard est une application permettant de consulter à tout moment les trois actifs sélectionnés par la stratégie momentum I3 : un actif pour le PEA, un pour le PER et un pour le CTO. Elle permet également de consulter les classements, les indicateurs techniques, les graphiques et les signaux historiques.

L’application fonctionne localement sous Windows. Aucun compte de courtage n’est connecté.

## Stratégie I3 — validée le 29 décembre 2026

La stratégie sélectionne un actif par enveloppe chaque mois. Le signal officiel est calculé à la dernière séance d’Euronext Paris du mois précédent. Un rendement à N mois est le dernier prix disponible divisé par le prix observé N mois auparavant, moins 1. Le composite est la moyenne arithmétique des rendements de ses horizons. Les calculs utilisent la devise native du signal, sans conversion vers celle du support acheté.

### PEA — règles conservées

Le composite **M = (R2 + R3 + R6 + R12) / 4** est ajusté par la volatilité : **score = M / volatilité^0,25**. La volatilité annualisée est l’écart-type échantillonnal des 63 derniers rendements logarithmiques, multiplié par √252.

Un actif doit avoir douze mois d’historique, un composite strictement positif et une moyenne mobile à 21 observations strictement supérieure à celle à 175 observations (**MM21 > MM175**). Le meilleur score admissible l’emporte, sinon le refuge est **Amundi PEA Euro Court Terme (OBLI)**. Les égalités suivent l’ordre fixe de configuration. Exécution théorique à **J+1**.

### PER — trois étapes de sélection

1. **Indices actions :** comparer le S&P 500 Total Return et le Nasdaq-100 Total Return avec exactement les règles du PEA : composite 2/3/6/12, score ajusté par la volatilité avec α = 0,25, composite strictement positif, MM21 > MM175 et douze mois d’historique. Seul le meilleur indice admissible est retenu. Si aucun n’est admissible, la sélection continue avec les secteurs.
2. **Secteurs :** évaluer séparément l’or XAU/USD, l’énergie XLE Total Return et le panier de métaux existant. Leur composite **M = (R6 + R9 + R12) / 3** doit être strictement positif, avec **MM15 > MM225** et douze mois d’historique. Aucun ajustement de volatilité. Tous les secteurs admissibles sont retenus.
3. **Classement final :** comparer l’unique indice présélectionné, s’il existe, et tous les secteurs admissibles avec le **momentum intermédiaire = Prix(t−6 mois) / Prix(t−12 mois) − 1**. Le score le plus élevé l’emporte. Il mesure la performance réalisée entre douze et six mois auparavant, pas celle des six derniers mois. Ce score peut être négatif : aucun filtre de positivité ni ajustement de volatilité ne lui est appliqué. Sans candidat admissible, le refuge est **Amundi Smart Overnight (CSH2)**. Exécution théorique à **J+2**.

Par exemple, avec un prix de 100 à t−12 et de 90 à t−6, le score final vaut −10 %, quel que soit le cours actuel. Cet actif peut gagner si sa présélection est admissible et si tous les autres finalistes ont un score inférieur. Les égalités, à la présélection des indices comme au classement final, suivent l’ordre fixe de `config.yaml`.

Les dates historiques sont recherchées indépendamment : pour chaque cible calendaire, prendre la dernière observation disponible à cette date ou avant. Le tableau affiche tous les horizons, les composites propres aux familles, le score ajusté des indices, leurs MM respectives, le score intermédiaire et le rang final. Un indice admissible non présélectionné reste distinct d’un actif non admissible. Le détail donne les dates cibles, les observations et les prix exacts des deux bornes du score final. Les courbes par défaut suivent la famille de l’actif, sauf préférence enregistrée.

### CTO — règles conservées

Les trois composites **(R1 + R8) / 2**, **(R1 + R9) / 2** et **(R1 + R10) / 2** votent indépendamment. Chaque votant exige un score strictement positif, supérieur au composite équivalent d’**IB01 USD**, ainsi que **MM40 > MM275** et douze mois d’historique. Chaque votant choisit le meilleur actif admissible, sinon IB01. Le plus grand nombre de voix l’emporte, puis le rang moyen, puis l’ordre fixe de configuration. Un actif non admissible reçoit un rang de pénalité après le dernier rang possible du refuge. Exécution théorique à **J+1**.

Tous les actifs configurés sont conservés, dont le MSCI EAFE, Bitcoin, les Treasuries, l’énergie et les matières premières. Le comportement des cours Bitcoin et la simulation historique sans Bitcoin restent identiques. Les données manquantes ou périmées continuent de produire un **Signal incomplet** lorsque le classement ne peut être établi de façon fiable.

## Démarrer

1. Installer Python 3.12 avec le lanceur Windows `py`.
2. Double-cliquer sur `launch.bat`. Au premier lancement, le script prépare `.venv` et télécharge les dépendances nécessaires.
3. Le navigateur ouvre `http://127.0.0.1:8765`. Laisser la fenêtre du serveur ouverte pendant l’utilisation. Pour l’arrêter, fermer la fenêtre ou appuyer sur Ctrl+C.

Depuis PowerShell, `.\launch.bat --port 8766` choisit un autre port. `--no-browser` désactive l’ouverture automatique. Un environnement Python déjà installé peut être indiqué avec `MOMENTUM_PYTHON`.

## Consulter les signaux

Les cases enregistrent les courbes choisies pour chaque couple enveloppe/actif. Le bouton de rétablissement revient aux courbes de l’enveloppe. Bitcoin (signal BTC-USD, support BITC) participe au vote du CTO. En mode Historique, la case « Simulation sans Bitcoin » permet une comparaison. Le MSCI EAFE 990300 NETR USD est le signal, avec un support UCITS à sélectionner. Placer les deux historiques de référence dans Dropbox/Finance ou indiquer leur dossier via la variable MOMENTUM_FINANCE_DIR. L’export MSCI local est prolongé par le cache officiel. Le mode Historique utilise le proxy Kenneth French avant le 29 décembre 2000, lorsque son fichier est disponible.

- **Analyse actuelle** est le mode sélectionné à l’ouverture. Le cache s’affiche d’abord, puis les fournisseurs sont interrogés à l’ouverture et toutes les cinq minutes si l’onglet est visible. Les cours Yahoo disponibles pendant la séance sont indicatifs et peuvent être différés. Les sources quotidiennes restent à leur dernière publication. **Actualiser** recharge les historiques. Les cotations en séance ne participent qu’à l’Analyse actuelle.
- **Signal mensuel officiel** ouvre la dernière séance d’Euronext Paris du mois précédent et archive le résultat. **Historique** calcule à la date sélectionnée. L’heure de coupure s’affiche en haut du tableau.
- Les cartes et onglets donnent accès au classement. Cliquer sur une ligne pour voir son historique, les sources et les cours exacts utilisés pour chaque horizon. Le sélecteur **Série** bascule entre signal et support acheté avec leurs propres cours et moyennes mobiles.
- En mode **Mesure**, maintenir le clic gauche et glisser sur le graphique. La variation se calcule entre les deux observations sélectionnées sur le graphique et reste affichée après relâchement. Échap ou un double-clic efface la mesure. **Déplacement / zoom** active les gestes de navigation.
- **Télécharger l’archive** exporte le résultat officiel et ses séries à la coupure. Une enveloppe incomplète peut être complétée lors d’une actualisation. Une enveloppe déjà complète est conservée dans l’archive de ce mois. La vue recalcule avec les données et validations courantes. Les nouvelles archives I3 portent le suffixe `-i3-btc.json`. Les anciennes archives I (`-i-btc.json` ou `-i.json`) et les archives précédentes sont conservées sans modification. Pour télécharger une archive I même si I3 existe à la même date, ouvrir `/api/archive/AAAA-MM-JJ?strategy=I`. Sans paramètre, la route sert I3 en priorité puis les formats précédents. Une demande explicite `?strategy=I3` ne renvoie que I3.

## Données, imports et limites de couverture

Les sources et supports configurés se trouvent dans `config.yaml`. Les fichiers bruts, séries validées et journaux d’actualisation se trouvent dans `data/cache`. L’application et les graphiques peuvent consulter les données en cache hors connexion.

| Série | Source et couverture |
| --- | --- |
| S&P 500 Total Return USD | Indice exact `^SP500TR` via Yahoo Finance |
| Nasdaq-100 Total Return USD | Indice exact Nasdaq via [FRED](https://fred.stlouisfed.org/series/NASDAQXNDX). L’historique Yahoo `^XNDX` sert de source exacte secondaire s’il couvre la période |
| PAASI | [MSCI 753837 NETR USD](https://www.msci.com/indexes/index/753837/msci-em-asia-screened-select-ex-thermal-coal-14-india-capped-index). Les niveaux recalculés avant le 6 juillet 2023 sont signalés en consultation historique |
| Énergie, signaux CTO et contrats Mining | Yahoo Finance. XLE est ajusté des dividendes. Les contrats continus HG=F, SI=F et PL=F suivent la convention du fournisseur. Le flux contrôlé publie ses clôtures les jours de séance américaine. Le détail de ses raccordements reste limité |
| Or spot XAU/USD | Actualisation quotidienne par l’API publique XAUS. Clôture à 22 h UTC, avec contrôle du calendrier de publication propre au fournisseur. Le cache conserve aussi les observations historiques plus anciennes |
| BGF World Gold, Energy, Mining | Valeurs liquidatives A2 EUR via les exports officiels BlackRock. CSH2 utilise l’historique Euronext en EUR avec le fractionnement de 2021 ajusté |
| BITC Xetra en EUR | La cotation du support reste importable en CSV, car l’historique public Yahoo ne fournit pas cette ligne Xetra. Cela ne bloque pas la sélection Bitcoin. Le signal et ses MM40 et MM275 sont automatiquement calculés sur BTC-USD |

L’import accepte un fichier UTF-8 avec les colonnes `date,close`, les dates `AAAA-MM-JJ` et un point décimal. Pour signaler une publication différée, ajouter `available_at` avec un horodatage ISO 8601 et son fuseau. Les dates importées complètent le cache et le remplacent uniquement aux dates fournies ; les autres observations du cache sont conservées. L’import reste prioritaire jusqu’au retrait de son fichier dans `data/manual`. Un nouvel import remplace le fichier manuel précédent : inclure les corrections antérieures à conserver.

```csv
date,close
2026-11-27,100.25
2026-11-30,100.74
```

Le tableau affiche les lacunes dans la période nécessaire au calcul. Un retard de publication limité à trois séances attendues est toléré pour comparer les actifs avec leur dernière clôture disponible. Au-delà de trois séances, ou en cas d’historique manquant ou d’anomalie, l’état **Signal incomplet** préserve l’incertitude sur le classement. Cette tolérance s’applique à toutes les séries de signal, y compris les refuges. Les avertissements d’un graphique du support s’affichent dans son détail. Pour les deux indices actions, ouvrir le détail de l’actif pour autoriser SPY ou QQQ ajusté si l’indice exact est indisponible. Cette autorisation identifie la série de remplacement et le fournisseur. Les paramètres et le détail permettent de la révoquer.

La coupure officielle est la fin de journée de la séance parisienne. Les clôtures sont datées selon leur marché. Les bougies BTC-USD utilisent les journées UTC révolues. Les exports de niveaux d’indice historiques fournissent principalement des dates de clôture et aucune heure de diffusion pour chaque observation. L’application utilise les calendriers de marché, une convention de fin de journée pour MSCI et les horodatages explicites lorsqu’ils sont disponibles. Les calendriers de VL sont indicatifs. L’exécution J+1 ou J+2 compte les séances de Paris, avec ajustement indiqué quand la place du support est fermée.

Le panier Mining est une série en base 100 issue de positions pondérées à 35 % or spot, 50 % cuivre, 10 % argent et 5 % platine. Les positions évoluent avec les prix entre deux remises aux poids mensuelles. Une valorisation peut reporter le cours d’un composant lorsque son marché est fermé. Un cours attendu qui manque apparaît dans les avertissements.

## Corriger un « Signal incomplet »

Ce statut indique une donnée indisponible, périmée ou anormale. Il ne correspond pas à une absence de candidat admissible, qui conduit normalement au refuge. Le détail de chaque actif et l’état des sources précisent les causes. Après une mise à jour du code, arrêter puis relancer `launch.bat` pour charger les corrections.

- **Or et panier de métaux :** le calendrier XAUS exclut Noël, le jour de l’An (avec report au jour ouvré) et le Vendredi saint. Pour l’historique précédant les enregistrements propres à XAUS du 24 novembre 2026, les séances attendues suivent le calendrier américain de la série historique. Les jours fériés ne sont pas remplis artificiellement. Depuis cette date, une bougie réellement attendue, par exemple à Thanksgiving, reste contrôlée. La dernière clôture complète reste utilisable le week-end ; la bougie en cours est exclue jusqu’à 22 h UTC. Ces conventions suivent la [documentation XAUS](https://xaus.com/api/).
- **Téléchargement MSCI :** le site peut accepter Chrome et refuser le client HTTP Python standard avec une erreur 403. L’adaptateur MSCI utilise donc `curl_cffi` avec un profil HTTP/TLS Chrome, sans lire les cookies ou le profil personnel du navigateur. Les deux historiques officiels USD NETR sont actualisés par **Actualiser** et par l’actualisation automatique de l’Analyse actuelle. La réponse doit correspondre au code d’indice, à la variante NETR et à la devise USD demandés. Une page HTML ou une réponse d’un autre indice est rejetée. Si le serveur refuse encore l’accès, les données en cache et les exports locaux restent utilisables, avec les mêmes contrôles de disponibilité.
- **Exports MSCI locaux :** placer `msci753837.json` pour l’Asie et `eafe2000.json` (ou `msci990300.json`) pour l’EAFE dans le dossier Finance. Le dossier est choisi par `MOMENTUM_FINANCE_DIR`, sinon `Dropbox/Finance`, puis `Documents/ChatGPT/Finance` dans le dossier utilisateur. L’ancien export `.collecte_indices_20261205/paasi.json` est aussi reconnu. Chaque export est contrôlé : code `753837` ou `990300`, variante `NETR`, devise `USD`, dates uniques et niveaux positifs. Les exports complètent le cache ; leurs dates communes sont prioritaires. Leur ancienneté reste contrôlée : un fichier arrêté début décembre ne permet pas une Analyse actuelle fin décembre, même s’il suffit au signal officiel du 30 novembre.
- **Clôture réellement absente chez Yahoo (IB01, par exemple) :** tenter **Actualiser**. Si la date reste absente chez le fournisseur, importer uniquement les clôtures vérifiées du même instrument et du même type de cours dans la série correspondante. Un CSV limité à une date peut compléter l’historique existant. Ni interpolation ni report automatique ne sont ajoutés pour masquer le manque. En particulier, la clôture du 18 décembre 2026 d’IB01 doit être obtenue d’une source vérifiée pour lever cette alerte en Analyse actuelle.

Les exports JSON MSCI conservent le format officiel : `msci_index_code`, `index_variant_type`, `ISO_currency_symbol`, puis `indexes.INDEX_LEVELS`, liste d’observations `calc_date` (AAAAMMJJ) et `level_eod`. Aucun ETF de substitution ni conversion de devise n’est utilisé pour ces exports.

## Reproduire les contrôles historiques

Le jeu historique reste dans `Reference_MM200_Codex_2026-12-09.zip`. Les tests chargent ses séries et ses conventions de simulation pour comparer le moteur à `signaux_mensuels_111.csv`, ligne par ligne. Ils incluent les variantes CTO avec et sans Bitcoin du jeu de contrôle. La date finale forcée est calculée selon l’archive et identifiée comme non exécutée.

```powershell
$env:MOMENTUM_REFERENCE_ZIP = 'CHEMIN\VERS\Reference_MM200_Codex_2026-12-09.zip'
.\.venv\Scripts\python.exe -m pytest -q
```

Par défaut, le test cherche `Dropbox/Finance/Reference_MM200_Codex_2026-12-09.zip` dans le dossier utilisateur ; sur un autre emplacement, définir `MOMENTUM_REFERENCE_ZIP`. Pour réinitialiser le cache d’un nouveau dossier à partir des séries identifiées dans l’archive, utiliser `python import_reference.py CHEMIN_DU_ZIP`. La commande conserve les séries déjà présentes.

Les tests I3 couvrent les deux familles du PER, les scores intermédiaires négatifs, les égalités, les données manquantes, les trois modes de consultation et la conservation des archives I. Les tests historiques précédents restent exécutés. Pour vérifier aussi le rendu des indicateurs et les préférences graphiques avec Node.js :

```powershell
node --test tests/test_charts.js tests/test_dashboard.js
```

Les écarts opérationnels avec le backtest peuvent notamment venir des indices Total Return exacts, du MSCI 753837, de XLE, de BTC-USD natif, d’IB01 et des contrôles de disponibilité. Les contraintes spécifiques au backtest ancien, dont la restriction S&P 500 avant juin 2006 et les cours historiques des supports au moment du classement, sont exercées par les tests de reproduction. La stratégie opérationnelle conserve les règles du cahier des charges.

Lightweight Charts 5.0.9 est distribué localement avec sa licence Apache 2.0 dans `static/vendor`. Graphiques par [TradingView](https://www.tradingview.com/).

