# Kubernetes

What a Kubernetes source is: one type for every cluster, a managed one being a
way in and a card rather than a type (D463), how its API server is reached and
signed in to (D464), what its catalog shows, built from the cluster's own
discovery and tables (D465), what an object opens as and how a Secret's values
are kept back (D466), who may do what and how a refusal is said (D467),
scaling, restarting, cordoning and suspending (D468), deleting (D469), YAML
edited and applied (D470), draining a node as a job (D471), a terminal in a
pod's container (D472), a container's logs told as they grow (D473), and a
port of the cluster carried for another connection, a database in it opened
as one (D474), metrics from `metrics.k8s.io` and the Top report (D475),
search and export (D476), a GKE cluster reached with a Google Cloud account
(D477) and what only GKE says of it (D478), an EKS cluster reached with an
AWS account (D503) and what only EKS says of it (D504).
The contract every source type follows is in [contract.md](contract.md); the
SSH tunnel it may ride is D282 in [ssh.md](ssh.md), and the TLS helpers it
builds its context with are D446–D448 in [cloud-auth.md](cloud-auth.md). Read
this before changing the `kubernetes` adapter.

Decisions here: D463, D464, D465, D466, D467, D468, D469, D470, D471, D472, D473, D474, D475, D476, D477, D478, D503, D504.

```
backend/app/adapters/kubernetes/
    options.py (the ways in), endpoint.py (a kubeconfig
    read as data), session.py (httpx, the version,
    refusals), discovery.py (kinds and sections),
    catalog.py (ids and nodes), tables.py (the server's
    tables, events, logs), reports.py (Cluster),
    card.py (views, YAML, a Secret kept back), adapter.py
```

## D463. One type, with a managed cluster as a way in

