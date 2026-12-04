"""First-run setup for DataPlayer: writes `.env`, starts nothing.

Run in a container, so a machine needs Docker alone:

    docker compose -f compose.setup.yml run --rm setup
    docker compose up -d --build

`python scripts/setup.py` on the host does the same. In a terminal it asks
what it needs; with --yes, or without a terminal, it takes its flags and the
current `.env` instead. Before writing it shows every line it will change and
asks to confirm.

The written `.env` is what every later `docker compose` command follows:
COMPOSE_FILE carries the mode, COMPOSE_PROFILES the preset.

    minimal   no profile: the memory read cache, no search by meaning.
    standard  profile `cache`: the shared Redis read cache (D103).
    full      profiles `cache,meaning`: plus search by meaning (D220), with
              a multilingual E5 model of the size asked for.

Whatever the preset, the `logs` profile adds a log shipper sending the
application's log files to an outside store (D539), off unless asked for.

A secret is generated only where `.env` holds nothing or `changethis`; one
already there is never replaced.
"""

from __future__ import annotations

import argparse
import base64
import getpass
import os
import re
import secrets
import shutil
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

REPO_ROOT = Path(__file__).resolve().parent.parent
ENV_PATH = REPO_ROOT / ".env"
ENV_EXAMPLE_PATH = REPO_ROOT / ".env.example"
FRONTEND_ENV_PATH = REPO_ROOT / "frontend" / ".env"
FRONTEND_ENV_EXAMPLE_PATH = REPO_ROOT / "frontend" / ".env.example"

PLACEHOLDER = "changethis"

MODES = ("prod", "dev")
PRESETS = ("minimal", "standard", "full")
PROFILES = {"minimal": (), "standard": ("cache",), "full": ("cache", "meaning")}
# compose.prod.yml's Caddy. Not a preset: whether it runs depends on the
# address and on what else holds ports 80 and 443, which only the person knows.
HTTPS_PROFILE = "https"
FRONTS = ("caddy", "own")
COMPOSE_FILES = {
    "dev": ("compose.yml", "compose.override.yml"),
    "prod": ("compose.yml", "compose.prod.yml"),
}
SERVICES_FILE = "compose.services.yml"

# The log shipper (D539): a profile beside the preset, kept on a rerun.
LOGS_PROFILE = "logs"
# In the order the question lists them.
LOG_SINKS = ("elasticsearch", "opensearch", "loki", "clickhouse", "http", "s3")
LOG_SINK_HELP = {
    "elasticsearch": "daily indexes, kept as long as an ILM policy says",
    "opensearch": "daily indexes, kept as long as an ISM policy says",
    "loki": "streams by process and level",
    "clickhouse": "rows of a table you make first (deploy/vector/clickhouse.sql)",
    "http": "a POST of JSON to any address, with a bearer token",
    "s3": "an archive of gzipped JSON lines in a bucket",
}
# What each one names besides its address, with the default offered.
LOG_TARGETS = {
    "elasticsearch": ("index prefix", "dataplayer-logs"),
    "opensearch": ("index prefix", "dataplayer-logs"),
    "clickhouse": ("table", "dataplayer_logs"),
    "s3": ("bucket", ""),
}
LOG_CLICKHOUSE_DATABASE = "logs"
LOG_S3_REGION = "us-east-1"
# Typed by the person and never generated, so they are kept rather than filled.
LOG_SECRETS = ("LOG_SHIP_PASSWORD", "LOG_SHIP_TOKEN")
LOG_CERTS_DIR = REPO_ROOT / "deploy" / "vector" / "certs"

# All of them whatever the preset: Compose interpolates the cache service even
# while its profile is off, and the settings refuse a placeholder cache key
# even while the memory cache never reads it.
KEYS = (
    "SECRET_KEY",
    "CONNECTOR_SECRET_KEY",
    "QUERY_CONTENT_KEY",
    "AI_CONTENT_KEY",
    "DATA_CACHE_SECRET_KEY",
)
PASSWORDS = ("POSTGRES_PASSWORD", "DATA_CACHE_REDIS_PASSWORD", "FIRST_SUPERUSER_PASSWORD")
SECRETS = KEYS + PASSWORDS

# Both are read only when the stack is created: PostgreSQL keeps the password
# its volume was initialised with, prestart keeps an existing superuser.
FIXED_AT_FIRST_START = {
    "POSTGRES_PASSWORD": "the database keeps the password it was created with",
    "FIRST_SUPERUSER_PASSWORD": "an existing superuser keeps the password it has",
}

DEV_HOST = "http://localhost:5173"
PROD_HOST = "http://localhost:8000"
EMBEDDER_URL = "http://embedder:80"
# Multilingual E5 alone: every size takes the same `query: ` and `passage: `
# prefixes and the same similarity floor, so a choice changes the model and
# nothing else. large-instruct is left out because its queries need another
# prefix.
MODELS = ("small", "base", "large")
MODEL_IDS = {size: f"intfloat/multilingual-e5-{size}" for size in MODELS}
DEFAULT_MODEL = "small"
LOCAL_HOSTS = {"localhost", "127.0.0.1"}

