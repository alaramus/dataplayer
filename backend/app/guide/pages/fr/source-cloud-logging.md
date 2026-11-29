# Cloud Logging

Les entrées de journal d’un projet Google Cloud, lues comme des lignes : tous
les journaux à la fois, chaque journal à part et le journal d’audit de qui a
fait quoi. Les journaux d’un cluster GKE, de Cloud SQL, d’AlloyDB et de tout
autre service du projet sont ici sans rien à configurer. Rien n’est écrit. Le
fonctionnement général des connexions est décrit sur la page
[Connexions](connections.md).

## Ce que vous pouvez voir

- Les entrées de tous les journaux du projet, les plus récentes d’abord
- Chaque journal du projet à part
- Le journal d’audit : qui a fait quoi, avec quel service et d’où
- Les entrées filtrées par temps, gravité, journal, ressource et texte
- Le contenu complet d’une entrée, en texte ou en JSON

## Se connecter

La page **Connexion** de la fenêtre demande :

- **Compte Google Cloud** : l’un de vos [comptes cloud](cloud-accounts.md). Il
  lui faut Logs Viewer, et Private Logs Viewer pour lire le journal d’audit de
  l’accès aux données ;
- **Projet** : de qui les journaux sont lus ; vide est le projet du fichier
  de clé du compte.

## Le catalogue

- **Entrées** : toutes les entrées de tous les journaux.
- **Journal d’audit** : les trois journaux d’audit du projet, activité
  d’administration, accès aux données et événements système. Ses colonnes
  sont le principal, le service, la méthode, la ressource, l’adresse de
  l’appelant et le code d’état.
- **Journaux du projet** liste chaque journal par son nom, comme `stderr` ou
  `cloudaudit.googleapis.com/activity`.

## Lire les entrées

- Les plus récentes viennent d’abord ; triez par temps pour lire depuis les
  plus anciennes. Aucune autre colonne ne trie.
- Filtres : une plage de temps sur **timestamp** ; **severity** égale à un
  niveau ou à partir d’un niveau (`WARNING` et pire) ; **log**, **resource
  type**, **insert id** et **trace** par égalité ; **message** et
  **resource** par le texte qu’ils contiennent. Le journal d’audit filtre par
  principal, service, méthode, ressource, adresse de l’appelant et code
  d’état.
- Les pages descendent jusqu’à 10 000 entrées. Resserrez le temps pour
  atteindre les plus anciennes.
- Google autorise 60 lectures par minute par défaut ; une page profonde en
  coûte plusieurs.