GKE, EKS and AKS speak the same conformant API as any cluster; what differs
is how the API server is found and how a request is signed. So there is one
source type, `kubernetes`, and a managed cluster is a variant of the options
(`auth`, chosen first, as Docker's transport is) plus a card, never a type of
its own or a subclass. What only a managed cluster has is a report of the
Cluster section shown for that way in. Inheritance was rejected: a kubeconfig
pointing at GKE and a GKE account would be two types showing one cluster
differently, and each capability would be written against a base and checked
on every heir.

Spec: [2026-11-28-kubernetes-source-design.md](../../decisions/2026-11-28-kubernetes-source-design.md)

## D464. HTTPS with httpx, and a kubeconfig read as data

The API server is dialled with httpx; no Kubernetes client library — the
official one is synchronous and generated, and its loader runs whatever a
kubeconfig's `exec` names. `session.py` keeps one client per session, checks
`/version` once (a minor may read `27+`) and refuses a server below **1.27**.
TLS is always verified, through the context of D446 with the server's own
host as the name (D448), so an SSH tunnel's loopback port changes nothing.

The ways in (`options.py`, resolved by `endpoint.py` to an `Endpoint`):

- **kubeconfig** — a secret; `yaml.safe_load` once per session, and of the
  chosen context only `server`, `certificate-authority-data`,
  `tls-server-name`, `client-certificate-data`, `client-key-data` and `token`
  are read. Refused, each with its sentence: `exec` (with the cloud named for
  `gke-gcloud-auth-plugin`, `aws`, `aws-iam-authenticator`, `kubelogin`) and
  `auth-provider`, any field naming a file, `insecure-skip-tls-verify`, and
  `username`/`password`.
- **token** — server, CA (empty for public roots), a bearer token.
- **certificate** — server, CA, a client certificate and an unencrypted key.

Every variant takes an SSH tunnel and a namespace, declared last so the way in
is the form's first choice; a namespace holds the catalog to that one, for a
role that may not list namespaces.

The kubeconfig is the first secret whose line breaks matter: a `SecretStr`
with `layout(multiline=True)` reaches the form as `FieldSpec.multiline`, and
`SchemaFields` draws it as a box masked with `-webkit-text-security` until its
eye is pressed (`AppInput`'s `masked`). A one-line password field drops the
breaks, which a PEM survives (D446 rewraps it) and YAML does not.

*Checked*, k3s 1.33: the log subresource refuses `Accept: text/plain` with
406 and answers `*/*`. The shared `_NamedContext` (D448) spells out the
parameters of `wrap_socket` and `wrap_bio`, because anyio under httpx passes
`server_hostname` by position.

Spec: [2026-11-28-kubernetes-source-design.md](../../decisions/2026-11-28-kubernetes-source-design.md)

## D465. A catalog from discovery, tables from the cluster

`discovery.py` reads `/api/v1` and every group of `/apis` at its preferred
version, keeps the resources answering `list` and `get` that are not
subresources, and holds them five minutes. A group whose aggregated server is
down (`metrics.k8s.io` answers 503 until its pod is up, *checked*) hides its
kinds, not the cluster. Core kinds nobody lists any more (`endpoints`,
`componentstatuses`, `podtemplates`, `replicationcontrollers`) and both
`events` are left out; events have their report and pages.

The top level is **Cluster** (reports), **Namespaces** (**All namespaces**
first) and **Cluster resources**. A kind is shown in a section by a closed
map of well-known `group/resource`; everything else, custom resources
included, is **Other**, named with its group. Node ids are in `catalog.py`;
every part is matched against the API's name rules there and against
discovery before a request is built, and goes into a path as one
percent-encoded segment.

A kind's table is the server's own: the list asked with
`Accept: …;as=Table;v=v1;g=meta.k8s.io`, its column definitions typed by the
server and its "Age" replaced by **Created** from the row's metadata. Lists
are read in pages of 500 by `limit` and `continue` to 10,000 and narrowed in
memory (`listed.py`). A catalog node is one class for every kind,
`KubeObjectNode` (`k8s_object`), whose `summary` is the first two priority-0
columns after the name.

The Overview report counts pods by phase from metadata-only lists
(`as=PartialObjectMetadataList`): with a field selector the server leaves
`remainingItemCount` out (*checked*, 1.33). The identity is
`SelfSubjectReview`, `v1` then `v1beta1`.

Spec: [2026-11-28-kubernetes-source-design.md](../../decisions/2026-11-28-kubernetes-source-design.md)

## D466. What an object opens as, and a Secret kept back

An object opens as **Overview** (a view, D419, built by `card.py`), **As
YAML** (`text`, which the client opens in its editor through the content-edit
contract, D470) and **As JSON** (`tree`); its pages (D423) are **Events**
(`involvedObject` field selector), **Pods** for the kinds whose selector picks
them (a workload's `LabelSelector` or a Service's map, written as the API's
query reads it), and a pod's **Logs**, one page per container, newest first,
read as `tailLines` deep as the page reaches, at most 10,000 lines, 16 MB and
16 KB a line.

`managedFields` are left out of every representation. **A Secret's values
never leave the adapter**: its overview lists keys and sizes,
its YAML and JSON carry `<n bytes, hidden>` in place of each value of `data`
and `stringData`, and `kubectl.kubernetes.io/last-applied-configuration`,
which holds a copy, is removed. Known deviation from the spec: a value shown
on request, with `write`, is not here yet.

Spec: [2026-11-28-kubernetes-source-design.md](../../decisions/2026-11-28-kubernetes-source-design.md)

## D467. Who refused, said by what was asked

The way in failing — unreachable, a certificate not trusted, a handshake
refused, 401 — is said by the check and by every failed read. A 403 is said
as "The cluster does not let this connection {verb} {resource}" with the verb
and resource the adapter itself asked (`Forbidden`), never the `Status`
message, which names the identity and its groups. A 422 is said with the
field paths of `details.causes`; 409, 404 and 429 have sentences of their
own; anything else is logged by status alone.

A menu is filtered by the cluster's RBAC: each object action names the verb,
resource and subresource it needs (`asked`), and `reviews.py` asks a
`SelfSubjectAccessReview` for it, kept a minute; a review the cluster will not
answer counts as allowed, so the route's refusal still speaks. Every object is
the one node kind `k8s_object`, so a listed object names in `actions` what
its kind and RBAC admit — asked once per kind and namespace, not per row — and
the catalog's menu offers a tick nothing else. Grants: `write`
for scale, restart, cordon, uncordon, suspend, resume and run now; `structure`
for delete, drain and New from YAML. Known deviation: editing YAML takes
`write`, the level the shared content-edit route asks of every source, where
the spec said `structure`.

Spec: [2026-11-28-kubernetes-source-design.md](../../decisions/2026-11-28-kubernetes-source-design.md)

## D468. Scale, restart, cordon, suspend, run now

Object actions in `actions.py`, each on the kinds it names by `group/resource`,
each rehearsed with `dryRun=All` before its preview answers: **Scale** patches
the `scale` subresource (merge patch, 0 to 1,000, the current count offered as
the form's value), **Restart** sets the pod template's
`kubectl.kubernetes.io/restartedAt` (strategic merge), **Cordon**/**Uncordon**
a node's `spec.unschedulable`, **Suspend**/**Resume** a CronJob's
`spec.suspend`, and **Run now** posts a Job from a CronJob's template, named
`<cronjob>-manual-<time>`, owned by it and annotated as kubectl annotates one.
Both of a pair are offered whatever the state; the preview says when it is
already so (D9).

Spec: [2026-11-28-kubernetes-source-design.md](../../decisions/2026-11-28-kubernetes-source-design.md)

## D469. Deleting is rehearsed by the cluster

**Delete** is offered on any object whose kind answers `delete`, on a set of
them (D68), with a propagation (Background, Foreground, Orphan) and, for a
pod, a grace period. Its preview is the cluster's own `dryRun=All` delete,
which runs admission, and names the controller that owns the object and will
make it again; a namespace's says everything in it goes too. Known deviation:
the preview does not count what the object owns by kind.

Spec: [2026-11-28-kubernetes-source-design.md](../../decisions/2026-11-28-kubernetes-source-design.md)

## D470. YAML edited at its resourceVersion, and applied rehearsed

**As YAML** is the shared editable content (`SupportsContentEdit`): the text
is the object without `managedFields` and `status`, the version its
`resourceVersion`, and saving is a `PUT` at that version, the cluster's 409
answered as the editor's conflict. The edited text must keep its group, kind,
name and namespace. A Secret's editor is read only (D466). Known deviation:
saving is not dry-run first; the cluster's validation on the `PUT` is what
refuses, with the field paths of D467.

**New from YAML** is a level action of a namespace or a kind (`acts_on`
level): up to 100 documents, each kind found in discovery by group and kind,
a namespaced one placed in the level's namespace when it names none, each
server-side applied (`fieldManager=dataplayer`, `force`) as a dry run in the
preview — 201 "will be created", 200 "will be changed", or the refusal — and
then for real in order, stopping at the first refused with what was applied.

Spec: [2026-11-28-kubernetes-source-design.md](../../decisions/2026-11-28-kubernetes-source-design.md)

## D471. Draining a node is a job

**Drain** (`jobs.py`, D123) cordons the node when the job is admitted, then
evicts one pod a unit through `pods/{name}/eviction`; DaemonSets' pods, mirror
pods and finished pods stay, as `kubectl drain` leaves them. A pod with an
`emptyDir` volume blocks the plan until the form's box accepts losing it. A
429 from a disruption budget is asked again every five seconds up to the
form's timeout, then refused for that pod. Reading back finds an evicted pod
gone; a node with nothing to evict is one unit, the cordon. A pod whose name
is longer than a job's target (63) blocks the preview.

Spec: [2026-11-28-kubernetes-source-design.md](../../decisions/2026-11-28-kubernetes-source-design.md)

## D472. A terminal in a pod's container is its owner's

**Terminal** (`terminal.py`) is an action of a pod that needs `own`, as a
container's does (D413): its form chooses the container — the pod's own,
the first by default — and the shell from `/bin/sh`, `/bin/bash`, `/bin/ash`,
argv only, and it opens a terminal rather than running. It is the pod's
`exec` subresource over a WebSocket (`KubernetesSession.socket`: the same
address, TLS and token as every request) with `v5.channel.k8s.io`, `v4`
accepted: every frame starts with its channel — 0 typed, 1 and 2 printed, 3
the API server's `Status` when the program ends, 4 a resize. The exit code is
the `Status`'s (`Success`, or `NonZeroExitCode` with an `ExitCode` cause). A
shell the image lacks ends at once with a `Status` naming the OCI runtime's
failure, said as a sentence naming the shell; a pod not running is refused
before. RBAC is asked `create pods/exec`. *Checked* on k3s 1.33.

Spec: [2026-11-28-kubernetes-source-design.md](../../decisions/2026-11-28-kubernetes-source-design.md)

## D473. A container's logs are told as they grow, over D303

Kubernetes implements `SupportsChangeWatch` (`watch.py`): for each open
**Logs** page of a pod it reads `log?follow=true&tailLines=0` for that
container and tells the page to read again, at most once every two seconds;
a stream that drops is opened again after five seconds, a pod that is gone
ends it. Known deviations, the same as Docker's (D414): the page is re-read
rather than appended to, so nothing is dropped and no count of dropped lines
is kept; a stream is one person's and closed by D303's lease rather than one
per container shared by everybody.

Spec: [2026-11-28-kubernetes-source-design.md](../../decisions/2026-11-28-kubernetes-source-design.md)

## D474. A port of the cluster is a tunnel, and a database in it a connection

A Kubernetes connection carries other connections the way an SSH connection
does (D282): it implements `ForwardsPorts`, its type says so with the
`tunnel` capability, and the form's tunnel choice offers every type that has
it. Through it a host is `<pod>.<namespace>.pod` or
`<service>.<namespace>.svc` (`.cluster.local` allowed). `forward.py` keeps one
listener on loopback per cluster, identity and target, in the process as the
SSH tunnels are, closed after ten idle minutes; every connection to it is one
`portforward` WebSocket (`v4.channel.k8s.io`, *checked* on k3s 1.33: each of
the data and error channels first carries the port as two bytes). A Service
is followed at every connection to a ready pod its selector finds and its
port to that pod's, a named `targetPort` by the containers' ports. A missing
pod or nothing ready is said to whoever asks for the address.

**Open as connection** (`connect.py`) is an action of a pod or a Service that
needs `own`: the first container whose image a type declares (D417) gives the
type, its port and the options its literal environment yields — a value from
a Secret or a ConfigMap is left to the form — and the draft's host is the pod
or the Service as above, its port the Service's own that leads to the
server's, its tunnel this connection. A node's menu reads the pod for the
image; a listed row cannot, so it names the action and the run refuses an
image no type declares.

A form choosing this connection as its way through is offered the cluster's
Services and pods as the host (D479, in [ssh.md](ssh.md)).

Known deviations: a Kubernetes connection that itself goes through an SSH
tunnel carries nothing, as a tunnel does not go through another; the
WebSocket has no half-close, so either side ending ends both.

Spec: [2026-11-28-kubernetes-source-design.md](../../decisions/2026-11-28-kubernetes-source-design.md)

## D475. Measured from metrics.k8s.io, and a Top report

Kubernetes implements `SupportsMetrics` (`metrics.py`). The numbers are
metrics-server's (`/apis/metrics.k8s.io/v1beta1`): every node's CPU and
memory, its share of what it offers pods (`allocatable`), and the pods' sums
over their containers, quantities read as cores and bytes (`894980n`,
`82m`, `600Ki`). CPU is a percent of one core, as Docker's (D415). A poll
measures every node and at most 200 pods, the busiest by CPU; `cluster`
counts the measured and the skipped. A connection held to a namespace
measures its pods only. The preset is **Kubernetes nodes and pods**.

**Top** in the Cluster section is the same reading as a table, nodes then pods
busiest first: kind, namespace, name, CPU in millicores, memory in MiB and,
for a node, both as a share of what it offers. A cluster that serves no
Metrics API — absent, 404, or 503 while metrics-server starts (*checked*,
k3s) — polls nothing, and Top says so above an empty table.

Known deviation from the spec: Top is one table of the whole cluster, nodes
and pods together, filtered by its Namespace column, rather than a report
per namespace.

Spec: [2026-11-28-kubernetes-source-design.md](../../decisions/2026-11-28-kubernetes-source-design.md)

## D476. Search reads metadata, and a kind's table is exported

`search.py` implements `SupportsNodeSearch` and `EnumeratesNames` over the
namespaces and the kinds a person looks for most — Pods, Deployments,
StatefulSets, Services, ConfigMaps, Secrets and Nodes — each list read as
`PartialObjectMetadataList`, so a Secret is found by its name and nothing of
its values is read. Each name is placed, and kept, under its kind in its own
namespace, as the catalog lists it. A search starts at the top, in the
Namespaces list, in a namespace, a section or a kind; an object or a Cluster
report is refused. A kind the connection may not list is left out; a list
past 10,000 says the search stopped short. Names are cheap, nothing else is
searched.

`export_rows` exports what the grid pages, read once: a kind's table, the
namespaces, an object's events and pods, filtered and ordered as asked
(D73). Known deviation: a Cluster report and a container's logs are
downloaded a page at a time, and an export of them is refused.

Spec: [2026-11-28-kubernetes-source-design.md](../../decisions/2026-11-28-kubernetes-source-design.md)

## D477. A GKE cluster is read with a Google Cloud account at every session

The `gke` way in (`GkeOptions`) names one of the owner's Google Cloud
accounts (D451) and a cluster as the Container API names it,
`projects/P/locations/L/clusters/N`, chosen in the form from those the
account may see (`GET /cloud-accounts/{id}/clusters`, the issuer's
`ClusterLister`, every location of the key's project; typed when there is no
list), and which control plane address to use: public, private (through an
SSH tunnel into its network) or the DNS name, refused before dialling when
the cluster takes no traffic from outside Google Cloud. `gke.py` asks the
account for an OAuth 2 access token of scope `cloud-platform`
(`GoogleAccessToken`, the GCP issuer's answer) and reads
`container.googleapis.com/v1/{cluster}` with it over httpx — google-auth
stays in `cloud/gcp` — for the address and the cluster's CA (none for the
DNS name, whose certificate public roots trust); the same token signs every
request to the API server. The session reads the cluster again when its token
has five minutes left: only the header changes when the address and CA did
not. A refusal is Google's status in a sentence: 403 a missing Kubernetes
Engine role, 404 a cluster to choose again. The account's IAM role is what
RBAC sees (Kubernetes Engine Developer for the test account). A GKE
connection can carry other connections (D474): the tunnel's context has the
owner's cloud accounts. **Google Kubernetes Engine** is a card (`gke`).
A Google service account's JSON key pasted or chosen as a kubeconfig — the
file people reach for with GKE — is refused by the form with a sentence
sending it to this way in, where the account field adds the key as a new
account; the kubeconfig's file button offers `.json`, which kubectl reads too.

*Checked* against a GKE 1.36 Standard cluster with a service account key:
the list, the check, the catalog and the GKE report; the DNS name refused,
the private address unreachable without a tunnel.

Spec: [2026-11-28-kubernetes-source-design.md](../../decisions/2026-11-28-kubernetes-source-design.md)

## D478. What only GKE says is a report

**GKE** in the Cluster section, listed for a `gke` connection only, is the
Container API answer the session holds: name, location, status, Autopilot or
Standard, release channel, control plane and node versions, public, private
and DNS endpoints (and whether the DNS one takes outside traffic), Workload
Identity's pool, network, and a line per node pool — machine type, nodes per
zone or the autoscaling bounds, Spot or preemptible, version, status. A
kubeconfig `gcloud` wrote is refused (D464) naming the cluster to choose,
read from its context's name `gke_PROJECT_LOCATION_NAME`.

Known deviation from the spec: the form does not turn such a kubeconfig into
the `gke` way in by itself; the refusal names the cluster to choose.

Spec: [2026-11-28-kubernetes-source-design.md](../../decisions/2026-11-28-kubernetes-source-design.md)

## D503. An EKS cluster is read with an AWS account at every session

The `eks` way in (`EksOptions`) names one of the owner's AWS accounts (D451)
and a cluster by its ARN, `arn:PARTITION:eks:REGION:ACCOUNT:cluster/NAME`,
chosen in the form from those the account may see in every region it has
enabled (the AWS issuer's `ClusterLister`, regions asked in parallel, one
refusing or switched off skipped) or typed. The field is the same
`managed-cluster` purpose as GKE's. The provider answers `EksAccess` with what
`aws eks get-token` hands kubectl — a presigned `sts:GetCallerIdentity` for the
cluster's region with `x-k8s-aws-id` among the signed headers, as
`k8s-aws-v1.` and unpadded base64url, taken for fourteen minutes — and
DescribeCluster's answer, made JSON-safe, in `IssuedSecret.described`; boto3
stays in `cloud/aws`. `eks.py` takes the cluster's `endpoint` and CA from it;
the session reads it again when five minutes are left, as GKE's (D477). An
endpoint without public access is refused before dialling unless the
connection has an SSH tunnel, which resolves the private name inside the VPC.
A refusal is AWS's code in a sentence: no such cluster in its region, or
`eks:DescribeCluster` denied. What RBAC sees is the IAM identity mapped by
the cluster's access entries or `aws-auth`; an identity mapped by neither is
the API server's 401, said as credentials not accepted. A kubeconfig running
`aws` or `aws-iam-authenticator` whose context is an EKS ARN — what
`aws eks update-kubeconfig` writes — is refused naming that cluster to choose.
**Amazon EKS** is a card (`eks`).

*Not yet checked* against a real cluster: DescribeCluster, ListClusters and
node groups answer through moto, and the token is checked by its shape.

Spec: [2026-11-30-eks-design.md](../../decisions/2026-11-30-eks-design.md)

## D504. What only EKS says is a report

**EKS** in the Cluster section, listed for an `eks` connection only, is the
DescribeCluster answer the session holds: name, ARN, status, Kubernetes and
platform versions, support policy, Auto Mode, the endpoint and whether it
takes public traffic (and from which ranges) and private traffic, the
authentication mode, VPC, subnets, security groups, the service range and IP
family, the control plane logs switched on, the cluster role, when it was
made, and a line per managed node group — instance types, capacity type,
scaling bounds, version, status. Node groups are read with the cluster; when
the account may not list them they are left out rather than refusing the
report. A cluster report is listed by the way in it belongs to
(`ClusterReport.way_in`), so GKE's and EKS's never show for another.

Spec: [2026-11-30-eks-design.md](../../decisions/2026-11-30-eks-design.md)
