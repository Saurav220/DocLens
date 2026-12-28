"""Export or check the stable, environment-independent development contract."""

import argparse
import json
import os
from pathlib import Path


def export(*, check: bool = False) -> None:
    os.environ["PRODUCTION"] = "false"
    from apps.api.main import app

    target = Path("docs/openapi.json")
    spec = json.dumps(app.openapi(), indent=2, sort_keys=True) + "\n"
    if check:
        if not target.is_file() or target.read_text(encoding="utf8") != spec:
            raise SystemExit("API contract changed. Run uv run python -m scripts.openapi")
    else:
        target.write_text(spec, encoding="utf8", newline="\n")
    print("Verified", len(app.openapi()["paths"]), "paths")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    export(check=parser.parse_args().check)
