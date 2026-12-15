# Momentum Dashboard

Application locale Windows qui calcule une sélection mensuelle pour chaque enveloppe PEA, PER et CTO. Les signaux servent à consulter un classement et des dates théoriques d’exécution. Aucun compte de courtage n’est connecté.

## Démarrer

1. Installer Python 3.12 avec le lanceur Windows `py`.
2. Double-cliquer sur `launch.bat`. Au premier lancement, le script prépare `.venv` et télécharge les dépendances nécessaires.
3. Le navigateur ouvre `http://127.0.0.1:8765`. Laisser la fenêtre du serveur ouverte pendant l’utilisation. Pour l’arrêter, fermer la fenêtre ou appuyer sur Ctrl+C.

Depuis PowerShell, `.\launch.bat --port 8766` choisit un autre port. `--no-browser` désactive l’ouverture automatique. Un environnement Python déjà installé peut être indiqué avec `MOMENTUM_PYTHON`.

## Consulter les signaux

La variante I applique au PEA le composite 2/3/6/12 mois et MM21 > MM175, avec l’ajustement de volatilité α = 0,25. Le PER utilise 6/9/12 mois et MM15 > MM225. Le CTO vote entre les composites 1/8, 1/9 et 1/10 mois. Chaque votant exige un score positif, supérieur au composite équivalent d’IB01, ainsi que MM40 > MM275. Le plus grand nombre de voix l’emporte, puis le rang moyen. Un actif non admissible reçoit un rang de pénalité après le dernier rang possible du refuge ; une égalité restante suit l’ordre fixe de la configuration.

Les cases enregistrent les courbes choisies pour chaque couple enveloppe/actif. Le bouton de rétablissement revient aux courbes de l’enveloppe. Bitcoin (signal BTC-USD, support BITC) participe au vote du CTO. En mode Historique, la case « Simulation sans Bitcoin » permet une comparaison. Le MSCI EAFE 990300 NETR USD est le signal, avec un support UCITS à sélectionner. Placer les deux historiques de référence dans Dropbox/Finance ou indiquer leur dossier via la variable MOMENTUM_FINANCE_DIR. L’export MSCI local est prolongé par le cache officiel. Le mode Historique utilise le proxy Kenneth French avant le 29 décembre 2000, lorsque son fichier est disponible.

- **Analyse actuelle** est le mode sélectionné à l’ouverture. Le cache s’affiche d’abord, puis les fournisseurs sont interrogés à l’ouverture et toutes les cinq minutes si l’onglet est visible. Les cours Yahoo disponibles pendant la séance sont indicatifs et peuvent être différés. Les sources quotidiennes restent à leur dernière publication. **Actualiser** recharge les historiques. Les cotations en séance ne participent qu’à l’Analyse actuelle.
- **Signal mensuel officiel** ouvre la dernière séance d’Euronext Paris du mois précédent et archive le résultat. **Historique** calcule à la date sélectionnée. L’heure de coupure s’affiche en haut du tableau.
- Les cartes et onglets donnent accès au classement. Cliquer sur une ligne pour voir son historique, les sources et les cours exacts utilisés pour chaque horizon. Le sélecteur **Série** bascule entre signal et support acheté avec leurs propres cours et moyennes mobiles.
- En mode **Mesure**, maintenir le clic gauche et glisser sur le graphique. La variation se calcule entre les deux observations sélectionnées sur le graphique et reste affichée après relâchement. Échap ou un double-clic efface la mesure. **Déplacement / zoom** active les gestes de navigation.
- **Télécharger l’archive** exporte le résultat officiel et ses séries à la coupure. Une enveloppe incomplète peut être complétée lors d’une actualisation. Une enveloppe déjà complète est conservée dans l’archive de ce mois. La vue recalcule avec les données et validations courantes. Les archives de la variante I avec Bitcoin portent le suffixe -i-btc.json, en parallèle des archives précédentes.

## Données, imports et limites de couverture

Les sources et supports configurés se trouvent dans `config.yaml`. Les fichiers bruts, séries validées et journaux d’actualisation se trouvent dans `data/cache`. L’application et les graphiques peuvent consulter les données en cache hors connexion.

