"""Validate a workflow model and render one offline, source-free HTML report."""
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
        raise ValueError(f"{at}: expected an object with keys {', '.join(required)}")
    missing = [key for key in required if key not in obj]
    extra = sorted(obj.keys() - set(required) - set(optional))
    if missing or extra:
        problems = []
        if missing:
            problems.append(f"missing {', '.join(missing)}")
        if extra:
            problems.append(f"unknown {', '.join(extra)}")
        allowed = ", ".join([*required, *optional])
        raise ValueError(f"{at}: {'; '.join(problems)}. Allowed keys: {allowed}")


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


TOP_KEYS = ("version", "layout", "project", "summary", "scenarios", "use_case_groups", "architecture", "groups", "flows")
FLOW_KEYS = ("id", "title", "trigger", "activation", "input", "table_result", "steps", "routes")


def validate(model):
    if not isinstance(model, dict) or model.get("version") != 5 or model.get("layout") != "reader":
        raise ValueError('Expected "version": 5 and "layout": "reader" (see references/format.md)')
    fields(model, TOP_KEYS, "model", ("work_handoff",))
    strings(model, ("project", "summary"), "model")
    validate_architecture(model["architecture"])
    if "work_handoff" in model:
        validate_work_handoff(model["work_handoff"])
    for flow, at in members(model, "flows", "model"):
        fields(flow, FLOW_KEYS, at, ("detail", "constraints", "options"))
        references(flow["activation"], ACTIVATION, f"{at}.activation")
        strings(flow, ("title", "trigger", "input", "table_result"), at)
        if "detail" in flow:
            strings(flow, ("detail",), at)
        if "constraints" in flow:
            constraints = flow["constraints"]
            if not isinstance(constraints, list) or not constraints or not all(
                isinstance(item, str) and item.strip() for item in constraints
            ):
                raise ValueError(f"{at}.constraints: expected a list of nonempty sentences")
        if "options" in flow:
            options = flow["options"]
            if not isinstance(options, list) or not options:
                raise ValueError(f"{at}.options: expected a list of {{guide, text}} entries")
            for index, option in enumerate(options):
                fields(option, ("guide", "text"), f"{at}.options[{index}]")
                strings(option, ("guide", "text"), f"{at}.options[{index}]")
        check_steps(flow, at)
        for route, loc in members(flow, "routes", at):
            fields(route, ("id", "when", "steps", "outcome", "status"), loc, ("unverified_completion",))
            strings(route, ("when", "outcome", "status"), loc)
            if route["status"] not in STATUS:
                raise ValueError(f"{loc}.status: {route['status']!r} is not one of {', '.join(STATUS)}")
            if "unverified_completion" in route:
                strings(route, ("unverified_completion",), loc)
                if route["status"] == "unverified":
                    raise ValueError(f"{loc}.unverified_completion: requires a traced or documented result")
            check_steps(route, loc)
    validate_groups(model)
    validate_scenarios(model)
    validate_use_case_groups(model)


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
    if not isinstance(values, list) or not values:
        raise ValueError(f"{at}: expected a nonempty list of IDs from: {', '.join(sorted(valid))}")
    unknown = [item for item in values if not isinstance(item, str) or item not in valid]
    if unknown:
        raise ValueError(f"{at}: {unknown} not found. Use IDs from: {', '.join(sorted(valid))}")
    if len(values) != len(set(values)):
        raise ValueError(f"{at}: repeated ID")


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
    claimed_results = set()
    for scenario, at in members(model, "scenarios", "model"):
        fields(scenario, ("id", "title", "description", "input", "adoption", "steps", "routes"), at,
               ("visual", "usage", "alternative_result", "preparation"))
        strings(scenario, ("title", "description", "input"), at)
        if "visual" in scenario:
            validate_case_visual(scenario["visual"], f"{at}.visual")
        if "usage" in scenario:
            usage = scenario["usage"]
            if not isinstance(usage, list) or not 1 <= len(usage) <= 3 or not all(
                isinstance(line, str) and line.strip() and "\n" not in line for line in usage
            ):
                raise ValueError(f"{at}.usage: expected one to three single-line commands, calls or screen paths")
        validate_adoption(scenario["adoption"], f"{at}.adoption")
        steps = scenario["steps"]
        if not isinstance(steps, list) or not steps or not all(isinstance(step, str) and step.strip() for step in steps):
            raise ValueError(f"{at}.steps: expected a list of nonempty sentences")
        references(scenario["routes"], routes, f"{at}.routes")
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
    if ordered != cases:
        raise ValueError(f"use_case_groups: list every case once, in scenario order: {', '.join(cases)}")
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
        raise ValueError(f"{at}.status: {fact['status']!r} is not one of {', '.join(STATUS)}")


