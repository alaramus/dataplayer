"""An EKS cluster, read through DescribeCluster at every session (D503, D504).

What `aws eks get-token` does for kubectl, without running it: the
connection's AWS account signs the token and reads the cluster — its address,
CA, versions and node groups — in one request (`EksAccess`), so boto3 stays in
`app.adapters.cloud.aws`. A token lives fourteen minutes; the session asks
again before it runs out, so an upgraded cluster needs no edit either.
"""

from typing import Any

from app.adapters.cloud import CloudAccess, issue
from app.adapters.cloud.requests import EksAccess
from app.adapters.kubernetes.endpoint import CloudCluster, Endpoint, pem_of
from app.adapters.kubernetes.options import EksOptions, checked_server
from app.adapters.protocol import AdapterError
from app.adapters.tunnels import tunnel_of
from app.core.translation import say


def address_of(cluster: dict[str, Any], tunnelled: bool) -> tuple[str, str]:
    """The API server and the CA to trust for it.

    One name serves both sides of an EKS endpoint: inside the VPC it resolves
    to the private address, so a private-only cluster is reached through an
    SSH tunnel into the VPC, where the name is resolved.
    """
    server = str(cluster.get("endpoint") or "")
    if not server:
        raise AdapterError(
            "config",
            say("The cluster has no API server address yet; it is {status}", status=str(cluster.get("status") or "—")),
        )
    vpc = cluster.get("resourcesVpcConfig") or {}
    if vpc.get("endpointPublicAccess") is False and not tunnelled:
        raise AdapterError(
            "config",
            say("The cluster's API server takes no traffic from outside its VPC; reach it through an SSH tunnel into the VPC"),
        )
    ca = pem_of((cluster.get("certificateAuthority") or {}).get("data"))
    if ca is None:
        raise AdapterError("config", say("AWS gave no CA certificate for the cluster"))
    try:
        return checked_server(server), ca
    except ValueError:
        raise AdapterError("unknown", say("AWS did not answer as expected")) from None


async def read_cluster(cloud: CloudAccess | None, options: EksOptions) -> CloudCluster:
    """The cluster as AWS describes it now, and a token to sign in to it with."""
    issued = await issue(cloud, options.account, ("aws",), EksAccess(cluster=options.cluster))
    cluster = issued.described or {}
    server, ca = address_of(cluster, tunnel_of(options.ssh_tunnel) is not None)
    return CloudCluster(
        endpoint=Endpoint(
            server=server,
            ca=ca,
            server_name=None,
            token=issued.value,
            client_certificate=None,
            client_key=None,
            context=str(cluster.get("name") or "") or None,
        ),
        cluster=cluster,
        expires_at=issued.expires_at,
    )


def _group_line(group: dict[str, Any]) -> str:
    scaling = group.get("scalingConfig") or {}
    size = (
        f"{scaling.get('minSize', 0)}–{scaling.get('maxSize', 0)} nodes, {scaling.get('desiredSize', 0)} wanted"
        if scaling
        else ""
    )
    parts = [
        ", ".join(str(one) for one in group.get("instanceTypes") or []) or "—",
        str(group.get("capacityType") or ""),
        size,
        str(group.get("version") or ""),
        str(group.get("status") or ""),
    ]
    return " · ".join(part for part in parts if part)


def _listed(values: Any) -> str:
    return ", ".join(str(one) for one in values or []) or "—"


def report_rows(cluster: dict[str, Any]) -> list[tuple[str, str]]:
    """What only EKS says of a cluster, from DescribeCluster's answer (D504)."""
    vpc = cluster.get("resourcesVpcConfig") or {}
    network = cluster.get("kubernetesNetworkConfig") or {}
    public = vpc.get("endpointPublicAccess", True)
    private = vpc.get("endpointPrivateAccess", False)
    logged = [
        str(kind)
        for entry in (cluster.get("logging") or {}).get("clusterLogging") or []
        if entry.get("enabled")
        for kind in entry.get("types") or []
    ]
    auto_mode = (cluster.get("computeConfig") or {}).get("enabled")
    rows: list[tuple[str, str]] = [
        ("Name", str(cluster.get("name") or "—")),
        ("ARN", str(cluster.get("arn") or "—")),
        ("Status", str(cluster.get("status") or "—")),
        ("Kubernetes version", str(cluster.get("version") or "—")),
        ("Platform version", str(cluster.get("platformVersion") or "—")),
        ("Support", str((cluster.get("upgradePolicy") or {}).get("supportType") or "—")),
        ("Auto Mode", "on" if auto_mode else "off"),
        ("Endpoint", str(cluster.get("endpoint") or "—")),
        (
            "Public access",
            f"on, from {_listed(vpc.get('publicAccessCidrs'))}" if public else "off",
        ),
        ("Private access", "on" if private else "off"),
        ("Authentication mode", str((cluster.get("accessConfig") or {}).get("authenticationMode") or "CONFIG_MAP")),
        ("VPC", str(vpc.get("vpcId") or "—")),
        ("Subnets", _listed(vpc.get("subnetIds"))),
        ("Security groups", _listed(one for one in (vpc.get("clusterSecurityGroupId"), *(vpc.get("securityGroupIds") or [])) if one)),
        ("Service range", str(network.get("serviceIpv4Cidr") or network.get("serviceIpv6Cidr") or "—")),
        ("IP family", str(network.get("ipFamily") or "ipv4")),
        ("Control plane logs", ", ".join(logged) or "off"),
        ("Cluster role", str(cluster.get("roleArn") or "—")),
        ("Created", str(cluster.get("createdAt") or "—")),
    ]
    for group in cluster.get("nodegroups") or []:
        if isinstance(group, dict) and group.get("nodegroupName"):
            rows.append((f"Node group {group['nodegroupName']}", _group_line(group)))
    return rows
