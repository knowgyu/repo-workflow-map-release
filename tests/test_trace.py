import copy
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from render import render, validate
from trace import (case_slice, check_audit, check_model, check_public_text, check_result_coverage, check_review,
                   guide_headings, inventory, progress, read, reconcile, visible_text)

TRACE = ROOT / "scripts" / "trace.py"


def example_model():
    source = (ROOT / "references" / "format.md").read_text(encoding="utf-8")
    return json.loads(re.search(r"^    \{\n(.*?)^    \}", source, re.S | re.M)[0])


def visible(page):
    return page.split("<body>", 1)[1].split('<details class="report-appendix">', 1)[0]


def appendix(page):
    return page.split('<details class="report-appendix">', 1)[1]


class ReportTest(unittest.TestCase):
    def setUp(self):
        self.model = example_model()
        self.base = Path(".")
        self.inventory = {
            "starts": [{"id": "review", "action": "신청 검토", "mode": "manual"}],
            "guide_files": [], "no_guide": "README가 없다.",
            "guide": [{"use": "대출 기간 바꾸기", "heading": "Loan period", "option_of": "review"}],
        }
        self.audit = {
            "discovered": [], "documentation": [],
            "checks": [{"id": "record", "result": "검토 결과 저장", "starts": ["review"],
                        "report": {"case": "book-checkout", "route": "review.approved"}}],
            "records": [{"id": "review", "state": "traced", "flows": ["review"], "finding": "검토 결과 저장",
                         "adoption": ["언어: 해당 없음"]}],
        }

    def add_return_case(self):
        case = copy.deepcopy(self.model["scenarios"][0])
        case.update(id="read-decision", title="대출 반려 사유 확인", routes=["review.returned"], usage=["loan show"])
        self.model["scenarios"].append(case)
        self.model["use_case_groups"][0]["cases"].append("read-decision")
        self.audit["checks"].append({"id": "notice", "result": "반려 사유 표시", "starts": ["review"],
                                     "report": {"case": "read-decision", "route": "review.returned"}})

    def review(self, model_bytes, **changes):
        ids = [case["id"] for case in self.model["scenarios"]]
        data = {
            "source_review_mode": "fresh-context",
            "model_sha256": sha256(model_bytes).hexdigest(), "overview": ids,
            "handoff": {"case": None, "finding": "사례와 대출 기록을 보여준다."},
            "cases": [{"id": case, "result": "결과 확인", "adoption": "입력 확인", "status": "covered"} for case in ids],
            "checks": [{"id": check, "finding": "private verification note", "status": "covered"}
                       for check in ("result-coverage", "architecture-path", "literal-values")],
        }
        data.update(changes)
        return data

    def publish(self, *, review=None, pass1="소스 먼저 읽음", extra=()):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            paths = [root / name for name in ("inventory.json", "audit.json", "model.json")]
            for path, value in zip(paths, (self.inventory, self.audit, self.model)):
                path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
            data = review(paths[2].read_bytes()) if callable(review) else self.review(paths[2].read_bytes())
            (root / "review.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            if pass1 is not None:
                (root / "review-pass1.md").write_text(pass1, encoding="utf-8")
            output = root / "report.html"
            result = subprocess.run(
                [sys.executable, "-X", "utf8", "-B", str(TRACE), "publish", *map(str, paths), str(output),
                 "--review", str(root / "review.json"), *extra],
                capture_output=True, text=True, encoding="utf-8")
            return result, output.read_text(encoding="utf-8") if output.exists() else ""

    # --- Model and rendering ---------------------------------------------------------------------

    def test_format_example_passes_and_renders_reader_sections(self):
        check_model(self.model)
        page = render(self.model)
        body = visible(page)
        self.assertEqual(re.findall(r"<h2[^>]*>([^<]+)</h2>", body), ["주요 활용 사례", "시스템 구성", "기능 목록"])
        case = self.model["scenarios"][0]
        for text in (case["description"], case["visual"]["caption"], *case["visual"]["lines"],
                     '<code>loan review --pending</code>', self.model["flows"][0]["table_result"]):
            self.assertIn(text, body)
        self.assertIn('href="#flow.review">결과 2가지·조건 1개·옵션 1개 보기', body)
        self.assertNotIn("<details", body)
        extra = appendix(page)
        for text in ("문서에 나온 옵션", "Loan period", "반려하면", "SQLite", "<h3>현재 구현</h3>"):
            self.assertIn(text, extra)
        self.assertNotIn("SQLite", body)
        payload = re.search(r'<script id="workflow-model" type="application/json">(.*?)</script>', page)[1]
        self.assertEqual(json.loads(payload), self.model)

    def test_only_the_reader_model_is_accepted_and_errors_list_allowed_keys(self):
        legacy = dict(self.model, version=4)
        with self.assertRaisesRegex(ValueError, '"version": 5 and "layout": "reader"'):
            validate(legacy)
        self.model["scenarios"][0]["process"] = "검토"
        with self.assertRaisesRegex(ValueError, r"scenarios\[0\]: unknown process\. Allowed keys: id, title"):
            validate(self.model)
        del self.model["scenarios"][0]["process"]
        self.model["scenarios"][0]["routes"] = ["review"]
        with self.assertRaisesRegex(ValueError, r"\['review'\] not found\. Use IDs from: review\.approved"):
            validate(self.model)

    def test_stories_group_cases_and_show_each_result_example(self):
        model = self.model
        case = model["scenarios"][0]
        del case["visual"]
        other = dict(case, id="return-request", routes=["review.returned"])
        model["scenarios"].append(other)
        model["use_case_groups"].append(dict(id="followup", title="신청 결과 확인", cases=[other["id"]]))
        model["flows"][0]["routes"][1]["unverified_completion"] = "신청자가 사유를 읽었는지"
        section = render(model).split('aria-labelledby="cases-title">', 1)[1].split("</section>", 1)[0]
        self.assertEqual(section.count('class="reader-story"'), 2)
        self.assertNotIn('class="story-group"', section)
        self.assertEqual(section.count('class="case-outcome"'), 2)
        self.assertEqual(section.count("신청자가 사유를 읽었는지"), 1)
        third = dict(case, id="third-case", routes=["review.approved"])
        model["scenarios"].append(third)
        model["use_case_groups"][1]["cases"].append(third["id"])
        with self.assertRaisesRegex(ValueError, "final route already used"):
            validate(model)
        examples = [
            {"kind": "sample", "caption": "결과 예시", "lines": ["<기록>"]},
            {"kind": "comparison", "caption": "기한 예시", "before": "10일", "after": "17일"},
            {"kind": "branches", "caption": "검토", "choices": [
                {"when": "승인", "result": "기록"}, {"when": "반려", "result": "사유 표시"}]},
            {"kind": "sequence", "caption": "인계", "steps": ["신청", "승인", "기록"]},
        ]
        model["scenarios"].pop()
        model["use_case_groups"][1]["cases"].pop()
        for item in examples:
            case["visual"] = item
            body = visible(render(model))
            self.assertIn(item["caption"], body)
            self.assertNotIn("<기록>", body)
        case["visual"]["steps"] = ["신청"]
        with self.assertRaisesRegex(ValueError, "steps"):
            validate(model)

    def test_usage_lines_are_short_and_single_line(self):
        case = self.model["scenarios"][0]
        for usage in ([], ["a", "b", "c", "d"], ["두 줄\n명령"], "loan review"):
            case["usage"] = usage
            with self.subTest(usage=usage), self.assertRaisesRegex(ValueError, "usage: expected one to three"):
                validate(self.model)

    def test_diagram_paths_must_follow_drawn_connections(self):
        arch = self.model["architecture"]
        arch["components"].append({"id": "receipt", "name": "수신함", "role": "승인 기록 표시"})
        arch["paths"][0]["stages"].append(["receipt"])
        arch["paths"][0]["transfers"].append("승인 통지")
        arch["connections"].append({"from": "receipt", "to": "ledger", "label": "승인 통지"})
        with self.assertRaisesRegex(ValueError, r"stages\[1\] -> stages\[2\]: no connection ledger -> receipt"):
            validate(self.model)
        edge = arch["connections"][-1]
        edge["from"], edge["to"] = "ledger", "receipt"
        body = visible(render(self.model))
        self.assertEqual(body.count('class="map-chain"'), 1)
        self.assertEqual(body.count('class="map-transfer"'), 2)

        arch["paths"][0]["transfers"][0] = "그려지지 않을 라벨"
        with self.assertRaisesRegex(ValueError, r"transfers\[0\].*differs from the drawn connection"):
            validate(self.model)
        arch["paths"][0]["transfers"][0] = "승인 내역"

        arch["components"].append({"id": "backup", "name": "백업", "role": "보관 사본"})
        arch["paths"].append({"id": "restore", "title": "복구", "stages": [["backup"], ["ledger"]]})
        arch["connections"].append({"from": "backup", "to": "ledger", "label": "복구 자료"})
        body = visible(render(self.model))
        self.assertIn("<h3>복구</h3>", body)
        self.assertIn('class="map-source"', body)
        arch["connections"][-1]["to"] = "unknown"
        with self.assertRaisesRegex(ValueError, "unknown component 'unknown'"):
            validate(self.model)

    def test_path_mechanism_and_database_category(self):
        path = self.model["architecture"]["paths"][0]
        path["mechanism"] = "Approve when count < 3"
        self.assertIn("Approve when count &lt; 3", render(self.model))
        path["mechanism"] = " "
        with self.assertRaisesRegex(ValueError, "mechanism"):
            validate(self.model)
        del path["mechanism"]
        self.model["architecture"]["components"][1]["technology"] = "SQLite 데이터베이스"
        with self.assertRaisesRegex(ValueError, "database category"):
            validate(self.model)

    def test_table_result_and_reader_text_rules(self):
        flow = self.model["flows"][0]
        flow["table_result"] = "가" * 61
        with self.assertRaisesRegex(ValueError, "table_result over 60 characters for review"):
            check_model(self.model)
        flow["table_result"] = "Approval record"
        with self.assertRaisesRegex(ValueError, r"flows\[0\]\.table_result: write reader-facing text in Korean"):
            check_model(self.model)

    def test_public_text_names_the_field_and_token(self):
        case = self.model["scenarios"][0]
        for allowed in ("Node.js와 Vue.js로 만든 화면", "setup.py나 manage.py로 실행", "vite.config.ts를 고친다"):
            case["title"] = allowed
            check_public_text(self.model)
        for name in ("server.js", "router.ts", "App.vue", "index.mjs", "worker.rb", "Main.kt"):
            case["title"] = f"{name}가 처리"
            with self.subTest(name=name), self.assertRaisesRegex(
                    ValueError, rf"model\.scenarios\[0\]\.title: '{re.escape(name)}' looks like"):
                check_public_text(self.model)
        case["title"] = "도서 대출 승인"
        case["usage"] = ["python tools/run_loans.py --pending"]
        check_public_text(self.model)
        case["usage"] = ["C:/Users/me/loans/run --pending"]
        with self.assertRaisesRegex(ValueError, r"usage\[0\]: 'C:/Users/me/loans/run'"):
            check_public_text(self.model)
        del case["usage"]
        case["alternative_result"] = "review.py"
        check_public_text(self.model)

    def test_case_results_alternatives_preparation_and_completion(self):
        case = self.model["scenarios"][0]
        routes = self.model["flows"][0]["routes"]
        case["alternative_result"] = "review.returned"
        routes[1]["status"] = "documented"
        body = visible(render(self.model))
        self.assertIn('<span class="result-condition">반려하면</span>', body)
        self.assertIn("문서에 기재", body)
        case["alternative_result"] = "review.approved"
        with self.assertRaisesRegex(ValueError, "select a different result"):
            validate(self.model)
        del case["alternative_result"]

        routes[0]["unverified_completion"] = "외부 앱에서 실제로 열리는지"
        self.assertIn('class="unverified-completion">확인 필요 · 외부 앱에서 실제로 열리는지', render(self.model))
        routes[0]["status"] = "unverified"
        with self.assertRaisesRegex(ValueError, "requires a traced or documented result"):
            validate(self.model)
        del routes[0]["unverified_completion"]
        case["routes"] = ["review.approved", "review.returned"]
        with self.assertRaisesRegex(ValueError, "stop at the unconfirmed route review.approved"):
            validate(self.model)
        routes[0]["status"] = "implemented"
        case["routes"] = ["review.approved"]

        case["preparation"] = {"routes": ["review.returned"], "handoff": "반려 기록을 다시 읽는다."}
        self.assertIn("<h4>자료 준비</h4>", appendix(render(self.model)))
        routes[1]["status"] = "unverified"
        with self.assertRaisesRegex(ValueError, "expected a separate, confirmed route"):
            validate(self.model)

    def test_role_diagram_lays_out_linear_branching_and_parallel_work(self):
        self.model["work_handoff"] = {"title": "승인과 등록", "stages": [
            {"actor": "관리자", "action": "신청 승인", "kind": "person"},
            {"actor": "대출 시스템", "action": "반납 기한 등록", "kind": "tool"},
        ]}
        section = re.search(r'<section class="work-handoff".*?</section>', render(self.model), re.S)[0]
        self.assertIn('class="stages handoff-linear"', section)
        self.assertIn('class="component role-person"><b>관리자</b>', section)
        approved = {"when": "승인하면", "steps": [{"actor": "대출 시스템", "action": "대출 등록"}]}
        returned = {"when": "보완이 필요하면", "steps": [{"actor": "신청자", "action": "다시 제출"}]}
        self.model["work_handoff"]["stages"] = [
            {"actor": "신청자", "action": "신청 제출"},
            {"parallel": [{"actor": "검토자", "action": "정보 확인"}, {"actor": "대출 시스템", "action": "재고 확인"}]},
            {"branches": [approved, returned]},
        ]
        section = re.search(r'<section class="work-handoff".*?</section>', render(self.model), re.S)[0]
        self.assertIn('class="handoff-parallel"', section)
        self.assertIn('class="handoff-branches"', section)
        returned["when"] = approved["when"]
        with self.assertRaisesRegex(ValueError, "repeated condition"):
            validate(self.model)

    # --- Inventory and audit ---------------------------------------------------------------------

    def test_inventory_guide_rows_take_one_kind(self):
        first = self.inventory
        inventory(first, self.base)
        first["guide"].append({"use": "예약", "start": "review", "reason": "중복"})
        with self.assertRaisesRegex(ValueError, "exactly one of start .*, option_of .* or reason"):
            inventory(first, self.base)
        first["guide"][-1] = {"use": "예약", "option_of": "absent"}
        with self.assertRaisesRegex(ValueError, r"guide\[1\]\.option_of: 'absent' is not an inventory start"):
            inventory(first, self.base)
        first["guide"].pop()
        del first["no_guide"]
        with self.assertRaisesRegex(ValueError, "guide_files is empty: .* no_guide"):
            inventory(first, self.base)
        del first["guide_files"]
        with self.assertRaisesRegex(ValueError, "missing guide_files"):
            inventory(first, self.base)

    def test_inventory_requires_a_guide_row_for_every_readme_section(self):
        first = self.inventory
        with TemporaryDirectory() as directory:
            base = Path(directory)
            readme = ["# 도서관", "", "## Borrowing", "본문", "```sh", "## not a heading", "```",
                      "### Using `holds`", "#### Deep detail"]
            (base / "README.md").write_text("\n".join(readme), encoding="utf-8")
            first.update(guide_files=["README.md"], guide=[{"heading": "Borrowing", "use": "대출", "start": "review"}])
            del first["no_guide"]
            with self.assertRaisesRegex(ValueError, r"README.md sections without a guide row: Using `holds`\."):
                inventory(first, base)
            first["guide"].append({"heading": "using holds", "use": "예약", "reason": "로드맵 항목"})
            self.assertEqual(inventory(first, base)[1], [("README.md", 2)])
            first["guide_files"] = ["missing.md"]
            with self.assertRaisesRegex(ValueError, "missing.md not found"):
                inventory(first, base)
            flat = base / "flat.md"
            flat.write_text("\n".join(["# Tool", "# Install", "# Usage", "Options", "-------", "", "- item",
                                       "---"]), encoding="utf-8")
            self.assertEqual(guide_headings(flat), ["Install", "Usage", "Options"])
            rst = base / "guide.rst"
            rst.write_text("\n".join(["Library", "=======", "", "Loans", "-----", "", "Holds", "-----"]),
                           encoding="utf-8")
            self.assertEqual(guide_headings(rst), ["Loans", "Holds"])

    def test_audit_checks_documented_claims_when_there_is_a_guide(self):
        check_audit(self.inventory, self.audit, self.base)
        with TemporaryDirectory() as directory:
            base = Path(directory)
            (base / "README.md").write_text("# 도서관\n", encoding="utf-8")
            self.inventory.update(guide_files=["README.md"])
            with self.assertRaisesRegex(ValueError, r"documentation: expected a list with entries"):
                check_audit(self.inventory, self.audit, base)
            self.audit["documentation"] = [{"claim": "반납 기한은 14일", "verdict": "conditional"}]
            with self.assertRaisesRegex(ValueError, r"documentation\[0\]\.finding: say in plain words"):
                check_audit(self.inventory, self.audit, base)
            self.audit["documentation"][0]["finding"] = "설정이 없을 때만 14일이다."
            check_audit(self.inventory, self.audit, base)
            self.audit["documentation"][0]["verdict"] = "maybe"
            with self.assertRaisesRegex(ValueError, "expected confirmed, conditional, contradicted, unverified"):
                check_audit(self.inventory, self.audit, base)

    def test_audit_accounts_for_every_start(self):
        self.inventory["starts"].append({"id": "export", "action": "내역 저장", "mode": "manual"})
        with self.assertRaisesRegex(ValueError, "Unprocessed starts: .*export"):
            check_audit(self.inventory, self.audit, self.base)
        self.inventory["starts"][-1]["mode"] = "daily"
        with self.assertRaisesRegex(ValueError, "'daily' is not one of manual, startup"):
            check_audit(self.inventory, self.audit, self.base)
        self.inventory["starts"].pop()
        self.audit["discovered"].append({"id": "sync", "action": "동기화", "mode": "scheduled"})
        with self.assertRaisesRegex(ValueError, "Discovered starts without a result: sync. Add each ID"):
            check_audit(self.inventory, self.audit, self.base)

    # --- Reconcile -------------------------------------------------------------------------------

    def test_reconcile_joins_the_draft_to_the_trace(self):
        reconcile(self.inventory, self.audit, self.model, self.base)
        self.model["flows"][0]["activation"].append("startup")
        with self.assertRaisesRegex(ValueError, "activation must match"):
            reconcile(self.inventory, self.audit, self.model, self.base)
        self.model["flows"][0]["activation"].pop()
        self.audit["records"][0]["flows"] = ["renamed"]
        with self.assertRaisesRegex(ValueError, "are not model flow IDs"):
            reconcile(self.inventory, self.audit, self.model, self.base)

    def test_case_results_map_to_one_check_whose_starts_reach_them(self):
        self.add_return_case()
        check = self.audit["checks"][1]
        correct = check.pop("report")
        with self.assertRaisesRegex(ValueError, r"checks\[1\].report: map every check"):
            check_result_coverage(self.audit, self.model)
        check["report"] = {"reason": "별도 결과 없음"}
        with self.assertRaisesRegex(ValueError, r"Use cases without a result-side check: read-decision"):
            check_result_coverage(self.audit, self.model)
        check["report"] = dict(correct, route="review.missing")
        with self.assertRaisesRegex(ValueError, "is not a case result"):
            check_result_coverage(self.audit, self.model)
        check["report"] = correct
        self.audit["checks"].append(dict(check, id="again"))
        with self.assertRaisesRegex(ValueError, "Checks notice and again both report read-decision"):
            check_result_coverage(self.audit, self.model)
        self.audit["checks"].pop()

        self.inventory["starts"].append({"id": "batch", "action": "일괄 검토", "mode": "manual"})
        self.audit["records"].append({"id": "batch", "state": "traced", "flows": ["other"], "finding": "다른 결과"})
        check["starts"].append("batch")
        with self.assertRaisesRegex(ValueError, "starts batch do not reach flow 'review'"):
            check_result_coverage(self.audit, self.model)
        check["starts"].pop()
        self.audit["records"][-1]["flows"] = ["review"]
        self.audit["checks"].append({"id": "bulk", "result": "일괄 검토", "starts": ["batch"],
                                     "report": {"reason": "같은 결과"}})
        with self.assertRaisesRegex(ValueError, "Documented starts without a case: batch.*naming that case"):
            check_result_coverage(self.audit, self.model, ["review", "batch"])
        self.audit["records"][-1]["case_reason"] = "book-checkout과 같은 기록을 남긴다."
        check_result_coverage(self.audit, self.model, ["review", "batch"])

    def test_documented_options_and_adoption_notes_are_required(self):
        del self.model["flows"][0]["options"]
        with self.assertRaisesRegex(ValueError, r"Documented options missing from the model: Loan period \(option of review\)"):
            reconcile(self.inventory, self.audit, self.model, self.base)
        self.model["flows"][0]["options"] = [{"guide": "loan  PERIOD", "text": "기한을 바꾼다."}]
        reconcile(self.inventory, self.audit, self.model, self.base)
        del self.audit["records"][0]["adoption"]
        with self.assertRaisesRegex(ValueError, "Case starts without adoption notes: review"):
            reconcile(self.inventory, self.audit, self.model, self.base)

    # --- Review and publishing -------------------------------------------------------------------

    def test_review_requires_its_checks_and_matches_the_report(self):
        model_bytes = json.dumps(self.model).encode()
        check_review(self.review(model_bytes), model_bytes, self.model, self.audit)
        for changes, error in (
            ({"checks": self.review(model_bytes)["checks"][:2]}, "Missing review checks: literal-values"),
            ({"source_review_mode": "solo"}, "source_review_mode: expected fresh-context or same-context"),
            ({"model_sha256": "0"}, "Review does not match this model. Recheck"),
            ({"overview": []}, "review.overview: list the case IDs in report order: book-checkout"),
            ({"cases": []}, "review.cases: expected a list with entries"),
            ({"handoff": {"case": "book-checkout", "finding": "역할"}}, "name the role diagram's case"),
            ({"recheck_mode": "fresh-context"}, "remove recheck_mode"),
        ):
            with self.subTest(error=error), self.assertRaisesRegex(ValueError, re.escape(error)):
                check_review(self.review(model_bytes, **changes), model_bytes, self.model, self.audit)
        self.audit["records"][0]["case_reason"] = "같은 결과"
        with self.assertRaisesRegex(ValueError, "Missing review checks: case-reasons"):
            check_review(self.review(model_bytes), model_bytes, self.model, self.audit)

    def test_resolved_findings_keep_their_history_and_recheck(self):
        model_bytes = json.dumps(self.model).encode()
        fixed = {"id": "literal-values", "finding": "옵션 이름 오류", "status": "resolved",
                 "resolution": "옵션 이름 수정", "fixed_by": "writer", "corrections": ["--days 철자"]}
        checks = self.review(model_bytes)["checks"][:2] + [fixed]
        check_review(self.review(model_bytes, checks=checks, recheck_mode="same-context"), model_bytes, self.model,
                     self.audit)
        for row, error in (
            (dict(fixed), "need recheck_mode"),
            ({k: v for k, v in fixed.items() if k != "fixed_by"}, "fixed_by: expected writer"),
            (dict(fixed, corrections="한 줄"), "corrections: expected a list"),
            (dict(fixed, status="covered"), "belong to a resolved finding"),
            (dict(fixed, status="needs-change", resolution=None, fixed_by=None), "belong to a resolved finding"),
        ):
            mode = {} if error == "need recheck_mode" else {"recheck_mode": "same-context"}
            data = self.review(model_bytes, checks=checks[:2] + [row], **mode)
            with self.subTest(error=error), self.assertRaisesRegex(ValueError, error):
                check_review(data, model_bytes, self.model, self.audit)
        pending = dict(fixed, status="needs-change")
        del pending["resolution"], pending["fixed_by"]
        with self.assertRaisesRegex(ValueError, "Review needs correction: literal-values"):
            check_review(self.review(model_bytes, checks=checks[:2] + [pending]), model_bytes, self.model, self.audit)

    def test_publish_requires_the_review_and_its_first_pass(self):
        result, page = self.publish(extra=("--require-reader",))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(page.startswith("<!doctype html>"))
        self.assertNotIn("private verification note", page)
        self.assertNotIn("same-context", result.stdout)

        result, page = self.publish(pass1=None)
        self.assertIn("Missing review-pass1.md next to review.json", result.stderr)
        self.assertEqual(page, "")
        result, page = self.publish(review=lambda b: dict(self.review(b), model_sha256="0"))
        self.assertIn("Review does not match this model", result.stderr)
        result, _ = self.publish(review=lambda b: dict(self.review(b), source_review_mode="same-context"))
        self.assertIn("same-context", result.stdout)

        with TemporaryDirectory() as directory:
            paths = [Path(directory) / name for name in ("i.json", "a.json", "m.json", "o.html")]
            missing = subprocess.run([sys.executable, "-B", str(TRACE), "publish", *map(str, paths)],
                                     capture_output=True, text=True)
            self.assertIn("--review", missing.stderr)

    def test_read_names_the_file_for_encoding_and_syntax_errors(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "audit.json"
            path.write_text('{"checks": []}', encoding="utf-16")
            with self.assertRaisesRegex(ValueError, "audit.json: not UTF-8 .*Save the file as UTF-8"):
                read(path)
            path.write_text('{"checks": [}', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "audit.json: invalid JSON at line 1"):
                read(path)
            path.write_text('{"a": 1, "a": 2}', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "audit.json: Duplicate field: a"):
                read(path)

    def test_status_lists_remaining_work_in_a_partial_audit(self):
        partial = {"discovered": [{"id": "sync", "action": "동기화", "mode": "scheduled"}],
                   "checks": [{"id": "record", "result": "검토 결과 저장", "starts": ["review"]}],
                   "records": [{"id": "review", "state": "traced", "flows": ["review"], "finding": "저장"}]}
        lines = progress(self.inventory, partial)
        self.assertEqual(lines[0], "inventory: 1 starts; guide rows 1 (start 0, option_of 1, reason 0)")
        self.assertIn("audit: 1/2 starts have records (1 discovered); 1 checks; 0 documentation rows", lines)
        self.assertIn("next: trace and write records for sync", lines)
        self.assertIn("next: add report to checks record (step 4)", lines)
        self.assertEqual(progress(self.inventory, self.audit)[-1], "next: run the audit check")
        self.assertEqual(len(progress({"starts": []})), 1)

    def test_show_prints_one_case_with_what_it_relies_on(self):
        self.add_return_case()
        piece = case_slice(self.model, "read-decision", self.audit)
        self.assertEqual(piece["case"]["id"], "read-decision")
        self.assertEqual([flow["id"] for flow in piece["flows"]], ["review"])
        self.assertEqual([row["id"] for row in piece["checks"]], ["notice"])
        self.assertEqual([row["id"] for row in piece["records"]], ["review"])
        self.assertNotIn("primary_path", piece)
        self.assertEqual(case_slice(self.model, "book-checkout")["primary_path"]["id"], "write")
        with self.assertRaisesRegex(ValueError, "No case 'nope'; cases: book-checkout, read-decision"):
            case_slice(self.model, "nope")

    def test_text_command_prints_visible_report_in_reading_order(self):
        text = visible_text(render(self.model))
        lines = text.splitlines()
        self.assertEqual(lines[0], self.model["project"])
        self.assertNotEqual(lines[1], self.model["project"])
        self.assertLess(lines.index("주요 활용 사례"), lines.index("시스템 구성"))
        self.assertLess(lines.index("시스템 구성"), lines.index("기능 목록"))
        self.assertIn("loan review --pending", lines)
        self.assertNotIn("AI용 상세 내용", text)
        self.assertNotIn("SQLite", text)
        with TemporaryDirectory() as directory:
            page = Path(directory) / "report.html"
            page.write_text(render(self.model), encoding="utf-8")
            result = subprocess.run([sys.executable, "-B", str(TRACE), "text", str(page)],
                                    capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout.strip(), text)


if __name__ == "__main__":
    unittest.main()