def validate_groups(model):
    flows = {flow["id"]: flow for flow in model["flows"]}
    covered = set()
    for group, at in members(model, "groups", "model"):
        fields(group, ("id", "title", "summary", "flows"), at)
        strings(group, ("title", "summary"), at)
        references(group["flows"], flows, f"{at}.flows")
        if covered.intersection(group["flows"]):
            raise ValueError(f"{at}: each flow belongs to one group")
        covered.update(group["flows"])
    if covered != flows.keys():
        raise ValueError(f"groups: put every flow in one group; missing {sorted(flows.keys() - covered)}")


def validate_architecture(arch):
    fields(arch, ("components", "connections", "paths", "primary"), "architecture", ("note",))
    if "note" in arch:
        strings(arch, ("note",), "architecture")
    nodes = set()
    for node, at in members(arch, "components", "architecture"):
        fields(node, ("id", "name", "role"), at, ("technology", "implementation", "external"))
        strings(node, ("name", "role"), at)
        strings(node, (key for key in ("technology", "implementation") if key in node), at)
        if "external" in node and type(node["external"]) is not bool:
            raise ValueError(f"{at}.external: expected true or false")
        if not node.get("external"):
            label = node.get("technology", node["name"]) if "implementation" in node else node["name"]
            if (DATABASE_PRODUCTS.search(label) or DATABASE_PRODUCTS.search(node.get("technology", ""))
                    or DATABASE_PRODUCTS.search(node["name"])):
                raise ValueError(f"{at}: use the database category in the diagram and put the product in implementation")
        nodes.add(node["id"])
    links = arch["connections"]
    if not isinstance(links, list):
        raise ValueError("architecture.connections: expected a list of {from, to, label}")
    labels = {}
    connected = set()
    for index, link in enumerate(links):
        at = f"architecture.connections[{index}]"
        fields(link, ("from", "to", "label"), at)
        strings(link, ("from", "to", "label"), at)
        for endpoint in (link["from"], link["to"]):
            if endpoint not in nodes:
                raise ValueError(f"{at}: unknown component {endpoint!r}, available: {sorted(nodes)}")
            connected.add(endpoint)
        labels.setdefault((link["from"], link["to"]), set()).add(link["label"])
    if len(nodes) > 1 and connected != nodes:
        raise ValueError(f"architecture.connections: connect every component; missing {sorted(nodes - connected)}")
    used = set()
    for path, at in members(arch, "paths", "architecture"):
        fields(path, ("id", "title", "stages"), at, ("transfers", "return", "mechanism"))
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
        # The diagram is drawn from connections, so every step of a path must be a drawn edge in that direction.
        for index in range(len(stages) - 1):
            for pair in ((origin, target) for origin in stages[index] for target in stages[index + 1]):
                if pair not in labels:
                    raise ValueError(f"{at}.stages[{index}] -> stages[{index + 1}]: no connection {pair[0]} -> {pair[1]}. "
                                     "Add it to architecture.connections in this direction, or fix the stage order")
        strings(path, (key for key in ("mechanism", "return") if key in path), at)
        if "transfers" in path:
            transfers = path["transfers"]
            expected = len(stages) - 1
            if not isinstance(transfers, list) or len(transfers) != expected:
                got = len(transfers) if isinstance(transfers, list) else "no list"
                raise ValueError(f"{at}.transfers: expected length {expected} for {len(stages)} stages, got {got}")
            for index, label in enumerate(transfers):
                if not isinstance(label, str) or not label.strip():
                    raise ValueError(f"{at}.transfers[{index}]: name the material passed between these stages")
                for pair in ((origin, target) for origin in stages[index] for target in stages[index + 1]):
                    if label not in labels[pair]:
                        raise ValueError(f"{at}.transfers[{index}]: {label!r} differs from the drawn connection "
                                         f"{pair[0]} -> {pair[1]} ({', '.join(sorted(labels[pair]))}). "
                                         "Use one label that fits every path through this connection.")
    if used != nodes:
        raise ValueError(f"architecture: put each component in a path; missing {sorted(nodes - used)}")
    primary = arch["primary"]
    fields(primary, ("case", "path"), "architecture.primary")
    strings(primary, ("case", "path"), "architecture.primary")
    paths = {path["id"]: path for path in arch["paths"]}
    if primary["path"] not in paths or "transfers" not in paths[primary["path"]]:
        raise ValueError("architecture.primary.path: select a path with explicit transfers")


def render_architecture(model):
    arch = model["architecture"]
    nodes = {node["id"]: node for node in arch["components"]}
    note = f'<p class="arch-note">{escape(arch["note"])}</p>' if "note" in arch else ""
    diagram = render_connections(arch, nodes)
    handoff = render_work_handoff(model["work_handoff"]) if "work_handoff" in model else ""
    return ('<section class="architecture" aria-labelledby="architecture-title">'
            f'<h2 id="architecture-title">시스템 구성</h2>{note}{diagram}{handoff}</section>')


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


