# Spanner

Google Cloud Spanner via son API REST avec l'un de vos comptes Google Cloud,
ou l'émulateur Spanner sur votre propre machine. Les bases de données en
GoogleSQL et en PostgreSQL sont toutes deux lues ici, chacune dans son
dialecte. Le fonctionnement des connexions en général est décrit sur la page
[Connexions](connections.md).

## Ce que vous pouvez voir

- Les instances du projet, leurs bases de données, schémas, tables et vues
- Les lignes d'une table page par page, dans l'ordre de sa clé primaire
- Des lignes filtrées et triées, chaque valeur envoyée au type de sa colonne
- Colonnes, clé primaire, index, clés étrangères et vérifications d'une table
- La table dans laquelle une table entrelacée est rangée
- Le DDL d'une table tel que Spanner le conserve, avec ses index
- Toutes les lignes d'une lecture, téléchargées en fichier
- Rapports : instances, bases, opérations, requêtes, tailles
- Sauvegardes : base, moment, expiration, taille, état, chiffrement
- Planifications : base, moment en UTC, durée de garde
- Instances, bases de données, schémas et tables trouvés par nom ou colonne
- Une base de données, un schéma ou des tables écrits en modèle de code
- CPU, stockage, sessions et requêtes sur un tableau de bord, de Cloud Monitoring
- GoogleSQL ou PostgreSQL dans une console, avec des paramètres `@name`
- Le plan de requête de Spanner pour une instruction, en arbre

## Ce que vous pouvez modifier

- Les lignes dans la grille : modifier, coller des blocs, ajouter, supprimer
- Les lignes et la structure, par DML et DDL dans la console
- Plusieurs instructions DML en une transaction, tout ou rien
- Une transaction ouverte entre les exécutions jusqu'à Commit ou Roll back
- Colonnes : ajout, suppression, défaut, obligatoire ou non, texte ou octets
- Index et clés uniques, clés étrangères : création et suppression
- Une nouvelle table dans le concepteur, ses instructions montrées d'abord
- Bases de données des deux dialectes et schémas : création et suppression
- Tables renommées et supprimées, un fichier CSV chargé en nouvelle table
- Tables copiées dans une autre base Spanner, de l'un ou l'autre dialecte
- Sauvegardes : créer, copier, restaurer, changer l'expiration, supprimer
- Planifications : créer, modifier, supprimer

## Se connecter

La fenêtre demande :

- **Compte Google Cloud** : l'un de vos comptes, ajouté dans
  [Comptes cloud](cloud-accounts.md). Ses rôles IAM décident de ce qu'il peut
  faire : Cloud Spanner Database Reader pour lire, Database User pour modifier
  les lignes, Database Admin pour modifier la structure ;
- **Projet** : dont les instances sont affichées. Vide : le projet de la clé
  du compte ;
- **Instance** : n'afficher que celle-ci. Vide : toutes les instances du projet ;
- **Base de données de la console** : la base où s'exécute la console. Vide :
  la seule base du projet ; s'il y en a plusieurs, la console demande d'en
  nommer une.

