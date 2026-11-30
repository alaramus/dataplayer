"""An EKS cluster read through DescribeCluster and signed in to with the
token its AWS account signs (D503, D504).

The cluster reading and the token answer through moto; the token is checked
by its shape, since only EKS's own authenticator can accept it.
"""

import base64
import copy
import json
import time
import uuid
from collections.abc import Iterator
from typing import Any
from urllib.parse import parse_qs, urlsplit

import boto3
import pytest
from botocore.exceptions import ClientError
from moto import mock_aws
from pydantic import ValidationError

from app.adapters.cloud import AccountKind, IssuedSecret, SecretRequest
from app.adapters.cloud.accounts import AwsAccessKey
from app.adapters.cloud.aws import issuer as aws_issuer
from app.adapters.cloud.aws.issuer import EKS_TOKEN_SECONDS, AwsIssuer
from app.adapters.cloud.requests import EksAccess
from app.adapters.kubernetes.adapter import KubernetesAdapter
from app.adapters.kubernetes.eks import address_of, read_cluster, report_rows
from app.adapters.kubernetes.endpoint import CloudCluster, from_kubeconfig
from app.adapters.kubernetes.options import EksOptions, GkeOptions, TokenOptions
from app.adapters.kubernetes.session import KubernetesSession
from app.adapters.protocol import AdapterError

ACCOUNT = str(uuid.uuid4())
ARN = "arn:aws:eks:eu-west-1:123456789012:cluster/dataplayer-test"
CA = "-----BEGIN CERTIFICATE-----\nMIIB\n-----END CERTIFICATE-----\n"
CLUSTER: dict[str, Any] = {
    "name": "dataplayer-test",
    "arn": ARN,
    "status": "ACTIVE",
    "version": "1.33",
    "platformVersion": "eks.9",
    "endpoint": "https://ABCDEF.gr7.eu-west-1.eks.amazonaws.com",
    "certificateAuthority": {"data": base64.b64encode(CA.encode()).decode()},
    "resourcesVpcConfig": {
        "vpcId": "vpc-1",
        "subnetIds": ["subnet-a", "subnet-b"],
        "clusterSecurityGroupId": "sg-cluster",
        "securityGroupIds": ["sg-extra"],
        "endpointPublicAccess": True,
        "endpointPrivateAccess": True,
        "publicAccessCidrs": ["0.0.0.0/0"],
    },
    "kubernetesNetworkConfig": {"serviceIpv4Cidr": "172.20.0.0/16", "ipFamily": "ipv4"},
    "accessConfig": {"authenticationMode": "API_AND_CONFIG_MAP"},
    "upgradePolicy": {"supportType": "STANDARD"},
    "logging": {"clusterLogging": [{"types": ["api", "audit"], "enabled": True}, {"types": ["scheduler"], "enabled": False}]},
    "roleArn": "arn:aws:iam::123456789012:role/eks",
    "createdAt": "2026-11-30 09:00:00+00:00",
    "nodegroups": [
        {
            "nodegroupName": "general",
            "instanceTypes": ["t3.medium"],
            "capacityType": "SPOT",
            "scalingConfig": {"minSize": 1, "maxSize": 3, "desiredSize": 2},
            "version": "1.33",
            "status": "ACTIVE",
        }
    ],
}


class FakeCloud:
    """Issues `token-<n>` with the cluster beside it, each living `seconds`."""

    def __init__(self, seconds: float = EKS_TOKEN_SECONDS, cluster: dict[str, Any] = CLUSTER) -> None:
        self.asked: list[SecretRequest] = []
        self.seconds = seconds
        self.cluster = cluster

    async def issue(
        self, account_id: uuid.UUID, kinds: tuple[AccountKind, ...], request: SecretRequest
    ) -> IssuedSecret:
        assert str(account_id) == ACCOUNT and kinds == ("aws",)
        self.asked.append(request)
        return IssuedSecret(
            value=f"token-{len(self.asked)}", expires_at=time.time() + self.seconds, described=self.cluster
        )


def options(**changed: Any) -> EksOptions:
    return EksOptions.model_validate({"auth": "eks", "account": ACCOUNT, "cluster": ARN, **changed})


def _key() -> AwsAccessKey:
    return AwsAccessKey.model_validate(
        {
            "method": "aws_access_key",
            "access_key_id": "AKIAIOSFODNN7EXAMPLE",
            "secret_access_key": "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY",
            "region": "eu-west-1",
        }
    )


