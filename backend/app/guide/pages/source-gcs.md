# Google Cloud Storage

Buckets and objects of Google Cloud Storage, signed in with one of your Google
Cloud accounts. You work with objects as with your own files: tables, SQL over
files, the viewers and search. Storage classes, old versions and signed links
are Google's own and are here too. How connections work in general is on the
[Connections](connections.md) page.

## What you can see

- Buckets, and the folders and objects in them
- Tables in CSV, TSV, Excel and Parquet files, and in logs
- Documents, code, images, PDFs, recordings and the insides of zip archives
- Objects found by name, or by the text inside them
- SQL run over tables kept in objects
- The storage class of a bucket and of an object
- Old versions of an object, beside it, in a bucket that keeps them

## What you can change

- Objects in a text editor
- The rows and columns of CSV and TSV files
- Objects and folders: create, upload, rename, delete, download
- Objects copied or moved between folders and connections
- Buckets: make one, or delete one with what it holds
- An object's storage class
- An old version: restore it, copy it elsewhere or delete it
- A signed link that reads an object without signing in

## Connecting

The **Connection** page of the window asks for:

- **Google Cloud account**: one of your [cloud accounts](cloud-accounts.md).
  Its roles decide what it may do: Storage Object Viewer to read, Storage
  Object User to write, Storage Admin to make and delete buckets;
- **Project**: where buckets are listed and made; empty is the project of the
  account's key file;
- **Location of new buckets**: a region such as `EUROPE-WEST1`, or `US`, `EU`
  or `ASIA`;
- **Bucket**: empty shows every bucket of the project;
- **Folder**: where browsing starts inside the bucket;
- **Show old versions**: an object's noncurrent versions beside it.

**URL** is `gs://bucket/folder`; pasting one fills the bucket and folder. The
account is never part of it.

The S3 type has a card for Google Cloud Storage too, signed in with HMAC keys.
Use this type to sign in with an account and to see classes, versions and
signed links.

## The catalog and the objects

A Google Cloud Storage connection is browsed like a [Files](source-file.md)
connection, with the same viewers, search, SQL over files and actions. As on
[S3](source-s3.md), a folder is the shared beginning of names, a rename copies
and deletes, and up to 10,000 objects are moved, copied or deleted at once.

- A new object never takes the place of one that appeared meanwhile, and a file
  saved over one that changed is refused: Google checks both itself.
- A large object goes up in pieces as it arrives, so a transfer between
  connections passes through this server a piece at a time.

### Storage classes

The summary of an object or a bucket names its class: Standard, Nearline,
Coldline or Archive. **Change storage class** rewrites the chosen objects in
place with another one. A colder class costs less to keep and more to read,
and is billed for at least 30, 90 or 365 days. In a bucket that keeps versions the previous copy stays as an old version.

### Old versions

With **Show old versions** on, in a bucket that keeps versions, each old
version of an object stands beside it, named with the moment it was written:
`notes ~2026-11-29 11.55.10,316.txt`. It opens like any file, downloads and
copies elsewhere, and is read-only.

- **Restore this version** makes it the current object again. A write that
  arrived meanwhile is not overwritten: the restore is refused instead.
- **Delete** on an old version deletes that version only.

### Signed links

**Copy signed link** on an object makes a link that reads it without signing
in, valid for 15 minutes, an hour, a day or seven days. The dialog shows the
link with a **Copy** button. Anyone holding it reads the object until it
expires, so it is not kept in the copy history, and only the connection's
owner may make one. The account signs it with its key, or as the service
account it acts as.

### Buckets

When **Bucket** is empty, the top of the catalog lists the project's buckets.
**New bucket** makes one in the location the form names, in the Standard class.
**Delete** removes a bucket with what it holds, up to 10,000 objects; a bucket
that keeps old versions is refused.
