"""Check discovery, tracing, drafting and review, then publish the reader report."""
import argparse
from hashlib import sha256
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import sys

# Allow `python -I` and any working directory: render.py sits next to this script.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from render import ACTIVATION, fields, members, strings, unique_keys, validate, write_report


LOCAL_PATH = re.compile(r"(?:\b[A-Za-z]:[\\/]|\\\\[\w.-]+\\|/(?:home|Users|mnt)/)[^\s]+")
SOURCE_FILE = re.compile(
    r"[\w.-]+\.(?:pyi?|[cm]?jsx?|[cm]?tsx?|vue|svelte|cs|csproj|cpp|cc|hpp|rs|go|java|kts?|scala|swift"
    r"|rb|php|dart|exs?)(?![a-zA-Z0-9_.-])",
    re.IGNORECASE,
)
# Library names such as Node.js or Vue.js are product names, not repository files.
PRODUCT_NAME = re.compile(r"[A-Z][A-Za-z0-9]*\.js")
# Files a user runs or edits by name, not implementation paths.
USER_FILES = {"setup.py", "manage.py", "conftest.py", "noxfile.py", "fabfile.py"}
USER_FILE = re.compile(r"[\w-]+\.config\.[\w]+", re.IGNORECASE)
# Keys whose values are validated route or ID references rather than prose.
REFERENCE_KEYS = {"routes", "alternative_result"}
HANGUL = re.compile(r"[가-힣]")
REVIEW_MODES = ("fresh-context", "same-context")
REVIEW_FIXERS = ("writer", "reviewer", "copyeditor", "coordinator")
REVIEW_CHECKS = ("result-coverage", "architecture-path", "literal-values")
VERDICTS = ("confirmed", "conditional", "contradicted", "unverified")
TABLE_RESULT_LIMIT = 60


def source_token(text, *, commands=False):
    """Return the first local path or implementation filename in reader text."""
    match = LOCAL_PATH.search(text)
    if match:
        return match[0]
    if commands:
        return None
    for match in SOURCE_FILE.finditer(text):
        token = match[0]
        if not (PRODUCT_NAME.fullmatch(token) or token.lower() in USER_FILES or USER_FILE.fullmatch(token)):
            return token
    return None


def check_public_text(value, at="model", *, commands=False):
    if isinstance(value, dict):
        for key, item in value.items():
            if key in REFERENCE_KEYS:
                continue
            check_public_text(item, f"{at}.{key}", commands=commands or key == "usage")
    elif isinstance(value, list):
        for index, item in enumerate(value):
            check_public_text(item, f"{at}[{index}]", commands=commands)
    elif isinstance(value, str):
        token = source_token(value, commands=commands)
        if token:
            raise ValueError(f"{at}: {token!r} looks like a local path or implementation filename. "
                             "Describe the part by its role, or remove it")


def check_korean(model):
    texts = [("model.summary", model["summary"])]
    for index, case in enumerate(model["scenarios"]):
        texts += [(f"model.scenarios[{index}].{key}", case[key]) for key in ("title", "description")]
    for index, flow in enumerate(model["flows"]):
        texts += [(f"model.flows[{index}].{key}", flow[key]) for key in ("title", "table_result")]
        texts += [(f"model.flows[{index}].routes[{n}].outcome", route["outcome"])
                  for n, route in enumerate(flow["routes"])]
    for at, text in texts:
        if not HANGUL.search(text):
            raise ValueError(f"{at}: write reader-facing text in Korean")


def read(path):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique_keys)
    except UnicodeDecodeError as exc:
        raise ValueError(f"{path.name}: not UTF-8 ({exc.reason}). Save the file as UTF-8; a PowerShell "
                         "redirect may have written UTF-16") from None
    except json.JSONDecodeError as exc:
        raise ValueError(f"{path.name}: invalid JSON at line {exc.lineno}, column {exc.colno}: {exc.msg}") from None
    except ValueError as exc:
        raise ValueError(f"{path.name}: {exc}") from None


