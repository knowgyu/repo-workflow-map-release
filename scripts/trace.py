"""Check discovery and reconciliation before publishing a workflow map."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

from render import ACTIVATION, fields, members, strings, unique_keys, validate, write_report


SOURCE_LOCATION = re.compile(
    r"(?:\b[A-Za-z]:[\\/]|\\\\[\w.-]+\\|/(?:home|Users|mnt)/)[^\s]+"
    r"|[\w.-]+\.(?:pyi?|[cm]?jsx?|[cm]?tsx?|vue|svelte|cs|csproj|cpp|cc|hpp|rs|go|java|kts?|scala|swift"
    r"|rb|php|dart|exs?)(?![a-zA-Z0-9_.-])",
    re.IGNORECASE,
)
# Library names such as Node.js or Vue.js are product names, not repository files.
PRODUCT_NAME = re.compile(r"[A-Z][A-Za-z0-9]*\.js")
# Conventional files a user runs or edits by name, not implementation paths.
USER_FILES = {"setup.py", "manage.py", "conftest.py", "noxfile.py"}
REVIEW_MODES = ("fresh-context", "same-context")
REVIEW_FIXERS = ("writer", "reviewer", "copyeditor", "coordinator")


def mentions_source_location(text):
    return any(not PRODUCT_NAME.fullmatch(match[0]) and match[0].lower() not in USER_FILES
               for match in SOURCE_LOCATION.finditer(text))


def check_public_text(value):
    if isinstance(value, dict):
        for key, item in value.items():
            # These string lists were validated as route addresses, not prose.
            if key in ("routes", "highlights") and isinstance(item, list) and all(isinstance(ref, str) for ref in item):
                continue
            check_public_text(item)
    elif isinstance(value, list):
        for item in value:
            check_public_text(item)
    elif isinstance(value, str) and mentions_source_location(value):
        raise ValueError("Public text contains a local path or implementation filename: " + value)


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique_keys)


def check_review(review, model_bytes, model, *, require_cases=False, require_overview=False):
    case_review = require_cases or require_overview or (isinstance(review, dict) and "cases" in review)
    if case_review:
        fields(review, ("model_sha256", "overview", "handoff", "cases", "checks"), "review",
               ("source_review_mode", "recheck_mode"))
        if model.get("layout") == "reader" and review.get("source_review_mode") not in REVIEW_MODES:
            raise ValueError("Record source_review_mode as fresh-context or same-context")
    else:
        fields(review, ("model_sha256", "checks"), "review", ("recheck_mode",))
    if review["model_sha256"] != sha256(model_bytes).hexdigest():
        raise ValueError("Review does not match this model")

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
    for row, loc in members(review, "checks", "review", allow_empty=case_review):
        fields(row, ("id", "finding", "status"), loc, ("resolution", "fixed_by", "corrections"))
        strings(row, ("finding",), loc)
        check_ids.add(row["id"])
        status(row, loc)
    if require_overview:
        missing = {"result-coverage", "architecture-path"} - check_ids
        if missing:
            raise ValueError(f"Missing overview review findings: {sorted(missing)}")
    if case_review:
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

        overview = [case["id"] for case in scenarios.values() if not case.get("appendix_only")]
        if review["overview"] != overview:
            raise ValueError(f"Reviewed overview does not match the report: {', '.join(overview)}")

        handoff = review["handoff"]
        fields(handoff, ("case", "finding"), "review.handoff")
        strings(handoff, ("finding",), "review.handoff")
        target = handoff["case"]
        if target is not None and (not isinstance(target, str) or target not in scenarios):
            raise ValueError("review.handoff.case: expected a reviewed case ID or null")
        if (target is not None) != ("work_handoff" in model):
            raise ValueError("Reviewed handoff does not match the report diagram")
    if pending:
        raise ValueError(f"Review needs correction: {', '.join(pending)}")
    recheck = review.get("recheck_mode")
    if resolved and recheck not in REVIEW_MODES:
        raise ValueError(f"Resolved findings {', '.join(resolved)} need recheck_mode: fresh-context or same-context")
    if not resolved and recheck is not None:
        raise ValueError("recheck_mode records how resolved findings were checked; no finding is resolved")


VERDICTS = ("confirmed", "contradicted", "unverified")


def inventory(data, require_mode=False, require_guide=False, base=None):
    fields(data, ("starts", "guide") if require_guide else ("starts",), "inventory",
           ("guide_files",) if require_guide else ("guide", "guide_files"))
    for row, loc in members(data, "starts", "inventory"):
        check_start(row, loc, require_mode)
    starts = {row["id"]: row.get("mode") for row in data["starts"]}
    if "guide" in data:
        check_guide(data, starts, base if require_guide else None)
    return starts


def rows(obj, key, at, allow_empty=False):
    values = obj[key]
    if not isinstance(values, list) or (not values and not allow_empty):
        raise ValueError(f"{at}.{key}: expected a list" + ("" if allow_empty else " with entries"))
    for index, value in enumerate(values):
        if not isinstance(value, dict):
            raise ValueError(f"{at}.{key}[{index}]: expected an object")
        yield value, f"{at}.{key}[{index}]"


def heading_key(text):
    return " ".join(re.sub(r"[`*_]", "", text).strip().strip("#").split()).casefold()


def guide_headings(path):
    """Section headings below the title of a Markdown or reStructuredText guide."""
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    found, fence = [], None
    if path.suffix.lower() == ".rst":
        marks = []
        for line, under in zip(lines, lines[1:]):
            mark = under[:1]
            if line.strip() and mark in "=-~^\"'" and mark and set(under.strip()) == {mark} and len(under.strip()) >= len(line.strip()):
                marks.append((mark, line.strip()))
        title = marks[0][0] if marks else None
        return [text for mark, text in marks[1:] if mark != title or text != marks[0][1]]
    for line in lines:
        stripped = line.strip()
        if stripped.startswith(("```", "~~~")):
            fence = None if fence and stripped.startswith(fence) else (fence or stripped[:3])
            continue
        match = None if fence else re.match(r"(#{2,3})\s+(.+?)\s*#*\s*$", line)
        if match:
            found.append(match[2])
    return found


def check_guide(data, starts, base=None):
    headings = set()
    for row, loc in rows(data, "guide", "inventory"):
        if len({"start", "reason"} & set(row)) != 1:
            raise ValueError(f"{loc}: give the documented use and either the start that runs it or a reason")
        fields(row, ("use",), loc, ("start", "reason", "heading"))
        strings(row, ("use",) + tuple(key for key in ("start", "reason", "heading") if key in row), loc)
        if "start" in row and row["start"] not in starts:
            raise ValueError(f"{loc}.start: {row['start']!r} is not an inventory start. Add a start for this use "
                             "or give a reason")
        if "heading" in row:
            headings.add(heading_key(row["heading"]))
    if base is None:
        return
    files = data.get("guide_files", [])
    if not isinstance(files, list) or not all(isinstance(name, str) and name.strip() for name in files):
        raise ValueError("inventory.guide_files: expected a list of guide file paths")
    for name in files:
        path = Path(name) if Path(name).is_absolute() else base / name
        if not path.is_file():
            raise ValueError(f"inventory.guide_files: {name} not found")
        missing = [text for text in guide_headings(path) if heading_key(text) not in headings]
        if missing:
            raise ValueError(f"{path.name} sections without a guide row: {'; '.join(missing)}. Add "
                             '{"heading": ..., "use": ..., "start" or "reason"} for each')


def check_documentation(audit):
    for row, loc in rows(audit, "documentation", "audit", allow_empty=True):
        if "finding" not in row:
            raise ValueError(f"{loc}.finding: say in plain words what the source does, including any limit the claim "
                             "leaves out; for unverified, why it could not be checked")
        fields(row, ("claim", "verdict", "finding"), loc)
        strings(row, ("claim", "verdict", "finding"), loc)
        if row["verdict"] not in VERDICTS:
            raise ValueError(f"{loc}.verdict: expected {', '.join(VERDICTS)}")


def check_start(row, loc, require_mode):
    required = ("id", "action", "mode") if require_mode else ("id", "action")
    fields(row, required, loc, () if require_mode else ("mode",))
    strings(row, ("action",), loc)
    if "mode" in row:
        strings(row, ("mode",), loc)
        if row["mode"] not in ACTIVATION:
            raise ValueError(f"{loc}.mode: unknown activation mode")


def check_audit(first, audit, require_mode, flow_ids=None, require_guide=False, base=None):
    starts = inventory(first, require_mode, require_guide, base)
    required = ("discovered", "checks", "records")
    fields(audit, required + ("documentation",) if require_guide else required, "audit",
           () if require_guide else ("documentation",))
    if "documentation" in audit:
        check_documentation(audit)
    for row, loc in members(audit, "discovered", "audit", allow_empty=True):
        check_start(row, loc, require_mode)
        if row["id"] in starts:
            raise ValueError(f"{loc}: discovery already in inventory")
        starts[row["id"]] = row.get("mode")
    start_ids = set(starts)
    checked = set()
    for row, loc in members(audit, "checks", "audit"):
        fields(row, ("id", "result", "starts"), loc, ("report",))
        strings(row, ("result",), loc)
        refs = row["starts"]
        if not isinstance(refs, list) or not refs or not all(isinstance(s, str) and s in start_ids for s in refs):
            raise ValueError(f"{loc}: reference the starts traced back from this result")
        checked.update(refs)
    discovered_ids = {row["id"] for row in audit["discovered"]}
    if discovered_ids - checked:
        raise ValueError(f"Missing reverse check for {sorted(discovered_ids - checked)}")
    mapped = set()
    modes = {}
    handled = set()
    for row, loc in members(audit, "records", "audit"):
        fields(row, ("id", "state", "flows", "finding"), loc, ("adoption", "case_reason"))
        if "case_reason" in row:
            strings(row, ("case_reason",), loc)
        strings(row, ("finding", "state"), loc)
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
            raise ValueError(f"{loc}: expected traced, merged or unresolved")
        if row["state"] != "unresolved":
            if not refs:
                raise ValueError(f"{loc}: traced and merged records require a public flow")
            if row["id"] not in checked:
                raise ValueError(f"{loc}: missing result-side check for {row['id']}")
        mapped.update(refs)
        handled.add(row["id"])
        if require_mode and row["id"] in starts:
            for ref in refs:
                modes.setdefault(ref, set()).add(starts[row["id"]])
    if handled != start_ids:
        raise ValueError(f"Unprocessed starts: {sorted(start_ids - handled)}; unknown records: {sorted(handled - start_ids)}")
    return start_ids, mapped, modes


def check_result_coverage(audit, model, documented=()):
    expected = {(case["id"], route) for case in model["scenarios"]
                for route in (case["routes"][-1], case.get("alternative_result")) if route}
    starts = {row["id"]: row["flows"] for row in audit["records"] if row["state"] != "unresolved"}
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
        flow = report["route"].split(".")[0]
        if pair not in expected or not any(flow in starts.get(start, []) for start in row["starts"]):
            raise ValueError(f"{loc}: reference a case result traced from this check's starts (the case's last "
                             "route or alternative_result); use a reason for an earlier step")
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
        raise ValueError(f"Documented starts without a case: {', '.join(hidden)}. Show each in a case result, or add "
                         "case_reason to its audit record saying why the reader does not need it as a case")


TABLE_RESULT_LIMIT = 60


def check_table_results(model):
    missing = [flow["id"] for flow in model["flows"] if "table_result" not in flow]
    if missing:
        raise ValueError(f"Missing table_result for {', '.join(missing)}: give one line of what the reader gets; "
                         "the appendix keeps every route and constraint")
    long = [flow["id"] for flow in model["flows"] if len(flow["table_result"]) > TABLE_RESULT_LIMIT]
    if long:
        raise ValueError(f"table_result over {TABLE_RESULT_LIMIT} characters for {', '.join(long)}: "
                         "name the main result and leave conditions to the appendix")


def check_model(model, *, require_adoption=False, require_overview=False, require_table=False, require_opening=False, require_reader=False):
    validate(model)
    if require_reader and model.get("layout") != "reader":
        raise ValueError("Expected layout: reader")
    if require_reader:
        check_table_results(model)
    if require_opening and not model.get("opening"):
        raise ValueError("Missing opening diagram: supply opening rows referencing visible cases")
    require_table = require_table or require_opening
    require_overview = require_overview or require_table or require_reader
    if require_table and (not all(case.get("process") for case in model.get("scenarios", []))
                          or "map" in model.get("architecture", {})):
        raise ValueError("Table reports require a process for each case and architecture paths without a coordinate map")
    if model["version"] < 2:
        raise ValueError("Publishing requires version 2–5")
    if require_overview and "use_case_groups" not in model:
        raise ValueError("Publishing requires a grouped use-case overview and a representative architecture path")
    if require_adoption or require_overview:
        if model["version"] < 5:
            raise ValueError("Case adoption facts require model version 5")
        missing = [scenario["id"] for scenario in model["scenarios"] if "adoption" not in scenario]
        if missing:
            raise ValueError(f"Missing adoption facts for {', '.join(missing)}")
    check_public_text(model)


def reconcile(first, audit, model, *, require_adoption=False, require_overview=False, require_table=False, require_opening=False, require_reader=False):
    check_model(model, require_adoption=require_adoption, require_overview=require_overview, require_table=require_table,
                require_opening=require_opening, require_reader=require_reader)
    require_mode = model["version"] >= 3
    flow_ids = {flow["id"] for flow in model["flows"]}
    start_ids, mapped, modes = check_audit(first, audit, require_mode, flow_ids)
    if flow_ids - mapped:
        raise ValueError(f"Flows absent from trace: {sorted(flow_ids - mapped)}. List each model flow in the "
                         "audit record of a start that reaches it.")
    if require_mode:
        for flow in model["flows"]:
            if set(flow["activation"]) != modes[flow["id"]]:
                expected = ", ".join(sorted(modes[flow["id"]]))
                raise ValueError(f"Flow {flow['id']}: activation must match its traced starts ({expected})")
    if "use_case_groups" in model:
        documented = [row["start"] for row in first.get("guide", []) if isinstance(row, dict) and "start" in row]
        check_result_coverage(audit, model, documented)
    print(f"{len(start_ids)} starts, {len(audit['checks'])} reverse checks, {len(mapped)} flows, "
          f"{sum(row['state'] == 'unresolved' for row in audit['records'])} unresolved")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    first = sub.add_parser("inventory", help="check a newly collected list of starts")
    first.add_argument("inventory", type=Path)
    traced = sub.add_parser("audit", help="check start coverage before drafting the report")
    traced.add_argument("inventory", type=Path)
    traced.add_argument("audit", type=Path)
    draft = sub.add_parser("check-model", help="validate a report draft without writing HTML")
    draft.add_argument("model", type=Path)
    joined = sub.add_parser("reconcile", help="check the draft against inventory and audit before review")
    for name in ("inventory", "audit", "model"):
        joined.add_argument(name, type=Path)
    finish = sub.add_parser("publish", help="reconcile and render the public HTML")
    for name in ("inventory", "audit", "model", "output"):
        finish.add_argument(name, type=Path)
    finish.add_argument("--review", type=Path, help="verify the private review of this model")
    finish.add_argument("--require-adoption", action="store_true", help="require adoption facts for every case")
    finish.add_argument("--require-case-review", action="store_true", help="require a complete case review")
    finish.add_argument("--require-overview", action="store_true", help="require a grouped, coverage-checked overview")
    for command in (draft, joined, finish):
        command.add_argument("--require-reader", action="store_true", help="require reader cases, the complete feature list and component connections")
        command.add_argument("--require-opening", action="store_true", help="require a grounded opening diagram and table report")
        command.add_argument("--require-table", action="store_true", help="require the input/process/output table and horizontal system paths")
    args = parser.parse_args()
    try:
        if args.command == "check-model":
            model = read(args.model)
            check_model(model, require_overview=True, require_table=args.require_table,
                        require_opening=args.require_opening, require_reader=args.require_reader)
            print("Report model is valid")
            return
        starts = read(args.inventory)
        if args.command == "inventory":
            print(f"{len(inventory(starts, require_guide=True, base=args.inventory.resolve().parent))} starts ready to trace")
            return
        if args.command == "audit":
            start_ids, _, _ = check_audit(starts, read(args.audit), require_mode=True, require_guide=True,
                                          base=args.inventory.resolve().parent)
            print(f"{len(start_ids)} starts accounted for")
            return
        if args.command == "reconcile":
            reconcile(starts, read(args.audit), read(args.model), require_overview=True, require_table=args.require_table,
                      require_opening=args.require_opening, require_reader=args.require_reader)
            print("Ready for source review")
            return
        if args.require_case_review and not args.review:
            raise ValueError("Case review requires --review")
        if (args.require_reader or args.require_opening or args.require_table or args.require_overview) and not args.review:
            raise ValueError("Overview publication requires --review")
        inputs = (args.inventory, args.audit, args.model, args.review)
        if any(path and path.resolve() == args.output.resolve() for path in inputs):
            raise ValueError("Use a separate .html destination")
        model_bytes = args.model.read_bytes()
        model = json.loads(model_bytes.decode("utf-8-sig"), object_pairs_hook=unique_keys)
        reconcile(starts, read(args.audit), model, require_adoption=args.require_adoption,
                  require_overview=args.require_overview, require_table=args.require_table,
                        require_opening=args.require_opening, require_reader=args.require_reader)
        if args.review:
            check_review(read(args.review), model_bytes, model, require_cases=args.require_case_review,
                         require_overview=args.require_overview or "use_case_groups" in model)
        write_report(model, args.output)
        print(args.output)
    except (ValueError, OSError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
