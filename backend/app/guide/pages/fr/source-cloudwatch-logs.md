# CloudWatch Logs

Les groupes de journaux d'une région AWS lus comme des lignes, et l'historique
des événements de CloudTrail : qui a fait quoi. Les journaux de Lambda, EKS,
RDS et de tout autre service qui écrit dans CloudWatch sont là sans rien
configurer. Rien n'est écrit. Le fonctionnement général des connexions est
décrit à la page [Connexions](connections.md).

## Ce que vous pouvez voir

- Chaque groupe de journaux, ses événements du plus ancien au plus récent
- Les événements filtrés par heure, flux de journal et mots du message
- Les événements de gestion de CloudTrail des 90 derniers jours
- Qui a fait quoi : utilisateur, service, événement, ressource, adresse, erreur

## Se connecter

La page **Connexion** de la fenêtre demande :

- **Compte AWS** : l'un de vos [comptes cloud](cloud-accounts.md). Il lui faut
  CloudWatchLogsReadOnlyAccess, et AWSCloudTrail_ReadOnlyAccess pour CloudTrail ;
- **Région** : celle dont les journaux sont lus ; vide, c'est la région du compte.

## Lire les événements

- Les événements d'un groupe arrivent du plus ancien au plus récent, comme
  CloudWatch les donne. Sans filtre de temps, la dernière heure est lue ;
  filtrez **timestamp** pour en lire une autre.
- **log_stream** filtre par un ou plusieurs flux ; **message** par les mots
  qu'il contient, chaque mot ou expression sans guillemets.
- **Événements CloudTrail** se filtrent par heure et par une seule autre
  colonne à la fois : l'événement, son service, l'utilisateur, la ressource,
  lecture seule ou non, la clé d'accès.
- Les pages vont jusqu'à 10 000 événements de profondeur. Logs Insights, facturé
  au gigaoctet, n'est pas utilisé.
