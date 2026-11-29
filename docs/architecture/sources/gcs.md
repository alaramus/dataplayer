# Google Cloud Storage

Google Cloud Storage on its JSON API, signed in with a Google Cloud account, as
one more storage under the file explorer (D150). Read [explorer.md](explorer.md)
first: the catalog, the viewers, SQL over files and search are the explorer's.
The S3 type reaches the same store with HMAC keys ([s3.md](s3.md)); this type
signs in with an account and shows what the S3 API hides.

Decisions here: D493, D494, D495, D496.

```
backend/app/adapters/gcs/
├── options.py   the form: account, project, location of new buckets, bucket, folder, versions
├── client.py    httpx with the account's token, refusals reduced to kinds by status
├── uploads.py   one media upload, or a resumable upload in 8 MB chunks
├── storage.py   GcsStorage: paths as node ids, buckets, generations, versions, links
├── actions.py   Change storage class, Restore this version, Copy signed link
└── adapter.py   GcsAdapter(Explorer), registered as `gcs`
```

No Google client library: requests go through httpx with the account's token,
and google-auth stays in the cloud package (`.importlinter`). The tests answer
from an in-process fake of the JSON API (`tests/adapters/gcs_fake.py`), written
from what Google answered when probed.

## D493. A storage on the JSON API, written under generations

- **As S3's in shape** (D379, D381): a node id is a path below the root, a
  bucket is a folder at the root when the connection names none, made and
  removed there; a folder is a common prefix or the console's `name/` marker.
- **The account's token** (`GoogleAccessToken`) is asked for from the worker
  thread on the loop the source was made on, kept until a minute before it
  expires. Buckets are listed and made in the connection's project, or the key
  file's; a new bucket takes the form's location and the Standard class.
- **Writes carry generation preconditions**, which Google applies:
  `ifGenerationMatch=0` claims a name, the generation a document was read as
  replaces it, and a 412 is a taken name or `VersionChanged`. Up to 8 MB is
  one media upload; above, a resumable upload of 8 MB chunks, a multiple of
  the 256 KiB Google takes. A transfer (D168) sends chunks as they arrive.
- **A copy or a move is a rewrite** on the server, repeated while Google
  answers with a token; a move then deletes, not atomically. A folder is
  deleted an object at a time, up to ten thousand.
- **Refusals are kinds by status**: 401 and 403 say which role is missing,
  404 is gone, 409 a taken name, 429 slow down; Google's text, which names
  buckets and objects, never reaches the caller.

Known deviations:

- **A transfer larger than one chunk asks first.** Its resumable session takes
  the precondition when it opens, before the caller says whether it may
  replace, so its name is checked when it is published, with that race.
- **Soft delete** keeps deleted objects for the bucket's period; the
  confirmation does not say so.

Spec: [Google Cloud Storage as a storage of the explorer](../../decisions/2026-11-29-gcs-storage-design.md)

## D494. Storage classes are shown and changed

An entry and a node's summary carry `storage_class`, as Google spells it; the
summary words the four current ones. *Change storage class* rewrites the
chosen files in place with Standard, Nearline, Coldline or Archive, under the
generation it found. In a bucket that keeps versions the rewrite is a new
generation, so the previous one stays as an old version, billed in its class.

Spec: [Google Cloud Storage as a storage of the explorer](../../decisions/2026-11-29-gcs-storage-design.md)

## D495. Old versions are entries

With *Show old versions*, a listing asks for every generation, and each
noncurrent one stands beside its object as a read-only file named
`name ~2026-11-29 11.55.10,316.ext`: the moment it was written to the
millisecond, its suffix kept so it opens as what it is. Its node id is the
object's path, a backslash and the generation; no segment of a path may hold a
backslash, so the id cannot be a name. It is read, downloaded and copied out
by its generation; *Delete* removes that generation alone; *Restore this
version* rewrites it over the live object under the live generation, so a
write that arrived meanwhile refuses the restore. Writing to it is refused,
and the menu offers it nothing that would write: a file node carries the
actions it admits (`FileNode.actions`, as a Kubernetes object's does, D467),
filled by the adapter, since the menu judges a tick by kind and every version
is a file. A live file's list leaves out Restore.

Spec: [Google Cloud Storage as a storage of the explorer](../../decisions/2026-11-29-gcs-storage-design.md)

## D496. A signed link is signed where the key lives

*Copy signed link* signs a V4 URL for GET, for 15 minutes up to Google's seven
days, of the live object or one old version. The Google provider answers two
requests: whose signature it is (`GoogleSignerIdentity`) and a signature of a
payload (`GoogleSignature`), by the key file or by IAM `signBlob` as the
account it acts as; the adapter never holds a key, and a signature is never
cached. The action's result carries the link as `copy_text`, which the action
dialog shows with a Copy button and copies as a secret (D460). Only the
connection's owner may make one.

Known deviations:

- **This server's own credentials** sign only where google-auth can sign with
  them; elsewhere the action is refused with a sentence.

Spec: [Google Cloud Storage as a storage of the explorer](../../decisions/2026-11-29-gcs-storage-design.md)
