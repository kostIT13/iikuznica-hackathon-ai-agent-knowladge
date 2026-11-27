from __future__ import annotations

import json
import secrets
from pathlib import Path

SECRET_NAMES = (
    "LANGFUSE_DB_PASSWORD",
    "LANGFUSE_SALT",
    "LANGFUSE_ENCRYPTION_KEY",
    "LANGFUSE_NEXTAUTH_SECRET",
    "LANGFUSE_CLICKHOUSE_PASSWORD",
    "LANGFUSE_REDIS_PASSWORD",
    "LANGFUSE_MINIO_PASSWORD",
    "GRAFANA_ADMIN_PASSWORD",
    "LANGFUSE_INIT_USER_PASSWORD",
)
LOCAL_DEFAULTS = {
    "LANGFUSE_BASE_URL": "http://127.0.0.1:3001",
    "LANGFUSE_MINIO_USER": "langfuse",
    "LANGFUSE_PUBLIC_KEY": "",
    "LANGFUSE_SECRET_KEY": "",
    "LANGFUSE_INIT_PROJECT_PUBLIC_KEY": "",
    "LANGFUSE_INIT_PROJECT_SECRET_KEY": "",
    "LANGFUSE_INIT_USER_EMAIL": "admin@local.ai-kuznica.test",
    "LANGFUSE_INIT_USER_NAME": "Local Admin",
}


def ensure_local_secrets(env_path: Path) -> int:
    if not env_path.exists():
        raise FileNotFoundError(
            f"{env_path} is missing. Copy .env.example to .env first."
        )

    lines = env_path.read_text(encoding="utf-8").splitlines()
    indexes = {
        line.split("=", maxsplit=1)[0]: index
        for index, line in enumerate(lines)
        if "=" in line and not line.lstrip().startswith("#")
    }
    generated = 0
    for name in SECRET_NAMES:
        index = indexes.get(name)
        if index is None:
            lines.append(f"{name}={secrets.token_hex(32)}")
            generated += 1
        elif not lines[index].split("=", maxsplit=1)[1].strip():
            lines[index] = f"{name}={secrets.token_hex(32)}"
            generated += 1

    aliases = (
        ("LANGFUSE_PUBLIC_KEY", "LANGFUSE_INIT_PROJECT_PUBLIC_KEY", "pk-lf-"),
        ("LANGFUSE_SECRET_KEY", "LANGFUSE_INIT_PROJECT_SECRET_KEY", "sk-lf-"),
    )
    for runtime_name, init_name, prefix in aliases:
        runtime_value = _value(lines, indexes, runtime_name)
        init_value = _value(lines, indexes, init_name)
        value = runtime_value or init_value or f"{prefix}{secrets.token_hex(32)}"
        for name in (runtime_name, init_name):
            generated += _set_value(lines, indexes, name, value)

    for name, default in LOCAL_DEFAULTS.items():
        if name in {"LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY"}:
            continue
        if name in {
            "LANGFUSE_INIT_PROJECT_PUBLIC_KEY",
            "LANGFUSE_INIT_PROJECT_SECRET_KEY",
        }:
            continue
        if not default:
            continue
        index = indexes.get(name)
        if index is None:
            lines.append(f"{name}={_format_env_value(default)}")
            generated += 1
        elif not lines[index].split("=", maxsplit=1)[1].strip():
            lines[index] = f"{name}={_format_env_value(default)}"
            generated += 1

    env_path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    return generated


def main() -> None:
    env_path = Path(__file__).resolve().parents[1] / ".env"
    generated = ensure_local_secrets(env_path)
    if generated:
        print(f"Generated {generated} local secrets in ignored .env.")
    else:
        print("Local observability secrets already exist; no values were changed.")
    print("Local Langfuse admin and project keys are stored in ignored .env.")


def _value(lines: list[str], indexes: dict[str, int], name: str) -> str:
    index = indexes.get(name)
    return lines[index].split("=", maxsplit=1)[1].strip() if index is not None else ""


def _set_value(lines: list[str], indexes: dict[str, int], name: str, value: str) -> int:
    formatted = _format_env_value(value)
    index = indexes.get(name)
    if index is None:
        lines.append(f"{name}={formatted}")
        indexes[name] = len(lines) - 1
        return 1
    if not lines[index].split("=", maxsplit=1)[1].strip():
        lines[index] = f"{name}={formatted}"
        return 1
    return 0


def _format_env_value(value: str) -> str:
    return (
        json.dumps(value) if any(character.isspace() for character in value) else value
    )


if __name__ == "__main__":
    main()
