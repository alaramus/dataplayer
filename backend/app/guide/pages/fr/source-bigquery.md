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
- Routines et modèles d'un jeu de données, chacun en DDL
- Tâches, jeux de données et emplacements en rapports, sans requête
- Recherche par nom, et téléchargement de toutes les lignes

## Ce que vous pouvez modifier

- Données et structure, en GoogleSQL dans la console, coût annoncé d'abord
- Jeux de données : créés à l'emplacement choisi, et supprimés
- Tables et vues : renommées, copiées, supprimées ; leurs propriétés
- Colonnes : ajout, suppression, nom, défaut ; type seulement élargi
- Nouvelles tables dans le concepteur, partitionnées et regroupées
- Lignes d'une autre connexion et fichiers CSV, chargés sans frais
- Lignes d'une table à clé primaire, dans la grille, si le payant est autorisé

## Pourquoi BigQuery fonctionne autrement ici

BigQuery facture chaque requête selon les octets lus, au moins 10 Mo par
table. Ce qui ne coûte rien dans les autres connexions — modifier une
cellule, lire les tables propres d'un serveur — coûterait ici de l'argent à
chaque fois. Certaines choses fonctionnent donc autrement, et c'est voulu :

- **Les lignes ne se modifient pas dans la grille.** Dans PostgreSQL ou MySQL
  une cellule se change sur place ; ici chaque modification serait une
  requête payante, et les lignes de BigQuery n'ont pas de clé pour les
  retrouver. Les données se modifient par `INSERT`, `UPDATE`, `DELETE` ou
  `MERGE` dans la console, où le coût est annoncé d'abord.
- **Une page sans filtre ni tri est gratuite**, lue sans requête. Un filtre
  ou un tri en fait une requête, chiffrée avant son exécution.
- **Chaque requête a un plafond et une question.** Au-dessus du plafond de
  coût de la connexion elle est refusée, et Google la refuse aussi ;
  au-dessus du seuil de question on vous demande d'abord, avec les octets et
  le prix.
- **Télécharger toutes les lignes au-dessus du seuil de question est
  refusé**, car un téléchargement ne peut pas s'arrêter pour demander.
- **Explain montre l'estimation de BigQuery, pas les étapes du plan** :
  Google ne les donne que pour une requête exécutée, donc payée.
- **Les rapports viennent des listes gratuites de BigQuery**, pas de
  `INFORMATION_SCHEMA`, dont chaque requête coûte au moins 10 Mo. Il n'y a
  donc pas de rapport sur le stockage par table, les partitions ou les slots.
- **La recherche par colonne ne regarde que les tables que vous avez
  ouvertes** depuis la connexion ; interroger chaque table serait une requête
  payante à chaque recherche.
- **Les lignes arrivent par des tâches de chargement, gratuites**, jamais par
  des instructions `INSERT`, payantes ; une table se copie par une tâche de
  copie gratuite.
- **Une modification de structure est d'abord vérifiée par une exécution à
  blanc gratuite**, si bien que ce que BigQuery refuserait est dit avant toute
  action.