PRESET_HELP = {
    "minimal": "the application alone",
    "standard": "plus a shared read cache in Redis",
    "full": "plus search by meaning; downloads a model once",
}
MODEL_HELP = {
    "small": "fastest; downloads about 0.5 GB",
    "base": "finds more by meaning; about 1.1 GB, slower",
    "large": "finds the most; about 2.2 GB, slow on a CPU",
}
FRONT_HELP = {
    "caddy": "DataPlayer gets and renews the certificate itself",
    "own": "a proxy already on this machine or network does it",
}
MODE_HELP = {
    "prod": "run it: the interface on one port, no samples",
    "dev": "develop it: sample data, the interface from Bun",
}


# --- Output ------------------------------------------------------------------


def _use_color() -> bool:
    if not sys.stdout.isatty() or os.environ.get("NO_COLOR") or os.environ.get("TERM") == "dumb":
        return False
    if os.name != "nt":
        return True
    # A Windows console prints escape codes as text until asked not to.
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]  # Windows only
        handle = kernel32.GetStdHandle(-11)
        mode = ctypes.c_uint32()
        if not kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            return False
        return bool(kernel32.SetConsoleMode(handle, mode.value | 0x0004))
    except (AttributeError, OSError):
        return False


COLOR = _use_color()


def paint(code: str, text: str) -> str:
    return f"\033[{code}m{text}\033[0m" if COLOR else text


def bold(text: str) -> str:
    return paint("1", text)


def dim(text: str) -> str:
    return paint("2", text)


def green(text: str) -> str:
    return paint("32", text)


def yellow(text: str) -> str:
    return paint("33", text)


def red(text: str) -> str:
    return paint("31", text)


# --- .env --------------------------------------------------------------------


def unquote(value: str) -> str:
    if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
        return value[1:-1]
    return value


class EnvFile:
    """Lines of a `.env` file, edited in place so its comments survive."""

    def __init__(self, lines: list[str]) -> None:
        self.lines = lines

    @classmethod
    def load(cls, path: Path) -> EnvFile:
        return cls(path.read_text(encoding="utf-8").splitlines())

    def copy(self) -> EnvFile:
        return EnvFile(list(self.lines))

    def render(self) -> str:
        return "\n".join(self.lines) + "\n"

    @staticmethod
    def _split(line: str) -> tuple[str, str] | None:
        if line.lstrip().startswith("#") or "=" not in line:
            return None
        name, _, value = line.partition("=")
        name = name.strip()
        if not name or " " in name:
            return None
        return name, value.strip()

    def _index(self, name: str) -> int | None:
        for index, line in enumerate(self.lines):
            split = self._split(line)
            if split is not None and split[0] == name:
                return index
        return None

    def names(self) -> list[str]:
        return [split[0] for line in self.lines if (split := self._split(line))]

    def get(self, name: str) -> str | None:
        index = self._index(name)
        if index is None:
            return None
        split = self._split(self.lines[index])
        return unquote(split[1]) if split else None

    def is_unset(self, name: str) -> bool:
        return self.get(name) in {None, "", PLACEHOLDER}

    def set(self, name: str, value: str, *, literal: bool = False) -> None:
        """Set an entry; `literal` single-quotes it.

        Compose and python-dotenv both expand `$` and cut at ` #` in an
        unquoted or double-quoted value, and neither does in single quotes.
        With no active entry a commented one (`# APP_PORT=8000`) is taken over
        in place, so a switch back and forth does not grow the file.
        """
        line = f"{name}='{value}'" if literal else f"{name}={value}"
        index = self._index(name)
        if index is None:
            for commented, existing in enumerate(self.lines):
                if re.match(rf"\s*#\s*{re.escape(name)}=", existing):
                    index = commented
                    break
        if index is None:
            self.lines.append(line)
        else:
            self.lines[index] = line

    def comment_out(self, name: str) -> None:
        index = self._index(name)
        if index is not None:
            self.lines[index] = "# " + self.lines[index]


def generate_key() -> str:
    """urlsafe base64 of 32 bytes: what every AES-GCM key is checked against."""
    return base64.urlsafe_b64encode(secrets.token_bytes(32)).decode()


def generate_password() -> str:
    # No `=` padding and nothing to encode: it lands inside DATABASE_URL and
    # DATA_CACHE_REDIS_URL.
    return secrets.token_urlsafe(24)


# --- What is being set up ----------------------------------------------------


@dataclass
class Choices:
    mode: str
    preset: str
    # None: neither a flag nor an earlier run decided, and nothing is allowed
    # unless the wizard is answered.
    services: bool | None
    email: str | None = None
    password: str | None = None
    host: str | None = None
    # Who serves HTTPS; None keeps what `.env` already says.
    front: str | None = None
    # The size of the model search by meaning uses; None keeps `.env`'s.
    model: str | None = None
    # Whether the log shipper runs; None keeps what `.env` says.
    ship_logs: bool | None = None
    # Where it sends; None keeps `.env`'s settings as they are.
    logs: LogShipping | None = None


@dataclass
class LogShipping:
    """Where the log shipper sends (D539). A None secret keeps `.env`'s."""

    sink: str
    endpoint: str
    target: str = ""
    database: str = ""
    region: str = ""
    user: str = ""
    password: str | None = None
    token: str | None = None
    # A file name in deploy/vector/certs; empty trusts the system's CAs alone.
    ca_file: str = ""


