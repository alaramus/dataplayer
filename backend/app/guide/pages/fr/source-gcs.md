# Google Cloud Storage

Les buckets et objets de Google Cloud Storage, connectés avec l’un de vos
comptes Google Cloud. Vous travaillez avec les objets comme avec vos propres
fichiers : tableaux, SQL sur fichiers, les visionneuses et la recherche. Les
classes de stockage, les anciennes versions et les liens signés sont propres à
Google et se trouvent ici aussi. Le fonctionnement général des connexions est
décrit sur la page [Connexions](connections.md).

## Ce que vous pouvez voir

- Les buckets, et les dossiers et objets qu’ils contiennent
- Les tableaux des fichiers CSV, TSV, Excel et Parquet, et des journaux
- Documents, code, images, PDF, enregistrements et intérieur des archives zip
- Les objets trouvés par nom, ou par le texte qu’ils contiennent
- Du SQL sur des tableaux conservés dans des objets
- La classe de stockage d’un bucket et d’un objet
- Les anciennes versions d’un objet à côté de lui, dans un bucket qui les garde

## Ce que vous pouvez modifier

- Les objets dans un éditeur de texte
- Les lignes et colonnes des fichiers CSV et TSV
- Objets et dossiers : créer, envoyer, renommer, supprimer, télécharger
- Les objets copiés ou déplacés entre dossiers et connexions
- Les buckets : en créer un, ou en supprimer un avec son contenu
- La classe de stockage d’un objet
- Une ancienne version : la restaurer, la copier ailleurs ou la supprimer
- Un lien signé qui lit un objet sans se connecter

## Se connecter

La page **Connexion** de la fenêtre demande :

- **Compte Google Cloud** : l’un de vos [comptes cloud](cloud-accounts.md).
  Ses rôles décident de ce qu’il peut faire : Storage Object Viewer pour lire,
  Storage Object User pour écrire, Storage Admin pour créer et supprimer des
  buckets ;
- **Projet** : où les buckets sont listés et créés ; vide est le projet du
  fichier de clé du compte ;
- **Emplacement des nouveaux buckets** : une région comme `EUROPE-WEST1`, ou
  `US`, `EU` ou `ASIA` ;
- **Bucket** : vide affiche tous les buckets du projet ;
- **Dossier** : où la navigation commence dans le bucket ;
- **Afficher les anciennes versions** : les versions non actuelles d’un objet
  à côté de lui.

**URL** est `gs://bucket/dossier` ; en coller une remplit le bucket et le
dossier. Le compte n’en fait jamais partie.

Le type S3 a aussi une carte pour Google Cloud Storage, avec des clés HMAC.
Utilisez ce type pour vous connecter avec un compte et voir les classes, les
versions et les liens signés.

## Le catalogue et les objets

Une connexion Google Cloud Storage se parcourt comme une connexion
[Fichiers](source-file.md), avec les mêmes visionneuses, la même recherche, le
SQL sur fichiers et les mêmes actions. Comme sur [S3](source-s3.md), un
dossier est le début commun des noms, renommer copie et supprime, et au plus
10 000 objets sont déplacés, copiés ou supprimés à la fois.

- Un nouvel objet ne prend jamais la place d’un objet apparu entre-temps, et
  l’enregistrement sur un fichier qui a changé est refusé : Google vérifie les
  deux lui-même.
- Un gros objet monte par morceaux à mesure qu’il arrive ; un transfert entre
  connexions traverse donc ce serveur morceau par morceau.

### Classes de stockage

Le résumé d’un objet ou d’un bucket nomme sa classe : Standard, Nearline,
Coldline ou Archive. **Changer la classe de stockage** réécrit sur place les
objets choisis avec une autre. Une classe plus froide coûte moins à conserver
et plus à lire, et est facturée pour au moins 30, 90 ou 365 jours. Dans un bucket qui garde les versions, la copie précédente reste comme ancienne version.

### Anciennes versions

Avec **Afficher les anciennes versions**, dans un bucket qui garde les
versions, chaque ancienne version d’un objet se tient à côté de lui, nommée
d’après le moment où elle a été écrite : `notes ~2026-11-29 11.55.10,316.txt`.
Elle s’ouvre comme n’importe quel fichier, se télécharge et se copie ailleurs,
et est en lecture seule.

- **Restaurer cette version** en refait l’objet actuel. Une écriture arrivée
  entre-temps n’est pas écrasée : la restauration est refusée.
- **Supprimer** sur une ancienne version ne supprime que cette version.

### Liens signés

**Copier le lien signé** sur un objet crée un lien qui le lit sans se
connecter, valable 15 minutes, une heure, un jour ou sept jours. La boîte de
dialogue affiche le lien avec un bouton **Copier**. Quiconque le détient lit
l’objet jusqu’à son expiration ; il n’est donc pas gardé dans l’historique des
copies, et seul le propriétaire de la connexion peut en créer un. Le compte le
signe avec sa clé, ou en tant que compte de service au nom duquel il agit.

### Buckets

Quand **Bucket** est vide, le haut du catalogue liste les buckets du projet.
**Nouveau bucket** en crée un à l’emplacement indiqué par le formulaire, dans
la classe Standard. **Supprimer** retire un bucket avec son contenu, jusqu’à
10 000 objets ; un bucket qui garde d’anciennes versions est refusé.
