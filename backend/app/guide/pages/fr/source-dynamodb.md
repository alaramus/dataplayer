# Amazon DynamoDB

Les tables d'une région AWS, ou de DynamoDB Local sur votre propre machine.
Les éléments se lisent comme des lignes, leurs colonnes déduites des éléments
eux-mêmes, et se modifient par leur clé. Le fonctionnement général des
connexions est décrit sur la page [Connexions](connections.md).

## Ce que vous pouvez voir

- Les tables de la région, chacune avec son nombre d'éléments et sa taille
- Les éléments en lignes, par Query si un filtre nomme la clé, sinon par Scan
- Ce que chaque page a coûté, en unités de capacité de lecture
- La clé d'une table, ses index globaux et locaux, son TTL et son mode de capacité
- La définition d'une table, telle que DescribeTable la donne
- Chaque élément entier, en JSON DynamoDB, avec le type de chaque valeur
- Des rapports sur les tables, la capacité, les index et les limites du compte
- Des instructions PartiQL et leurs résultats, dans la console
- L'AWS CLI dans un terminal, connectée pour la connexion
- Tous les éléments d'une lecture, téléchargés dans un fichier
- Éléments, taille et capacité consommée de chaque table, sur un tableau de bord

## Ce que vous pouvez modifier

- Les éléments : modifier des attributs, coller des blocs, ajouter, supprimer
- Les tables : en créer une avec sa clé et son mode de capacité, en supprimer
- Le mode de capacité, les unités et la protection d'une table
- Les tables et leurs éléments, copiées vers une autre connexion DynamoDB
- Une table faite d'un fichier CSV, avec sa première colonne pour clé
- Les index globaux : les créer et les supprimer
- Le TTL : l'activer pour un attribut ou le désactiver
- Tout ce que PartiQL peut modifier, dans la console

## Se connecter

La page **Connexion** de la fenêtre propose l'un de deux accès :

- **Compte AWS** : l'un de vos [comptes cloud](cloud-accounts.md) et une
  **Région**, vide pour celle du compte. La lecture demande
  AmazonDynamoDBReadOnlyAccess, la modification AmazonDynamoDBFullAccess, et la
  capacité du tableau de bord CloudWatchReadOnlyAccess ;
- **DynamoDB Local** : son **Endpoint**, par exemple `http://localhost:8000`,
  une **Région** et une **Clé d'accès**. Aucun compte n'est nécessaire. Sans
  `-sharedDb`, DynamoDB Local sépare les tables de chaque clé et région :
  utilisez la clé avec laquelle les tables ont été créées.

La page [Services](services.md) démarre votre propre DynamoDB Local avec un
labo de deux tables, `lab_orders` et `lab_events`. Ses tables vivent en
mémoire : elles disparaissent à l'arrêt.

## Les éléments en lignes

- Viennent d'abord les colonnes de la clé, puis les clés des index, puis
  chaque attribut trouvé dans les cent premiers éléments. Un attribut trouvé
  seulement sur une page y est affiché et ne se filtre pas.
- Chaque colonne indique le type de ses valeurs : String, Number, Binary,
  Boolean, un ensemble, List ou Map. Des éléments en désaccord la rendent Mixed.
- Un nombre s'affiche avec tous ses chiffres, des octets en base64, un
  ensemble, une liste ou une map en JSON. Un attribut absent et NULL donnent
  tous deux une cellule vide.
- Filtrez la clé de partition avec **=** et la page est lue par Query, qui ne
  lit que les éléments correspondants ; la clé de tri accepte alors **=**,
  **<**, **>**, **commence par** ou un intervalle entre deux bornes, et la page
  peut être triée par elle. Il en va de même d'un index global qui garde tous
  les attributs.
- Sans un tel filtre, la page est un Scan, qui lit la table depuis le début et
  facture chaque élément lu, qu'il corresponde ou non. La note sous la grille
  dit combien d'éléments il a lus et quelle capacité il a consommée.
- Les pages vont jusqu'à 10 000 éléments de profondeur. Un téléchargement lit
  jusqu'au bout et coûte comme la page.

## Modifier les éléments

- Une cellule est un attribut d'un élément. Ce que vous tapez est enregistré
  dans le type de la colonne : un nombre comme nombre, un ensemble, une liste
  ou une map en JSON sous la forme que montre la cellule. Une colonne Mixed
  prend la saisie comme String.
- Vider une cellule supprime l'attribut. La clé ne se modifie pas : un élément
  est désigné par elle.
- Un élément modifié par quelqu'un d'autre depuis la lecture de la page n'est
  pas écrasé : vous en êtes averti et la page est relue.
- Un nouvel élément a besoin de toute sa clé et ne remplace jamais un élément
  de même clé. Un bloc collé de nouveaux éléments entre en entier ou pas du
  tout.
- Une liste ou une map contenant un ensemble ou des octets ne se modifie pas
  dans sa cellule : modifiez l'élément comme document ou passez par PartiQL.

## Les éléments comme documents

- **Voir sous forme de documents** montre les éléments de la table, avec ses filtres,
  son ordre et ses pages, chacun en JSON DynamoDB : chaque valeur est un objet
  de son type, comme `{"S": "text"}`, `{"N": "1.50"}`, `{"SS": ["a"]}` ou
  `{"M": {…}}`. L'arbre nomme le type de chaque valeur ; une liste et une map
  s'ouvrent niveau par niveau.