def rows(obj, key, at, allow_empty=False):
    values = obj[key]
    if not isinstance(values, list) or (not values and not allow_empty):
        raise ValueError(f"{at}.{key}: expected a list" + ("" if allow_empty else " with entries"))
    for index, value in enumerate(values):
        if not isinstance(value, dict):
            raise ValueError(f"{at}.{key}[{index}]: expected an object")
        yield value, f"{at}.{key}[{index}]"


# --- Step 2: inventory -------------------------------------------------------------------------

def heading_key(text):
    return " ".join(re.sub(r"[`*_]", "", text).strip().strip("#").split()).casefold()


def guide_headings(path):
    """Section headings below the title of a Markdown or reStructuredText guide."""
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    if path.suffix.lower() == ".rst":
        marks = []
        for line, under in zip(lines, lines[1:]):
            mark = under[:1]
            if (line.strip() and mark and mark in "=-~^\"'" and set(under.strip()) == {mark}
                    and len(under.strip()) >= len(line.strip())):
                marks.append((mark, line.strip()))
        title = marks[0][0] if marks else None
        return [text for mark, text in marks[1:] if mark != title or text != marks[0][1]]
    found, fence, previous = [], None, ""
    for line in lines:
        stripped = line.strip()
        if stripped.startswith(("```", "~~~")):
            fence = None if fence and stripped.startswith(fence) else (fence or stripped[:3])
            previous = ""
            continue
        if fence:
            continue
        match = re.match(r"(#{1,3})\s+(.+?)\s*#*\s*$", line)
        if match:
            found.append((len(match[1]), match[2]))
        elif (re.fullmatch(r"=+|-+", stripped) and len(stripped) >= 3 and previous.strip()
              and not previous.lstrip().startswith(("-", "*", "|", ">"))):
            found.append((1 if stripped[0] == "=" else 2, previous.strip()))
        previous = line
    # The first top-level heading is the title; further top-level headings are sections.
    if found and found[0][0] == 1:
        found = found[1:]
    return [text for _, text in found]


def check_start(row, loc):
    fields(row, ("id", "action", "mode"), loc)
    strings(row, ("action", "mode"), loc)
    if row["mode"] not in ACTIVATION:
        raise ValueError(f"{loc}.mode: {row['mode']!r} is not one of {', '.join(ACTIVATION)}")


def inventory(data, base):
    """Check inventory.json and return ({start: mode}, [(file, heading count)])."""
    fields(data, ("starts", "guide_files", "guide"), "inventory", ("no_guide",))
    for row, loc in members(data, "starts", "inventory"):
        check_start(row, loc)
    starts = {row["id"]: row["mode"] for row in data["starts"]}
    headings = set()
    for row, loc in rows(data, "guide", "inventory", allow_empty=True):
        kinds = {"start", "option_of", "reason"} & set(row)
        if len(kinds) != 1:
            raise ValueError(f"{loc}: give the documented use and exactly one of start (it runs this use), "
                             "option_of (a documented option of that start) or reason (why it is not a use)")
        fields(row, ("use",), loc, ("start", "option_of", "reason", "heading"))
        strings(row, ("use", *kinds, *(("heading",) if "heading" in row else ())), loc)
        for key in ("start", "option_of"):
            if key in row and row[key] not in starts:
                raise ValueError(f"{loc}.{key}: {row[key]!r} is not an inventory start; use one of "
                                 f"{', '.join(starts)}")
        if "heading" in row:
            headings.add(heading_key(row["heading"]))
    files = data["guide_files"]
    if not isinstance(files, list) or not all(isinstance(name, str) and name.strip() for name in files):
        raise ValueError("inventory.guide_files: expected a list of guide file paths")
    if not files:
        if not isinstance(data.get("no_guide"), str) or not data["no_guide"].strip():
            raise ValueError("inventory.guide_files is empty: list the README or guide you read, or explain in "
                             "no_guide why the project has none")
    elif not data["guide"]:
        raise ValueError("inventory.guide: add one row per documented use in the guide files")
    counts = []
    for name in files:
        path = Path(name) if Path(name).is_absolute() else base / name
        if not path.is_file():
            raise ValueError(f"inventory.guide_files: {name} not found")
        sections = guide_headings(path)
        missing = [text for text in sections if heading_key(text) not in headings]
        if missing:
            raise ValueError(f"{path.name} sections without a guide row: {'; '.join(missing)}. Add "
                             '{"heading": ..., "use": ..., and start, option_of or reason} for each')
        counts.append((path.name, len(sections)))
    return starts, counts


