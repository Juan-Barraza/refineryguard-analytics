"""Export or check the private Analytics OpenAPI contract."""

import argparse
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
OPENAPI_PATH = ROOT / "contracts" / "analytics.openapi.yaml"


def render_openapi() -> str:
    try:
        import yaml
    except ImportError as error:
        raise SystemExit("PyYAML is required to export or check the Analytics OpenAPI contract.") from error

    from app.main import app

    return yaml.safe_dump(app.openapi(), allow_unicode=True, sort_keys=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="fail if the committed OpenAPI differs")
    args = parser.parse_args()
    rendered = render_openapi()
    if args.check:
        if not OPENAPI_PATH.is_file() or OPENAPI_PATH.read_text(encoding="utf-8") != rendered:
            print("OpenAPI is missing or stale. Run python scripts/export_openapi.py.", file=sys.stderr)
            return 1
    else:
        OPENAPI_PATH.parent.mkdir(parents=True, exist_ok=True)
        OPENAPI_PATH.write_text(rendered, encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    raise SystemExit(main())
