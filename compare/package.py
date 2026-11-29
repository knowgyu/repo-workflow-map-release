"""Package the standalone comparison page with local v5 report data."""
import argparse
from base64 import b64encode
from html import escape
import json
from pathlib import Path
import re
import sys
from tempfile import NamedTemporaryFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from render import unique_keys, validate
from trace import check_public_text

REPORT_DATA = re.compile(r'<script id="workflow-model" type="application/json">(.*?)</script>', re.S | re.I)
EMPTY_SAMPLE = '<script id="comparison-reports" type="application/json">[]</script>'


def load_report(path):
    payload = REPORT_DATA.search(path.read_text(encoding="utf-8-sig"))
    if not payload:
        raise ValueError(f"{path.name}: no workflow report data")
    model = json.loads(payload[1], object_pairs_hook=unique_keys)
    validate(model)
    if model["version"] != 5:
        raise ValueError(f"{path.name}: expected version 5")
    check_public_text(model)
    return {"model": model, "file": path.name}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("reports", type=Path, nargs="+")
    parser.add_argument("--label", help="label the imported dataset on the page")
    args = parser.parse_args()
    template = ROOT / "compare" / "comparison.html"
    temporary = None
    try:
        if args.output.suffix.lower() != ".html" or args.output.resolve() in {
            path.resolve() for path in (template, *args.reports)
        }:
            raise ValueError("Choose a new .html destination")
        payload = json.dumps([load_report(path) for path in args.reports], ensure_ascii=False, separators=(",", ":"))
        payload = payload.replace("<", r"\u003c")
        page = template.read_text(encoding="utf-8")
        if page.count(EMPTY_SAMPLE) != 1:
            raise ValueError("Comparison template must contain one empty sample")
        page = page.replace(EMPTY_SAMPLE, EMPTY_SAMPLE.replace("[]", payload))
        if args.label:
            page = page.replace('<p id="dataset-label"></p>', f'<p id="dataset-label">{escape(args.label)}</p>')
        fonts = ROOT / "assets" / "fonts"
        font = b64encode((fonts / "PretendardVariable.woff2").read_bytes()).decode("ascii")
        style = ("@font-face{font-family:Pretendard;font-weight:45 920;font-display:swap;"
                 f"src:url(data:font/woff2;base64,{font}) format('woff2');" + "}")
        license_text = (fonts / "OFL.txt").read_text(encoding="utf-8")
        page = page.replace('<style id="report-font"></style>',
                            f'<!-- {license_text} -->\n<style id="report-font">{style}</style>')
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(mode="w", encoding="utf-8", suffix=".tmp",
                                dir=args.output.parent, delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(page)
        temporary.replace(args.output)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"{exc}\n")
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    print(args.output)


if __name__ == "__main__":
    main()