def render_flow(flow):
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
    options = ""
    if "options" in flow:
        items = "".join(f'<dt>{escape(option["guide"])}</dt><dd>{escape(option["text"])}</dd>'
                        for option in flow["options"])
        options = f'<h5>문서에 나온 옵션</h5><dl class="flow-options">{items}</dl>'
    activation = " · ".join(ACTIVATION[mode] for mode in flow["activation"])
    mechanics = (f'<div class="mechanics"><h5>입력과 처리 순서</h5><p>{escape(flow["input"])}</p>'
                 f'{common}{constraints}</div>')
    return (
        f'<section class="flow" id="{root}" aria-labelledby="{root}.title">'
        f'<h4 id="{root}.title">{escape(flow["title"])}</h4>'
        f'<dl class="origin"><dt>시작 방식</dt><dd>{activation}</dd>'
        f'<dt>시작 조건</dt><dd>{escape(flow["trigger"])}</dd></dl>'
        f'<figure aria-label="조건별 결과"><ul class="branches">{"".join(branches)}</ul></figure>'
        f'{detail}{mechanics}{options}</section>'
    )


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
            usage = ""
            if "usage" in case:
                lines = "".join(f"<code>{escape(line)}</code>" for line in case["usage"])
                usage = f'<div class="case-usage" aria-label="사용 예">{lines}</div>'
            label = f'story-{escape(case_id)}'
            parts.append(f'<article class="reader-story" aria-labelledby="{label}"><div>'
                         f'<{heading} id="{label}">{escape(case["title"])}</{heading}>'
                         f'<p>{escape(case["description"])}</p>{usage}{qualifier}</div>{visual}</article>')
        if show_group:
            parts.append('</div>')
    return "".join(parts)


def table_details(flow):
    parts = []
    if len(flow["routes"]) > 1:
        parts.append(f'결과 {len(flow["routes"])}가지')
    if flow.get("constraints"):
        parts.append(f'조건 {len(flow["constraints"])}개')
    if flow.get("options"):
        parts.append(f'옵션 {len(flow["options"])}개')
    if not parts:
        return ""
    return f'<small class="more-limits"><a href="#flow.{flow["id"]}">{"·".join(parts)} 보기</a></small>'


def render_feature_table(model):
    flows = {flow["id"]: flow for flow in model["flows"]}
    bodies = []
    for group in model["groups"]:
        rows = []
        for number, flow_id in enumerate(group["flows"]):
            flow = flows[flow_id]
            heading = (f'<th scope="rowgroup" rowspan="{len(group["flows"])}">{escape(group["title"])}</th>'
                       if number == 0 else "")
            rows.append(f'<tr>{heading}<th scope="row">{escape(flow["title"])}</th>'
                        f'<td><p>{escape(flow["table_result"])}</p>{table_details(flow)}</td></tr>')
        bodies.append('<tbody>' + "".join(rows) + '</tbody>')
    headings = "".join(f'<th scope="col">{title}</th>' for title in ("구분", "기능", "결과"))
    return ('<section aria-labelledby="features-title"><h2 id="features-title">기능 목록</h2>'
            f'<table class="reader-features compact"><thead><tr>{headings}</tr></thead>' + "".join(bodies) +
            '</table></section>')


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
    return ('<section aria-labelledby="cases-title"><h2 id="cases-title">주요 활용 사례</h2>'
            f'{render_reader_stories(model, routes)}</section>')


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
    sections = []
    for scenario in model["scenarios"]:
        preparation = render_preparation(scenario["preparation"], titles) if "preparation" in scenario else ""
        steps = render_scenario_steps(scenario)
        adoption = render_adoption(scenario["adoption"])
        sections.append(f'<section id="scenario.{scenario["id"]}"><h3>{escape(scenario["title"])}</h3>'
                        f'{steps}{adoption}{preparation}</section>')
    implementations = render_implementations(model["architecture"]["components"])
    if implementations:
        sections.append(f'<section class="implementation"><h3>현재 구현</h3>{implementations}</section>')
    for group in model["groups"]:
        details = "".join(render_flow(flows[fid]) for fid in group["flows"])
        sections.append(f'<section><h3>{escape(group["title"])}</h3>'
                        f'<p class="group-summary">{escape(group["summary"])}</p>{details}</section>')
    return ('<details class="report-appendix"><summary>AI용 상세 내용'
            '<small>사례별 조건과 세부 단계</small></summary>' + "".join(sections) + '</details>')


def render(model):
    assets = Path(__file__).resolve().parent.parent / "assets"
    style = (assets / "report.css").read_text(encoding="utf-8")
    payload = json.dumps(model, ensure_ascii=False, separators=(",", ":")).replace("<", r"\u003c")
    title = escape(model["project"])
    routes = route_index(model)
    content = render_feature_table(model) + render_appendix(model)
    return f"""<!doctype html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title><style>{style}</style></head>
<body><main class="table-report reader-report"><header><h1>{title}</h1>
<p class="summary summary-wide">{escape(model['summary'])}</p></header>{render_overview(model, routes)}{render_architecture(model)}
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
