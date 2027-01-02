# Momentum Dashboard

Un tableau de bord pour consulter les actifs sélectionnés par la stratégie **I3** : un pour le **PEA**, un pour le **PER** et un pour le **CTO**. Le site affiche les classements, les graphiques et les signaux passés. Il ne passe aucun ordre.

## Utilisation

1. Installer **Python 3.12**, puis double-cliquer sur **`launch.bat`**.
2. Le site s’ouvre dans le navigateur. Garder la fenêtre du serveur ouverte pendant l’utilisation.
3. Choisir une enveloppe et un mode : **Analyse actuelle** pour suivre la situation du moment, **Signal mensuel officiel** pour la sélection du mois, ou **Historique** pour consulter une date passée.
4. Cliquer sur un actif pour voir son graphique et ses indicateurs. **Actualiser** recharge les données.

**Signal incomplet** indique que les données ne permettent pas de conclure : consulter le détail de l’actif concerné.

Les horizons de momentum sont exprimés en mois calendaires. En **Analyse actuelle**, ils partent de la date du dernier cours du signal. Le **Signal mensuel officiel** et l’**Historique** utilisent la date du signal ou la date demandée. Survoler un rendement pour voir les dates, les cours et son calcul.

## Stratégie I3

I3 sélectionne chaque mois les actifs dont la dynamique de prix est favorable. Le signal officiel utilise la dernière séance de Paris du mois précédent. Un rendement mesure la variation du prix sur une période ; une moyenne mobile sert à vérifier la tendance.

- **PEA :** comparer les rendements moyens sur **2, 3, 6 et 12 mois**, ajustés par la volatilité. Retenir le meilleur score avec un rendement moyen positif et une moyenne mobile **21 jours > 175 jours**. Sinon : **OBLI**.
- **PER :** présélectionner le meilleur indice entre **S&P 500 et Nasdaq-100** avec les règles du PEA. Ajouter les secteurs admissibles (**or, énergie, métaux**) : rendement moyen sur **6, 9 et 12 mois** positif et moyenne mobile **15 jours > 225 jours**. Parmi ces candidats, choisir la meilleure performance réalisée **entre 12 et 6 mois auparavant**. Sinon : **CSH2**.
- **CTO :** trois classements combinent les rendements **1/8, 1/9 et 1/10 mois**. Chaque classement vote pour le meilleur actif avec un score positif, supérieur à celui d’**IB01**, et une moyenne mobile **40 jours > 275 jours**. L’actif ayant le plus de voix gagne. Sans candidat admissible : **IB01**.
