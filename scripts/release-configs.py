"""Write deploy/vector into release/compose.yml's `configs:` (D539, D544).

The released file travels alone, so the log shipper's configuration is carried
inside it; this keeps that copy equal to the files a checkout mounts.
backend/tests/test_deployment.py fails while the two differ.

    python scripts/release-configs.py
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RELEASE = ROOT / "release" / "compose.yml"
VECTOR = ROOT / "deploy" / "vector"
SINKS = ("elasticsearch", "opensearch", "loki", "clickhouse", "http", "s3")
HEAD = "configs:\n"


def block(name: str, path: Path) -> str:
    text = path.read_text(encoding="utf-8").replace("\r\n", "\n")
    # Compose would read ${…} itself; $$ leaves it for Vector.
    lines = text.replace("$", "$$").rstrip("\n").split("\n")
    body = "\n".join(("      " + line).rstrip() for line in lines)
    return f"  {name}:\n    content: |\n{body}\n"


def main() -> None:
    current = RELEASE.read_text(encoding="utf-8").replace("\r\n", "\n")
    kept, _, _ = current.partition("\n" + HEAD)
    parts = [block("vector-common", VECTOR / "common.yaml")]
    parts += [block(f"vector-{sink}", VECTOR / "sinks" / f"{sink}.yaml") for sink in SINKS]
    note = (
        "# The log shipper's configuration, written from deploy/vector by\n"
        "# scripts/release-configs.py: one part every store shares and one per\n"
        "# store, chosen by LOG_SHIP_SINK.\n"
    )
    RELEASE.write_text(
        kept.rstrip("\n").removesuffix(note.rstrip("\n")).rstrip("\n")
        + "\n\n" + note + HEAD + "\n".join(parts),
        encoding="utf-8",
        newline="\n",
    )


if __name__ == "__main__":
    main()