def current_mode(env: EnvFile) -> str | None:
    files = env.get("COMPOSE_FILE") or ""
    if "compose.prod.yml" in files:
        return "prod"
    if "compose.override.yml" in files:
        return "dev"
    return None


def current_preset(env: EnvFile) -> str | None:
    profiles = env.get("COMPOSE_PROFILES")
    if profiles is None:
        return None
    names = {p.strip() for p in profiles.split(",")}
    if "meaning" in names:
        return "full"
    return "standard" if "cache" in names else "minimal"


def current_ship_logs(env: EnvFile) -> bool:
    profiles = {p.strip() for p in (env.get("COMPOSE_PROFILES") or "").split(",")}
    return LOGS_PROFILE in profiles


def current_logs(env: EnvFile) -> LogShipping | None:
    """What `.env` says the shipper sends to, whether or not it runs."""
    sink = env.get("LOG_SHIP_SINK") or ""
    if sink not in LOG_SINKS:
        return None
    return LogShipping(
        sink,
        env.get("LOG_SHIP_ENDPOINT") or "",
        target=env.get("LOG_SHIP_TARGET") or "",
        database=env.get("LOG_SHIP_DATABASE") or "",
        region=env.get("LOG_SHIP_REGION") or "",
        user=env.get("LOG_SHIP_USER") or "",
        ca_file=env.get("LOG_SHIP_CA_FILE") or "",
    )


def logs_problem(env: EnvFile) -> str | None:
    """Why a shipper switched on in `.env` could not start, if it could not."""
    if not current_ship_logs(env):
        return None
    logs = current_logs(env)
    if logs is None:
        return f"LOG_SHIP_SINK must be one of {', '.join(LOG_SINKS)}."
    if not valid_host_url(logs.endpoint):
        return "LOG_SHIP_ENDPOINT must be an http:// or https:// address."
    if logs.sink in LOG_TARGETS and not logs.target:
        return f"LOG_SHIP_TARGET must name the {LOG_TARGETS[logs.sink][0]}."
    if logs.sink == "clickhouse" and not logs.database:
        return "LOG_SHIP_DATABASE must name the ClickHouse database."
    for name, value in (
        ("LOG_SHIP_TARGET", logs.target),
        ("LOG_SHIP_DATABASE", logs.database),
        ("LOG_SHIP_REGION", logs.region),
    ):
        if value and not valid_file_name(value):
            return f"{name} takes letters, digits, dots, dashes and underscores."
    if logs.ca_file and not valid_file_name(logs.ca_file):
        return "LOG_SHIP_CA_FILE is a file name in deploy/vector/certs, not a path."
    # Single-quoted in `.env`, where neither has an escape.
    for name in ("LOG_SHIP_USER", *LOG_SECRETS):
        value = env.get(name) or ""
        if "'" in value or "\\" in value:
            return f"{name} may hold no single quote and no backslash."
    return None


def current_model(env: EnvFile) -> str | None:
    """The size `.env` names, or None for a model that is not one of ours."""
    named = env.get("EMBEDDINGS_MODEL")
    return next((size for size, model in MODEL_IDS.items() if model == named), None)


def current_services(env: EnvFile) -> bool | None:
    """What an earlier run chose; None when no run of a running installation did."""
    if SERVICES_FILE in (env.get("COMPOSE_FILE") or ""):
        return True
    return False if current_mode(env) == "prod" else None


def is_local(host: str) -> bool:
    """Whether the address is this machine itself."""
    return urlsplit(host).hostname in LOCAL_HOSTS


def default_services(decided: bool | None, host: str) -> bool:
    # An address on this machine is an installation for the person at it, who
    # risks nothing new; elsewhere they stay off until somebody says otherwise.
    return decided if decided is not None else is_local(host)


def own_compose_files(env: EnvFile) -> list[str]:
    """The files in COMPOSE_FILE that the setup did not put there."""
    ours = {name for names in COMPOSE_FILES.values() for name in names} | {SERVICES_FILE}
    named = [name.strip() for name in (env.get("COMPOSE_FILE") or "").split(",")]
    return [name for name in named if name and name not in ours]


def needs_front(host: str) -> bool:
    """Whether people open the address over HTTPS on a name of its own."""
    parts = urlsplit(host)
    return parts.scheme == "https" and parts.hostname not in LOCAL_HOSTS


def current_front(env: EnvFile) -> str | None:
    profiles = {p.strip() for p in (env.get("COMPOSE_PROFILES") or "").split(",")}
    if HTTPS_PROFILE in profiles:
        return "caddy"
    return "own" if needs_front(env.get("FRONTEND_HOST") or "") else None


def loopback_port(env: EnvFile) -> str:
    """APP_PORT on this machine alone, so nothing goes around the proxy."""
    port = (env.get("APP_PORT") or "").rsplit(":", 1)[-1] or "8000"
    return f"127.0.0.1:{port}"


def default_preset(mode: str) -> str:
    # Development runs everything the presets cover, so nothing in it is
    # untested by the person changing it.
    return "full" if mode == "dev" else "minimal"


def is_dev_origin(value: str | None) -> bool:
    """Whether an address is a Vite dev server, a LAN one included.

    The API accepts calls from FRONTEND_HOST alone, so in development it must
    be the Vite origin, and a running installation must not keep one.
    """
    if not value:
        return False
    try:
        return urlsplit(value).port == 5173
    except ValueError:
        return False


