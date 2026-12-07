"""Validate a workflow model and render one offline, source-free HTML report."""
import argparse
from html import escape
import json
from pathlib import Path
import re
from tempfile import NamedTemporaryFile

STATUS = {"implemented": "구현 확인", "documented": "문서에 기재", "unverified": "이후 동작 미확인"}
ACTIVATION = {
    "manual": "수동 실행", "startup": "시작 시", "event": "이벤트 수신",
    "scheduled": "예약 실행", "internal": "다른 작업에서 호출",
}
DATABASE_PRODUCTS = re.compile(r"\b(?:SQLite|PostgreSQL|Postgres|MongoDB|Qdrant)\b", re.IGNORECASE)
MAP_NODE_WIDTH, MAP_NODE_HEIGHT, MAP_GAP = 176, 68, 6


def fields(obj, required, at, optional=()):
    if not isinstance(obj, dict):
        raise ValueError(f"{at}: expected an object")
    missing = set(required) - obj.keys()
    extra = obj.keys() - set(required) - set(optional)
    if missing or extra:
        raise ValueError(f"{at}: missing {sorted(missing)}, unknown {sorted(extra)}")


def strings(obj, keys, at):
    for key in keys:
        value = obj[key]
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{at}.{key}: expected nonempty text")


def members(obj, key, at, allow_empty=False):
    values = obj[key]
    if not isinstance(values, list) or (not values and not allow_empty):
        raise ValueError(f"{at}.{key}: expected a list" + ("" if allow_empty else " with entries"))
    seen = set()
    for index, value in enumerate(values):
        loc = f"{at}.{key}[{index}]"
        slug = value.get("id") if isinstance(value, dict) else None
        if not isinstance(slug, str) or not re.fullmatch(r"[a-z][a-z0-9-]*", slug):
            raise ValueError(f"{loc}.id: expected [a-z][a-z0-9-]*, got {slug!r}")
        if slug in seen:
            raise ValueError(f"{loc}.id: repeated id {slug!r}")
        seen.add(slug)
        yield value, loc


def check_steps(obj, at):
    for step, loc in members(obj, "steps", at, allow_empty=True):
        fields(step, ("id", "text"), loc)
        strings(step, ("text",), loc)


def validate(model):
    if not isinstance(model, dict) or type(model.get("version")) is not int or model["version"] not in (1, 2, 3, 4, 5):
        raise ValueError("Expected model version 1–5")
    version = model["version"]
    grouped = version >= 3
    required = ("version", "project", "summary", "flows")
    if version >= 2:
        required += ("architecture", "groups") if grouped else ("architecture",)
        if version >= 4:
            required += ("scenarios",)
        fields(model, required, "model", ("use_case_basis", "work_handoff", "use_case_groups", "opening", "layout") if version >= 5 else ())
        validate_architecture(model["architecture"], grouped, overview="use_case_groups" in model)
    else:
        fields(model, required, "model", ("example",))
    strings(model, ("project", "summary"), "model")
    if "use_case_basis" in model:
        strings(model, ("use_case_basis",), "model")
    if "work_handoff" in model:
        validate_work_handoff(model["work_handoff"])
    for flow, at in members(model, "flows", "model"):
        required = ("id", "title", "trigger", "input", "steps", "routes")
        fields(flow, required + ("activation",) if grouped else required,
               at, ("detail", "constraints", "table_result") if grouped else ("detail",))
        if grouped:
            references(flow["activation"], ACTIVATION, f"{at}.activation")
        if "constraints" in flow:
            constraints = flow["constraints"]
            if not isinstance(constraints, list) or not constraints or not all(
                isinstance(item, str) and item.strip() for item in constraints
            ):
                raise ValueError(f"{at}.constraints: expected nonempty text entries")
        strings(flow, ("title", "trigger", "input"), at)
        if "detail" in flow:
            strings(flow, ("detail",), at)
        if "table_result" in flow:
            strings(flow, ("table_result",), at)
        check_steps(flow, at)
        for route, loc in members(flow, "routes", at):
            fields(route, ("id", "when", "steps", "outcome", "status"), loc,
                   ("unverified_completion",) if version >= 5 else ())
            strings(route, ("when", "outcome", "status"), loc)
            if route["status"] not in STATUS:
                raise ValueError(f"{loc}.status: unknown outcome status")
            if "unverified_completion" in route:
                strings(route, ("unverified_completion",), loc)
                if route["status"] == "unverified":
                    raise ValueError(f"{loc}.unverified_completion: requires a traced or documented result")
            check_steps(route, loc)
    if grouped:
        validate_groups(model)
    if version >= 4:
        validate_scenarios(model)
    if "use_case_groups" in model:
        validate_use_case_groups(model)
    if "layout" in model:
        if model["layout"] != "reader" or "use_case_groups" not in model:
            raise ValueError("layout: reader requires grouped cases")
        if "opening" in model or "map" in model["architecture"]:
            raise ValueError("layout: reader uses the abstract and component connections")
        for case in model["scenarios"]:
            if not case.get("description"):
                raise ValueError(f"scenario {case['id']}: supply a reader-facing description")
        if "connections" not in model["architecture"]:
            raise ValueError("layout: supply architecture.connections for the reader diagram")
    if "opening" in model:
        validate_opening(model)
    if "example" in model:
        example = model["example"]
        fields(example, ("request", "flow", "route", "sources"), "example")
        strings(example, ("request", "flow", "route"), "example")
        flows = {flow["id"]: flow for flow in model["flows"]}
        selected = flows.get(example["flow"])
        if not selected or not any(route["id"] == example["route"] and route["status"] == "implemented"
                                   for route in selected["routes"]):
            raise ValueError("example: select a confirmed route in an existing flow")
        for source, at in members(example, "sources", "example"):
            fields(source, ("id", "label"), at)
            strings(source, ("label",), at)
            if source["id"] not in flows or source["id"] == selected["id"]:
                raise ValueError(f"{at}: expected a distinct source flow")


def validate_opening(model):
    groups = model.get("use_case_groups")
    if not isinstance(groups, list) or not groups:
        raise ValueError("opening: expected visible use-case groups")
    if not isinstance(model["opening"], list) or len(model["opening"]) > 3:
        raise ValueError("opening: select one to three visible cases")
    visible = {cid for group in groups for cid in group["cases"]}
    for row, at in members(model, "opening", "model"):
        fields(row, ("id", "input", "action", "result"), at, ("visual",))
        strings(row, ("input", "action", "result"), at)
        if row["id"] not in visible:
            raise ValueError(f"{at}.id: select a visible case")
        if "visual" in row and row["visual"] != "timeline":
            raise ValueError(f"{at}.visual: expected timeline")


def render_opening(rows):
    if not rows:
        return ""
    lanes = []
    for row in rows:
        timeline = row.get("visual") == "timeline"
        stages = []
        for key, label in (("input", "시작 자료"), ("action", "처리"), ("result", "결과")):
            icon = f'<span class="opening-mark mark-{key}" aria-hidden="true"><i></i><i></i><i></i></span>' if timeline else ""
            stages.append(f'<li>{icon}<small>{label}</small><strong>{escape(row[key])}</strong></li>')
        lanes.append('<ol class="opening-lane">' + "".join(stages) + '</ol>')
    return '<figure class="opening-figure" aria-label="프로젝트 소개 도식">' + "".join(lanes) + '</figure>'


