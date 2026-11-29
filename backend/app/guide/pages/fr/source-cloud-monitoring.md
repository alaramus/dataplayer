# Cloud Monitoring

Les propres mesures de Google sur un projet Google Cloud, tracées sur vos
[tableaux de bord](dashboards.md) à côté de ce que rapportent les agents et
connexions de DataPlayer : CPU et mémoire des nœuds et espaces de noms GKE,
instances Cloud SQL, BigQuery et buckets Cloud Storage. Lire les métriques
intégrées de Google ne coûte rien. Le fonctionnement général des connexions est
décrit sur la page [Connexions](connections.md).

## Ce que vous pouvez voir

- CPU et mémoire de chaque nœud GKE, en part de ce qu’il offre à ses pods
- Cœurs CPU et mémoire utilisés par chaque espace de noms GKE
- CPU, mémoire, disque et connexions de chaque instance Cloud SQL
- Requêtes BigQuery en cours, slots alloués, octets de chaque jeu
- Octets, objets, requêtes et octets envoyés de chaque bucket
- Les relevés du moment, en tableau

## Se connecter

La page **Connexion** de la fenêtre demande :

- **Compte Google Cloud** : l’un de vos [comptes cloud](cloud-accounts.md). Il
  lui faut Monitoring Viewer sur le projet ;
- **Projet** : de qui les métriques sont lues ; vide est le projet du fichier
  de clé du compte.

## Sur un tableau de bord

Activez les rapports de la connexion dans la vue **Connexions** de la fenêtre
**Sources** de l’espace Tableaux de bord, et choisissez leur fréquence. Chaque
relevé lit la valeur la plus récente que Google a de chaque mesure. Choisie
dans **Ajouter des widgets**, la connexion propose quatre dispositions toutes
prêtes : **Nœuds et espaces de noms GKE**, **Instances Cloud SQL**, **Requêtes et jeux de données BigQuery** et **Buckets Cloud Storage**.

- Les pourcentages sont de ce qu’un nœud offre à ses pods, ou du CPU, de la
  mémoire et du disque d’une instance.
- Google mesure les octets et objets d’un bucket une fois par jour ; un
  nouveau bucket les montre un jour plus tard.
- Un produit que le projet n’utilise pas ne lit rien, et sa disposition reste
  vide.

## Le catalogue

**Relevés maintenant** est un tableau de ce qu’un relevé lit à cet instant :
la mesure, ce qu’elle concerne, sa valeur et son unité.