def local_port(host: str) -> int | None:
    """The port of an address on this machine itself, which APP_PORT must match."""
    parts = urlsplit(host)
    if parts.hostname in LOCAL_HOSTS:
        return parts.port
    return None


def configure(env: EnvFile, choices: Choices) -> None:
    """Bring `.env` in line with the choices. A chosen secret is never replaced."""
    for name in SECRETS:
        if name == "FIRST_SUPERUSER_PASSWORD" and choices.password is not None:
            env.set(name, choices.password, literal=True)
        elif env.is_unset(name):
            env.set(name, generate_key() if name in KEYS else generate_password())
    if choices.email is not None:
        env.set("FIRST_SUPERUSER", choices.email)

    profiles = PROFILES[choices.preset]
    host = choices.host
    if host is None:
        stored = env.get("FRONTEND_HOST")
        host = stored if stored and not is_dev_origin(stored) else PROD_HOST
    front = choices.front or current_front(env)
    caddy = choices.mode == "prod" and needs_front(host) and front == "caddy"
    if caddy:
        profiles += (HTTPS_PROFILE,)
    ship_logs = current_ship_logs(env) if choices.ship_logs is None else choices.ship_logs
    if ship_logs:
        profiles += (LOGS_PROFILE,)
    if choices.logs is not None:
        configure_logs(env, choices.logs)
    files = list(COMPOSE_FILES[choices.mode])
    if choices.mode == "prod" and choices.services:
        files.append(SERVICES_FILE)
    if choices.mode == "prod":
        files.extend(own_compose_files(env))
    env.set("COMPOSE_PATH_SEPARATOR", ",")
    env.set("COMPOSE_FILE", ",".join(files))
    env.set("COMPOSE_PROFILES", ",".join(profiles))
    env.set("DATA_CACHE_BACKEND", "redis" if "cache" in profiles else "memory")
    if "meaning" not in profiles:
        # Search never aims at a model that is not running.
        env.set("EMBEDDINGS_URL", "")
    else:
        if env.is_unset("EMBEDDINGS_URL"):
            env.set("EMBEDDINGS_URL", EMBEDDER_URL)
        if choices.model is not None:
            env.set("EMBEDDINGS_MODEL", MODEL_IDS[choices.model])

    if choices.mode == "dev":
        env.set("FASTAPI_ENV", "development")
        if not is_dev_origin(env.get("FRONTEND_HOST")):
            env.set("FRONTEND_HOST", DEV_HOST)
        if env.get("DATA_CACHE_DEPLOYMENT") in {None, "", "production"}:
            env.set("DATA_CACHE_DEPLOYMENT", "development")
        # The override mounts the socket and switches services on itself.
        return

    # Without FASTAPI_ENV a placeholder secret stops the start.
    env.comment_out("FASTAPI_ENV")
    env.set("FRONTEND_HOST", host)
    port = local_port(host)
    if port is not None:
        env.set("APP_PORT", str(port))
    elif caddy:
        env.set("APP_PORT", loopback_port(env))
    elif not needs_front(host) and (env.get("APP_PORT") or "").startswith("127.0.0.1:"):
        # Caddy is gone and people open the port itself again.
        env.set("APP_PORT", loopback_port(env).removeprefix("127.0.0.1:"))
    if env.get("DATA_CACHE_DEPLOYMENT") in {None, "", "development"}:
        env.set("DATA_CACHE_DEPLOYMENT", "production")
    env.set("SERVICES_ENABLED", "true" if choices.services else "false")
    if choices.services:
        # The names compose.yml's `name:` gives this project's network and
        # volume; the override sets the same pair for development.
        if env.is_unset("SERVICE_NETWORK"):
            env.set("SERVICE_NETWORK", "dataplayer_default")
        if env.is_unset("SERVICE_STORAGE_VOLUME"):
            env.set("SERVICE_STORAGE_VOLUME", "dataplayer_user-storage")


def configure_logs(env: EnvFile, logs: LogShipping) -> None:
    """Write where the shipper sends. Switching it off leaves these in place.

    An empty value is written only over one that `.env` has, so a destination
    needing no database or region adds no line saying so.
    """

    def put(name: str, value: str, *, literal: bool = False) -> None:
        if value or env.get(name) is not None:
            env.set(name, value, literal=literal and bool(value))

    put("LOG_SHIP_SINK", logs.sink)
    put("LOG_SHIP_ENDPOINT", logs.endpoint)
    put("LOG_SHIP_TARGET", logs.target)
    put("LOG_SHIP_DATABASE", logs.database)
    put("LOG_SHIP_REGION", logs.region)
    put("LOG_SHIP_USER", logs.user, literal=True)
    put("LOG_SHIP_CA_FILE", logs.ca_file)
    # None keeps the one `.env` has: a secret is replaced only by one given.
    for name, secret in (("LOG_SHIP_PASSWORD", logs.password), ("LOG_SHIP_TOKEN", logs.token)):
        if secret is not None:
            env.set(name, secret, literal=True)


@dataclass
class Change:
    name: str
    before: str | None
    after: str | None


def changes(before: EnvFile, after: EnvFile) -> list[Change]:
    found = []
    for name in dict.fromkeys(before.names() + after.names()):
        old, new = before.get(name), after.get(name)
        if old != new:
            found.append(Change(name, old, new))
    return found


