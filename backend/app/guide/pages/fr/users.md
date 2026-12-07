# Utilisateurs et accès

Un DataPlayer sert autant de personnes que vous leur créez de comptes. Chacune
a ses propres connexions, fichiers, requêtes, pipelines, tableaux de bord et
conversations, et ne voit ceux d'une autre que lorsqu'ils sont partagés avec
elle.

## Trois rôles

- **Utilisateur** : travaille avec ses propres connexions et avec ce qui est
  partagé avec lui.
- **Superutilisateur** : gère en plus les comptes, sous **Administration** dans
  le menu utilisateur. Un superutilisateur gère les personnes, pas leurs
  données : il ne voit les connexions des autres que si elles sont partagées
  avec lui, comme n'importe qui.
- **Administrateur** : un seul par installation, et superutilisateur lui
  aussi. Seul l'administrateur modifie les paramètres du serveur et son
  propre compte.

L'administrateur est celui qui a saisi le code d'installation du journal du
serveur lors de la première visite.

## Comptes

**Administration** ouvre la fenêtre du même nom. Sa page **Utilisateurs**
liste chaque compte avec son rôle, son état et sa limite de stockage.

- **Nouvel utilisateur** crée un compte sans mot de passe. **Lien pour définir
  le mot de passe** donne un lien à envoyer à la personne ; il sert une fois et
  pour une durée limitée, et personne d'autre ne connaît le mot de passe
  choisi. Le même lien réinitialise un mot de passe oublié : l'ancien cesse
  aussitôt de fonctionner.
- **Modifier ce compte** change le nom, si la personne **Peut se connecter**,
  si elle est **Superutilisateur**, et sa **Limite de stockage** : la place
  que peuvent prendre ses propres fichiers, la limite du serveur si le champ
  est vide, aucune à 0.
- **Supprimer ce compte et tout ce qu'il possède** retire la personne avec ses
  connexions et ses fichiers.

## L'administrateur

**Nommer administrateur**, dans une ligne de **Utilisateurs**, transmet le rôle
à un autre compte actif qui a un mot de passe. Celui qui l'avait reste
superutilisateur. Personne d'autre ne peut supprimer l'administrateur,
modifier son compte ni réinitialiser son mot de passe, et l'administrateur ne
peut pas se désactiver lui-même.

**Paramètres du serveur**, la deuxième page d'**Administration**, n'est vue
que par l'administrateur : limites, délais et messagerie de toute
l'installation. Certains ne prennent effet qu'après un redémarrage du backend,
et la page dit lesquels. Les paramètres écrits dans `.env` ou dans le fichier
compose sont affichés, mais se modifient là-bas ; les clés et les mots de passe
ne sont jamais affichés.

Un administrateur perdu se remplace depuis le serveur lui-même, par quelqu'un
qui peut y exécuter des commandes :

```bash
docker compose exec backend python -m app.users.administrator person@example.com
```

## Partage

Ce qu'une personne crée lui appartient jusqu'à ce qu'elle le partage :

- **Une connexion** se partage à l'un de trois niveaux : **Lire**, **Modifier
  les lignes** ou **Modifier la structure**. La page
  [connexions](connections.md) les décrit.
- **Une vue d'une table** se partage par un lien, avec ses filtres et ses
  colonnes. Un lien ne donne aucun accès par lui-même : qui n'en a pas le
  demande, et le propriétaire répond depuis la page **Autorisations** de la
  connexion.
- **Un tableau de bord** se partage avec **Peut consulter** ou **Peut
  modifier** ; voir [tableaux de bord](dashboards.md).

Seul le propriétaire d'une connexion la partage plus loin, change ses
paramètres ou la supprime, et ses mots de passe et clés ne sont jamais montrés
à ceux avec qui elle est partagée.