@pytest.fixture
def aws(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    # moto answers whatever key it is given; the environment's own is not read.
    for name in ("AWS_PROFILE", "AWS_ENDPOINT_URL"):
        monkeypatch.delenv(name, raising=False)
    with mock_aws():
        yield


def _make_cluster(region: str, name: str, with_group: bool = False) -> None:
    client = boto3.client(
        "eks",
        region_name=region,
        aws_access_key_id="AKIAIOSFODNN7EXAMPLE",
        aws_secret_access_key="wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY",
    )
    client.create_cluster(
        name=name, roleArn="arn:aws:iam::123456789012:role/eks", resourcesVpcConfig={"subnetIds": ["subnet-1"]}
    )
    if with_group:
        client.create_nodegroup(
            clusterName=name,
            nodegroupName="general",
            nodeRole="arn:aws:iam::123456789012:role/node",
            subnets=["subnet-1"],
        )


def test_a_cluster_is_named_by_its_arn() -> None:
    assert options().cluster == ARN
    options(cluster="arn:aws-cn:eks:cn-north-1:123456789012:cluster/x")
    for wrong in ("dataplayer-test", "arn:aws:eks:eu-west-1:123:cluster/x", f"{ARN}/extra"):
        with pytest.raises(ValidationError):
            options(cluster=wrong)


@pytest.mark.usefixtures("aws")
def test_the_accounts_clusters_are_listed_from_every_region() -> None:
    _make_cluster("eu-west-1", "alpha")
    _make_cluster("us-east-2", "beta")

    found = AwsIssuer().clusters(_key())

    assert [(one.name, one.title) for one in found] == [
        ("arn:aws:eks:eu-west-1:123456789012:cluster/alpha", "alpha · eu-west-1"),
        ("arn:aws:eks:us-east-2:123456789012:cluster/beta", "beta · us-east-2"),
    ]


@pytest.mark.usefixtures("aws")
def test_listing_refused_everywhere_is_said(monkeypatch: pytest.MonkeyPatch) -> None:
    denied = ClientError({"Error": {"Code": "AccessDeniedException", "Message": "secret text"}}, "ListClusters")
    monkeypatch.setattr(aws_issuer, "_cluster_names", lambda client: denied)

    with pytest.raises(AdapterError, match="eks:ListClusters") as refused:
        AwsIssuer().clusters(_key())
    assert "secret text" not in refused.value.message


@pytest.mark.usefixtures("aws")
def test_the_token_is_what_aws_eks_get_token_makes() -> None:
    _make_cluster("eu-west-1", "dataplayer-test", with_group=True)

    issued = AwsIssuer().issue(_key(), EksAccess(cluster=ARN))

    assert issued.value.startswith("k8s-aws-v1.") and "=" not in issued.value
    encoded = issued.value.removeprefix("k8s-aws-v1.")
    url = urlsplit(base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4)).decode())
    query = parse_qs(url.query)
    assert url.hostname == "sts.eu-west-1.amazonaws.com"
    assert query["Action"] == ["GetCallerIdentity"]
    assert query["X-Amz-Expires"] == ["60"]
    assert query["X-Amz-SignedHeaders"] == ["host;x-k8s-aws-id"]
    assert issued.expires_at is not None
    assert abs(issued.expires_at - (time.time() + EKS_TOKEN_SECONDS)) < 30
    described = issued.described
    assert described is not None and described["name"] == "dataplayer-test"
    assert [group["nodegroupName"] for group in described["nodegroups"]] == ["general"]
    # Times arrive as datetimes and are kept as text.
    json.dumps(described)


@pytest.mark.usefixtures("aws")
def test_a_cluster_aws_does_not_have_is_said_by_what_it_means() -> None:
    with pytest.raises(AdapterError, match="no such cluster"):
        AwsIssuer().issue(_key(), EksAccess(cluster=ARN))
    with pytest.raises(AdapterError, match="named by its ARN"):
        AwsIssuer().issue(_key(), EksAccess(cluster="dataplayer-test"))