- **Sauf si la connexion autorise les requêtes payantes pour plus de
  confort.** Coché dans la fenêtre de la connexion, cela ajoute ce qui coûte
  au moins 10 Mo par requête : la DDL telle que BigQuery la garde, les
  rapports **Tâches, 30 jours** et **Stockage des tables** (qu'un projet doit
  d'abord activer ; le rapport dit comment), une recherche par colonne dans
  chaque table de l'emplacement du projet de facturation, et une question
  plutôt qu'un refus avant un téléchargement coûteux. Le plafond et la
  question s'appliquent dans tous les cas.
- **Avec les requêtes payantes autorisées, une table qui déclare une clé
  primaire se modifie dans la grille.** Les lignes de BigQuery n'ont pas
  d'identité propre, c'est donc la clé qui désigne la ligne ; une table sans
  clé reste en lecture seule. Chaque modification est une requête payante,
  chiffrée d'abord : plusieurs cellules ou lignes partent en une seule
  modification, tout ou rien, et une modification au-dessus du seuil de
  question est renvoyée vers la console. Si quelqu'un a modifié ou supprimé
  une ligne depuis votre lecture, rien ne change et la grille le dit.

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
- **Autoriser les requêtes payantes pour plus de confort** : désactivé tant
  que ce n'est pas coché. Coché, cette connexion peut lancer ses propres
  requêtes payantes — ce que cela apporte est dit plus bas.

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
- Un jeu de données qui contient des routines ou des modèles montre d'abord
  les dossiers Routines et Modèles ; chacun s'ouvre en DDL. Ils sont lus ici,
  pas modifiés.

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

## Modifier la structure

- Chaque modification depuis le catalogue part d'abord vers BigQuery en
  exécution à blanc gratuite ; ce que BigQuery refuse est dit avant toute
  action.
- **Nouveau jeu de données** dans un projet demande son nom, son emplacement —
  qui ne pourra plus changer —, combien de jours garder les nouvelles tables,
  et une description.
- **Supprimer le jeu de données** compte ce qu'il contient et ne le supprime
  que si **Supprimer aussi tout son contenu** est coché.
- **Renommer** s'applique à une table ; une vue se recrée dans la console.
  **Supprimer** en prend plusieurs à la fois, chacune supprimée séparément.
- **Copier la table** copie une table dans un jeu de données du même projet et
  du même emplacement, sans frais.
- **Description, expiration et étiquettes** s'ouvre avec ce que la table a
  déjà ; un champ vide l'efface. Les étiquettes : une `clé=valeur` par ligne.
- Colonnes : une nouvelle colonne peut être vide, une colonne existante peut
  cesser d'exiger une valeur mais pas commencer, et un type ne fait que
  s'élargir : `INT64` en `NUMERIC`, `BIGNUMERIC` ou `FLOAT64`, `NUMERIC` en
  `BIGNUMERIC` ou `FLOAT64`. Une colonne de partition ou de regroupement est
  gardée.
- **Créer une table** ouvre le concepteur. **Moteur** choisit aucune partition, une partition par jour, heure, mois ou année d'une
  colonne de date ou d'heure, ou par jour de chargement, et jusqu'à quatre
  colonnes de regroupement. BigQuery n'a ni clés, ni index, ni vérifications.
- BigQuery accepte environ cinq modifications d'une table en dix secondes ;
  au-delà, une modification attend quelques secondes et réessaie.

## Rapports, recherche et téléchargements

- **Système**, au-dessus des projets, contient trois rapports, aucun facturé :
  **Tâches** (la dernière journée du projet de facturation : qui a lancé quoi,
  combien de temps, pour quel montant), **Jeux de données** (emplacement, tables,
  expiration par défaut) et **Emplacements**.
- La recherche par nom parcourt chaque jeu de données des projets affichés,
  ce qui prend du temps sur un grand projet comme `bigquery-public-data`. La
  recherche par colonne ne regarde que les tables ouvertes depuis la
  connexion.
- Télécharger toutes les lignes d'une table sans filtre ni tri est gratuit.
  Avec l'un d'eux, c'est une requête chiffrée d'abord ; au-dessus du seuil de
  question, le téléchargement est refusé avec son coût, car il ne peut pas
  s'arrêter pour demander.
- Le tableau de bord **Tâches BigQuery** montre les tâches, les octets
  facturés, le temps de slot et qui les a lancées sur la dernière heure.

## Charger des lignes

- Les lignes copiées depuis une autre connexion sont collées dans un jeu de
  données comme nouvelle table, ou dans une table cochée, par une tâche de
  chargement que BigQuery ne facture pas.
- **Charger depuis un CSV** sur un jeu de données fait d'un fichier une table
  de colonnes texte.
- Chaque valeur est d'abord vérifiée selon sa colonne ; une valeur qui ne
  convient pas est nommée avec sa ligne, et rien n'est chargé.
- Un chargement raté ne laisse rien : la nouvelle table arrive avec ses
  lignes ou pas du tout.
