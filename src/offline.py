"""Build a standalone dashboard using only public aggregates."""
from pathlib import Path
import json

ROOT = Path(__file__).resolve().parents[1]


def render():
    page = (ROOT / "app/overview.html").read_text(encoding="utf-8")
    for key, name in [("__DATA__", "conversion"), ("__QUALITY__", "data_quality")]:
        payload = json.loads((ROOT / f"reports/{name}.json").read_text(encoding="utf-8"))
        page = page.replace(key, json.dumps(payload, ensure_ascii=False).replace("<", "\\u003c"))
    return page


if __name__ == "__main__":
    (ROOT / "reports/overview.html").write_text(render(), encoding="utf-8")
