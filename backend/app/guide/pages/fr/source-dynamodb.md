# Amazon DynamoDB

Les tables d'une région AWS, ou de DynamoDB Local sur votre propre machine.
Les éléments se lisent comme des lignes, leurs colonnes déduites des éléments
eux-mêmes. Le fonctionnement général des connexions est décrit sur la page
[Connexions](connections.md).

## Ce que vous pouvez voir

- Les tables de la région, chacune avec son nombre d'éléments et sa taille
- Les éléments en lignes, par Query si un filtre nomme la clé, sinon par Scan
- Ce que chaque page a coûté, en unités de capacité de lecture
- La clé d'une table, ses index globaux et locaux, son TTL et son mode de capacité
- La définition d'une table, telle que DescribeTable la donne
- Des rapports sur les tables, la capacité, les index et les limites du compte

## Se connecter

La page **Connexion** de la fenêtre propose l'un de deux accès :

- **Compte AWS** : l'un de vos [comptes cloud](cloud-accounts.md) et une
  **Région**, vide pour celle du compte. La lecture demande
  AmazonDynamoDBReadOnlyAccess ;
- **DynamoDB Local** : son **Endpoint**, par exemple `http://localhost:8000`,
  une **Région** et une **Clé d'accès**. Aucun compte n'est nécessaire. Sans
  `-sharedDb`, DynamoDB Local sépare les tables de chaque clé et région :
  utilisez la clé avec laquelle les tables ont été créées.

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
- Les pages vont jusqu'à 10 000 éléments de profondeur.

## Ce que DynamoDB n'a pas encore ici

- La modification des éléments, la création de tables et d'index, PartiQL, la
  recherche, l'export et les métriques viendront dans des versions ultérieures.
