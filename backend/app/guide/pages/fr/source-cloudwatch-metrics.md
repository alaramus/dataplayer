# CloudWatch Metrics

Les mesures d'Amazon pour une région AWS, tracées sur vos
[tableaux de bord](dashboards.md) à côté de ce que rapportent les agents et
connexions de DataPlayer : instances EC2, bases RDS et Aurora, fonctions
Lambda, clusters EKS, buckets S3 et tables DynamoDB. Le fonctionnement général
des connexions est décrit à la page [Connexions](connections.md).

## Ce que vous pouvez voir

- Le CPU et le réseau de chaque instance EC2
- CPU, connexions, mémoire et stockage libres des instances RDS et Aurora
- Les invocations, les erreurs et la durée de chaque fonction Lambda
- CPU, mémoire et pods de chaque cluster EKS, via Container Insights
- Les octets et objets de chaque bucket S3
- La capacité de lecture et d'écriture que consomme chaque table DynamoDB
- Les relevés du moment, sous forme de tableau

## Se connecter

La page **Connexion** de la fenêtre demande :

- **Compte AWS** : l'un de vos [comptes cloud](cloud-accounts.md). Il lui faut
  CloudWatchReadOnlyAccess ;
- **Région** : celle dont les mesures sont lues ; vide, c'est la région du compte.

## Sur un tableau de bord

Activez l'envoi pour la connexion dans la vue **Connexions** de la fenêtre
**Sources** de l'espace Tableaux de bord, et choisissez la fréquence. En
choisissant la connexion dans **Ajouter des widgets**, six dispositions toutes
prêtes sont proposées : **Instances EC2**, **Bases RDS**, **Fonctions Lambda**,
**Clusters EKS**, **Buckets S3** et **Tables DynamoDB**.

- Trouver les mesures ne coûte rien ; AWS facture leur lecture par mesure, donc
  interroger souvent une grande région coûte un peu.
- S3 mesure les octets et objets d'un bucket une fois par jour.