# --- Step 3: audit -----------------------------------------------------------------------------

def check_documentation(audit, required):
    for row, loc in rows(audit, "documentation", "audit", allow_empty=not required):
        if "finding" not in row:
            raise ValueError(f"{loc}.finding: say in plain words what the source does, including any limit the claim "
                             "leaves out; for unverified, why it could not be checked")
        fields(row, ("claim", "verdict", "finding"), loc)
        strings(row, ("claim", "verdict", "finding"), loc)
        if row["verdict"] not in VERDICTS:
            raise ValueError(f"{loc}.verdict: expected {', '.join(VERDICTS)}")


def check_audit(first, audit, base, flow_ids=None):
    starts, _ = inventory(first, base)
    fields(audit, ("discovered", "documentation", "checks", "records"), "audit")
    check_documentation(audit, required=bool(first["guide_files"]))
    for row, loc in members(audit, "discovered", "audit", allow_empty=True):
        check_start(row, loc)
        if row["id"] in starts:
            raise ValueError(f"{loc}: {row['id']!r} is already in the inventory")
        starts[row["id"]] = row["mode"]
    checked = set()
    for row, loc in members(audit, "checks", "audit"):
        fields(row, ("id", "result", "starts"), loc, ("report",))
        strings(row, ("result",), loc)
        refs = row["starts"]
        if not isinstance(refs, list) or not refs or not all(isinstance(s, str) and s in starts for s in refs):
            raise ValueError(f"{loc}.starts: list the start IDs this result traces back to, from: {', '.join(starts)}")
        checked.update(refs)
    unchecked = sorted({row["id"] for row in audit["discovered"]} - checked)
    if unchecked:
        raise ValueError(f"Discovered starts without a result: {', '.join(unchecked)}. Add each ID to the starts "
                         "of a checks[] row")
    mapped = set()
    modes = {}
    handled = set()
    for row, loc in members(audit, "records", "audit"):
        fields(row, ("id", "state", "flows", "finding"), loc, ("adoption", "case_reason"))
        strings(row, ("finding", "state", *(("case_reason",) if "case_reason" in row else ())), loc)
        notes = row.get("adoption", [])
        if not isinstance(notes, list) or not all(isinstance(note, str) and note.strip() for note in notes):
            raise ValueError(f"{loc}.adoption: expected a list of checklist notes")
        refs = row["flows"]
        if not isinstance(refs, list) or not all(isinstance(ref, str) and ref.strip() for ref in refs):
            raise ValueError(f"{loc}.flows: expected a list of flow IDs")
        unknown = [ref for ref in refs if flow_ids is not None and ref not in flow_ids]
        if unknown:
            raise ValueError(f"{loc}.flows: {unknown} are not model flow IDs. Rename the audit flow or the model flow "
                             "so both files use the same ID.")
        if row["state"] not in ("traced", "merged", "unresolved"):
            raise ValueError(f"{loc}.state: expected traced, merged or unresolved")
        if row["state"] != "unresolved":
            if not refs:
                raise ValueError(f"{loc}: traced and merged records require a public flow")
            if row["id"] not in checked:
                raise ValueError(f"{loc}: no result for {row['id']!r}. Add it to the starts of a checks[] row")
        mapped.update(refs)
        handled.add(row["id"])
        if row["id"] in starts:
            for ref in refs:
                modes.setdefault(ref, set()).add(starts[row["id"]])
    if handled != set(starts):
        raise ValueError(f"Unprocessed starts: {sorted(set(starts) - handled)}; unknown records: "
                         f"{sorted(handled - set(starts))}. Write one records[] row per start")
    return set(starts), mapped, modes


# --- Steps 4-5: cases and draft ----------------------------------------------------------------

