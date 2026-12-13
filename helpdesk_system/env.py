"""Zero-dependency .env loader for local development.

Environment variables already present in the shell or deployment environment
always take precedence over values read from the .env file unless override=True.
"""

from pathlib import Path
import os


def _parse_value(raw: str) -> str:
    value = raw.strip()
    if not value:
        return ""

    if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
        quote = value[0]
        inner = value[1:-1]
        if quote == '"':
            return (
                inner.replace(r"\\", "\\")
                .replace(r'\"', '"')
                .replace(r"\n", "\n")
                .replace(r"\r", "\r")
                .replace(r"\t", "\t")
            )
        return inner

    # Strip inline comments only when `#` is preceded by whitespace so unquoted
    # values like `abc#123` remain intact.
    for index, char in enumerate(value):
        if char == "#" and index > 0 and value[index - 1].isspace():
            return value[:index].rstrip()
    return value


def parse_dotenv(text: str) -> dict[str, str]:
    parsed: dict[str, str] = {}
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export ") and len(line) > 7:
            line = line[7:].lstrip()
        key, sep, raw_value = line.partition("=")
        if not sep:
            continue
        key = key.strip()
        if not key or any(ch.isspace() for ch in key):
            continue
        parsed[key] = _parse_value(raw_value)
    return parsed


def load_dotenv(env_path: str | Path, *, override: bool = False) -> dict[str, str]:
    path = Path(env_path)
    if not path.is_file():
        return {}
    # utf-8-sig transparently strips UTF-8 BOM written by Windows editors/PowerShell.
    parsed = parse_dotenv(path.read_text(encoding="utf-8-sig"))
    applied: dict[str, str] = {}
    for key, value in parsed.items():
        if override or key not in os.environ:
            os.environ[key] = value
            applied[key] = value
    return applied


def env_bool(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


def env_list(name: str) -> list[str]:
    raw = os.environ.get(name, "")
    return [item.strip() for item in raw.split(",") if item.strip()]

