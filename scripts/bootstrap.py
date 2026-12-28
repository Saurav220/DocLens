"""Generate local settings without overwriting an existing configuration."""

import secrets
from pathlib import Path


def bootstrap(root: Path) -> None:
    template = (root / ".env.example").read_text(encoding="utf-8")
    value = template.replace("POSTGRES_PASSWORD=\n", f"POSTGRES_PASSWORD={secrets.token_hex(24)}\n")
    value = value.replace("APP_DB_PASSWORD=\n", f"APP_DB_PASSWORD={secrets.token_hex(24)}\n")
    try:
        with (root / ".env").open("x", encoding="utf-8") as output:
            output.write(value)
    except FileExistsError:
        if "APP_DB_PASSWORD=" in template and "APP_DB_PASSWORD=" not in (root / ".env").read_text():
            with (root / ".env").open("a", encoding="utf-8") as output:
                output.write(f"\nAPP_DB_PASSWORD={secrets.token_hex(24)}\n")
            print("Added application role password without changing existing settings.")
        else:
            print("Keeping existing .env")
    else:
        print("Created .env with a generated local database password.")


if __name__ == "__main__":
    bootstrap(Path(__file__).resolve().parents[1])