def check_result_coverage(audit, model, documented=()):
    expected = {(case["id"], route) for case in model["scenarios"]
                for route in (case["routes"][-1], case.get("alternative_result")) if route}
    reaches = {row["id"]: row["flows"] for row in audit["records"] if row["state"] != "unresolved"}
    covered = {}
    in_case = set()
    for row, at in members(audit, "checks", "audit"):
        report = row.get("report")
        loc = f"{at}.report"
        if report is None:
            raise ValueError(f"{loc}: map every check to a case result {{case, route}} or give a {{reason}}")
        if isinstance(report, dict) and "reason" in report:
            fields(report, ("reason",), loc)
            strings(report, ("reason",), loc)
            continue
        fields(report, ("case", "route"), loc)
        strings(report, ("case", "route"), loc)
        pair = (report["case"], report["route"])
        if pair not in expected:
            raise ValueError(f"{loc}: {pair[0]} ({pair[1]}) is not a case result. Use a case's last route or "
                             "alternative_result, or a reason for an earlier step")
        flow = report["route"].split(".")[0]
        stray = [start for start in row["starts"] if flow not in reaches.get(start, [])]
        if stray:
            raise ValueError(f"{loc}: starts {', '.join(stray)} do not reach flow {flow!r} in their audit records. "
                             "Move them to the check for their own result")
        if pair in covered:
            raise ValueError(f"Checks {covered[pair]} and {row['id']} both report {pair[0]} ({pair[1]}). If they are "
                             "the same result, merge them into one check listing both starts; otherwise give the "
                             "second its own case or the case's alternative_result")
        covered[pair] = row["id"]
        in_case.update(row["starts"])
    if set(covered) != expected:
        missing = [f"{case} ({route})" for case, route in sorted(expected - set(covered))]
        raise ValueError(f"Use cases without a result-side check: {', '.join(missing)}")
    reasons = {row["id"] for row in audit["records"] if row.get("case_reason")}
    hidden = sorted(set(documented) - in_case - reasons)
    if hidden:
        raise ValueError(f"Documented starts without a case: {', '.join(hidden)}. Show each as a case or a case's "
                         "alternative_result. Only if its result is the same as an existing case, add case_reason "
                         "to its audit record naming that case")
    return in_case


def check_options(first, audit, model):
    reaches = {row["id"]: set(row["flows"]) for row in audit["records"]}
    listed = {}
    for flow in model["flows"]:
        for option in flow.get("options", []):
            listed.setdefault(heading_key(option["guide"]), set()).add(flow["id"])
    missing = []
    for row in first["guide"]:
        if "option_of" in row:
            name = row.get("heading", row["use"])
            if not listed.get(heading_key(name), set()) & reaches.get(row["option_of"], set()):
                missing.append(f"{name} (option of {row['option_of']})")
    if missing:
        raise ValueError(f"Documented options missing from the model: {'; '.join(missing)}. Add "
                         '{"guide": <the guide row heading, or its use>, "text": <what it changes>} to options of a '
                         "flow that start reaches")


def check_table_results(model):
    long = [flow["id"] for flow in model["flows"] if len(flow["table_result"]) > TABLE_RESULT_LIMIT]
    if long:
        raise ValueError(f"table_result over {TABLE_RESULT_LIMIT} characters for {', '.join(long)}: "
                         "name the main result and leave conditions to the appendix")


def check_model(model):
    validate(model)
    check_table_results(model)
    check_korean(model)
    check_public_text(model)


def reconcile(first, audit, model, base):
    check_model(model)
    flow_ids = {flow["id"] for flow in model["flows"]}
    start_ids, mapped, modes = check_audit(first, audit, base, flow_ids)
    if flow_ids - mapped:
        raise ValueError(f"Flows absent from trace: {sorted(flow_ids - mapped)}. List each model flow in the "
                         "audit record of a start that reaches it.")
    for flow in model["flows"]:
        if set(flow["activation"]) != modes[flow["id"]]:
            expected = ", ".join(sorted(modes[flow["id"]]))
            raise ValueError(f"Flow {flow['id']}: activation must match its traced starts ({expected})")
    documented = [row["start"] for row in first["guide"] if "start" in row]
    in_case = check_result_coverage(audit, model, documented)
    bare = sorted(row["id"] for row in audit["records"] if row["id"] in in_case and not row.get("adoption"))
    if bare:
        raise ValueError(f"Case starts without adoption notes: {', '.join(bare)}. Fill the adoption checklist "
                         "(references/trace.md) in each record")
    check_options(first, audit, model)
    print(f"{len(start_ids)} starts, {len(audit['checks'])} reverse checks, {len(mapped)} flows, "
          f"{sum(row['state'] == 'unresolved' for row in audit['records'])} unresolved")