| Série | Source et couverture |
| --- | --- |
| S&P 500 Total Return USD | Indice exact `^SP500TR` via Yahoo Finance |
| Nasdaq-100 Total Return USD | Indice exact Nasdaq via [FRED](https://fred.stlouisfed.org/series/NASDAQXNDX). L’historique Yahoo `^XNDX` sert de source exacte secondaire s’il couvre la période |
| PAASI | [MSCI 753837 NETR USD](https://www.msci.com/indexes/index/753837/msci-em-asia-screened-select-ex-thermal-coal-14-india-capped-index). Les niveaux recalculés avant le 6 juillet 2023 sont signalés en consultation historique |
| Énergie, signaux CTO et contrats Mining | Yahoo Finance. XLE est ajusté des dividendes. Les contrats continus HG=F, SI=F et PL=F suivent la convention du fournisseur. Le flux contrôlé publie ses clôtures les jours de séance américaine. Le détail de ses raccordements reste limité |
| Or spot XAU/USD | Actualisation quotidienne par l’API publique XAUS. Le cache conserve aussi les observations historiques plus anciennes |
| BGF World Gold, Energy, Mining | Valeurs liquidatives A2 EUR via les exports officiels BlackRock. CSH2 utilise l’historique Euronext en EUR avec le fractionnement de 2021 ajusté |
| BITC Xetra en EUR | La cotation du support reste importable en CSV, car l’historique public Yahoo ne fournit pas cette ligne Xetra. Cela ne bloque pas la sélection Bitcoin. Le signal et ses MM40 et MM275 sont automatiquement calculés sur BTC-USD |

L’import accepte un fichier UTF-8 avec les colonnes `date,close`, les dates `AAAA-MM-JJ` et un point décimal. Pour signaler une publication différée, ajouter `available_at` avec un horodatage ISO 8601 et son fuseau. L’import reste prioritaire sur le cache automatique de la série jusqu’au retrait de son fichier dans `data/manual`.

```csv
date,close
2026-11-27,100.25
2026-11-30,100.74
```

Le tableau affiche les lacunes dans la période nécessaire au calcul. Un retard de publication limité à trois séances attendues est toléré pour comparer les actifs avec leur dernière clôture disponible. Au-delà de trois séances, ou en cas d’historique manquant ou d’anomalie, l’état **Signal incomplet** préserve l’incertitude sur le classement. Cette tolérance s’applique à toutes les séries de signal, y compris les refuges. Les avertissements d’un graphique du support s’affichent dans son détail. Pour les deux indices actions, ouvrir le détail de l’actif pour autoriser SPY ou QQQ ajusté si l’indice exact est indisponible. Cette autorisation identifie la série de remplacement et le fournisseur. Les paramètres et le détail permettent de la révoquer.

La coupure officielle est la fin de journée de la séance parisienne. Les clôtures sont datées selon leur marché. Les bougies BTC-USD utilisent les journées UTC révolues. Les exports de niveaux d’indice historiques fournissent principalement des dates de clôture et aucune heure de diffusion pour chaque observation. L’application utilise les calendriers de marché, une convention de fin de journée pour MSCI et les horodatages explicites lorsqu’ils sont disponibles. Les calendriers de VL sont indicatifs. L’exécution J+1 ou J+2 compte les séances de Paris, avec ajustement indiqué quand la place du support est fermée.

Le panier Mining est une série en base 100 issue de positions pondérées à 35 % or spot, 50 % cuivre, 10 % argent et 5 % platine. Les positions évoluent avec les prix entre deux remises aux poids mensuelles. Une valorisation peut reporter le cours d’un composant lorsque son marché est fermé. Un cours attendu qui manque apparaît dans les avertissements.

## Reproduire les contrôles historiques

Le jeu historique reste dans `Reference_MM200_Codex_2026-12-09.zip`. Les tests chargent ses séries et ses conventions de simulation pour comparer le moteur à `signaux_mensuels_111.csv`, ligne par ligne. Ils incluent les variantes CTO avec et sans Bitcoin du jeu de contrôle. La date finale forcée est calculée selon l’archive et identifiée comme non exécutée.

```powershell
$env:MOMENTUM_REFERENCE_ZIP = 'CHEMIN\VERS\Reference_MM200_Codex_2026-12-09.zip'
.\.venv\Scripts\python.exe -m pytest -q
```

Par défaut, le test cherche `Dropbox/Finance/Reference_MM200_Codex_2026-12-09.zip` dans le dossier utilisateur ; sur un autre emplacement, définir `MOMENTUM_REFERENCE_ZIP`. Pour réinitialiser le cache d’un nouveau dossier à partir des séries identifiées dans l’archive, utiliser `python import_reference.py CHEMIN_DU_ZIP`. La commande conserve les séries déjà présentes.

Les écarts opérationnels avec le backtest peuvent notamment venir des indices Total Return exacts, du MSCI 753837, de XLE, de BTC-USD natif, d’IB01 et des contrôles de disponibilité. Les contraintes spécifiques au backtest ancien, dont la restriction S&P 500 avant juin 2006 et les cours historiques des supports au moment du classement, sont exercées par les tests de reproduction. La stratégie opérationnelle conserve les règles du cahier des charges.

Lightweight Charts 5.0.9 est distribué localement avec sa licence Apache 2.0 dans `static/vendor`. Graphiques par [TradingView](https://www.tradingview.com/).