def warnings(changed: list[Change], existed: bool) -> list[str]:
    """What a change cannot do to a stack that has already been started."""
    if not existed:
        return []
    return [
        f"{change.name} is new, but {reason}: "
        "set it back if this stack was started before."
        for change in changed
        if (reason := FIXED_AT_FIRST_START.get(change.name)) and change.before is not None
    ]


# --- Questions ---------------------------------------------------------------


def erase_by_character() -> None:
    """Make Backspace erase a whole character rather than one byte of it.

    A pseudo-terminal starts without IUTF8, Docker's included: Backspace after
    a letter of another layout removes one of its bytes, and a second press
    rubs out the prompt on screen while erasing the rest.
    """
    try:
        import termios
    except ImportError:  # Windows: the console edits characters itself
        return
    flag = getattr(termios, "IUTF8", 0)
    if not flag:
        return
    try:
        attributes = termios.tcgetattr(sys.stdin)
        attributes[0] |= flag
        termios.tcsetattr(sys.stdin, termios.TCSANOW, attributes)
    # OSError and ValueError: a stdin with no descriptor behind it, pytest's
    # included, raises io.UnsupportedOperation rather than termios.error.
    except (termios.error, OSError, ValueError):
        pass


def printable(text: str) -> str:
    """What the screen showed.

    Where IUTF8 could not be set, a half-erased letter reaches Python as a lone
    surrogate the screen does not show, and `y` stops being `y`. A terminal that
    sends Backspace as ^H, which the line discipline does not take for erase,
    leaves it in the text: it is applied here.
    """
    shown: list[str] = []
    for char in text:
        if char in "\b\x7f":
            if shown:
                shown.pop()
        elif char.isprintable():
            shown.append(char)
    return "".join(shown)


def ask_line(prompt: str) -> str:
    return printable(input(prompt)).strip()


def ask_secret(prompt: str) -> str:
    # Not stripped: a space is a character of a password.
    return printable(getpass.getpass(prompt))


def ask_choice(prompt: str, options: tuple[str, ...], default: str, notes: dict[str, str]) -> str:
    print(bold(prompt))
    for number, option in enumerate(options, start=1):
        print(f"  {number}) {option:<9} {dim(notes.get(option, ''))}")
    default_number = options.index(default) + 1
    while True:
        answer = ask_line(f"number [{default_number}]: ")
        if not answer:
            return default
        if answer.isdigit() and 1 <= int(answer) <= len(options):
            return options[int(answer) - 1]
        print(red(f"enter a number from 1 to {len(options)}."))


def ask_text(prompt: str, default: str) -> str:
    return ask_line(f"{bold(prompt)} [{default}]: ") or default


def ask_confirm(prompt: str, default_yes: bool = True) -> bool:
    hint = "Y/n" if default_yes else "y/N"
    while True:
        answer = ask_line(f"{bold(prompt)} [{hint}]: ").lower()
        if not answer:
            return default_yes
        if answer in {"y", "yes", "n", "no"}:
            return answer.startswith("y")
        print(red("answer y or n."))


def valid_email(value: str) -> bool:
    return re.fullmatch(r"[^@\s'\"$#\\]+@[^@\s'\"$#\\]+\.[^@\s'\"$#\\]+", value) is not None


def valid_host(value: str) -> bool:
    return re.fullmatch(r"https?://[^/\s'\"$#\\]+", value) is not None


def valid_host_url(value: str) -> bool:
    """An address with a path allowed, as an HTTP endpoint or Loki's has one."""
    return re.fullmatch(r"https?://[^/\s'\"$#\\]+(/[^\s'\"$\\]*)?", value) is not None


def valid_file_name(value: str) -> bool:
    return re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", value) is not None


def valid_plain(value: str) -> bool:
    """A value written unquoted into `.env`, where `$`, `#` and quotes mean more."""
    return re.fullmatch(r"[^\s'\"$#\\]*", value) is not None


def password_problem(value: str) -> str | None:
    if not 8 <= len(value) <= 128:
        return "between 8 and 128 characters."
    # Written single-quoted into `.env`, where neither has an escape.
    if "'" in value or "\\" in value:
        return "no single quote and no backslash."
    return None


def ask_password() -> str | None:
    """A typed password, or nothing for a generated one."""
    choice = ask_choice(
        "superuser password",
        ("generate", "type"),
        "generate",
        {"generate": "shown once at the end, kept in .env", "type": "your own"},
    )
    if choice == "generate":
        return None
    # A terminal shows nothing of a password, not even dots, which looks
    # like a hang to somebody who has never met it.
    print(dim("Nothing appears on screen while you type the password; press Enter when done."))
    while True:
        first = ask_secret("password (hidden): ")
        problem = password_problem(first)
        if problem is not None:
            print(red(problem))
        elif ask_secret("again (hidden): ") != first:
            print(red("the two do not match."))
        else:
            return first


def ask_until(prompt: str, default: str, valid: Callable[[str], bool], problem: str) -> str:
    """A value that passes `valid`; Enter takes the default when there is one."""
    while True:
        value = ask_text(prompt, default) if default else ask_line(f"{bold(prompt)}: ")
        if value and valid(value):
            return value
        print(red(problem))