# --- Step 6: review ----------------------------------------------------------------------------

def check_review(review, model_bytes, model, audit):
    fields(review, ("source_review_mode", "model_sha256", "overview", "handoff", "cases", "checks"), "review",
           ("recheck_mode",))
    if review["source_review_mode"] not in REVIEW_MODES:
        raise ValueError(f"review.source_review_mode: expected {' or '.join(REVIEW_MODES)}")
    if review["model_sha256"] != sha256(model_bytes).hexdigest():
        raise ValueError("Review does not match this model. Recheck every claim changed since the review, then set "
                         "model_sha256 to the SHA-256 of the final model.json bytes")

    pending = []
    resolved = []

    def status(row, loc):
        if row["status"] not in ("covered", "needs-change", "resolved"):
            raise ValueError(f"{loc}.status: expected covered, needs-change or resolved")
        if row["status"] == "needs-change":
            pending.append(row["id"])
        if row["status"] == "resolved":
            strings(row, ("resolution",), loc)
            if row.get("fixed_by") not in REVIEW_FIXERS:
                raise ValueError(f"{loc}.fixed_by: expected {', '.join(REVIEW_FIXERS)}")
            resolved.append(row["id"])
        elif "resolution" in row or "fixed_by" in row:
            raise ValueError(f"{loc}: resolution and fixed_by belong to a resolved finding")
        notes = row.get("corrections", [])
        if not isinstance(notes, list) or not all(isinstance(note, str) and note.strip() for note in notes):
            raise ValueError(f"{loc}.corrections: expected a list of separate corrections")

    check_ids = set()
    for row, loc in members(review, "checks", "review"):
        fields(row, ("id", "finding", "status"), loc, ("resolution", "fixed_by", "corrections"))
        strings(row, ("finding",), loc)
        check_ids.add(row["id"])
        status(row, loc)
    required = set(REVIEW_CHECKS)
    if any(row.get("case_reason") for row in audit["records"]):
        required.add("case-reasons")
    missing = sorted(required - check_ids)
    if missing:
        raise ValueError(f"Missing review checks: {', '.join(missing)}. See references/review.md for what each records")
    scenarios = {case["id"]: case for case in model["scenarios"]}
    reviewed = set()
    for row, loc in members(review, "cases", "review"):
        fields(row, ("id", "result", "adoption", "status"), loc, ("resolution", "fixed_by", "corrections"))
        strings(row, ("result", "adoption"), loc)
        status(row, loc)
        reviewed.add(row["id"])
    if reviewed != scenarios.keys():
        raise ValueError(f"Case review coverage mismatch. Missing: {sorted(scenarios.keys() - reviewed)}. "
                         f"Unknown: {sorted(reviewed - scenarios.keys())}.")
    if review["overview"] != list(scenarios):
        raise ValueError(f"review.overview: list the case IDs in report order: {', '.join(scenarios)}")
    handoff = review["handoff"]
    fields(handoff, ("case", "finding"), "review.handoff")
    strings(handoff, ("finding",), "review.handoff")
    target = handoff["case"]
    if target is not None and (not isinstance(target, str) or target not in scenarios):
        raise ValueError("review.handoff.case: expected a reviewed case ID or null")
    if (target is not None) != ("work_handoff" in model):
        raise ValueError("review.handoff.case: name the role diagram's case when the model has work_handoff, "
                         "otherwise null")
    if pending:
        raise ValueError(f"Review needs correction: {', '.join(pending)}")
    recheck = review.get("recheck_mode")
    if resolved and recheck not in REVIEW_MODES:
        raise ValueError(f"Resolved findings {', '.join(resolved)} need recheck_mode: fresh-context or same-context")
    if not resolved and recheck is not None:
        raise ValueError("No finding is resolved, so remove recheck_mode from review.json")


# --- Step 8: proofreading aid ------------------------------------------------------------------