def validate_work_handoff(handoff):
    at = "work_handoff"
    fields(handoff, ("title", "stages"), at)
    strings(handoff, ("title",), at)
    stages = handoff["stages"]
    if not isinstance(stages, list) or len(stages) < 2 or not all(isinstance(stage, dict) for stage in stages):
        raise ValueError(f"{at}.stages: expected at least two stages")

    def check_action(action, loc):
        fields(action, ("actor", "action"), loc, ("kind",))
        strings(action, ("actor", "action"), loc)
        if "kind" in action and action["kind"] not in ("person", "tool"):
            raise ValueError(f"{loc}.kind: expected person or tool")

    def check_actions(actions, loc, minimum):
        if not isinstance(actions, list) or len(actions) < minimum:
            raise ValueError(f"{loc}: expected at least {minimum} actions")
        for index, action in enumerate(actions):
            check_action(action, f"{loc}[{index}]")

    for index, stage in enumerate(stages):
        loc = f"{at}.stages[{index}]"
        if "branches" in stage:
            fields(stage, ("branches",), loc)
            branches = stage["branches"]
            if not isinstance(branches, list) or len(branches) < 2:
                raise ValueError(f"{loc}.branches: expected at least two branches")
            conditions = set()
            for branch_index, branch in enumerate(branches):
                branch_loc = f"{loc}.branches[{branch_index}]"
                fields(branch, ("when", "steps"), branch_loc)
                strings(branch, ("when",), branch_loc)
                condition = branch["when"].strip()
                if condition in conditions:
                    raise ValueError(f"{branch_loc}.when: repeated condition")
                conditions.add(condition)
                check_actions(branch["steps"], f"{branch_loc}.steps", 1)
        elif "parallel" in stage:
            fields(stage, ("parallel",), loc)
            check_actions(stage["parallel"], f"{loc}.parallel", 2)
        else:
            check_action(stage, loc)


def references(values, valid, at):
    if (not isinstance(values, list) or not values
            or not all(isinstance(item, str) and item in valid for item in values)
            or len(values) != len(set(values))):
        raise ValueError(f"{at}: expected distinct references to existing values")


def route_index(model):
    return {f'{flow["id"]}.{route["id"]}': route
            for flow in model["flows"] for route in flow["routes"]}


def validate_case_visual(visual, at):
    required = {"sample": ("lines",), "comparison": ("before", "after"),
                "sequence": ("steps",), "branches": ("choices",)}
    kind = visual.get("kind") if isinstance(visual, dict) else None
    if not isinstance(kind, str) or kind not in required:
        raise ValueError(f"{at}.kind: expected sample, comparison, sequence or branches")
    fields(visual, ("kind", "caption", *required[kind]), at)
    strings(visual, ("caption",), at)
    if kind == "comparison":
        strings(visual, ("before", "after"), at)
        return
    key = required[kind][0]
    entries = visual[key]
    minimum = 1 if kind == "sample" else 2
    if not isinstance(entries, list) or len(entries) < minimum:
        raise ValueError(f"{at}.{key}: expected at least {minimum} entries")
    for index, entry in enumerate(entries):
        loc = f"{at}.{key}[{index}]"
        if kind == "branches":
            fields(entry, ("when", "result"), loc)
            strings(entry, ("when", "result"), loc)
        elif not isinstance(entry, str) or not entry.strip():
            raise ValueError(f"{loc}: expected nonempty text")


def validate_scenarios(model):
    routes = route_index(model)
    with_map = model["version"] >= 5
    optional = ("preparation", "input", "description", "process", "alternative_result", "appendix_only", "adoption", "overview_condition") if with_map else ()
    claimed_results = set()
    for index, (scenario, at) in enumerate(members(model, "scenarios", "model")):
        extras = optional + ("visual",) if model.get("layout") == "reader" else optional
        fields(scenario, ("id", "title", "steps", "routes"), at, extras)
        if "visual" in scenario:
            validate_case_visual(scenario["visual"], f"{at}.visual")
        strings(scenario, ("title",), at)
        strings(scenario, (key for key in ("input", "description", "process") if key in scenario), at)
        if "appendix_only" in scenario:
            if type(scenario["appendix_only"]) is not bool:
                raise ValueError(f"{at}.appendix_only: expected true or false")
            if index == 0 and scenario["appendix_only"]:
                raise ValueError(f"{at}.appendix_only: the first case must appear in the overview")
        if "adoption" in scenario:
            validate_adoption(scenario["adoption"], f"{at}.adoption")
        if "overview_condition" in scenario:
            condition = scenario["overview_condition"]
            conditions = scenario.get("adoption", {}).get("conditions", [])
            if type(condition) is not int or not 0 <= condition < len(conditions):
                raise ValueError(f"{at}.overview_condition: select an adoption condition by its zero-based index")
        steps = scenario["steps"]
        if not isinstance(steps, list) or not steps or not all(isinstance(step, str) and step.strip() for step in steps):
            raise ValueError(f"{at}.steps: expected nonempty text entries")
        references(scenario["routes"], routes, f"{at}.routes")
        if with_map:
            final = scenario["routes"][-1]
            results = [final]
            if "alternative_result" in scenario:
                alternate = scenario["alternative_result"]
                loc = f"{at}.alternative_result"
                references([alternate], routes, loc)
                if alternate in scenario["routes"] or alternate.split(".")[0] != final.split(".")[0]:
                    raise ValueError(f"{loc}: select a different result from the final route's flow")
                results.append(alternate)
            for result in results:
                if result in claimed_results:
                    raise ValueError(f"{at}: final route already used ({result}); group examples under one use case")
                claimed_results.add(result)
        for ref in scenario["routes"][:-1]:
            if routes[ref]["status"] != "implemented":
                raise ValueError(f"{at}.routes: stop at the unconfirmed route {ref}")
        if "preparation" in scenario:
            preparation = scenario["preparation"]
            loc = f"{at}.preparation"
            fields(preparation, ("routes", "handoff"), loc)
            strings(preparation, ("handoff",), loc)
            references(preparation["routes"], routes, f"{loc}.routes")
            for ref in preparation["routes"]:
                if (ref in scenario["routes"] or ref == scenario.get("alternative_result")
                        or routes[ref]["status"] != "implemented"):
                    raise ValueError(f"{loc}.routes: expected a separate, confirmed route ({ref})")