**L'émulateur Spanner** est une seconde voie, pour des tests sur votre
machine : une adresse (`http://localhost:9020` est le port REST de
l'émulateur) et un projet, sans compte. Il accepte toute requête et garde tout
en mémoire. **Émulateur Spanner** parmi les services en démarre un ici avec un
labo : une instance `lab` avec une base GoogleSQL et une base PostgreSQL pour
tout essayer.

## Le catalogue

- Le premier niveau, ce sont les instances du projet.
- Dans une instance se trouvent ses bases de données, chacune comme un dossier,
  et au-dessus **Sauvegardes**, si l'instance en garde.
- Dans une base se trouvent ses schémas, choisis par un filtre au-dessus de la
  liste : d'abord le sien — le schéma par défaut en GoogleSQL, `public` en
  PostgreSQL —, puis chaque schéma nommé. Les tables des schémas choisis sont
  listées ensemble, et une nouvelle table va dans l'un d'eux.
- Une table entrelacée indique dans ses détails la table où elle est rangée.

## Les lignes

- Une page est lue par une lecture forte, dans l'ordre de la clé primaire
  après l'ordre que vous choisissez.
- Les nombres arrivent exactement tels qu'ils sont stockés : un entier de
  64 bits et un `NUMERIC` ne sont pas arrondis. Un flottant qui n'est pas un
  nombre s'affiche `NaN`.
- Les horodatages s'affichent en UTC avec un `Z` et jusqu'à neuf décimales.
- Les octets s'affichent en hexadécimal (`0x0102`), les tableaux et le JSON en JSON.
- Les tableaux et le JSON ne se trient ni ne se filtrent, on vérifie seulement s'ils sont vides.
- Une ligne est nommée par sa clé primaire. Une colonne de la clé ne se
  modifie pas sur place, et une colonne générée appartient à Spanner.
- Une modification n'est faite que si la ligne contient encore ce que vous
  avez vu ; si quelqu'un l'a changée entre-temps, rien n'est modifié et la
  grille le dit. Plusieurs cellules ou lignes partent en une modification,
  tout ou rien.
- Un tableau se modifie en JSON (`["a","b"]`), des octets en hexadécimal
  (`0x0102`). `spanner.commit_timestamp()` écrit l'heure de validation dans une
  colonne qui l'autorise.
- Les valeurs laissées vides d'une nouvelle ligne prennent leurs défauts, et
  la ligne revient avec elles, clé comprise.
- Supprimer une ligne d'une table parente supprime ses lignes entrelacées
  quand la table enfant dit `ON DELETE CASCADE` ; sinon Spanner refuse.
- Une clé étrangère mène à la ligne qu'elle nomme, et une table entrelacée à la
  ligne de son parent ; une table montre ce qui pointe vers elle : ses tables
  entrelacées et les clés étrangères des autres.

## La console

- La console s'exécute dans la base de données de la console de la connexion,
  dans le dialecte de cette base.
- **Consulter** n'exécute que des lectures. **Auto-commit** exécute aussi des
  modifications : plusieurs instructions DML forment une transaction, gardée
  seulement si toutes réussissent. **Manual** garde une transaction ouverte
  entre les exécutions jusqu'à ce que vous la validiez ou l'annuliez.
- Un paramètre s'écrit `@name` dans les deux dialectes. Spanner déduit son
  type de sa place, donc `WHERE id = @id` prend `1` comme un nombre.
- Un changement de structure (`CREATE`, `ALTER`, `DROP`) ne s'exécute qu'avec
  d'autres changements de structure et jamais dans une transaction gardée :
  Spanner ne les garde dans aucune. Plusieurs partent en un lot, appliqués
  dans l'ordre ; l'exécution dit lesquels ont été appliqués avant qu'un soit
  refusé.
- `INSERT`, `UPDATE` et `DELETE` avec `THEN RETURN` (GoogleSQL) ou `RETURNING`
  (PostgreSQL) montrent les lignes modifiées.
- **Arrêter** annule l'instruction en cours.
- Non exécutés ici : `BEGIN`, `COMMIT` et `ROLLBACK` écrits à la main, `SET`
  et `EXPLAIN` écrit en toutes lettres ; **Explain** est le bouton propre de la
  console et montre le plan de Spanner en arbre. L'émulateur ne planifie pas
  les requêtes.

## La structure

- Chaque changement est envoyé à Spanner en DDL et attendu ; Spanner le garde
  aussitôt, et il ne peut pas être annulé.
- Avant de rendre une colonne obligatoire, un index unique ou d'ajouter une clé
  étrangère, les lignes qui l'empêcheraient sont comptées et le changement
  n'est pas envoyé.
- Une nouvelle colonne accepte les valeurs vides ; rendez-la obligatoire une
  fois que chaque ligne en a une.
- Le type d'une colonne ne change qu'entre texte et octets ou vers une autre
  longueur, et seulement tant qu'aucun index ne la couvre. Une colonne de la
  clé ne change pas.
- Une colonne ne peut pas être renommée : Spanner n'en a pas le moyen.
- En GoogleSQL, un index peut laisser de côté les lignes ayant une colonne
  vide (`NULL_FILTERED`).
- Le concepteur de tables écrit `CREATE TABLE` avec sa clé primaire et ses
  index dans le dialecte de la base. Une vérification, une colonne calculée,
  un défaut écrit en expression et une table entrelacée s'écrivent dans la
  console.

## Les rapports

- **Instances** et **Bases de données** disent ce que contient le projet :
  l'édition et la capacité d'une instance, le dialecte, la conservation et la
  protection contre la suppression d'une base.
- **Opérations** liste chaque instruction DDL envoyée à une base, quand
  Spanner l'a gardée, et l'erreur de la première refusée ; ainsi que chaque
  sauvegarde créée ou copiée et chaque base restaurée, où elle en est et quand
  elle s'est terminée.
- **Requêtes par heure**, **Requêtes en cours** et **Tailles des tables** sont
  les statistiques propres de Spanner, lues dans chaque base. L'émulateur n'en
  tient pas, elles y sont donc vides.

## Les actions du catalogue

- **Nouvelle base de données** dans une instance, en GoogleSQL ou PostgreSQL ;
  le dialecte ne peut plus être changé ensuite. **Supprimer la base de
  données** dit d'abord ce qu'elle contient, et est refusé tant que sa
  protection contre la suppression est active.
- **Nouveau schéma** dans une base. **Supprimer le schéma** ne marche que sur un schéma vide.
- **Renommer** une table. En PostgreSQL, une table d'un schéma nommé n'est pas
  renommée ici : Spanner la sortirait de son schéma.
- **Supprimer** des tables et des vues avec leurs index. Plusieurs sont
  supprimées ensemble, l'enfant avant le parent ; une table dont une autre a
  encore besoin est refusée.
- **Charger depuis un CSV** crée une table dont la clé est la première colonne
  du fichier : chaque ligne y a besoin d'une valeur, chaque valeur une seule
  fois. Toutes les colonnes sont du texte.

## Les sauvegardes

- Une instance d'une édition payante montre **Sauvegardes** au-dessus de ses
  bases. Une instance gratuite et l'émulateur n'en gardent pas : ils n'ont pas
  ce dossier, et **Sauvegarder** sur leurs bases dit pourquoi.
- Une sauvegarde s'ouvre sur sa vue d'ensemble : sa base, le moment de ses
  données, son expiration, sa taille, son état et son chiffrement. **En JSON**
  montre ce qu'en dit Spanner.
- **Sauvegarder** sur une base en crée une : un nom, combien de jours la
  garder et, si vous voulez, un moment dans la conservation des versions.
- **Restaurer dans une nouvelle base** la restaure dans une base qui n'existe
  pas encore, dans son instance ou une autre de même configuration. Spanner
  optimise ensuite la nouvelle base un moment ; elle est utilisable pendant ce
  temps.
- **Copier vers une instance** en garde une copie dans cette instance ou une
  autre, autant de jours que demandé. **Modifier l'expiration** déplace le
  moment où Spanner la supprime.
- Créer, restaurer et copier prennent des minutes à Spanner même pour une
  petite base : chacun s'exécute comme une tâche dans **Activité**, et
  **Arrêter** l'annule aussi dans Spanner. Le rapport **Opérations** montre où
  chacun en est.
- **Planifications**, en tête de **Sauvegardes**, liste celles de toutes
  les bases ; une instance payante en donne d'office une quotidienne à chaque
  nouvelle base. **Nouvelle planification de sauvegarde** sur une base ou
  sur le dossier demande un nom, la fréquence (chaque jour, deux fois par
  jour, chaque semaine, chaque mois), une heure sur l'horloge et les jours de
  garde. L'heure est en UTC, et le champ la dit aussi à votre heure. Douze
  heures d'écart au moins ; un crontab reste possible avec **Selon un
  crontab**. **Modifier la planification** et **Supprimer la planification**
  agissent aussitôt ; les sauvegardes déjà faites restent jusqu'à leur
  expiration.
- **Supprimer la sauvegarde** dit d'abord ce qui sera supprimé, et est refusé tant qu'une
  restauration ou une copie lit encore la sauvegarde. Un compte qui fait des
  sauvegardes peut manquer de `spanner.backups.restoreDatabase` pour restaurer ; le refus le nomme.

## Copier des tables

- Les tables sont copiées dans une base ou un schéma d'une autre connexion
  Spanner, ou de celle-ci, dans l'un ou l'autre dialecte : une table GoogleSQL
  devient une table PostgreSQL et inversement.
- Une table arrive avec ses colonnes, sa clé primaire, ses lignes, ses index
  et les clés étrangères que vous gardez. Les défauts, colonnes calculées,
  vérifications, l'option d'horodatage de validation et l'entrelacement
  restent ; le plan dit lesquels.
- Si quoi que ce soit échoue, chaque table créée par la copie est supprimée.

## Les métriques

- Activez l'envoi des métriques pour la connexion et choisissez la
  disposition **Instances Spanner** : CPU par instance et base de données,
  requêtes par minute, sessions ouvertes, espace utilisé et unités de
  traitement, tels que Cloud Monitoring les conserve.
- Le compte a besoin du rôle Monitoring Viewer. L'émulateur ne signale rien.