def ask_kept_secret(prompt: str, stored: bool) -> str | None:
    """A typed secret, or None to keep the one `.env` has (or none)."""
    keep = "Enter keeps the one in .env" if stored else "Enter for none"
    while True:
        value = ask_secret(f"{prompt} (hidden; {keep}): ")
        if not value:
            return None
        # Written single-quoted into `.env`, where neither has an escape.
        if "'" not in value and "\\" not in value:
            return value
        print(red("no single quote and no backslash."))


def ask_logs(env: EnvFile, ship: bool) -> tuple[bool, LogShipping | None]:
    """The log shipper's question (D539), and where it sends when it does."""
    print(dim("A log shipper can send what DataPlayer writes to its log to a store of yours."))
    if not ask_confirm("send logs to an outside store", default_yes=ship):
        return False, None
    stored = current_logs(env)
    sink = ask_choice("where to", LOG_SINKS, stored.sink if stored else LOG_SINKS[0], LOG_SINK_HELP)
    # Another destination starts from its own defaults rather than the last one's.
    same = stored if stored is not None and stored.sink == sink else LogShipping(sink, "")
    print(dim("Seen from a container, a store on this machine is host.docker.internal."))
    endpoint = ask_until(
        "address to POST to" if sink == "http" else "address",
        same.endpoint,
        valid_host_url,
        "an address like http://opensearch:9200 or https://logs.example.com.",
    )
    if sink != "http":
        endpoint = endpoint.rstrip("/")
    name_problem = "letters, digits, dots, dashes or underscores."
    database = target = region = ""
    if sink == "clickhouse":
        database = ask_until(
            "database", same.database or LOG_CLICKHOUSE_DATABASE, valid_file_name, name_problem
        )
    if sink in LOG_TARGETS:
        label, offered = LOG_TARGETS[sink]
        target = ask_until(label, same.target or offered, valid_file_name, name_problem)
    if sink == "s3":
        region = ask_until("region", same.region or LOG_S3_REGION, valid_file_name, name_problem)

    user = ""
    password = token = None
    if sink == "http":
        token = ask_kept_secret("bearer token", not env.is_unset("LOG_SHIP_TOKEN"))
    else:
        user_label, secret_label = (
            ("access key id", "secret access key") if sink == "s3" else ("user", "password")
        )
        while True:
            user = ask_line(f"{bold(user_label)} [{same.user or 'none'}]: ") or same.user
            if valid_plain(user):
                break
            print(red("no spaces, quotes, $, # or backslashes."))
        password = ask_kept_secret(secret_label, not env.is_unset("LOG_SHIP_PASSWORD"))

    while True:
        shown = same.ca_file or "none"
        answer = ask_line(f"{bold('CA certificate in deploy/vector/certs')} [{shown}; - for none]: ")
        ca_file = "" if answer == "-" else (answer or same.ca_file)
        if not ca_file or valid_file_name(ca_file):
            break
        print(red("a file name such as ca.pem, the file put into deploy/vector/certs."))
    return True, LogShipping(
        sink,
        endpoint,
        target=target,
        database=database,
        region=region,
        user=user,
        password=password,
        token=token,
        ca_file=ca_file,
    )


def run_wizard(env: EnvFile, defaults: Choices) -> Choices:
    print()
    print(bold("DataPlayer setup") + dim("   Enter takes the value in brackets."))
    print()
    mode = ask_choice("what for", MODES, defaults.mode, MODE_HELP)
    if mode != defaults.mode and defaults.preset == default_preset(defaults.mode):
        defaults.preset = default_preset(mode)
    preset = ask_choice("preset", PRESETS, defaults.preset, PRESET_HELP)
    model = None
    if preset == "full":
        model = ask_choice("model", MODELS, defaults.model or DEFAULT_MODEL, MODEL_HELP)

    while True:
        email = ask_text("superuser email", env.get("FIRST_SUPERUSER") or "admin@example.com")
        if valid_email(email):
            break
        print(red("that does not look like an email address."))
    password = ask_password() if env.is_unset("FIRST_SUPERUSER_PASSWORD") else None

    host = None
    front = None
    services = False
    if mode == "prod":
        stored = env.get("FRONTEND_HOST")
        while True:
            host = ask_text(
                "address people open",
                stored if stored and not is_dev_origin(stored) else PROD_HOST,
            ).rstrip("/")
            if valid_host(host):
                break
            print(red("an address like http://localhost:8000 or https://data.example.com."))
        front = None
        if needs_front(host):
            front = ask_choice(
                "who serves HTTPS", FRONTS, defaults.front or "caddy", FRONT_HELP
            )
        print(dim("Managed services let the server start databases in containers of its own."))
        print(dim("Whatever reaches the container runtime reaches the whole host."))
        services = ask_confirm(
            "allow managed services", default_yes=default_services(defaults.services, host)
        )
    ship_logs, logs = ask_logs(env, bool(defaults.ship_logs))
    return Choices(
        mode,
        preset,
        services,
        email=email,
        password=password,
        host=host,
        front=front,
        model=model,
        ship_logs=ship_logs,
        logs=logs,
    )