class VisibleText(HTMLParser):
    BLOCKS = {"h1", "h2", "h3", "h4", "p", "li", "tr", "figcaption", "dt", "dd", "code", "div"}

    def __init__(self):
        super().__init__()
        self.lines, self.current, self.skip, self.done = [], [], 0, False

    def flush(self):
        text = " ".join("".join(self.current).split())
        if text:
            self.lines.append(text)
        self.current = []

    def handle_starttag(self, tag, attrs):
        if self.done:
            return
        if tag == "details" and ("class", "report-appendix") in attrs:
            self.flush()
            self.done = True
        elif tag in ("script", "style", "title"):
            self.skip += 1
        elif tag in self.BLOCKS:
            self.flush()
        elif tag in ("td", "th"):
            self.current.append(" | ")
        else:
            self.current.append(" ")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "title") and self.skip:
            self.skip -= 1
        elif not self.done and tag in self.BLOCKS:
            self.flush()

    def handle_data(self, data):
        if not self.done and not self.skip:
            self.current.append(data)


def visible_text(html):
    parser = VisibleText()
    parser.feed(html)
    parser.flush()
    return "\n".join(parser.lines)


# --- Progress and slices for small contexts ----------------------------------------------------

def _ids(data, key):
    values = data.get(key, []) if isinstance(data, dict) else []
    return [row["id"] for row in values if isinstance(row, dict) and isinstance(row.get("id"), str)]


def progress(first, audit=None):
    """Summarize unfinished work without failing on a partial file."""
    lines = []
    starts = _ids(first, "starts")
    guide = [row for row in first.get("guide", []) if isinstance(row, dict)]
    kinds = {kind: sum(kind in row for row in guide) for kind in ("start", "option_of", "reason")}
    lines.append(f"inventory: {len(starts)} starts; guide rows {len(guide)} "
                 f"(start {kinds['start']}, option_of {kinds['option_of']}, reason {kinds['reason']})")
    if audit is None:
        return lines
    discovered = _ids(audit, "discovered")
    every = starts + discovered
    records = {row["id"]: row for row in audit.get("records", []) if isinstance(row, dict) and "id" in row}
    checks = [row for row in audit.get("checks", []) if isinstance(row, dict)]
    checked = {start for row in checks for start in row.get("starts", []) if isinstance(start, str)}
    lines.append(f"audit: {len(records)}/{len(every)} starts have records ({len(discovered)} discovered); "
                 f"{len(checks)} checks; {len(audit.get('documentation', []))} documentation rows")
    todo = [start for start in every if start not in records]
    if todo:
        lines.append(f"next: trace and write records for {', '.join(todo)}")
    unchecked = [start for start in every if start in records and records[start].get("state") != "unresolved"
                 and start not in checked]
    if unchecked:
        lines.append(f"next: add result-side checks for {', '.join(unchecked)}")
    unmapped = [row.get("id", "?") for row in checks if "report" not in row]
    if unmapped:
        lines.append(f"next: add report to checks {', '.join(unmapped)} (step 4)")
    if not (todo or unchecked or unmapped):
        lines.append("next: run the audit check")
    return lines


