# An EKS cluster through an AWS account

Status: implemented on `main`, not yet tried against a real cluster.

## Why

A Kubernetes connection reaches GKE through a Google Cloud account (D477).
Amazon's managed Kubernetes is the same API behind a different way of finding
the server and signing a request, and the person who has an AWS account here
already (D451) should not have to export a kubeconfig that runs `aws`, which
this server refuses (D464).

## What kubectl does, and what is done here instead

`aws eks update-kubeconfig` writes a context named by the cluster's ARN and a
user whose `exec` runs `aws eks get-token`. That command:

1. signs `sts:GetCallerIdentity` as a presigned GET for the cluster's region,
   with the header `x-k8s-aws-id: <cluster name>` among the signed headers;
2. hands kubectl `k8s-aws-v1.` followed by the URL in unpadded base64url;
3. says the token expires in fourteen minutes.

The API server's authenticator sends the URL to STS, learns the IAM identity
from the answer and maps it to Kubernetes users and groups through the
cluster's access entries or its `aws-auth` ConfigMap.

Here the same token is signed by the AWS provider (`cloud/aws`, where boto3
stays), with no program run, and the cluster's address and CA are read from
`eks:DescribeCluster` with the same account at every session.

## Decisions

**D503. An EKS cluster is read with an AWS account at every session.** A
fifth way in, `eks` (`EksOptions`): one of the owner's AWS accounts and a
cluster by its ARN, `arn:PARTITION:eks:REGION:ACCOUNT:cluster/NAME`, chosen in
the form from those the account may see in every region it has enabled
(`GET /cloud-accounts/{id}/clusters`) or typed. The provider answers one
request, `EksAccess`, with the token above and DescribeCluster's answer
beside it; the session reads it again when five minutes are left, as GKE's.
The API server is the cluster's `endpoint` and its CA the cluster's own. A
cluster whose endpoint takes no traffic from outside its VPC is refused
before dialling unless the connection goes through an SSH tunnel, which then
resolves the private name inside the VPC. The IAM identity needs an access
entry (or an `aws-auth` line) on the cluster; without one the API server
answers 401, said as the credentials not being accepted. A kubeconfig that
runs `aws` or `aws-iam-authenticator` is refused naming the cluster to
choose when its context is an EKS ARN.

**D504. What only EKS says is a report.** **EKS** in the Cluster section,
listed for an `eks` connection only: status, Kubernetes and platform
versions, support policy, Auto Mode, endpoint and who may reach it, the
authentication mode, VPC, subnets and security groups, the service range and
IP family, control plane logs, the cluster role, when it was made, and a line
per managed node group — instance types, capacity type, scaling bounds,
version, status. Node groups the account may not list are left out, not a
refusal.

## What is proven where

DescribeCluster, ListClusters, node groups and STS answer through moto in the
test process; the token is checked by its shape — prefix, region, action and
the signed header. No real EKS cluster has accepted one yet.

## Not planned

- **AKS**, the same move with an Azure account: next, when wanted.
- Fargate profiles, add-ons and access entries as nodes or reports.
- EKS Pod Identity and IRSA: they concern workloads, not this connection.