# --- Running -----------------------------------------------------------------


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Write .env for DataPlayer.")
    parser.add_argument("--mode", choices=MODES, help="prod runs it, dev develops it.")
    parser.add_argument("--preset", choices=PRESETS)
    parser.add_argument(
        "--model",
        choices=MODELS,
        help="the multilingual E5 model search by meaning uses, for the full preset.",
    )
    parser.add_argument("--superuser", metavar="EMAIL", help="the first superuser's email.")
    services = parser.add_mutually_exclusive_group()
    services.add_argument(
        "--enable-services",
        dest="services",
        action="store_true",
        default=None,
        help="let a running installation start containers (D82, D86).",
    )
    services.add_argument("--disable-services", dest="services", action="store_false")
    parser.add_argument(
        "--https",
        dest="front",
        choices=FRONTS,
        help="for an https:// address: caddy gets the certificate, own is a proxy of yours.",
    )
    logs = parser.add_argument_group(
        "log shipping (D539)",
        "The password, secret access key or token comes from the environment "
        "variable LOG_SHIP_PASSWORD or LOG_SHIP_TOKEN, never from a flag.",
    )
    ship = logs.add_mutually_exclusive_group()
    ship.add_argument(
        "--ship-logs",
        metavar="SINK",
        choices=LOG_SINKS,
        help="send the log to " + ", ".join(LOG_SINKS) + ".",
    )
    ship.add_argument("--no-ship-logs", action="store_true", help="stop sending it.")
    logs.add_argument("--log-endpoint", metavar="URL")
    logs.add_argument("--log-target", metavar="NAME", help="index prefix, table or bucket.")
    logs.add_argument("--log-database", metavar="NAME", help="ClickHouse's database.")
    logs.add_argument("--log-region", metavar="NAME", help="the S3 region.")
    logs.add_argument("--log-user", metavar="NAME", help="user, or S3 access key id.")
    logs.add_argument("--log-ca-file", metavar="NAME", help="a file in deploy/vector/certs.")
    parser.add_argument("--yes", action="store_true", help="ask nothing, write at once.")
    return parser.parse_args(argv)


def logs_from(env: EnvFile | None, args: argparse.Namespace) -> LogShipping | None:
    """Where the flags send the log, over what `.env` says; None changes nothing."""
    flags = (
        args.ship_logs,
        args.log_endpoint,
        args.log_target,
        args.log_database,
        args.log_region,
        args.log_user,
        args.log_ca_file,
    )
    password = os.environ.get("LOG_SHIP_PASSWORD") or None
    token = os.environ.get("LOG_SHIP_TOKEN") or None
    if all(flag is None for flag in flags) and password is None and token is None:
        return None
    stored = (env and current_logs(env)) or None
    sink = args.ship_logs or (stored.sink if stored else None)
    if sink is None:
        return None
    same = stored if stored is not None and stored.sink == sink else LogShipping(sink, "")
    target = args.log_target or same.target or LOG_TARGETS.get(sink, ("", ""))[1]
    endpoint = args.log_endpoint or same.endpoint
    return LogShipping(
        sink,
        endpoint if sink == "http" else endpoint.rstrip("/"),
        target=target if sink in LOG_TARGETS else "",
        database=(args.log_database or same.database or LOG_CLICKHOUSE_DATABASE)
        if sink == "clickhouse"
        else "",
        region=(args.log_region or same.region or LOG_S3_REGION) if sink == "s3" else "",
        user=same.user if args.log_user is None else args.log_user,
        password=password,
        token=token,
        ca_file=same.ca_file if args.log_ca_file is None else args.log_ca_file,
    )


def defaults_from(env: EnvFile | None, args: argparse.Namespace) -> Choices:
    """What the flags say, then what `.env` already says, then the defaults."""
    mode = args.mode or (env and current_mode(env)) or "prod"
    preset = args.preset or (env and current_preset(env)) or default_preset(mode)
    services = args.services if args.services is not None else (
        current_services(env) if env else None
    )
    front = args.front or (env and current_front(env)) or None
    model = args.model or (env and current_model(env)) or None
    if args.no_ship_logs:
        ship_logs: bool | None = False
    elif args.ship_logs:
        ship_logs = True
    else:
        ship_logs = current_ship_logs(env) if env else False
    return Choices(
        mode,
        preset,
        services,
        email=args.superuser,
        front=front,
        model=model,
        ship_logs=ship_logs,
        logs=logs_from(env, args),
    )


def shipping(env: EnvFile) -> str:
    """Where the log goes, in a line."""
    logs = current_logs(env)
    if not current_ship_logs(env) or logs is None:
        return "kept on this machine alone"
    where = f"{logs.target} at " if logs.target else ""
    return f"sent to {logs.sink}, {where}{logs.endpoint}"


def describe(
    choices: Choices, after: EnvFile, changed: list[Change], notes: list[str]
) -> None:
    profiles = ",".join(PROFILES[choices.preset]) or "none"
    print()
    print(bold("To be written to .env"))
    print(f"  mode {choices.mode}, preset {choices.preset} (profiles: {profiles})")
    if choices.preset == "full" and choices.model is not None:
        print(f"  search by meaning: {MODEL_IDS[choices.model]}")
    print(f"  logs: {shipping(after)}")
    generated = [c.name for c in changed if c.name in SECRETS + LOG_SECRETS]
    if generated:
        print("  " + green("secrets: ") + ", ".join(generated))
    for change in changed:
        if change.name not in SECRETS + LOG_SECRETS:
            print(f"  {change.name}: {dim(change.before or '-')} -> {change.after or dim('-')}")
    for note in notes:
        print("  " + yellow("note: ") + note)
    print()


