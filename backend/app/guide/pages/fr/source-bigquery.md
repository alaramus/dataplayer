# BigQuery

Google BigQuery, par son API REST, avec l'un de vos comptes Google Cloud. Vous
parcourez projets, jeux de données et tables, lisez les lignes d'une table page
par page et voyez comment une table est construite. Une page qui demande une
requête annonce son coût avant de s'exécuter. Le fonctionnement général des
connexions est décrit à la page [Connexions](connections.md).

## Ce que vous pouvez voir

- Les projets, leurs jeux de données, et les tables et vues de chacun
- Les lignes d'une table page par page, gratuites sans filtre ni tri
- Pages filtrées et triées, lues par une requête au coût annoncé d'abord
- Colonnes, partitionnement, clustering, taille et nombre de lignes
- Le DDL d'une table, généré à partir de ce que BigQuery en dit
- Du GoogleSQL en console, chaque exécution chiffrée ; Explain en estimation

## Ce que vous pouvez modifier

- Données et structure, en GoogleSQL dans la console, coût annoncé d'abord

## Connexion

La fenêtre demande :

- **Compte Google Cloud** : l'un de vos comptes, ajouté sous
  [Comptes cloud](cloud-accounts.md). Ses rôles IAM décident de ce qu'il peut
  faire : BigQuery Data Viewer pour lire les tables, Job User pour les
  requêtes ;
- **Projet de facturation** : où chaque requête s'exécute et est facturée.
  Vide, c'est le projet de la clé du compte ;
- **Autres projets** : projets dont le compte peut lire les données, un par
  ligne, affichés à côté du projet de facturation. `bigquery-public-data`
  contient les jeux de données publics de Google ;
- **Plafond de coût** : Google refuse toute requête qui facturerait davantage.
  10 Go sauf modification ;
- **Demander au-delà de** : une requête estimée au-delà fait d'abord l'objet
  d'une question. 1 Go sauf modification ;
- **Prix par Tio** : seulement pour annoncer le coût d'une requête. Mettez 0
  si votre projet paie la capacité plutôt que les octets ; seuls les octets
  sont alors annoncés ;
- **Emplacement par défaut** : où s'exécute une requête qui ne nomme aucune
  table. US si vide.

**L'émulateur BigQuery** est une seconde entrée, pour des tests sur votre
propre machine : une adresse et un projet, sans compte. Il accepte toute
requête.

## Le catalogue

- Le premier niveau est le projet de facturation, puis chacun des autres
  projets.
- Dans un projet se trouvent ses jeux de données, choisis au-dessus de la
  liste comme un schéma ailleurs.
- Dans un jeu de données se trouvent tables, vues, vues matérialisées,
  instantanés et tables externes. La liste ne compte pas les lignes ; le
  détail d'une table le fait.
- Un projet que le compte ne peut pas lister le dit à l'ouverture.

## Lignes

- Une table ou un instantané sans filtre ni tri se lit page par page sans
  requête, gratuitement.
- Un filtre, un tri, une vue, une vue matérialisée ou une table externe font de
  la page une requête. BigQuery l'estime d'abord gratuitement :
  - au-delà du plafond de la connexion, la page est refusée, octets à l'appui ;
  - au-delà du seuil de question, la page demande d'abord, avec les octets et
    le prix, et **Lire** la lit ;
  - sinon elle est lue, et la ligne au-dessus de la grille dit ce qui a été
    facturé, ou que BigQuery a répondu depuis son cache.
- Chaque page, filtre ou tri est une requête à part et fait l'objet d'une
  nouvelle question.
- Google facture au moins 10 Mo par table lue par une requête.
- Une table qui exige un filtre de partition ne se lit par requête qu'avec un
  filtre sur sa colonne de partitionnement ; le refus la nomme.
- Les nombres arrivent exactement tels que stockés. Les horodatages sont
  affichés en UTC avec un `Z`. Structures et tableaux sont affichés en JSON,
  les octets en base64.
- Structures, tableaux, JSON et géographie ne se trient ni ne se filtrent.

## La console

- **Lecture** n'exécute que des lectures ; **Validation automatique** exécute
  aussi des modifications. Il n'y a pas de transaction manuelle.
- Chaque exécution est d'abord estimée gratuitement par BigQuery. Au-delà du
  plafond elle est refusée ; au-delà du seuil de question, Exécuter demande
  une fois, avec les octets et le prix, en même temps que le reste.
- Plusieurs instructions qui modifient des lignes s'exécutent en un script
  dans une transaction : si l'une échoue, tout est annulé, et les instructions
  précédentes le disent. Une modification de structure s'exécute seule.
- Un paramètre s'écrit `@name` et arrive comme texte : convertissez-le là où
  l'instruction a besoin d'un autre type, `CAST(@id AS INT64)`.
- La ligne de chaque instruction nomme sa tâche, ce qu'elle a facturé et son
  temps de slot, ou que BigQuery a répondu depuis son cache. **Arrêter**
  annule la tâche.
- Ne s'exécutent pas ici : Legacy SQL, `EXPORT DATA`, `LOAD DATA`, tables
  externes, connexions, `GRANT` et `REVOKE`, capacité et réservations,
  variables de script, procédures, et `BEGIN`, `COMMIT` ou `ROLLBACK` écrits à
  la main.
- **Explain** montre l'estimation de BigQuery avant une exécution : type,
  octets, prix, colonnes et tables lues.

## Ce que BigQuery n'a pas encore ici

- Créer, renommer, supprimer jeux de données, tables et colonnes
- Routines et modèles d'un jeu de données
- Tâches, jeux de données et emplacements en rapports ; recherche ; export
- Copier des tables vers et depuis BigQuery, charger des fichiers
