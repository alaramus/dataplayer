# Google Cloud Storage as a storage of the explorer

Decisions D493–D496. Google Cloud Storage was reachable only through the S3
card, with HMAC keys. This makes it a source type of its own, `gcs`, on
Google's JSON API and signed in with a Google Cloud account as GKE and
BigQuery are, and shows what the S3 API hides: storage classes, the old
versions of an object and signed links.

## The S3 card, tried live first (2026-11-29)

The app's S3 storage against `storage.googleapis.com` with a service account's
HMAC key: listing, ranged reads, multipart uploads, copies, moves and deletes
work. Two things did not, both fixed in the S3 storage:

- **Conditions are ignored.** A PUT with `If-None-Match: *` or `If-Match`
  is answered 200 and the condition is not applied, so a name was taken over
  and a changed version overwritten. On Google's endpoint a write now asks
  first, as for a store that refuses conditions (D380), with that race.
- **`auto` is not a location.** A bucket made in region `auto`, which the
  card fills in, was refused with `InvalidLocationConstraint`; none is sent.

The S3 card stays for HMAC keys, and says that a service account signs in on
the Google Cloud Storage card.

## What it does

- **D493. A storage on the JSON API.** Ids are paths, a bucket is a folder at
  the root when the connection names none, made and removed there (as D379
  and D381). Requests go through httpx with the account's token
  (`GoogleAccessToken`), asked for from the worker thread on the loop the
  source was made on. Writes carry generation preconditions:
  `ifGenerationMatch=0` claims a name, the generation a document was read as
  replaces it, and a 412 is a taken name or `VersionChanged` — no race. Up to
  8 MB is one upload; above, a resumable upload in 8 MB chunks, sent as they
  arrive for a transfer (D168). A copy or a move is a rewrite on the server,
  repeated while Google answers with a token; a move then deletes. A folder
  is a common prefix or the console's `name/` marker. The project buckets are
  listed and made in is the connection's, or the key file's.
- **D494. Storage classes are shown and changed.** An object's and a bucket's
  class is a fact of its summary. *Change storage class* rewrites the chosen
  objects in place with the class asked for: Standard, Nearline, Coldline or
  Archive. A new bucket takes the location the form names, in Standard.
- **D495. Old versions are entries.** With *Show old versions* on, a file
  that has noncurrent generations shows each beside it as
  `name ~2026-11-29 11.55.10,316.ext`, read-only: it opens in every viewer,
  downloads and copies elsewhere like any file. *Restore this version*
  rewrites it over the live object under its generation precondition;
  deleting it deletes that generation only. The node id carries the
  generation after a backslash, which no path segment may hold, so a name with
  `~` in it is still a name. Named to the millisecond, since two versions
  written within a second shared a name when tried live.
- **D496. A signed link.** *Copy signed link* on a file signs a V4 URL for
  GET, valid for the time chosen up to Google's seven days, by the account's
  key or, for an account that acts as another, by IAM `signBlob`. The signing
  happens in the Google provider; the adapter never holds a key. The link is
  handed back to copy, marked as a secret in the copy history (D460), since
  anyone holding it reads the object.

## Rejected

- **The google-cloud-storage library.** It would be a second HTTP stack and a
  second way of signing in beside the account's token.
- **Old versions as a report.** A table of generations cannot be opened as a
  CSV or a picture; an entry can.
- **A V2 signed link.** V4 is Google's current scheme and the only one that
  takes an account acting as another.

## Known deviations

- **Deleting a folder is a request per object**, up to ten thousand as on S3;
  the JSON API's batch endpoint is not used.
- **Soft delete.** A bucket's soft-delete policy keeps deleted objects for its
  period (seven days by default); the confirmation does not say so.
- **The server's own credentials** sign a link only where they can sign, as a
  key or by `signBlob`; otherwise the action is refused with a sentence.
- **A transfer larger than one chunk asks first** whether its name is free:
  its resumable session took the precondition before the caller said whether
  it may replace.
- **Proven live once, by hand,** on 2026-11-29 against two buckets in
  `europe-west1`, one keeping versions: listing, claimed names and stale
  versions refused, a 20 MB resumable upload, copies and moves, buckets made
  and removed, old versions read and restored, a class changed and signed
  links of a live object and an old version fetched without signing in.

## Slices

1. The type: form, storage, buckets, preconditions, storage classes in the
   summary, the card, the guide, tests against a fake of the JSON API and a
   live check.
2. Changing a class, old versions, signed links and the copy dialog.
