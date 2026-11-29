"""Validate a workflow model and render one offline, source-free HTML report."""
import argparse
from base64 import b64encode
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
        if not isinstance(slug, str) or not re.fullmatch(r"[a-z][a-z0-9-]*", slug) or slug in seen:
            raise ValueError(f"{loc}: invalid or repeated id")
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
        fields(model, required, "model", ("use_case_basis", "work_handoff") if version >= 5 else ())
        validate_architecture(model["architecture"], grouped)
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
               at, ("detail", "constraints") if grouped else ("detail",))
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


def validate_scenarios(model):
    routes = route_index(model)
    with_map = model["version"] >= 5
    optional = ("preparation", "input", "alternative_result", "appendix_only", "adoption") if with_map else ()
    claimed_results = set()
    for index, (scenario, at) in enumerate(members(model, "scenarios", "model")):
        fields(scenario, ("id", "title", "steps", "routes"), at, optional)
        strings(scenario, ("title",), at)
        if "input" in scenario:
            strings(scenario, ("input",), at)
        if "appendix_only" in scenario:
            if type(scenario["appendix_only"]) is not bool:
                raise ValueError(f"{at}.appendix_only: expected true or false")
            if index == 0 and scenario["appendix_only"]:
                raise ValueError(f"{at}.appendix_only: the first case must appear in the overview")
        if "adoption" in scenario:
            validate_adoption(scenario["adoption"], f"{at}.adoption")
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


def validate_architecture(arch, current=False):
    fields(arch, ("components", "paths"), "architecture", ("note",))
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
            if DATABASE_PRODUCTS.search(label) or DATABASE_PRODUCTS.search(node.get("technology", "")):
                raise ValueError(f"{at}: use the database category in the diagram and put the product in implementation")
        nodes.add(node["id"])
    used = set()
    for path, at in members(arch, "paths", "architecture"):
        fields(path, ("id", "title", "stages"), at)
        strings(path, ("title",), at)
        stages = path["stages"]
        if not isinstance(stages, list) or not stages:
            raise ValueError(f"{at}: expected at least one component stage")
        for stage in stages:
            if not isinstance(stage, list) or not stage or not all(isinstance(n, str) and n in nodes for n in stage):
                raise ValueError(f"{at}: stage must reference existing components")
            if len(stage) != len(set(stage)):
                raise ValueError(f"{at}: repeated component in one stage")
            used.update(stage)
    if used != nodes:
        raise ValueError("architecture: each component needs a path")


def render_architecture(model):
    arch = model.get("architecture")
    if not arch:
        return ""
    nodes = {node["id"]: node for node in arch["components"]}
    rows = []
    for path in arch["paths"]:
        stages = []
        for stage in path["stages"]:
            labels = "".join(render_component(nodes[n]) for n in stage)
            stages.append(f'<li>{labels}</li>')
        rows.append(f'<div class="lane"><h3>{escape(path["title"])}</h3>'
                    f'<ol class="stages">{"".join(stages)}</ol></div>')
    note = f'<p class="arch-note">{escape(arch["note"])}</p>' if "note" in arch else ""
    implementations = render_implementations(arch["components"]) if model["version"] < 5 else ""
    impl = f'<details class="implementation"><summary>현재 구현</summary>{implementations}</details>' if implementations else ""
    return '<section class="architecture"><h2>시스템 구성</h2>' + "".join(rows) + note + impl + '</section>'


def render_implementations(components):
    rows = "".join(
        f'<dt>{escape(node["name"])}</dt><dd>{escape(node["implementation"])}</dd>'
        for node in components if "implementation" in node
    )
    return f'<dl>{rows}</dl>' if rows else ""


def render_component(node):
    internal = "implementation" in node and not node.get("external")
    label = node.get("technology", node["name"]) if internal else node["name"]
    style = ' class="technology"' if internal and "technology" in node else ""
    category = node.get("technology") if not internal else None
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
    font = b64encode((assets / "fonts" / "PretendardVariable.woff2").read_bytes()).decode("ascii")
    license_text = (assets / "fonts" / "OFL.txt").read_text(encoding="utf-8")
    font_css = ("@font-face{font-family:Pretendard; font-weight:45 920; font-display:swap;"
                f"src:url(data:font/woff2;base64,{font}) format('woff2');" + "}")
    payload = json.dumps(model, ensure_ascii=False, separators=(",", ":")).replace("<", r"\u003c")
    title = escape(model["project"])
    routes = route_index(model)
    scenarios = ""
    handoff = render_work_handoff(model["work_handoff"]) if "work_handoff" in model else ""
    if model["version"] >= 5:
        scenarios = render_overview(model, routes)
        content = render_appendix(model)
    elif model["version"] >= 3:
        if model["version"] == 4:
            scenarios = render_scenarios(model, routes)
        content = render_groups(model, routes)
    else:
        content = "".join(render_flow(flow) for flow in model["flows"])
    return f"""<!doctype html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title><style>{font_css}\n{style}</style></head>
<body><main><header><h1>{title}</h1>
<p class="summary">{escape(model['summary'])}</p></header>{scenarios}{handoff}{render_architecture(model)}
{content}</main>
<!-- {license_text} -->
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