def validate_use_case_groups(model):
    cases = [case["id"] for case in model["scenarios"]]
    ordered = []
    for group, at in members(model, "use_case_groups", "model"):
        fields(group, ("id", "title", "cases"), at)
        strings(group, ("title",), at)
        references(group["cases"], cases, f"{at}.cases")
        ordered.extend(group["cases"])
    if any("process" in case for case in model["scenarios"]):
        if not all("process" in case for case in model["scenarios"]):
            raise ValueError("use_case_groups: include process on every case in the input/output table")
    if ordered != cases:
        raise ValueError("use_case_groups: include every case once in scenario order")
    for case in model["scenarios"]:
        if not case.get("input") or case.get("appendix_only"):
            raise ValueError(f'Case {case["id"]}: grouped reports require a visible case with a starting input')
    primary_case = model["architecture"]["primary"]["case"]
    if primary_case != cases[0]:
        raise ValueError(f"architecture.primary.case: select the first use case {cases[0]!r}, got {primary_case!r}")


def validate_adoption(adoption, at):
    fields(adoption, ("source", "conditions"), at)
    source = adoption["source"]
    loc = f"{at}.source"
    if isinstance(source, dict) and source.get("status") == "not-applicable":
        fields(source, ("status",), loc)
    else:
        validate_adoption_fact(source, loc)
    conditions = adoption["conditions"]
    if not isinstance(conditions, list):
        raise ValueError(f"{at}.conditions: expected a list")
    for index, condition in enumerate(conditions):
        validate_adoption_fact(condition, f"{at}.conditions[{index}]")


def validate_adoption_fact(fact, at):
    fields(fact, ("status", "text"), at)
    strings(fact, ("status", "text"), at)
    if fact["status"] not in STATUS:
        raise ValueError(f"{at}.status: unknown evidence status")


def validate_groups(model):
    flows = {flow["id"]: flow for flow in model["flows"]}
    covered = set()
    for group, at in members(model, "groups", "model"):
        fields(group, ("id", "title", "summary", "flows"), at, ("highlights",))
        strings(group, ("title", "summary"), at)
        references(group["flows"], flows, f"{at}.flows")
        if covered.intersection(group["flows"]):
            raise ValueError(f"{at}: each flow belongs to one group")
        covered.update(group["flows"])
        if "highlights" in group:
            routes = {
                f"{fid}.{route['id']}"
                for fid in group["flows"] for route in flows[fid]["routes"]
            }
            references(group["highlights"], routes, f"{at}.highlights")
    if covered != flows.keys():
        raise ValueError("groups: every flow needs a group")


def validate_architecture(arch, current=False, *, overview=False):
    required = ("components", "paths", "primary") if overview else ("components", "paths")
    fields(arch, required, "architecture", ("note", "map", "connections") if overview else ("note",))
    if "note" in arch:
        strings(arch, ("note",), "architecture")
    nodes = set()
    for node, at in members(arch, "components", "architecture"):
        fields(node, ("id", "name", "role"), at, ("technology", "implementation", "external") if current else ())
        strings(node, ("name", "role"), at)
        strings(node, (key for key in ("technology", "implementation") if key in node), at)
        if "external" in node and type(node["external"]) is not bool:
            raise ValueError(f"{at}.external: expected true or false")
        if not node.get("external") and current:
            label = node.get("technology", node["name"]) if "implementation" in node else node["name"]
            if (DATABASE_PRODUCTS.search(label) or DATABASE_PRODUCTS.search(node.get("technology", ""))
                    or (overview and DATABASE_PRODUCTS.search(node["name"]))):
                raise ValueError(f"{at}: use the database category in the diagram and put the product in implementation")
        nodes.add(node["id"])
    used = set()
    for path, at in members(arch, "paths", "architecture"):
        fields(path, ("id", "title", "stages"), at, ("transfers", "return", "group", "mechanism") if overview else ())
        strings(path, ("title",), at)
        stages = path["stages"]
        if not isinstance(stages, list) or not stages:
            raise ValueError(f"{at}: expected at least one component stage")
        for index, stage in enumerate(stages):
            if not isinstance(stage, list) or not stage:
                raise ValueError(f"{at}.stages[{index}]: expected a nonempty list of component IDs")
            for node_id in stage:
                if not isinstance(node_id, str) or node_id not in nodes:
                    raise ValueError(f"{at}.stages[{index}]: unknown component {node_id!r}, available: {sorted(nodes)}")
            if len(stage) != len(set(stage)):
                raise ValueError(f"{at}: repeated component in one stage")
            used.update(stage)
        strings(path, (key for key in ("group", "mechanism") if key in path), at)
        if "transfers" in path:
            transfers = path["transfers"]
            expected = len(stages) - 1
            if not isinstance(transfers, list):
                raise ValueError(f"{at}.transfers: expected a list of {expected} handoff labels")
            if len(transfers) != expected:
                raise ValueError(f"{at}.transfers: expected length {expected} for {len(stages)} stages, got {len(transfers)}")
            for index, label in enumerate(transfers):
                if not isinstance(label, str) or not label.strip():
                    raise ValueError(f"{at}.transfers[{index}]: name the material passed between these stages")
        if "return" in path:
            strings(path, ("return",), at)
    if used != nodes:
        raise ValueError("architecture: each component needs a path")
    if "connections" in arch:
        links = arch["connections"]
        if not isinstance(links, list):
            raise ValueError("architecture.connections: expected a list")
        connected = set()
        for index, link in enumerate(links):
            at = f"architecture.connections[{index}]"
            fields(link, ("from", "to", "label"), at)
            strings(link, ("from", "to", "label"), at)
            for endpoint in (link["from"], link["to"]):
                if endpoint not in nodes:
                    raise ValueError(f"{at}: unknown component {endpoint!r}")
                connected.add(endpoint)
        if len(nodes) > 1 and connected != nodes:
            raise ValueError("architecture.connections: include each mapped component")
        # The reader diagram draws connection labels, so a differing path transfer would never appear.
        labels = {}
        for link in links:
            labels.setdefault((link["from"], link["to"]), set()).add(link["label"])
        for path, at in members(arch, "paths", "architecture"):
            for index, label in enumerate(path.get("transfers", ())):
                for pair in ((origin, target) for origin in path["stages"][index] for target in path["stages"][index + 1]):
                    if pair in labels and label not in labels[pair]:
                        raise ValueError(f"{at}.transfers[{index}]: {label!r} differs from the drawn connection "
                                         f"{pair[0]} -> {pair[1]} ({', '.join(sorted(labels[pair]))}). "
                                         "Use one label that fits every path through this connection.")
    if overview:
        primary = arch["primary"]
        fields(primary, ("case", "path"), "architecture.primary")
        strings(primary, ("case", "path"), "architecture.primary")
        paths = {path["id"]: path for path in arch["paths"]}
        if primary["path"] not in paths or "transfers" not in paths[primary["path"]]:
            raise ValueError("architecture.primary.path: select a path with explicit transfers")
    if "map" in arch:
        validate_system_map(arch["map"], nodes)


def map_point(point, at):
    if not isinstance(point, list) or len(point) != 2 or not all(type(n) is int and 0 <= n <= 1100 for n in point):
        raise ValueError(f"{at}: expected two nonnegative map coordinates up to 1100")
    return tuple(point)


