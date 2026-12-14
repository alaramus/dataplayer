"""The files that start the backend start one process (D124).

Development runs `fastapi dev`, a single reloading process, so a second worker
in the image breaks nothing anybody working on the code can see. This is where
it is caught instead.
"""

import json
import re
from pathlib import Path
from typing import Any

import yaml

REPOSITORY = Path(__file__).resolve().parents[2]


def _image_command() -> list[str]:
    text = (REPOSITORY / "backend" / "Dockerfile").read_text(encoding="utf-8")
    commands = re.findall(r"^CMD\s+(.+)$", text, flags=re.MULTILINE)
    assert len(commands) == 1, "the image should have exactly one CMD"
    command = json.loads(commands[0])
    assert isinstance(command, list)
    return [str(part) for part in command]


def test_the_image_names_exactly_one_worker() -> None:
    """Named, not defaulted: without the flag uvicorn reads `WEB_CONCURRENCY`."""
    command = _image_command()

    assert command[:2] == ["fastapi", "run"]
    assert not [part for part in command if part.startswith("--workers=")]
    assert command.count("--workers") == 1
    assert command[command.index("--workers") + 1] == "1"


def test_no_compose_file_asks_for_a_worker_count() -> None:
    for name in ("compose.yml", "compose.override.yml", "compose.prod.yml", "release/compose.yml"):
        text = (REPOSITORY / name).read_text(encoding="utf-8")

        assert "--workers" not in text, name
        assert "WEB_CONCURRENCY" not in text, name


def _release() -> dict[str, Any]:
    loaded = yaml.safe_load((REPOSITORY / "release" / "compose.yml").read_text(encoding="utf-8"))
    assert isinstance(loaded, dict)
    return loaded


def test_the_release_builds_nothing_and_runs_one_image() -> None:
    """Whoever downloads the file has no checkout to build from (D544)."""
    services = _release()["services"]
    ours = {name: s for name, s in services.items() if "dataplayer" in str(s.get("image", ""))}

    assert not [name for name, s in services.items() if "build" in s]
    assert set(ours) == {
        "keys",
        "prestart",
        "backend",
        "metrics",
        "search-keeper",
        "pipeline-runner",
        "updater",
    }
    assert len({s["image"] for s in ours.values()}) == 1


def test_the_release_needs_no_setting_to_start() -> None:
    """Every key and the database password come from the keys volume (D545)."""
    release = _release()
    services = release["services"]
    text = (REPOSITORY / "release" / "compose.yml").read_text(encoding="utf-8")

    assert ":?" not in text, "a required variable would stop a start without .env"
    assert services["keys"]["command"] == ["python", "-m", "app.keys", "/keys"]
    assert services["db"]["environment"]["POSTGRES_PASSWORD_FILE"] == "/keys/POSTGRES_PASSWORD"
    for name in ("prestart", "backend", "metrics", "search-keeper", "pipeline-runner", "updater"):
        environment = services[name]["environment"]
        assert environment["KEYS_DIR"] == "/keys", name
        assert "keys:/keys:ro" in services[name]["volumes"], name
        for key in ("SECRET_KEY", "CONNECTOR_SECRET_KEY", "POSTGRES_PASSWORD"):
            assert key not in environment, (name, key)


BACKEND_IMAGE = ("prestart", "backend", "metrics", "search-keeper", "pipeline-runner")


def test_every_setting_in_env_reaches_the_application() -> None:
    """A list of variables alone dropped every setting it did not name."""
    for name in ("compose.yml", "release/compose.yml"):
        loaded = yaml.safe_load((REPOSITORY / name).read_text(encoding="utf-8"))
        for service in BACKEND_IMAGE:
            assert loaded["services"][service]["env_file"] == [
                {"path": ".env", "required": False}
            ], (name, service)


def test_the_release_carries_the_log_shippers_configuration() -> None:
    """The file travels alone, so deploy/vector is inside it (D539)."""
    release = _release()
    configs = release["configs"]
    vector = REPOSITORY / "deploy" / "vector"
    expected = {"vector-common": vector / "common.yaml"}
    expected |= {f"vector-{path.stem}": path for path in (vector / "sinks").glob("*.yaml")}

    assert set(configs) == set(expected)
    for name, path in expected.items():
        # yaml has already read Compose's $$ back as $$; Compose leaves $ to Vector.
        carried = configs[name]["content"].replace("$$", "$")
        written = path.read_text(encoding="utf-8").replace("\r\n", "\n")
        assert carried.rstrip("\n") == written.rstrip("\n"), (
            f"{name} differs from {path.name}: run python scripts/release-configs.py"
        )


def test_only_the_updater_holds_the_socket_in_the_release() -> None:
    """The backend may not update itself; the updater may (D553).

    Managed services are the other, separate way a socket reaches the
    backend, and that line stays commented in the release file.
    """
    release = _release()
    services = release["services"]
    updater = services["updater"]

    assert updater["command"] == ["python", "-m", "app.updater"]
    assert "/var/run/docker.sock:/var/run/docker.sock" in updater["volumes"]
    assert ".:/deployment" in updater["volumes"]
    assert updater["environment"]["COMPOSE_PROJECT_NAME"] == "dataplayer"
    for name, service in services.items():
        if name != "updater":
            assert not [v for v in service.get("volumes", []) if "docker.sock" in str(v)], name
    for name in ("backend", "updater"):
        environment = services[name]["environment"]
        assert environment["DEPLOYMENT_PLACE"] == "${DATAPLAYER_PLACE:-local}", name
        assert environment["SELF_UPDATE_IMAGE"] == "${DATAPLAYER_IMAGE:-alaramus/dataplayer}", name


def test_a_checkout_says_it_is_one_and_has_no_updater() -> None:
    loaded = yaml.safe_load((REPOSITORY / "compose.yml").read_text(encoding="utf-8"))
    text = (REPOSITORY / "compose.yml").read_text(encoding="utf-8")

    assert loaded["x-backend-environment"]["DEPLOYMENT_PLACE"] == "checkout"
    assert "updater:" not in loaded["services"]
    assert "app.updater" not in text


def test_the_release_log_shipper_mounts_nothing_of_a_checkout() -> None:
    shipper = _release()["services"]["log-shipper"]

    assert shipper["profiles"] == ["logs"]
    assert not [v for v in shipper["volumes"] if str(v).startswith(".")]