def test_the_endpoint_and_its_ca_come_from_the_cluster() -> None:
    assert address_of(CLUSTER, tunnelled=False) == ("https://ABCDEF.gr7.eu-west-1.eks.amazonaws.com", CA)
    private = copy.deepcopy(CLUSTER)
    private["resourcesVpcConfig"]["endpointPublicAccess"] = False
    with pytest.raises(AdapterError, match="SSH tunnel into the VPC"):
        address_of(private, tunnelled=False)
    assert address_of(private, tunnelled=True)[1] == CA
    creating = {**CLUSTER, "endpoint": "", "status": "CREATING"}
    with pytest.raises(AdapterError, match="CREATING"):
        address_of(creating, tunnelled=False)
    with pytest.raises(AdapterError, match="no CA certificate"):
        address_of({**CLUSTER, "certificateAuthority": {"data": "bm90IGEgY2VydA=="}}, tunnelled=False)


async def test_the_cluster_is_read_with_the_accounts_token() -> None:
    cloud = FakeCloud()

    found = await read_cluster(cloud, options())

    assert cloud.asked == [EksAccess(cluster=ARN)]
    endpoint = found.endpoint
    assert (endpoint.server, endpoint.ca, endpoint.token) == (
        "https://ABCDEF.gr7.eu-west-1.eks.amazonaws.com",
        CA,
        "token-1",
    )
    with pytest.raises(AdapterError, match="signs in with a cloud account"):
        await read_cluster(None, options())


async def test_a_session_renews_a_token_about_to_run_out(monkeypatch: pytest.MonkeyPatch) -> None:
    cloud = FakeCloud(seconds=60)

    async def read(cloud_: Any, options_: EksOptions) -> CloudCluster:
        return await read_cluster(cloud_, options_)

    monkeypatch.setattr("app.adapters.kubernetes.eks.read_cluster", read)
    session = KubernetesSession(options(), None, cloud=cloud)
    with pytest.raises(AdapterError, match="not been read yet"):
        session.endpoint()
    assert await session._read_managed() is True
    assert session.endpoint().token == "token-1"
    # A minute left is inside the five minutes the session renews within.
    assert await session._read_managed() is True
    assert session.endpoint().token == "token-2"
    assert session.managed_cluster is not None and session.managed_cluster["arn"] == ARN
    cloud.seconds = EKS_TOKEN_SECONDS
    assert await session._read_managed() is True
    assert await session._read_managed() is False


def test_the_eks_report_says_what_only_eks_has() -> None:
    rows = dict(report_rows(CLUSTER))
    assert rows["Authentication mode"] == "API_AND_CONFIG_MAP"
    assert rows["Public access"] == "on, from 0.0.0.0/0"
    assert rows["Security groups"] == "sg-cluster, sg-extra"
    assert rows["Control plane logs"] == "api, audit"
    assert rows["Node group general"] == "t3.medium · SPOT · 1–3 nodes, 2 wanted · 1.33 · ACTIVE"


async def test_each_cloud_report_is_listed_for_its_own_way_in() -> None:
    eks = [node.id for node in await KubernetesAdapter(options()).list_children("cluster")]
    gke = [
        node.id
        for node in await KubernetesAdapter(
            GkeOptions.model_validate(
                {"auth": "gke", "account": ACCOUNT, "cluster": "projects/demo-project-1/locations/x/clusters/y"}
            )
        ).list_children("cluster")
    ]
    plain = [
        node.id
        for node in await KubernetesAdapter(
            TokenOptions.model_validate({"auth": "token", "server": "https://k8s.example", "token": "t"})
        ).list_children("cluster")
    ]
    assert "cluster/eks" in eks and "cluster/gke" not in eks
    assert "cluster/gke" in gke and "cluster/eks" not in gke
    assert "cluster/eks" not in plain and "cluster/gke" not in plain


def test_an_aws_cli_kubeconfig_is_told_which_cluster_to_choose() -> None:
    kubeconfig = {
        "apiVersion": "v1",
        "current-context": ARN,
        "contexts": [{"name": ARN, "context": {"cluster": ARN, "user": ARN}}],
        "clusters": [{"name": ARN, "cluster": {"server": "https://ABCDEF.gr7.eu-west-1.eks.amazonaws.com"}}],
        "users": [{"name": ARN, "user": {"exec": {"command": "aws", "args": ["eks", "get-token"]}}}],
    }
    with pytest.raises(AdapterError, match="AWS account instead and choose the cluster arn:aws:eks"):
        from_kubeconfig(json.dumps(kubeconfig), "")