def hand_over(path: Path, owner: Path) -> None:
    """Give a file written by root in a container to whoever owns the checkout."""
    if os.name == "nt" or os.geteuid() != 0:
        return
    stat = owner.stat()
    if stat.st_uid != 0:
        os.chown(path, stat.st_uid, stat.st_gid)


def write(path: Path, text: str) -> None:
    created = not path.exists()
    path.write_text(text, encoding="utf-8", newline="\n")
    if created:
        path.chmod(0o600)
    hand_over(path, path.parent)


def next_steps(
    choices: Choices, env: EnvFile, password_shown: bool, logs_stopped: bool = False
) -> None:
    print(green(".env is written.") + " Start DataPlayer with:")
    print()
    print("  docker compose up -d --build")
    print()
    if choices.mode == "dev":
        print("then the interface: cd frontend && bun install && bun run dev")
        print("  http://localhost:5173, the API's docs at http://localhost:8000/docs")
        print(dim("examples for the connections panel: bun run seed:connectors"))
        print(dim("Adminer, Mailcatcher, a test Redis and SSH: docker compose --profile tools up -d"))
    else:
        host = env.get("FRONTEND_HOST") or ""
        print(f"then open {host}, sign in as {env.get('FIRST_SUPERUSER')}")
        for line in front_notes(host, current_front(env), env.get("APP_PORT") or "8000"):
            print(dim(line))
    if password_shown:
        print("password: " + bold(env.get("FIRST_SUPERUSER_PASSWORD") or "") + dim("  (also in .env)"))
    if choices.preset == "full":
        print(dim("The first start of a model downloads it; until then search has no meaning."))
    if current_ship_logs(env):
        print(dim(f"Logs are {shipping(env)}; see it work: docker compose logs -f log-shipper"))
    elif logs_stopped:
        # Compose leaves a running service alone once its profile is gone.
        print(dim("Log shipping is off; stop the running shipper: docker compose stop log-shipper"))
    print(dim("Every docker compose command follows .env; run setup again to change it."))


def front_notes(host: str, front: str | None, port: str) -> list[str]:
    """What the machine must provide for the address to open."""
    name = urlsplit(host).hostname
    if front == "caddy":
        return [
            f"Caddy gets the certificate for {name} on the first start: the domain",
            "must point at this machine and ports 80 and 443 be open to the internet.",
            "Watch it with: docker compose logs -f caddy",
        ]
    if front == "own":
        return [
            f"Point your proxy at port {port.rsplit(':', 1)[-1]}, WebSockets included;",
            "docs/deployment.md has nginx and Traefik examples.",
        ]
    if name in LOCAL_HOSTS:
        return []
    return [
        "The port speaks plain HTTP: passwords typed into DataPlayer cross the",
        "network as text. docs/deployment.md says how to put HTTPS in front.",
    ]


def main(
    argv: list[str] | None = None,
    env_path: Path = ENV_PATH,
    frontend_env_path: Path = FRONTEND_ENV_PATH,
    certs_dir: Path = LOG_CERTS_DIR,
) -> int:
    args = parse_args(argv)
    existed = env_path.exists()
    before = EnvFile.load(env_path if existed else ENV_EXAMPLE_PATH)
    defaults = defaults_from(before if existed else None, args)

    interactive = sys.stdin.isatty() and not args.yes
    if interactive:
        erase_by_character()
    choices = run_wizard(before, defaults) if interactive else defaults
    password_generated = choices.password is None and before.is_unset("FIRST_SUPERUSER_PASSWORD")

    after = before.copy()
    configure(after, choices)
    changed = changes(before, after)
    notes = warnings(changed, existed)
    if not existed:
        notes.append(".env is created from .env.example.")
    if choices.mode == "dev" and not frontend_env_path.exists():
        notes.append("frontend/.env is created from frontend/.env.example.")
    problem = logs_problem(after)
    if problem is None and current_ship_logs(after):
        ca_file = after.get("LOG_SHIP_CA_FILE")
        if ca_file and not (certs_dir / ca_file).is_file():
            notes.append(f"put {ca_file} into deploy/vector/certs before starting.")
        if after.get("LOG_SHIP_SINK") == "clickhouse":
            notes.append("make the table first: deploy/vector/clickhouse.sql.")
    describe(choices, after, changed, notes)
    if problem is not None:
        print(red(problem) + " Nothing was written.")
        return 2

    if interactive and not ask_confirm("write it"):
        print("Nothing was written.")
        return 1
    write(env_path, after.render())
    if choices.mode == "dev" and not frontend_env_path.exists():
        write(frontend_env_path, FRONTEND_ENV_EXAMPLE_PATH.read_text(encoding="utf-8"))
    # Shown on a terminal only, so a log of an unattended run never holds it.
    next_steps(
        choices,
        after,
        password_shown=password_generated and sys.stdout.isatty(),
        logs_stopped=current_ship_logs(before) and not current_ship_logs(after),
    )
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (KeyboardInterrupt, EOFError):
        print()
        print("Nothing was written.")
        sys.exit(1)