def case_slice(model, case_id, audit=None):
    """Return one case with the flows, components and audit rows it relies on."""
    cases = {case.get("id"): case for case in model.get("scenarios", [])}
    if case_id not in cases:
        raise ValueError(f"No case {case_id!r}; cases: {', '.join(map(str, cases))}")
    case = cases[case_id]
    refs = [*case.get("routes", []), case.get("alternative_result"), *case.get("preparation", {}).get("routes", [])]
    flow_ids = list(dict.fromkeys(ref.split(".")[0] for ref in refs if isinstance(ref, str)))
    result = {
        "case": case,
        "group": next((group.get("id") for group in model.get("use_case_groups", [])
                       if case_id in group.get("cases", [])), None),
        "flows": [flow for flow in model.get("flows", []) if flow.get("id") in flow_ids],
    }
    arch = model.get("architecture", {})
    if arch.get("primary", {}).get("case") == case_id:
        result["primary_path"] = next((path for path in arch.get("paths", [])
                                       if path.get("id") == arch["primary"].get("path")), None)
    if audit is not None:
        checks = [row for row in audit.get("checks", []) if isinstance(row, dict)
                  and isinstance(row.get("report"), dict) and row["report"].get("case") == case_id]
        starts = {start for row in checks for start in row.get("starts", [])}
        result["checks"] = checks
        result["records"] = [row for row in audit.get("records", []) if row.get("id") in starts
                             or set(row.get("flows", [])) & set(flow_ids)]
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    first = sub.add_parser("inventory", help="step 2: check the list of starts and the guide map")
    first.add_argument("inventory", type=Path)
    traced = sub.add_parser("audit", help="step 3: check that every start is traced")
    traced.add_argument("inventory", type=Path)
    traced.add_argument("audit", type=Path)
    draft = sub.add_parser("check-model", help="step 5: validate model.json")
    draft.add_argument("model", type=Path)
    joined = sub.add_parser("reconcile", help="step 5: check model.json against the inventory and audit")
    for name in ("inventory", "audit", "model"):
        joined.add_argument(name, type=Path)
    finish = sub.add_parser("publish", help="step 8: check everything and write the HTML")
    for name in ("inventory", "audit", "model", "output"):
        finish.add_argument(name, type=Path)
    finish.add_argument("--review", type=Path, required=True, help="the reviewer's review.json")
    text = sub.add_parser("text", help="print the visible report text in reading order, without the appendix")
    text.add_argument("html", type=Path)
    status = sub.add_parser("status", help="summarize what is still missing in a partial inventory and audit")
    status.add_argument("inventory", type=Path)
    status.add_argument("audit", type=Path, nargs="?")
    show = sub.add_parser("show", help="print one case with its flows and audit rows")
    show.add_argument("model", type=Path)
    show.add_argument("--case", required=True)
    show.add_argument("--audit", type=Path)
    for command in (draft, joined, finish):
        # Accepted for older instructions; the reader checks always apply.
        command.add_argument("--require-reader", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    try:
        if args.command in ("status", "show"):
            sys.stdout.reconfigure(encoding="utf-8")
        if args.command == "status":
            audit = read(args.audit) if args.audit and args.audit.exists() else None
            print(chr(10).join(progress(read(args.inventory), audit)))
            return
        if args.command == "show":
            audit = read(args.audit) if args.audit else None
            print(json.dumps(case_slice(read(args.model), args.case, audit), ensure_ascii=False, indent=1))
            return
        if args.command == "text":
            sys.stdout.reconfigure(encoding="utf-8")
            print(visible_text(args.html.read_text(encoding="utf-8")))
            return
        if args.command == "check-model":
            check_model(read(args.model))
            print("Report model is valid")
            return
        base = args.inventory.resolve().parent
        first = read(args.inventory)
        if args.command == "inventory":
            starts, counts = inventory(first, base)
            for name, count in counts:
                print(f"{name}: {count} section headings matched to guide rows")
            print(f"{len(starts)} starts ready to trace")
            return
        if args.command == "audit":
            start_ids, _, _ = check_audit(first, read(args.audit), base)
            print(f"{len(start_ids)} starts accounted for")
            return
        if args.command == "reconcile":
            reconcile(first, read(args.audit), read(args.model), base)
            print("Ready for source review")
            return
        inputs = (args.inventory, args.audit, args.model, args.review)
        if any(path.resolve() == args.output.resolve() for path in inputs):
            raise ValueError("Use a separate .html destination")
        pass1 = args.review.resolve().parent / "review-pass1.md"
        if not pass1.is_file() or not pass1.read_text(encoding="utf-8-sig").strip():
            raise ValueError(f"Missing {pass1.name} next to {args.review.name}: the reviewer saves the source-first "
                             "pass there before comparing the draft")
        model_bytes = args.model.read_bytes()
        model = read(args.model)
        audit = read(args.audit)
        reconcile(first, audit, model, base)
        review = read(args.review)
        check_review(review, model_bytes, model, audit)
        write_report(model, args.output)
        if review["source_review_mode"] == "same-context":
            print("Note: the source review ran in the writer's context (same-context)")
        print(args.output)
    except (ValueError, OSError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