- Le bouton de l'en-tête transforme la page en **cartes** et inversement.
  Une carte met en avant le titre, la description, un état et une image,
  replie les objets, les longs textes et les vecteurs en sections, masque un
  champ nommé comme un mot de passe jusqu'à ce que vous l'affichiez, et ne
  charge une image que sur demande, car la charger prévient son site. Le
  choix est gardé pour chaque table ; une carte garde Copier, Modifier,
  Cloner et Supprimer.
- **Modifier en JSON** ouvre un élément comme texte. L'enregistrement n'écrit
  que les attributs modifiés, et seulement si personne n'a changé l'élément
  entre-temps. Un nombre s'écrit comme une suite de chiffres, un ensemble
  garde chaque élément une fois.
- **Cloner** ouvre un nouvel élément rempli avec celui-ci, clé comprise :
  changez la clé, car un nouvel élément n'en remplace jamais un.
  **Supprimer** demande d'abord.

## Tables et index

- **Nouvelle table**, en haut, demande un nom, la clé de partition, une clé de
  tri facultative, leurs types et le mode de capacité. L'aperçu montre la
  requête qui sera envoyée.
- **Nouvel index global** et **Supprimer l'index global** sont dans le menu
  d'une table. AWS construit l'index après la réponse ; le rapport **Index**
  montre quand il est actif.
- **Durée de vie (TTL)** active le TTL pour un attribut Number de secondes
  depuis 1970, ou le désactive.
- **Supprimer** demande de taper le nom de la table et refuse tant que la
  protection contre la suppression est active.

## Capacité et protection

- **Nouvelle table** prend aussi un index local, trié selon un attribut à lui
  sous la clé de partition de la table, avec sa projection ; une classe de
  table ; et la protection contre la suppression. Un index local ne se crée
  qu'avec la table, et la table doit avoir une clé de tri.
- **Capacité** dans le menu d'une table passe de la facturation à la requête à
  la capacité provisionnée et inversement, règle les unités de lecture et
  d'écriture, et active ou désactive la protection contre la suppression. Ce
  qui reste à *Tel quel* ou 0 ne change pas. L'aperçu montre la table telle
  qu'elle est et la requête `UpdateTable` ; une table passée en capacité
  provisionnée donne les mêmes unités à ses index globaux.
- AWS ne laisse changer le mode de capacité d'une table que de temps en temps ;
  son refus est montré tel quel.

## PartiQL

- La console exécute SELECT, INSERT, UPDATE et DELETE l'un après l'autre. Une
  instruction qui modifie quelque chose s'exécute seule : DynamoDB la garde
  aussitôt et n'a pas de transaction pour l'annuler.
- Les valeurs s'écrivent dans l'instruction ; les paramètres `?` ne sont pas
  acceptés.
- Une instruction refusée par DynamoDB est expliquée avec les mots de
  DynamoDB.
- **Ouvrir comme requête** au-dessus d'une table écrit `SELECT * FROM` pour
  elle, avec un commentaire : sans WHERE sur la clé de partition, c'est un
  Scan de toute la table.

## Terminal

Le terminal d'une connexion DynamoDB est bash avec l'AWS CLI, dans un conteneur
de l'image d'Amazon, donc `aws dynamodb …` marche comme sur votre machine. Le
serveur doit pouvoir démarrer des conteneurs.

- Avec DynamoDB Local, il joint l'adresse de la connexion, comme le ferait
  `--endpoint-url`, avec la clé d'accès de la connexion.
- Avec un compte AWS, il est connecté au compte et à la région pour une heure,
  avec des clés faites pour cette heure. Ensuite, fermez-le et ouvrez-en un
  autre.
- `env` ne montre pas les clés, et ni l'historique du shell ni celui de la CLI
  ne sont gardés.
- L'adresse est jointe depuis le conteneur : `localhost` est le conteneur
  lui-même.

## Copier des tables

Cochez des tables, **Copier**, puis **Coller** dans une autre connexion
DynamoDB : la région d'un compte AWS ou un DynamoDB Local. La fenêtre montre
la requête `CreateTable` qui crée chaque copie.

- Une copie a la clé de la table, ses index globaux et locaux avec leurs
  projections, son mode de capacité avec ses unités de lecture et d'écriture,
  et sa classe de table. La durée de vie, le flux et la protection contre la
  suppression ne sont pas copiés : la fenêtre dit ce qui reste derrière.
- Une copie prend un nom libre, `orders_copy` si `orders` est pris ; tapez-en
  un autre dans la fenêtre.
- Les éléments sont lus par Scan et écrits par 25. Les deux sont facturés, et
  une table à capacité provisionnée peut ralentir les écritures.
- Si quelque chose échoue ou si la copie est annulée, les tables qu'elle a
  créées sont supprimées.

## Charger un fichier, modèle en code

- **Charger depuis un CSV** en haut du catalogue crée une nouvelle table
  facturée à la requête à partir d'un fichier CSV ou TSV de 5 000 lignes au
  plus. La première colonne gardée est la clé de partition, de type String ;
  chaque valeur est un String, une cellule vide n'est pas un attribut. Chaque
  ligne a sa propre clé : un fichier où une clé manque ou revient est refusé
  avant qu'une table soit créée.
- **Modèle en code** sur des tables cochées les télécharge en SQLAlchemy,
  Django ou DBML : la clé, les clés des index et les attributs trouvés dans les
  cent premiers éléments.

## Ce que DynamoDB n'a pas encore ici

- Les sauvegardes et exports vers S3, les transactions PartiQL.
- La modification des flux ou de la classe de table : cela se fait dans AWS.
- Rien ici n'a encore été essayé sur un vrai compte AWS.