def map_anchor(position, side, offset, at):
    x, y = position
    w, h, gap = MAP_NODE_WIDTH, MAP_NODE_HEIGHT, MAP_GAP
    limit = h // 2 if side in ("left", "right") else w // 2
    if type(offset) is not int or abs(offset) > limit - gap:
        raise ValueError(f"{at}: port offset exceeds its node side")
    anchors = {"left": (x - gap, y + h // 2 + offset), "right": (x + w + gap, y + h // 2 + offset),
               "top": (x + w // 2 + offset, y - gap), "bottom": (x + w // 2 + offset, y + h + gap)}
    if not isinstance(side, str) or side not in anchors:
        raise ValueError(f"{at}: use left, right, top or bottom")
    return anchors[side]


def map_vertices(link, positions, at):
    points = []
    for key in ("from", "to"):
        target = link[key]
        if not isinstance(target, str) or target not in positions:
            raise ValueError(f"{at}.{key}: select a node in the map")
        points.append(map_anchor(positions[target], link[f"{key}_side"], link.get(f"{key}_offset", 0), f"{at}.{key}"))
    vias = link.get("via", [])
    if not isinstance(vias, list):
        raise ValueError(f"{at}.via: expected a list of bend coordinates")
    return [points[0], *(map_point(point, f"{at}.via") for point in vias), points[1]]


def validate_system_map(diagram, components):
    fields(diagram, ("nodes", "links"), "architecture.map")
    positions = {}
    for node, at in members(diagram, "nodes", "architecture.map"):
        fields(node, ("id", "at", "caption"), at)
        strings(node, ("caption",), at)
        if node["id"] not in components:
            raise ValueError(f"{at}.id: select an architecture component")
        x, y = map_point(node["at"], f"{at}.at")
        if any(abs(x - a) < MAP_NODE_WIDTH + MAP_GAP and abs(y - b) < MAP_NODE_HEIGHT + MAP_GAP
               for a, b in positions.values()):
            raise ValueError(f"{at}.at: nodes overlap or have insufficient clearance")
        positions[node["id"]] = (x, y)
    for link, at in members(diagram, "links", "architecture.map"):
        fields(link, ("id", "from", "to", "from_side", "to_side", "label", "label_at"), at,
               ("from_offset", "to_offset", "via", "both"))
        strings(link, ("label", "from", "to"), at)
        if link["from"] == link["to"] or type(link.get("both", False)) is not bool:
            raise ValueError(f"{at}: use different nodes and a boolean for the reverse arrow")
        map_point(link["label_at"], f"{at}.label_at")
        points = map_vertices(link, positions, at)
        for (x1, y1), (x2, y2) in zip(points, points[1:]):
            if (x1 == x2) == (y1 == y2):
                raise ValueError(f"{at}: use a nonzero vertical or horizontal segment")
            for a, b in positions.values():
                if (max(x1, x2) >= a and min(x1, x2) <= a + MAP_NODE_WIDTH
                        and max(y1, y2) >= b and min(y1, y2) <= b + MAP_NODE_HEIGHT):
                    raise ValueError(f"{at}: a connection runs through a node")


def render_system_map(diagram, components):
    positions = {node["id"]: tuple(node["at"]) for node in diagram["nodes"]}
    bounds = [(x + MAP_NODE_WIDTH, y + MAP_NODE_HEIGHT) for x, y in positions.values()]
    wires, labels, summaries = [], [], []
    for link in diagram["links"]:
        points = map_vertices(link, positions, "architecture.map")
        coords = " ".join(f"{x},{y}" for x, y in points)
        start = ' marker-start="url(#system-arrow)"' if link.get("both") else ""
        wires.append(f'<polyline points="{coords}" marker-end="url(#system-arrow)"{start}/>')
        x, y = link["label_at"]
        bounds.extend([*points, (x + 12, y)])
        labels.append(f'<text x="{x}" y="{y}">{escape(link["label"])}</text>')
        names = (components[link[key]]["name"] for key in ("from", "to"))
        summaries.append(f'{"와 ".join(names)}: {link["label"]}')
    cards = []
    for node in diagram["nodes"]:
        component = components[node["id"]]
        x, y = node["at"]
        style = " system-map-external" if component.get("external") else ""
        cards.append(f'<g class="system-map-node{style}" transform="translate({x} {y})">'
                     f'<rect width="{MAP_NODE_WIDTH}" height="{MAP_NODE_HEIGHT}" rx="8"/>'
                     f'<text x="14" y="29">{escape(component["name"])}</text>'
                     f'<text class="system-map-caption" x="14" y="51">{escape(node["caption"])}</text></g>')
    width = max(x for x, _ in bounds) + 24
    height = max(y for _, y in bounds) + 24
    description = escape(". ".join(summaries))
    return (f'<div class="system-map-frame"><svg class="system-map-svg" viewBox="0 0 {width} {height}" '
            f'role="img" aria-labelledby="system-map-title system-map-desc" xmlns="http://www.w3.org/2000/svg">'
            f'<title id="system-map-title">시스템 구성요소의 연결</title><desc id="system-map-desc">{description}</desc>'
            '<defs><marker id="system-arrow" markerWidth="9" markerHeight="10" refX="7" refY="5" '
            'orient="auto-start-reverse" markerUnits="userSpaceOnUse">'
            '<path d="M1 1L7 5 1 9" fill="none" stroke="currentColor" stroke-width="1.3"/></marker></defs>'
            f'<g class="system-map-edges">{"".join(wires)}</g>'
            f'<g class="system-map-labels">{"".join(labels)}</g>{"".join(cards)}</svg></div>')


def render_architecture(model):
    arch = model.get("architecture")
    if not arch:
        return ""
    nodes = {node["id"]: node for node in arch["components"]}
    note = f'<p class="arch-note">{escape(arch["note"])}</p>' if "note" in arch else ""
    if model.get("layout") == "reader":
        diagram = render_connections(arch, nodes)
        handoff = render_work_handoff(model["work_handoff"]) if "work_handoff" in model else ""
        return ('<section class="architecture" aria-labelledby="architecture-title">'
                f'<h2 id="architecture-title">시스템 구성</h2>{note}{diagram}{handoff}</section>')
    if "map" in arch:
        fallback = render_architecture_lanes(arch["paths"], nodes)
        return ('<section class="architecture" aria-labelledby="architecture-title">'
                '<h2 id="architecture-title">시스템 구성</h2>'
                f'{render_system_map(arch["map"], nodes)}'
                f'<div class="system-map-fallback">{fallback}</div>{note}</section>')
    if "primary" in arch:
        path = next(path for path in arch["paths"] if path["id"] == arch["primary"]["path"])
        ordered = [path, *(other for other in arch["paths"] if other is not path)]
        families = {}
        for item in ordered:
            families.setdefault(item.get("group", ""), []).append(item)
        lanes = "".join(
            f'<section class="path-family"><h3>{escape(group)}</h3>{render_architecture_lanes(items, nodes)}</section>'
            if group else render_architecture_lanes(items, nodes)
            for group, items in families.items()
        )
        handoff = render_work_handoff(model["work_handoff"]) if "work_handoff" in model else ""
        return ('<section class="architecture overview-architecture" aria-labelledby="architecture-title">'
                '<h2 id="architecture-title">시스템 구성</h2>'
                f'{note}{lanes}{handoff}</section>')
    rows = render_architecture_lanes(arch["paths"], nodes)
    implementations = render_implementations(arch["components"]) if model["version"] < 5 else ""
    impl = f'<details class="implementation"><summary>현재 구현</summary>{implementations}</details>' if implementations else ""
    return '<section class="architecture"><h2>시스템 구성</h2>' + rows + note + impl + '</section>'


def render_transfer(label):
    return (f'<span class="map-transfer"><span>{escape(label)}</span>'
            '<i aria-hidden="true"></i></span>')


def render_incoming(sources, nodes):
    return "".join(f'<div class="map-source">{render_component(nodes[link["from"]], role_name=True)}'
                   f'{render_transfer(link["label"])}</div>' for link in sources)


def render_path_block(title, diagram, path):
    notes = "".join(f'<p class="{style}">{escape(path[key])}</p>'
                    for key, style in (("return", "architecture-return"), ("mechanism", "mechanism-note"))
                    if path.get(key))
    return f'<div class="map-path"><h3>{escape(title)}</h3>{diagram}{notes}</div>'


def incoming_title(name):
    """Name what reaches a shared receiver, so the heading does not read like a feature."""
    last = name.rstrip()[-1:]
    batchim = "가" <= last <= "힣" and (ord(last) - ord("가")) % 28 not in (0, 8)
    return f'{name}{"으로" if batchim else "로"} 들어오는 자료'


def render_connections(arch, nodes):
    """A checked edge may be shared by paths. Group unplaced links by receiver."""
    links = arch["connections"]
    remaining = list(links)
    blocks = [] if links else [render_component(next(iter(nodes.values())), role_name=True)]
    drawn = set()
    paths = sorted(arch["paths"], key=lambda p: p["id"] != arch["primary"]["path"])
    for path in paths:
        stages = path["stages"]
        if len(stages) < 3 or any(len(stage) != 1 for stage in stages[1:]):
            continue
        head = stages[0]
        tail = [stage[0] for stage in stages[1:]]
        pairs = [(origin, tail[0]) for origin in head] + list(zip(tail, tail[1:]))
        if len(set(pairs)) != len(pairs):
            continue
        edges = [[link for link in links if (link["from"], link["to"]) == pair] for pair in pairs]
        if any(len(matches) != 1 for matches in edges):
            continue
        matched = [matches[0] for matches in edges]
        if not any(edge in remaining for edge in matched):
            continue
        if len(head) > 1:
            segments = [f'<div class="map-fan">{render_incoming(matched[:len(head)], nodes)}</div>',
                        f'<div class="map-target">{render_component(nodes[tail[0]], role_name=True)}</div>']
            onward = matched[len(head):]
        else:
            segments = [render_component(nodes[head[0]], role_name=True)]
            onward = matched
        for edge in onward:
            segments.extend([render_transfer(edge["label"]), render_component(nodes[edge["to"]], role_name=True)])
        remaining = [edge for edge in remaining if edge not in matched]
        diagram = f'<div class="map-chain">{"".join(segments)}</div>'
        blocks.append(render_path_block(path["title"], diagram, path))
        drawn.add(path["id"])
    incoming = {}
    for link in remaining:
        incoming.setdefault(link["to"], []).append(link)
    for target, sources in incoming.items():
        rows = render_incoming(sources, nodes)
        diagram = (f'<div class="map-group"><div>{rows}</div><div class="map-target">'
                   f'{render_component(nodes[target], role_name=True)}</div></div>')
        origins = sorted(link["from"] for link in sources)
        candidates = [path for path in paths if len(path["stages"]) == 2
                      and sorted(path["stages"][0]) == origins and path["stages"][1] == [target]]
        if len(candidates) == 1:
            path = candidates[0]
            blocks.append(render_path_block(path["title"], diagram, path))
            drawn.add(path["id"])
        else:
            blocks.append(render_path_block(incoming_title(nodes[target]["name"]), diagram, {}))
    for path in paths:
        if path["id"] not in drawn and (path.get("mechanism") or path.get("return")):
            blocks.append(render_path_block(path["title"], "", path))
    return '<div class="reader-map" aria-label="구성요소 간 자료 전달">' + "".join(blocks) + '</div>'


def render_architecture_lanes(paths, nodes):
    rows = []
    for path in paths:
        mechanism = f'<p class="path-mechanism">{escape(path["mechanism"])}</p>' if "mechanism" in path else ""
        rows.append(f'<div class="lane"><h3>{escape(path["title"])}</h3>{render_architecture_path(path, nodes)}{mechanism}</div>')
    return "".join(rows)


def render_architecture_path(path, nodes):
    transfers = path.get("transfers")
    if transfers is None:
        stages = "".join('<li>' + "".join(render_component(nodes[n]) for n in stage) + '</li>'
                         for stage in path["stages"])
        return f'<ol class="stages">{stages}</ol>'
    route = []
    for index, stage in enumerate(path["stages"]):
        if index:
            route.append(f'<span class="architecture-transfer">{escape(transfers[index - 1])}</span>')
        labels = "".join(render_component(nodes[n], role_name=True) for n in stage)
        route.append(f'<div class="architecture-stage">{labels}</div>')
    returned = f'<p class="architecture-return">{escape(path["return"])}</p>' if "return" in path else ""
    return f'<div class="architecture-route">{"".join(route)}</div>' + returned


def render_implementations(components):
    rows = "".join(
        f'<dt>{escape(node["name"])}</dt><dd>{escape(node["implementation"])}</dd>'
        for node in components if "implementation" in node
    )
    return f'<dl>{rows}</dl>' if rows else ""


def render_component(node, *, role_name=False):
    internal = not role_name and "implementation" in node and not node.get("external")
    label = node.get("technology", node["name"]) if internal else node["name"]
    style = ' class="technology"' if internal and "technology" in node else ""
    category = node.get("technology") if not role_name and not internal else None
    technology = f'<span class="technology">{escape(category)}</span>' if category else ""
    external = " component-external" if node.get("external") else ""
    return (f'<span class="component{external}"><b{style}>{escape(label)}</b>{technology}'
            f'<small>{escape(node["role"])}</small></span>')


def ordered_steps(steps, prefix):
    if not steps:
        return ""
    items = "".join(
        f'<li id="{prefix}.step.{step["id"]}">{escape(step["text"])}</li>'
        for step in steps
    )
    return f'<ol class="steps">{items}</ol>'


def render_flow(flow, grouped=False, *, appendix=False):
    root = "flow." + flow["id"]
    common = ordered_steps(flow["steps"], root)
    branches = []
    for route in flow["routes"]:
        addr = root + ".route." + route["id"]
        steps = ordered_steps(route["steps"], addr)
        branches.append(
            f'<li class="branch" id="{addr}"><strong>{escape(route["when"])}</strong>'
            f'<div>{steps}{route_result(route)}</div></li>'
        )
    detail = f'<p class="detail">{escape(flow["detail"])}</p>' if "detail" in flow else ""
    constraints = ""
    if "constraints" in flow:
        items = "".join(f"<li>{escape(item)}</li>" for item in flow["constraints"])
        constraints = f'<ul class="constraints">{items}</ul>'
    activation = " · ".join(ACTIVATION[mode] for mode in flow.get("activation", []))
    origin = f'<dt>시작 방식</dt><dd>{activation}</dd>' if activation else ""
    mechanics = f'<p>{escape(flow["input"])}</p>{common}{constraints}'
    if appendix:
        mechanics = f'<div class="mechanics"><h5>입력과 처리 순서</h5>{mechanics}</div>'
    else:
        mechanics = f'<details class="mechanics"><summary>입력과 처리 순서</summary>{mechanics}</details>'
    body = (
        f'<dl class="origin">{origin}<dt>시작 조건</dt><dd>{escape(flow["trigger"])}</dd></dl>'
        f'<figure aria-label="조건별 결과"><ul class="branches">{"".join(branches)}</ul></figure>'
        f'{detail}{mechanics}'
    )
    if grouped:
        return (f'<details class="flow" id="{root}"><summary>{escape(flow["title"])}</summary>'
                f'<div class="flow-body">{body}</div></details>')
    heading = "h4" if appendix else "h2"
    return (
        f'<section class="flow" id="{root}" aria-labelledby="{root}.title">'
        f'<{heading} id="{root}.title">{escape(flow["title"])}</{heading}>{body}</section>'
    )


def route_link(ref, label):
    fid, rid = ref.split(".")
    return f'<a href="#flow.{fid}.route.{rid}">{escape(label)}</a>'


def route_result(route, *, conditional=False, show_status=True):
    status = route["status"]
    qualification = f' <small>{STATUS[status]}</small>' if show_status and status != "implemented" else ""
    condition = f'<span class="result-condition">{escape(route["when"])}</span>' if conditional else ""
    unknown = route.get("unverified_completion")
    completion = f'<small class="unverified-completion">확인 필요 · {escape(unknown)}</small>' if unknown else ""
    return f'<p>{condition}{escape(route["outcome"])}{qualification}{completion}</p>'


def render_case_results(scenario, routes):
    result = routes[scenario["routes"][-1]]
    alternate_ref = scenario.get("alternative_result")
    if not alternate_ref:
        return route_result(result)
    alternate = routes[alternate_ref]
    status = result["status"]
    shared_status = status == alternate["status"]
    qualification = f'<small>{STATUS[status]}</small>' if shared_status and status != "implemented" else ""
    outcomes = "".join(route_result(route, conditional=True, show_status=not shared_status)
                       for route in (result, alternate))
    return f'<div class="case-results">{outcomes}{qualification}</div>'


def render_use_cases(model, routes):
    basis = model.get("use_case_basis")
    scenarios = [scenario for scenario in model["scenarios"] if not scenario.get("appendix_only")]
    if not basis:
        inputs = {flow["id"]: flow["input"] for flow in model["flows"]}
        rows = []
        for scenario in scenarios:
            first_flow = scenario["routes"][0].split(".")[0]
            entry = scenario.get("input", inputs[first_flow])
            rows.append(f'<tr><td>{escape(entry)}</td><td><strong>{escape(scenario["title"])}</strong></td>'
                        f'<td>{render_case_results(scenario, routes)}</td></tr>')
        return ('<div class="use-case-map"><table class="use-case-paths">'
                '<thead><tr><th scope="col">입력</th><th scope="col">하는 일</th><th scope="col">결과</th></tr></thead>'
                f'<tbody>{"".join(rows)}</tbody></table></div>')

    root = f'<p class="use-case-basis">{escape(basis)}</p>'
    cases = "".join(
        f'<li><strong>{escape(scenario["title"])}</strong>'
        f'{render_case_results(scenario, routes)}</li>'
        for scenario in scenarios
    )
    return f'<div class="use-case-map has-basis">{root}<ul class="use-case-list">{cases}</ul></div>'


def render_case_visual(case, routes):
    visual = case.get("visual")
    if visual is None:
        result = render_case_results(case, routes)
        return ('<figure class="case-visual"><figcaption>처리 결과</figcaption>'
                f'<div class="case-outcome">{result}</div></figure>')
    kind = visual["kind"]
    if kind == "comparison":
        content = (f'<dl class="case-comparison"><div><dt>이전</dt><dd>{escape(visual["before"])}</dd></div>'
                   f'<div><dt>이후</dt><dd>{escape(visual["after"])}</dd></div></dl>')
    elif kind == "branches":
        pairs = "".join(f'<div><dt>{escape(choice["when"])}</dt><dd>{escape(choice["result"])}</dd></div>'
                        for choice in visual["choices"])
        content = f'<dl class="case-choices">{pairs}</dl>'
    elif kind == "sequence":
        steps = "".join(f'<li>{escape(step)}</li>' for step in visual["steps"])
        content = f'<ol class="story-path">{steps}</ol>'
    else:
        lines = "".join(f'<div>{escape(line)}</div>' for line in visual["lines"])
        content = f'<div class="case-sample">{lines}</div>'
    return f'<figure class="case-visual"><figcaption>{escape(visual["caption"])}</figcaption>{content}</figure>'


def render_reader_stories(model, routes):
    cases = {case["id"]: case for case in model["scenarios"]}
    groups = model["use_case_groups"]
    parts = []
    for group in groups:
        show_group = len(groups) > 1 and len(group["cases"]) > 1
        if show_group:
            parts.append('<div class="story-family">')
            parts.append(f'<h3 class="story-group">{escape(group["title"])}</h3>')
        heading = "h4" if show_group else "h3"
        for case_id in group["cases"]:
            case = cases[case_id]
            visual = render_case_visual(case, routes)
            final = routes[case["routes"][-1]]
            qualifier = ""
            if "visual" in case and (case.get("alternative_result") or final["status"] != "implemented"
                                     or final.get("unverified_completion")):
                qualifier = f'<div class="story-qualification">{render_case_results(case, routes)}</div>'
            label = f'story-{escape(case_id)}'
            parts.append(f'<article class="reader-story" aria-labelledby="{label}"><div>'
                         f'<{heading} id="{label}">{escape(case["title"])}</{heading}>'
                         f'<p>{escape(case["description"])}</p>{qualifier}</div>{visual}</article>')
        if show_group:
            parts.append('</div>')
    return "".join(parts)


# The visible table is for people; the appendix keeps every route and constraint for AI readers.
TABLE_CONSTRAINTS = 2


def table_details(flow):
    parts = []
    if len(flow["routes"]) > 1:
        parts.append(f'결과 {len(flow["routes"])}가지')
    if flow.get("constraints"):
        parts.append(f'조건 {len(flow["constraints"])}개')
    if not parts:
        return ""
    return f'<small class="more-limits"><a href="#flow.{flow["id"]}">{"·".join(parts)} 보기</a></small>'


def legacy_feature_cells(flow):
    results = "".join(route_result(route, conditional=len(flow["routes"]) > 1) for route in flow["routes"])
    constraints = flow.get("constraints", [])
    shown = constraints if len(constraints) <= TABLE_CONSTRAINTS + 1 else constraints[:TABLE_CONSTRAINTS]
    limits = "".join(f'<small>{escape(limit)}</small>' for limit in shown)
    if len(shown) < len(constraints):
        limits += (f'<small class="more-limits"><a href="#flow.{flow["id"]}">'
                   f'조건 {len(constraints) - len(shown)}개 더 보기</a></small>')
    return f'<td>{escape(flow["input"])}{limits}</td><td>{results}</td>'


def render_feature_table(model):
    flows = {flow["id"]: flow for flow in model["flows"]}
    compact = all("table_result" in flow for flow in model["flows"])
    bodies = []
    for group in model["groups"]:
        rows = []
        for number, flow_id in enumerate(group["flows"]):
            flow = flows[flow_id]
            heading = (f'<th scope="rowgroup" rowspan="{len(group["flows"])}">{escape(group["title"])}</th>'
                       if number == 0 else "")
            cells = (f'<td><p>{escape(flow["table_result"])}</p>{table_details(flow)}</td>' if compact
                     else legacy_feature_cells(flow))
            rows.append(f'<tr>{heading}<th scope="row">{escape(flow["title"])}</th>{cells}</tr>')
        bodies.append('<tbody>' + "".join(rows) + '</tbody>')
    columns = ("구분", "기능", "결과") if compact else ("구분", "기능", "입력·조건", "결과")
    headings = "".join(f'<th scope="col">{title}</th>' for title in columns)
    css = "reader-features compact" if compact else "reader-features"
    return ('<section aria-labelledby="features-title"><h2 id="features-title">기능 목록</h2>'
            f'<table class="{css}"><thead><tr>{headings}</tr></thead>' + "".join(bodies) + '</table></section>')


def render_case_table(model, routes):
    cases = {case["id"]: case for case in model["scenarios"]}
    index = []
    bodies = []
    for group in model["use_case_groups"]:
        title = escape(group["title"])
        names = []
        rows = []
        for case_id in group["cases"]:
            case = cases[case_id]
            name = escape(case["title"])
            names.append(f"<li>{name}</li>")
            rows.append(f'<tr><th scope="row">{name}</th><td>{escape(case["input"])}</td>'
                        f'<td>{escape(case["process"])}</td><td>{render_case_results(case, routes)}</td></tr>')
        index.append(f'<section><h3>{title} <small>{len(names)}</small></h3><ul>{"".join(names)}</ul></section>')
        bodies.append(f'<tbody><tr><th colspan="4" scope="rowgroup">{title}</th></tr>{"".join(rows)}</tbody>')
    headings = "".join(f'<th scope="col">{title}</th>' for title in ("기능", "입력", "처리", "출력"))
    return (f'<div class="case-index">{"".join(index)}</div><table class="case-table" aria-label="기능별 입력과 결과">'
            f'<thead><tr>{headings}</tr></thead>{"".join(bodies)}</table>')


def render_grouped_use_cases(model, routes):
    if all("process" in case for case in model["scenarios"]):
        return render_case_table(model, routes)
    scenarios = {case["id"]: case for case in model["scenarios"]}
    groups = []
    for group in model["use_case_groups"]:
        rows = []
        for case_id in group["cases"]:
            case = scenarios[case_id]
            condition = ""
            if "overview_condition" in case:
                fact = case["adoption"]["conditions"][case["overview_condition"]]
                qualifier = f' <small>{STATUS[fact["status"]]}</small>' if fact["status"] != "implemented" else ""
                condition = f'<p class="case-condition">{escape(fact["text"])}{qualifier}</p>'
            introduction = ""
            materials = f'<dt>시작</dt><dd>{escape(case["input"])}</dd>'
            if "description" in case:
                introduction = f'<p class="case-intro">{escape(case["description"])}</p>'
                source = case.get("adoption", {}).get("source", {})
                materials = ""
                if source.get("text"):
                    status = {"documented": "문서에 기재", "unverified": "확인 필요"}.get(source["status"])
                    badge = f' <small>{escape(status)}</small>' if status else ""
                    materials = f'<dt>자료</dt><dd>{escape(source["text"])}{badge}</dd>'
            rows.append(f'<li><h4>{escape(case["title"])}</h4>{introduction}<dl>{materials}'
                        f'<dt>결과</dt><dd>{render_case_results(case, routes)}</dd></dl>{condition}</li>')
        groups.append(f'<section class="purpose-group"><h3>{escape(group["title"])}</h3>'
                      f'<ul>{"".join(rows)}</ul></section>')
    return f'<div class="purpose-map">{"".join(groups)}</div>'


def render_preparation(preparation, titles):
    activities = dict.fromkeys(titles[ref.split(".")[0]] for ref in preparation["routes"])
    rows = "".join(f'<li>{escape(title)}</li>' for title in activities)
    return (f'<div class="scenario-preparation"><h4>자료 준비</h4>'
            f'<p>{escape(preparation["handoff"])}</p><ul>{rows}</ul></div>')


def render_scenario_steps(scenario):
    steps = "".join(f'<li>{escape(step)}</li>' for step in scenario["steps"])
    return f'<ol class="scenario-steps">{steps}</ol>'


def render_adoption(adoption):
    def fact_text(fact):
        status = {"documented": "문서에 기재", "unverified": "확인 필요"}.get(fact["status"])
        qualification = f' <small>{status}</small>' if status else ""
        return escape(fact["text"]) + qualification

    source = adoption["source"]
    items = []
    if source["status"] != "not-applicable":
        items.append(f'<dt>읽는 자료</dt><dd>{fact_text(source)}</dd>')
    if adoption["conditions"]:
        conditions = "".join(f'<li>{fact_text(condition)}</li>' for condition in adoption["conditions"])
        items.append(f'<dt>사용 조건</dt><dd><ul>{conditions}</ul></dd>')
    return f'<dl class="case-adoption">{"".join(items)}</dl>' if items else ""


def render_overview(model, routes):
    if model.get("layout") == "reader":
        return ('<section aria-labelledby="cases-title"><h2 id="cases-title">주요 활용 사례</h2>'
                f'{render_reader_stories(model, routes)}</section>')
    if "use_case_groups" in model:
        return ('<section class="scenarios" aria-labelledby="scenarios-title">'
                '<h2 id="scenarios-title">유즈케이스</h2>'
                f'{render_grouped_use_cases(model, routes)}</section>')
    return ('<section class="scenarios" aria-labelledby="scenarios-title">'
            '<h2 id="scenarios-title">주요 활용 사례</h2>'
            f'{render_use_cases(model, routes)}</section>')


def render_work_handoff(handoff):
    def action_block(action):
        kind = f' role-{action["kind"]}' if "kind" in action else ""
        return (f'<span class="component{kind}"><b>{escape(action["actor"])}</b>'
                f'{escape(action["action"])}</span>')

    def action_list(actions):
        return "".join(f'<li>{action_block(action)}</li>' for action in actions)

    stages = handoff["stages"]
    if len(stages) <= 6 and all("actor" in stage for stage in stages):
        sequence = f'<ol class="stages handoff-linear" role="list">{action_list(stages)}</ol>'
    else:
        items = []
        for stage in stages:
            if "branches" in stage:
                branches = ''.join(
                    f'<li><strong>{escape(branch["when"])}</strong>'
                    f'<ol class="handoff-branch-steps">{action_list(branch["steps"])}</ol></li>'
                    for branch in stage["branches"]
                )
                block = f'<ul class="handoff-branches" role="list">{branches}</ul>'
            elif "parallel" in stage:
                block = ('<span class="handoff-parallel-label">병행 작업</span>'
                         f'<ul class="handoff-parallel" role="list">{action_list(stage["parallel"])}</ul>')
            else:
                block = action_block(stage)
            items.append(f'<li>{block}</li>')
        sequence = f'<ol class="handoff-vertical" role="list">{"".join(items)}</ol>'
    return ('<section class="work-handoff" aria-labelledby="work-handoff-title">'
            f'<h2 id="work-handoff-title">{escape(handoff["title"])}</h2>'
            f'<div class="handoff-figure">{sequence}</div></section>')


def render_appendix(model):
    flows = {flow["id"]: flow for flow in model["flows"]}
    titles = {fid: flow["title"] for fid, flow in flows.items()}
    routes = route_index(model)
    sections = []
    for scenario in model["scenarios"]:
        preparation = render_preparation(scenario["preparation"], titles) if "preparation" in scenario else ""
        steps = render_scenario_steps(scenario)
        adoption = render_adoption(scenario["adoption"]) if "adoption" in scenario else ""
        result = (f'<div class="appendix-result"><h4>결과</h4>{render_case_results(scenario, routes)}</div>'
                  if scenario.get("appendix_only") else "")
        sections.append(f'<section id="scenario.{scenario["id"]}"><h3>{escape(scenario["title"])}</h3>'
                        f'{steps}{result}{adoption}{preparation}</section>')
    implementations = render_implementations(model["architecture"]["components"])
    if implementations:
        sections.append(f'<section class="implementation"><h3>현재 구현</h3>{implementations}</section>')
    for group in model["groups"]:
        details = "".join(render_flow(flows[fid], appendix=True) for fid in group["flows"])
        sections.append(f'<section><h3>{escape(group["title"])}</h3>'
                        f'<p class="group-summary">{escape(group["summary"])}</p>{details}</section>')
    return ('<details class="report-appendix"><summary>AI용 상세 내용'
            '<small>사례별 조건과 세부 단계</small></summary>' + "".join(sections) + '</details>')


def render_scenarios(model, routes):
    titles = {flow["id"]: flow["title"] for flow in model["flows"]}
    sections = []
    for scenario in model["scenarios"]:
        refs = scenario["routes"]
        details = route_link(refs[0], "결과 상세")
        if len(refs) > 1:
            links = "".join(f'<li>{route_link(ref, titles[ref.split(".")[0]])}</li>' for ref in refs)
            details = f'<details><summary>흐름 상세</summary><ul>{links}</ul></details>'
        steps = "".join(f'<li>{escape(step)}</li>' for step in scenario["steps"])
        title = escape(scenario["title"])
        body = (f'<ol>{steps}<li class="scenario-result"><strong>결과</strong>'
                f'{route_result(routes[refs[-1]])}</li></ol>{details}')
        attrs = f'class="scenario" id="scenario.{scenario["id"]}"'
        sections.append(f'<article {attrs}><h3>{title}</h3>{body}</article>')
    return ('<section class="scenarios" aria-labelledby="scenarios-title">'
            '<h2 id="scenarios-title">대표 업무 흐름</h2>' + "".join(sections) + '</section>')


def render_groups(model, routes):
    flows = {flow["id"]: flow for flow in model["flows"]}
    sections = []
    for group in model["groups"]:
        details = "".join(render_flow(flows[fid], grouped=True) for fid in group["flows"])
        highlights = []
        for ref in group.get("highlights", []):
            route = routes[ref]
            highlights.append(f'<li>{route_link(ref, route["when"])}{route_result(route)}</li>')
        key_results = f'<ul class="highlights">{"".join(highlights)}</ul>' if highlights else ""
        sections.append(f'<section class="group"><h2>{escape(group["title"])}</h2>'
                        f'<p class="group-summary">{escape(group["summary"])}</p>{key_results}'
                        f'<details class="group-flows"><summary>세부 흐름 {len(group["flows"])}개</summary>'
                        f'{details}</details></section>')
    return "".join(sections)


def render(model):
    assets = Path(__file__).resolve().parent.parent / "assets"
    style = (assets / "report.css").read_text(encoding="utf-8")
    payload = json.dumps(model, ensure_ascii=False, separators=(",", ":")).replace("<", r"\u003c")
    title = escape(model["project"])
    routes = route_index(model)
    scenarios = ""
    grouped_overview = "use_case_groups" in model
    handoff = render_work_handoff(model["work_handoff"]) if "work_handoff" in model and not grouped_overview else ""
    summary_style = ' class="summary summary-wide"' if grouped_overview else ' class="summary"'
    if model["version"] >= 5:
        scenarios = render_overview(model, routes)
        content = render_appendix(model)
    elif model["version"] >= 3:
        if model["version"] == 4:
            scenarios = render_scenarios(model, routes)
        content = render_groups(model, routes)
    else:
        content = "".join(render_flow(flow) for flow in model["flows"])
    page_class = ' class="table-report"' if grouped_overview and "process" in model["scenarios"][0] else ""
    if model.get("layout") == "reader":
        page_class = ' class="table-report reader-report"'
        content = render_feature_table(model) + content
    return f"""<!doctype html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title><style>{style}</style></head>
<body><main{page_class}><header><h1>{title}</h1>
<p{summary_style}>{escape(model['summary'])}</p>{render_opening(model.get("opening"))}</header>{scenarios}{handoff}{render_architecture(model)}
{content}</main>
<script id="workflow-model" type="application/json">{payload}</script>
<script>
function revealTarget() {{
  const target = document.getElementById(location.hash.slice(1));
  if (!target) return;
  for (let node = target; node; node = node.parentElement) {{
    if (node.tagName === 'DETAILS') node.open = true;
  }}
  target.scrollIntoView({{block: 'center'}});
}}
addEventListener('hashchange', revealTarget);
revealTarget();
</script></body></html>"""


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate field: {key}")
        result[key] = value
    return result


def write_report(model, output):
    if output.suffix.lower() != ".html":
        raise ValueError("Use a distinct .html output path")
    html = render(model)
    temporary = None
    try:
        output.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(mode="w", encoding="utf-8", suffix=".tmp",
                                dir=output.parent, delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(html)
        temporary.replace(output)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        if args.model.resolve() == args.output.resolve():
            raise ValueError("Use a distinct .html output path")
        model = json.loads(args.model.read_text(encoding="utf-8-sig"), object_pairs_hook=unique_keys)
        validate(model)
        write_report(model, args.output)
    except (ValueError, OSError) as exc:
        parser.exit(1, f"{exc}\n")
    print(args.output)


if __name__ == "__main__":
    main()
