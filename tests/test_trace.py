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
from trace import check_audit, check_model, inventory, check_public_text, check_result_coverage, check_review, reconcile


class WorkflowReportTest(unittest.TestCase):
    def setUp(self):
        example = (ROOT / "references" / "format.md").read_text(encoding="utf-8")
        source = re.search(r"^    \{\n(.*?)^    \}", example, re.S | re.M)[0]
        self.model = json.loads(source)
        # Exercise the earlier v5 shape unless a test opts into grouped reports.
        self.model.pop("layout")
        self.model["architecture"].pop("connections")
        self.model["scenarios"][0].pop("description")
        self.model.pop("opening", None)
        self.model.pop("use_case_groups")
        self.model["architecture"].pop("primary")
        self.model["architecture"]["paths"][0].pop("transfers")
        for key in ("input", "process", "adoption", "visual"):
            self.model["scenarios"][0].pop(key)
        routes = self.model["flows"][0]["routes"]
        routes[0]["outcome"] = "대출 기록에 도서와 반납 기한이 남는다."
        routes[1]["outcome"] = "신청자가 반려 사유를 확인할 수 있다."
        self.inventory = {"starts": [{"id": "review", "action": "신청 검토", "mode": "manual"}]}
        self.audit = {
            "discovered": [],
            "checks": [{"id": "record", "result": "검토 결과 저장", "starts": ["review"]}],
            "records": [{"id": "review", "state": "traced", "flows": ["review"], "finding": "검토 결과 저장"}],
        }

    def test_reader_expands_each_grouped_case_with_its_verified_result(self):
        source = (ROOT / "references" / "format.md").read_text(encoding="utf-8")
        model = json.loads(re.search(r"^    \{\n(.*?)^    \}", source, re.S | re.M)[0])
        case = model["scenarios"][0]
        del case["visual"]  # Exercise the traced-result fallback before adding illustrations.
        other = dict(case, id="return-request", routes=["review.returned"])
        model["scenarios"].append(other)
        model["use_case_groups"].append(dict(id="followup", title="신청 결과 확인", cases=[other["id"]]))
        result = model["flows"][0]["routes"][1]
        result["unverified_completion"] = "신청자가 사유를 읽었는지"
        section = render(model).split('aria-labelledby="cases-title">', 1)[1].split("</section>", 1)[0]
        self.assertEqual(section.count('class="reader-story"'), 2)
        self.assertNotIn('class="story-group"', section)
        self.assertEqual(section.count('<h3 id="story-'), 2)
        third = dict(case, id="third-case")
        model["scenarios"].append(third)
        model["use_case_groups"][1]["cases"].append(third["id"])
        grouped = render(model).split('aria-labelledby="cases-title">', 1)[1].split("</section>", 1)[0]
        self.assertEqual(grouped.count('class="story-group"'), 1)
        self.assertEqual(grouped.count('<h4 id="story-'), 2)
        self.assertEqual(section.count('class="case-visual"'), 2)
        self.assertEqual(section.count('class="case-outcome"'), 2)
        self.assertEqual(section.count(result["unverified_completion"]), 1)
        self.assertNotIn('class="story-path"', section)
        self.assertIn(result["unverified_completion"], section)
        examples = [
            {"kind": "sample", "caption": "결과 예시", "lines": ["<기록>"]},
            {"kind": "comparison", "caption": "기한 예시", "before": "10일", "after": "17일"},
            {"kind": "branches", "caption": "검토", "choices": [
                {"when": "승인", "result": "기록"}, {"when": "반려", "result": "사유 표시"}]},
            {"kind": "sequence", "caption": "인계", "steps": ["신청", "승인", "기록"]},
        ]
        for visual in examples:
            case["visual"] = visual
            body = render(model).split('<details class="report-appendix">')[0].split("<body>")[1]
            self.assertEqual(body.count('class="case-visual"'), 3)
            self.assertEqual(body.count('class="case-outcome"'), 2)
            self.assertIn(visual["caption"], body)
            self.assertNotIn("<기록>", body)
            if visual["kind"] == "sample":
                self.assertIn("&lt;기록&gt;", body)
        case["visual"]["steps"] = ["신청"]
        with self.assertRaisesRegex(ValueError, "steps"):
            validate(model)

    def test_chain_consumes_only_edges_matching_directed_stages(self):
        spec = (ROOT / "references" / "format.md").read_text(encoding="utf-8")
        model = json.loads(re.search(r"^    \{\n(.*?)^    \}", spec, re.S | re.M)[0])
        arch = model["architecture"]
        arch["components"].append({"id": "receipt", "name": "수신함", "role": "승인 기록 표시"})
        arch["paths"][0]["stages"].append(["receipt"])
        arch["paths"][0]["transfers"].append("승인 통지")
        arch["connections"].append({"from": "ledger", "to": "receipt", "label": "승인 통지"})
        for direction in ("forward", "reverse"):
            body = render(model).split('<details class="report-appendix">')[0].split("<body>")[1]
            self.assertEqual(body.count('class="map-chain"'), int(direction == "forward"))
            self.assertEqual(body.count('class="map-transfer"'), 2)
            edge = arch["connections"][-1]
            edge["from"], edge["to"] = edge["to"], edge["from"]

        arch["components"].append({"id": "catalog", "name": "목록", "role": "자료 확인"})
        arch["paths"][0]["stages"][0].append("catalog")
        arch["connections"].append({"from": "catalog", "to": "ledger", "label": "자료 정보"})
        body = render(model).split("<body>")[1].split('<details class="report-appendix">')[0]
        self.assertEqual(body.count('class="map-chain"'), 1)
        self.assertEqual(body.count('class="map-target"'), 1)
        self.assertEqual(body.count('class="map-transfer"'), 3)

        arch["components"].append({"id": "desk", "name": "창구", "role": "기록 확인"})
        arch["connections"].append({"from": "desk", "to": "ledger", "label": "조회 요청"})
        arch["paths"].append({"id": "lookup", "title": "창구 조회",
                              "stages": [["desk"], ["ledger"], ["receipt"]],
                              "mechanism": "공유 장부 조회", "return": "결과 전달"})
        body = render(model).split("<body>")[1].split('<details class="report-appendix">')[0]
        self.assertEqual(body.count('class="map-chain"'), 2)
        lookup = body.split("<h3>창구 조회</h3>", 1)[1].split("</section>", 1)[0]
        for label in ("조회 요청", "승인 통지", "공유 장부 조회", "결과 전달"):
            self.assertIn(label, lookup)

    def test_documented_draft_passes_model_only_check(self):
        example = (ROOT / "references/format.md").read_text(encoding="utf-8")
        model = json.loads(re.search(r"^    \{\n(.*?)^    \}", example, re.S | re.M)[0])
        with TemporaryDirectory() as directory:
            path = Path(directory) / "model.json"
            command = [sys.executable, "-B", str(ROOT / "scripts/trace.py"), "check-model", str(path), "--require-table"]
            path.write_text(json.dumps(model), encoding="utf-8")
            checked = subprocess.run(command, capture_output=True)
            self.assertEqual(checked.returncode, 0, checked.stderr)
            self.assertEqual(list(path.parent.iterdir()), [path])
            reader_command = [*command[:-1], "--require-reader"]
            self.assertEqual(subprocess.run(reader_command, capture_output=True).returncode, 0)
            body = render(model).split('<details class="report-appendix">')[0].split("<body>")[1]
            self.assertEqual(re.findall(r'<h2[^>]*>([^<]+)</h2>', body),
                             ["주요 활용 사례", "시스템 구성", "기능 목록"])
            self.assertIn(model["scenarios"][0]["description"], body)
            visual = model["scenarios"][0]["visual"]
            for text in (visual["caption"], *visual["lines"]):
                self.assertIn(text, body)
            self.assertIn(model["flows"][0]["title"], body)
            self.assertIn('class="map-target"', body)
            self.assertNotIn("<details", body)
            del model["layout"]
            del model["scenarios"][0]["visual"]
            del model["architecture"]["connections"]
            path.write_text(json.dumps(model), encoding="utf-8")
            self.assertNotEqual(subprocess.run(reader_command, capture_output=True).returncode, 0)
            opening = [dict(id=model["scenarios"][0]["id"], input="신청서", action="검토", result="기록")]
            model["opening"] = opening
            body = render(model)
            command[-1] = "--require-opening"
            self.assertIn('<figure class="opening-figure"', body.split("</header>")[0])
            del model["opening"]
            path.write_text(json.dumps(model), encoding="utf-8")
            self.assertNotEqual(subprocess.run(command, capture_output=True).returncode, 0)
            model["opening"] = [dict(opening[0], id="unknown")]
            with self.assertRaisesRegex(ValueError, "visible case"):
                validate(model)
            model["opening"] = opening
            process = model["scenarios"][0].pop("process")
            path.write_text(json.dumps(model), encoding="utf-8")
            self.assertNotEqual(subprocess.run(command, capture_output=True).returncode, 0)
            model["scenarios"][0]["process"] = process
            del model["use_case_groups"]
            path.write_text(json.dumps(model), encoding="utf-8")
            self.assertNotEqual(subprocess.run(command, capture_output=True).returncode, 0)

    def test_reader_keeps_supporting_features_and_shared_receivers_visible(self):
        spec = (ROOT / "references/format.md").read_text(encoding="utf-8")
        model = json.loads(re.search(r"^    \{\n(.*?)^    \}", spec, re.S | re.M)[0])
        extra = copy.deepcopy(model["flows"][0])
        extra.update(id="restore", title="장부 복구")
        model["flows"].append(extra)
        model["groups"][0]["flows"].append("restore")
        arch = model["architecture"]
        arch["components"].append({"id": "backup", "name": "백업", "role": "보관 사본"})
        arch["paths"].append({"id": "restore", "title": "복구", "stages": [["backup"], ["ledger"]]})
        arch["connections"].append({"from": "backup", "to": "ledger", "label": "복구 자료"})
        validate(model)
        before_appendix = render(model).split("<body>")[1].split('<details class="report-appendix">')[0]
        self.assertNotIn("장부 복구", before_appendix.split('id="features-title"')[0])
        self.assertIn("장부 복구", before_appendix)
        self.assertEqual(before_appendix.count('class="map-target"'), 1)
        self.assertEqual(before_appendix.count('class="map-source"'), 2)
        self.assertIn("<h3>대출 장부로 들어오는 자료</h3>", before_appendix)
        arch["connections"][-1]["to"] = "unknown"
        with self.assertRaisesRegex(ValueError, "unknown component"):
            validate(model)

    def test_startup_cannot_be_added_to_manual_flow(self):
        reconcile(self.inventory, self.audit, self.model)
        self.model["flows"][0]["activation"].append("startup")
        with self.assertRaisesRegex(ValueError, "activation must match"):
            reconcile(self.inventory, self.audit, self.model)

    def publish(self, review_status=None, stale=False, require_adoption=False, *, case_review=None,
                require_case_review=False):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            paths = [root / name for name in ("inventory.json", "audit.json", "model.json", "report.html")]
            for path, value in zip(paths, (self.inventory, self.audit, self.model)):
                path.write_text(json.dumps(value), encoding="utf-8")
            review_args = []
            if review_status is not None or case_review is not None:
                review_path = root / "review.json"
                review_path.write_text(json.dumps({
                    "model_sha256": sha256(paths[2].read_bytes()).hexdigest(),
                    "checks": ([{"id": "outcome", "finding": "private verification note", "status": review_status}]
                               if review_status is not None else []),
                    **(case_review or {}),
                }), encoding="utf-8")
                if stale:
                    paths[2].write_text(json.dumps(self.model, indent=2), encoding="utf-8")
                review_args = ["--review", str(review_path)]
            if require_adoption:
                review_args.append("--require-adoption")
            if require_case_review:
                review_args.append("--require-case-review")
            result = subprocess.run(
                [sys.executable, "-X", "utf8", str(ROOT / "scripts" / "trace.py"), "publish", *map(str, paths), *review_args],
                capture_output=True, text=True, encoding="utf-8",
            )
            return result, paths[-1].read_text(encoding="utf-8") if paths[-1].exists() else ""

    def test_reviewed_report_does_not_include_private_findings(self):
        result, html = self.publish(review_status="covered")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(html)
        self.assertNotIn("private verification note", html)

    def test_report_with_a_pending_correction_cannot_be_published(self):
        result, html = self.publish(review_status="needs-change")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Review needs correction: outcome", result.stderr)
        self.assertEqual(html, "")

    def test_resolved_findings_keep_their_history_and_recheck(self):
        fixed = {"id": "outcome", "finding": "반려 결과 누락", "status": "resolved",
                 "resolution": "반려 경로 추가", "fixed_by": "writer", "corrections": ["반려 경로", "반려 사유 표시"]}
        result, html = self.publish(case_review={"checks": [fixed], "recheck_mode": "fresh-context"})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("반려 경로 추가", html)
        for data, error in (
            ({"checks": [fixed]}, "need recheck_mode"),
            ({"checks": [{k: v for k, v in fixed.items() if k != "fixed_by"}], "recheck_mode": "same-context"},
             "fixed_by: expected writer, reviewer, copyeditor, coordinator"),
            ({"checks": [dict(fixed, corrections="한 줄")], "recheck_mode": "same-context"},
             "corrections: expected a list"),
            ({"checks": [dict(fixed, status="covered")], "recheck_mode": "same-context"},
             "belong to a resolved finding"),
            ({"checks": [dict(fixed, status="covered", resolution=None, fixed_by=None)]}, "belong to a resolved"),
            ({"checks": [{"id": "outcome", "finding": "확인", "status": "covered"}], "recheck_mode": "fresh-context"},
             "no finding is resolved"),
        ):
            with self.subTest(error=error):
                result, html = self.publish(case_review=data)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(error, result.stderr)
                self.assertEqual(html, "")

    def test_review_of_an_earlier_draft_cannot_publish_changed_model(self):
        result, html = self.publish(review_status="covered", stale=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Review does not match this model", result.stderr)
        self.assertEqual(html, "")

    def test_case_review_requires_a_receipt_and_covers_appendix_cases(self):
        self.model["scenarios"].append({
            "id": "returned", "title": "반려 확인", "steps": ["반려 내용을 확인한다."],
            "routes": ["review.returned"], "appendix_only": True,
        })
        main = {"id": "book-checkout", "result": "장부에 승인 내역 반영", "adoption": "신청서 필요", "status": "covered"}
        appendix = {"id": "returned", "result": "반려 사유 표시", "adoption": "권한 범위 확인 필요", "status": "covered"}
        self.model["scenarios"][1]["adoption"] = {
            "source": {"status": "not-applicable"},
            "conditions": [{"status": "unverified", "text": "권한 범위"}],
        }
        receipt = {
            "overview": [main["id"]],
            "handoff": {"case": None, "finding": "사례 표에서 결과를 확인할 수 있음"},
            "cases": [main, appendix],
        }
        for data, error in (
            (None, "Case review requires --review"),
            ({}, "review: missing"),
            ({**receipt, "cases": [main]}, "Case review coverage mismatch"),
            ({**receipt, "overview": [main["id"], appendix["id"]]}, "Reviewed overview does not match"),
            ({**receipt, "handoff": {"case": main["id"], "finding": "승인과 반영을 그림"}},
             "Reviewed handoff does not match"),
            ({**receipt, "cases": [main, {**appendix, "status": "needs-change"}]},
             "Review needs correction: returned"),
        ):
            with self.subTest(error=error):
                result, html = self.publish(case_review=data, require_case_review=True)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(error, result.stderr)
                self.assertEqual(html, "")

        result, html = self.publish(case_review=receipt, require_case_review=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("권한 범위 <small>확인 필요</small>", html)
        self.assertNotIn("장부에 승인 내역 반영", html)

    def test_audit_accounts_for_every_start_before_model_exists(self):
        check_audit(self.inventory, self.audit, require_mode=True)
        self.inventory["starts"].append({"id": "export", "action": "내역 저장", "mode": "manual"})
        with self.assertRaisesRegex(ValueError, "Unprocessed starts: .*export"):
            check_audit(self.inventory, self.audit, require_mode=True)

    def grouped_overview(self):
        main = self.model["scenarios"][0]
        adoption = {"source": {"status": "not-applicable"}, "conditions": [
            {"status": "implemented", "text": "대출 가능한 도서만 승인할 수 있다."},
        ]}
        main.update(input="신청서 선택", adoption=adoption, overview_condition=0)
        self.model["scenarios"].append({
            "id": "read-decision", "title": "대출 반려 사유 확인", "input": "처리된 신청 선택",
            "steps": ["반려 사유를 연다."], "routes": ["review.returned"], "adoption": adoption,
        })
        self.model["use_case_groups"] = [
            {"id": "loans", "title": "대출 신청", "cases": [main["id"], "read-decision"]},
        ]
        architecture = self.model["architecture"]
        architecture["primary"] = {"case": main["id"], "path": "write"}
        architecture["paths"][0]["transfers"] = ["대출 내역"]
        architecture["paths"].append({"id": "lookup", "title": "처리 결과 조회", "stages": [["ledger"], ["review"]],
                                      "transfers": ["신청 기록"], "return": "반려 사유를 화면에 표시한다."})
        self.audit["checks"][0]["report"] = {"case": main["id"], "route": "review.approved"}
        self.audit["checks"].append({
            "id": "notice", "result": "반려 사유 표시", "starts": ["review"],
            "report": {"case": "read-decision", "route": "review.returned"},
        })

    def test_grouped_overview_shows_each_case_and_the_representative_path(self):
        self.grouped_overview()
        reconcile(self.inventory, self.audit, self.model, require_overview=True)
        main = render(self.model).split('<details class="report-appendix">', 1)[0]
        for text in (">유즈케이스</h2>", "신청서 선택", "대출 반려 사유 확인", "대출 가능한 도서만 승인할 수 있다.",
                     'class="architecture-transfer">대출 내역', "시스템 구성", "처리 결과 조회", "신청 기록"):
            self.assertIn(text, main)
        self.model["scenarios"][1]["appendix_only"] = True
        with self.assertRaisesRegex(ValueError, "require a visible case"):
            validate(self.model)

    def test_invalid_path_names_the_field_and_expected_repair(self):
        self.grouped_overview()
        path = self.model["architecture"]["paths"][0]
        path["transfers"] = []
        with self.assertRaisesRegex(ValueError, r"paths\[0\]\.transfers: expected length 1 for 2 stages, got 0"):
            validate(self.model)
        path["transfers"] = ["대출 내역"]
        path["stages"][1] = ["absent"]
        with self.assertRaisesRegex(ValueError, r"paths\[0\]\.stages\[1\]: unknown component 'absent'"):
            validate(self.model)

    def test_feature_table_shows_one_result_line_and_links_details(self):
        spec = (ROOT / "references/format.md").read_text(encoding="utf-8")
        model = json.loads(re.search(r"^    \{\n(.*?)^    \}", spec, re.S | re.M)[0])
        flow = model["flows"][0]
        flow["constraints"] = [f"조건 {n}" for n in range(1, 5)]
        page = render(model)
        table = page.split('id="features-title"')[1].split("</table>")[0]
        self.assertIn(flow["table_result"], table)
        self.assertNotIn(flow["routes"][0]["outcome"], table)
        self.assertNotIn("조건 1", table)
        self.assertIn(f'href="#flow.{flow["id"]}">결과 2가지·조건 4개 보기', table)
        appendix = page.split('<details class="report-appendix">')[1]
        for text in ("조건 4", flow["routes"][0]["outcome"]):
            self.assertIn(text, appendix)

        flow["table_result"] = "가" * 61
        with self.assertRaisesRegex(ValueError, "table_result over 60 characters for review"):
            check_model(model, require_reader=True)
        del flow["table_result"]
        with self.assertRaisesRegex(ValueError, "Missing table_result for review"):
            check_model(model, require_reader=True)
        table = render(model).split('id="features-title"')[1].split("</table>")[0]
        self.assertIn("입력·조건", table)
        self.assertIn(f'href="#flow.{flow["id"]}">조건 2개 더 보기', table)

    def test_inventory_maps_documented_uses_and_audit_checks_claims(self):
        first = copy.deepcopy(self.inventory)
        start = first["starts"][0]["id"]
        with self.assertRaisesRegex(ValueError, r"missing \['guide'\]"):
            inventory(first, require_guide=True)
        first["guide"] = [{"use": "대출", "start": start}, {"use": "예약", "reason": "로드맵 항목"}]
        inventory(first, require_guide=True)
        first["guide"][1] = {"use": "예약", "start": "absent"}
        with self.assertRaisesRegex(ValueError, r"guide\[1\]\.start: 'absent' is not an inventory start"):
            inventory(first, require_guide=True)
        first["guide"][1] = {"use": "예약", "start": start, "reason": "중복"}
        with self.assertRaisesRegex(ValueError, "either the start that runs it or a reason"):
            inventory(first, require_guide=True)
        first["guide"][1] = {"use": "예약", "reason": "로드맵 항목"}

        audit = copy.deepcopy(self.audit)
        with self.assertRaisesRegex(ValueError, r"missing \['documentation'\]"):
            check_audit(first, audit, require_mode=True, require_guide=True)
        audit["documentation"] = [{"claim": "반납 기한은 14일", "verdict": "contradicted"}]
        with self.assertRaisesRegex(ValueError, r"documentation\[0\]\.finding: say in plain words"):
            check_audit(first, audit, require_mode=True, require_guide=True)
        audit["documentation"][0]["finding"] = "설정이 없으면 7일이다."
        check_audit(first, audit, require_mode=True, require_guide=True)
        audit["documentation"][0]["verdict"] = "maybe"
        with self.assertRaisesRegex(ValueError, "expected confirmed, contradicted, unverified"):
            check_audit(first, audit, require_mode=True, require_guide=True)
        del first["guide"], audit["documentation"]
        check_audit(first, audit, require_mode=True)

    def test_inventory_requires_a_guide_row_for_every_readme_section(self):
        first = copy.deepcopy(self.inventory)
        start = first["starts"][0]["id"]
        with TemporaryDirectory() as directory:
            base = Path(directory)
            readme = ["# 도서관", "", "## Borrowing", "본문", "```sh", "## not a heading", "```",
                      "### Using `holds`", "#### Deep detail"]
            (base / "README.md").write_text("\n".join(readme), encoding="utf-8")
            first["guide_files"] = ["README.md"]
            first["guide"] = [{"heading": "Borrowing", "use": "대출", "start": start}]
            with self.assertRaisesRegex(ValueError, r"README.md sections without a guide row: Using `holds`\."):
                inventory(first, require_guide=True, base=base)
            first["guide"].append({"heading": "using holds", "use": "예약", "reason": "로드맵 항목"})
            inventory(first, require_guide=True, base=base)
            guide = ["Library", "=======", "", "Loans", "-----", "", "Holds", "-----"]
            (base / "guide.rst").write_text("\n".join(guide), encoding="utf-8")
            first["guide_files"].append("guide.rst")
            with self.assertRaisesRegex(ValueError, "guide.rst sections without a guide row: Loans; Holds"):
                inventory(first, require_guide=True, base=base)
            first["guide_files"] = ["missing.md"]
            with self.assertRaisesRegex(ValueError, "missing.md not found"):
                inventory(first, require_guide=True, base=base)

    def test_audit_records_carry_adoption_notes(self):
        self.audit["records"][0]["adoption"] = ["언어: 해당 없음"]
        check_audit(self.inventory, self.audit, require_mode=True)
        self.audit["records"][0]["adoption"] = "언어: 해당 없음"
        with self.assertRaisesRegex(ValueError, "adoption: expected a list"):
            check_audit(self.inventory, self.audit, require_mode=True)

    def test_path_transfer_must_match_the_connection_drawn_for_it(self):
        spec = (ROOT / "references/format.md").read_text(encoding="utf-8")
        model = json.loads(re.search(r"^    \{\n(.*?)^    \}", spec, re.S | re.M)[0])
        validate(model)
        path = model["architecture"]["paths"][0]
        path["transfers"][0] = "그려지지 않을 라벨"
        with self.assertRaisesRegex(ValueError, r"paths\[0\]\.transfers\[0\].*differs from the drawn connection"):
            validate(model)

    def test_public_text_rejects_script_names_but_keeps_library_names(self):
        self.model["scenarios"][0]["title"] = "Node.js와 Vue.js로 만든 화면"
        check_public_text(self.model)
        self.model["scenarios"][0]["title"] = "setup.py나 manage.py로 실행"
        check_public_text(self.model)
        for name in ("server.js", "router.ts", "App.vue", "index.mjs", "worker.rb", "Main.kt"):
            self.model["scenarios"][0]["title"] = f"{name}가 처리"
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "implementation filename"):
                check_public_text(self.model)

    def test_reconcile_command_checks_draft_against_trace_before_review(self):
        self.grouped_overview()
        with TemporaryDirectory() as directory:
            paths = [Path(directory) / name for name in ("inventory.json", "audit.json", "model.json")]

            def run():
                for path, value in zip(paths, (self.inventory, self.audit, self.model)):
                    path.write_text(json.dumps(value), encoding="utf-8")
                return subprocess.run(
                    [sys.executable, "-X", "utf8", "-B", str(ROOT / "scripts" / "trace.py"), "reconcile", *map(str, paths)],
                    capture_output=True, text=True, encoding="utf-8")

            result = run()
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("Ready for source review", result.stdout)
            self.assertEqual(sorted(p.name for p in Path(directory).iterdir()), sorted(p.name for p in paths))
            self.audit["checks"][1].pop("report")
            self.assertIn("map every check to a case result", run().stderr)
            self.audit["records"][0]["flows"] = ["renamed"]
            self.assertIn("are not model flow IDs", run().stderr)

    def test_grouped_publication_rejects_unaccounted_and_mislabeled_results(self):
        self.grouped_overview()
        check = self.audit["checks"][1]
        correct = check.pop("report")
        with self.assertRaisesRegex(ValueError, r"checks\[1\].report"):
            reconcile(self.inventory, self.audit, self.model, require_overview=True)

        check["report"] = {"reason": "별도 결과 없음"}
        with self.assertRaisesRegex(ValueError, "Use cases without a result-side check: read-decision"):
            reconcile(self.inventory, self.audit, self.model, require_overview=True)

        check["report"] = {**correct, "route": "review.approved"}
        with self.assertRaisesRegex(ValueError, "reference a case result traced"):
            reconcile(self.inventory, self.audit, self.model, require_overview=True)

    def test_case_results_are_unique_and_documented_starts_stay_visible(self):
        self.grouped_overview()
        self.audit["checks"].append(dict(self.audit["checks"][1], id="again"))
        with self.assertRaisesRegex(ValueError, "Checks notice and again both report read-decision"):
            check_result_coverage(self.audit, self.model)
        self.audit["checks"].pop()

        self.audit["records"].append({"id": "batch", "state": "merged", "flows": ["review"], "finding": "같은 검토"})
        self.audit["checks"].append({"id": "bulk", "result": "일괄 검토", "starts": ["batch"],
                                     "report": {"reason": "같은 결과"}})
        with self.assertRaisesRegex(ValueError, "Documented starts without a case: batch"):
            check_result_coverage(self.audit, self.model, ["review", "batch"])
        self.audit["records"][-1]["case_reason"] = "검토와 같은 화면에서 끝난다."
        check_result_coverage(self.audit, self.model, ["review", "batch"])

    def test_grouped_review_requires_discovery_and_architecture_findings(self):
        self.grouped_overview()
        model_bytes = json.dumps(self.model).encode()
        ids = [case["id"] for case in self.model["scenarios"]]
        review = {
            "model_sha256": sha256(model_bytes).hexdigest(), "overview": ids,
            "handoff": {"case": None, "finding": "사례와 대출 기록을 보여준다."},
            "cases": [{"id": case, "result": "결과 확인", "adoption": "입력 확인", "status": "covered"}
                      for case in ids],
            "checks": [{"id": "result-coverage", "finding": "대출과 반려 사유 표시를 확인했다.", "status": "covered"}],
        }
        with self.assertRaisesRegex(ValueError, "architecture-path"):
            check_review(review, model_bytes, self.model, require_overview=True)
        review["checks"].append({"id": "architecture-path", "finding": "승인 내역이 대출 기록으로 전달된다.",
                                 "status": "covered"})
        check_review(review, model_bytes, self.model, require_overview=True)

    def test_path_mechanism_is_optional_and_escaped(self):
        self.grouped_overview()
        path = self.model["architecture"]["paths"][0]
        self.assertNotIn('<p class="path-mechanism">', render(self.model))
        path["mechanism"] = "Approve when count < 3"
        validate(self.model)
        self.assertIn('<p class="path-mechanism">Approve when count &lt; 3</p>', render(self.model))
        path["mechanism"] = " "
        with self.assertRaisesRegex(ValueError, "mechanism"):
            validate(self.model)

    def test_static_map_renders_referenced_components_and_rejects_crossing_a_node(self):
        self.grouped_overview()
        arch = self.model["architecture"]
        arch["map"] = {
            "nodes": [{"id": "review", "at": [20, 35], "caption": "대출 여부 확인"},
                      {"id": "ledger", "at": [480, 35], "caption": "대출 기록 보관"}],
            "links": [{"id": "record", "from": "review", "to": "ledger", "from_side": "right",
                       "to_side": "left", "label_at": [335, 58], "label": "승인 내역", "both": True}],
        }
        validate(self.model)
        page = render(self.model)
        diagram = page.split('<svg class="system-map-svg"', 1)[1].split("</svg>", 1)[0]
        self.assertIn("대출 기록 보관", diagram)
        self.assertIn('marker-start="url(#system-arrow)"', diagram)

        arch["components"].append({"id": "notifier", "name": "알림", "role": "대출 결과 알림"})
        arch["paths"].append({"id": "notice", "title": "알림", "stages": [["notifier"]]})
        arch["map"]["nodes"].append({"id": "notifier", "at": [230, 35], "caption": "대출 결과 알림"})
        with self.assertRaisesRegex(ValueError, "connection runs through a node"):
            validate(self.model)

    def test_appendix_case_and_its_adoption_facts_are_included_for_comparison(self):
        self.model["scenarios"][0]["adoption"] = {"source": {"status": "not-applicable"}, "conditions": []}
        case = {
            "id": "decline", "title": "도서 대출 신청 반려", "appendix_only": True,
            "steps": ["관리자가 반려 사유를 남긴다."], "routes": ["review.returned"],
            "adoption": {
                "source": {"status": "implemented", "text": "접수한 도서 대출 신청"},
                "conditions": [{"status": "unverified", "text": "도서별 대출 가능 기간"}],
            },
        }
        self.model["scenarios"].append(case)
        result, page = self.publish(require_adoption=True, review_status="covered")
        self.assertEqual(result.returncode, 0, result.stderr)
        visible, appendix = page[page.index("<body>"):page.index("</main>")].split("AI용 상세 내용")
        self.assertNotIn(case["title"], visible)
        self.assertIn(case["title"], appendix)
        self.assertIn("신청자가 반려 사유를 확인할 수 있다.", appendix)
        self.assertIn("접수한 도서 대출 신청", appendix)
        self.assertIn("도서별 대출 가능 기간 <small>확인 필요</small>", appendix)
        model = json.loads(re.search(r'<script id="workflow-model" type="application/json">(.*?)</script>', page)[1])
        self.assertEqual(model["scenarios"][1], case)

    def test_strict_publication_requires_adoption_and_a_visible_principal_case(self):
        result, page = self.publish(require_adoption=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Missing adoption facts for book-checkout", result.stderr)
        self.assertEqual(page, "")

        scenario = self.model["scenarios"][0]
        scenario["adoption"] = {"source": {"status": "unverified"}, "conditions": []}
        with self.assertRaisesRegex(ValueError, r"adoption\.source"):
            validate(self.model)

        scenario["adoption"]["source"]["text"] = "신청을 가져오는 경로 확인 필요"
        scenario["appendix_only"] = True
        with self.assertRaisesRegex(ValueError, "first case must appear in the overview"):
            validate(self.model)

    def test_published_report_shows_outcomes_and_keeps_scenario_steps_in_appendix(self):
        self.model["use_case_basis"] = "접수된 도서 대출 신청"
        result, page = self.publish()
        self.assertEqual(result.returncode, 0, result.stderr)
        report = page[page.index("<body>"):page.index("</main>")]
        visible, appendix = report.split('<details class="report-appendix">', 1)
        self.assertIn('class="use-case-map has-basis"', visible)
        self.assertNotIn('class="use-case-paths"', visible)
        outcome = "대출 기록에 도서와 반납 기한이 남는다."
        expected = [self.model["summary"], "주요 활용 사례", "접수된 도서 대출 신청", outcome, "시스템 구성"]
        cursor = 0
        for item in expected:
            cursor = visible.index(item, cursor) + len(item)
        self.assertEqual(visible.count(outcome), 1)
        self.assertNotIn("반려하면", visible)
        self.assertNotIn("처리 과정", visible)
        self.assertNotIn('class="work-handoff"', visible)
        first = self.model["scenarios"][0]
        section = re.search(r'<section id="scenario.book-checkout">(.*?)</section>', appendix, re.S)
        self.assertIsNotNone(section)
        self.assertTrue(section[1].startswith(f'<h3>{first["title"]}</h3>'))
        for step in first["steps"]:
            self.assertNotIn(step, visible)
            self.assertIn(f'<li>{step}</li>', section[1])
        self.assertIn("AI용 상세 내용<small>사례별 조건과 세부 단계</small>", appendix)
        self.assertNotIn('href="#', report)
        self.assertEqual(report.count("<details"), 1)
        self.assertTrue(appendix.endswith("</details>"))

    def test_role_diagram_shows_a_short_handoff_in_order(self):
        self.model["work_handoff"] = {
            "title": "승인 확인과 대출 등록",
            "stages": [
                {"actor": "관리자", "action": "신청 승인", "kind": "person"},
                {"actor": "대출 시스템", "action": "반납 기한 등록", "kind": "tool"},
            ],
        }
        result, page = self.publish()
        self.assertEqual(result.returncode, 0, result.stderr)
        section = re.search(r'<section class="work-handoff".*?</section>', page, re.S)[0]
        self.assertIn('class="stages handoff-linear"', section)
        self.assertIn('class="component role-person"><b>관리자</b>', section)
        self.assertIn('class="component role-tool"><b>대출 시스템</b>', section)
        self.assertLess(section.index("신청 승인"), section.index("반납 기한 등록"))
        self.assertLess(page.index(section), page.index("시스템 구성"))

        self.model["work_handoff"]["stages"][0]["kind"] = "unknown"
        result, page = self.publish()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(".kind: expected person or tool", result.stderr)
        self.assertEqual(page, "")

    def test_role_diagram_arranges_real_branches_and_parallel_actions(self):
        parallel = {"parallel": [
            {"actor": "검토자", "action": "이용자 정보 확인"},
            {"actor": "대출 시스템", "action": "대출 가능 여부 확인"},
        ]}
        approved = {"when": "승인하면", "steps": [{"actor": "대출 시스템", "action": "대출 등록"}]}
        returned = {"when": "보완이 필요하면", "steps": [{"actor": "신청자", "action": "도서 정보 다시 제출"}]}
        self.model["work_handoff"] = {"title": "도서 대출 신청의 검토와 처리", "stages": [
            {"actor": "신청자", "action": "도서 대출 신청 제출"},
            parallel,
            {"branches": [approved, returned]},
        ]}
        result, page = self.publish()
        self.assertEqual(result.returncode, 0, result.stderr)
        section = re.search(r'<section class="work-handoff".*?</section>', page, re.S)[0]
        self.assertIn('class="handoff-vertical"', section)
        self.assertIn('class="handoff-parallel"', section)
        self.assertIn('class="handoff-branches"', section)
        self.assertRegex(section, "승인하면.*대출 등록.*보완이 필요하면.*도서 정보 다시 제출")

        returned["when"] = approved["when"]
        result, page = self.publish()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("repeated condition", result.stderr)
        self.assertEqual(page, "")

    def test_independent_cases_each_show_an_input_action_and_result(self):
        self.model["scenarios"].append({
            "id": "decline", "title": "도서 대출 신청 반려", "input": "반려 사유와 접수된 신청",
            "steps": ["관리자가 반려 사유를 작성한다."], "routes": ["review.returned"],
        })
        self.model["flows"][0]["routes"][1]["status"] = "documented"
        result, page = self.publish()
        self.assertEqual(result.returncode, 0, result.stderr)
        diagram = re.search(r'<table class="use-case-paths">(.+?)</table>', page, re.S)
        self.assertIsNotNone(diagram)
        rows = re.findall(r"<tr>(.*?)</tr>", diagram[1], re.S)
        self.assertEqual(re.findall(r'<th scope="col">(.*?)</th>', rows[0]), ["입력", "하는 일", "결과"])
        self.assertEqual(re.findall(r"<td>(.*?)</td>", rows[1]), [
            "대출할 도서와 이용자 정보", "<strong>도서 대출 승인</strong>", "<p>대출 기록에 도서와 반납 기한이 남는다.</p>",
        ])
        self.assertEqual(re.findall(r"<td>(.*?)</td>", rows[2]), [
            "반려 사유와 접수된 신청", "<strong>도서 대출 신청 반려</strong>",
            "<p>신청자가 반려 사유를 확인할 수 있다. <small>문서에 기재</small></p>",
        ])

    def test_scenario_input_override_requires_nonempty_text(self):
        self.model["scenarios"][0]["input"] = " "
        result, page = self.publish()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(".input: expected nonempty text", result.stderr)
        self.assertEqual(page, "")

    def test_alternative_result_shows_conditions_in_either_use_case_diagram(self):
        self.model["scenarios"][0]["alternative_result"] = "review.returned"
        self.model["flows"][0]["routes"][1]["status"] = "documented"
        for basis in (None, "접수된 도서 대출 신청"):
            with self.subTest(basis=basis):
                if basis:
                    self.model["use_case_basis"] = basis
                result, page = self.publish()
                self.assertEqual(result.returncode, 0, result.stderr)
                overview = page[page.index("<body>"):page.index("시스템 구성")]
                self.assertIn('<span class="result-condition">승인하면</span>대출 기록에 도서와 반납 기한이 남는다.', overview)
                self.assertIn('<span class="result-condition">반려하면</span>신청자가 반려 사유를 확인할 수 있다. '
                              '<small>문서에 기재</small>', overview)

        self.model["flows"][0]["routes"][0]["status"] = "documented"
        result, page = self.publish()
        self.assertEqual(result.returncode, 0, result.stderr)
        overview = page[page.index("<body>"):page.index("시스템 구성")]
        self.assertEqual(overview.count("문서에 기재"), 1)

    def test_alternative_result_requires_a_distinct_route_from_the_final_flow(self):
        scenario = self.model["scenarios"][0]
        other_flow = copy.deepcopy(self.model["flows"][0])
        other_flow["id"] = "other-review"
        self.model["flows"].append(other_flow)
        self.model["groups"][0]["flows"].append("other-review")
        for alternate, error in (("review.approved", "select a different result"),
                                 ("other-review.returned", "select a different result"),
                                 ("unknown.done", ".alternative_result: expected")):
            with self.subTest(alternate=alternate):
                scenario["alternative_result"] = alternate
                result, page = self.publish()
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(error, result.stderr)
                self.assertEqual(page, "")

    def test_preparation_is_in_the_appendix_and_requires_a_confirmed_route(self):
        scenario = self.model["scenarios"][0]
        scenario["preparation"] = {
            "routes": ["requests.imported"],
            "handoff": "가져온 신청 내역을 검토 화면에서 읽는다.",
        }
        self.model["flows"].append({
            "id": "requests", "title": "도서 대출 신청 가져오기", "trigger": "신청 내역을 수신할 때",
            "activation": ["event"], "input": "도서 대출 신청 내역", "steps": [],
            "routes": [{"id": "imported", "when": "신청을 받으면", "steps": [],
                        "outcome": "신청을 검토 대기 목록에 저장한다.", "status": "implemented"}],
        })
        self.model["groups"][0]["flows"].append("requests")
        self.inventory["starts"].append({"id": "receive", "action": "신청 수신", "mode": "event"})
        self.audit["checks"].append({"id": "enqueue", "result": "검토 대기 목록 저장", "starts": ["receive"]})
        self.audit["records"].append({
            "id": "receive", "state": "traced", "flows": ["requests"], "finding": "검토 대기 목록 저장",
        })
        result, page = self.publish()
        self.assertEqual(result.returncode, 0, result.stderr)
        handoff = scenario["preparation"]["handoff"]
        body, appendix = page[page.index("<body>"):page.index("</main>")].split("AI용 상세 내용")
        self.assertNotIn(handoff, body)
        self.assertIn("<h4>자료 준비</h4>", appendix)
        self.assertIn("도서 대출 신청 가져오기", appendix)
        self.assertIn(handoff, appendix)

        preparation_route = self.model["flows"][-1]["routes"][0]
        preparation_route["status"] = "unverified"
        result, page = self.publish()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("expected a separate, confirmed route", result.stderr)
        self.assertEqual(page, "")

    def test_variants_of_the_same_final_route_share_one_use_case(self):
        scenario = self.model["scenarios"][0]
        self.model["scenarios"].append({**scenario, "id": "second", "title": "다른 도서 대출 승인"})
        result, page = self.publish()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("final route already used", result.stderr)
        self.assertEqual(page, "")

    def test_outbound_result_retains_its_status_when_completion_is_unverified(self):
        route = self.model["flows"][0]["routes"][0]
        route["outcome"] = "운영체제에 원본 문서 열기를 요청한다."
        route["unverified_completion"] = "외부 앱에서 원본 문서가 실제로 열리는지"
        result, page = self.publish()
        self.assertEqual(result.returncode, 0, result.stderr)
        notice = '<small class="unverified-completion">확인 필요 · ' + route["unverified_completion"] + '</small>'
        visible, appendix = page[page.index("<body>"):page.index("</main>")].split("AI용 상세 내용")
        self.assertIn(route["outcome"] + notice, visible)
        self.assertIn(route["outcome"] + notice, appendix)
        payload = re.search(r'<script id="workflow-model" type="application/json">(.*?)</script>', page)[1]
        self.assertEqual(json.loads(payload)["flows"][0]["routes"][0], route)

        route["status"] = "unverified"
        with self.assertRaisesRegex(ValueError, "requires a traced or documented result"):
            validate(self.model)

    def test_unconfirmed_handoff_ends_the_representative_scenario(self):
        handoff = self.model["flows"][0]["routes"][0]
        handoff.update(status="unverified", outcome="승인 내역을 외부 대출 시스템에 전송한다.")
        result, page = self.publish()
        self.assertEqual(result.returncode, 0, result.stderr)
        visible = page[page.index("<body>"):page.index("시스템 구성")]
        self.assertIn(handoff["outcome"], visible)
        self.assertIn("이후 동작 미확인", visible)

        self.model["scenarios"][0]["routes"].append("review.returned")
        result, page = self.publish()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("unconfirmed route", result.stderr)
        self.assertEqual(page, "")

    def test_route_addresses_are_allowed_but_source_locations_in_steps_are_rejected(self):
        self.model["flows"][0]["routes"][0]["id"] = "go"
        self.model["scenarios"][0]["routes"] = ["review.go"]
        result, page = self.publish()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('id="flow.review.route.go"', page)

        self.model["scenarios"][0]["steps"] = ["관리자가 process.go에서 신청을 연다."]
        result, page = self.publish()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Public text contains", result.stderr)
        self.assertEqual(page, "")

    def test_published_scenarios_can_span_groups_and_show_distinct_results(self):
        self.model["flows"].append({
            "id": "ledger", "title": "대출 장부 반영", "trigger": "승인 내역을 받았을 때",
            "activation": ["internal"], "input": "승인 내역", "steps": [],
            "routes": [{"id": "posted", "when": "장부 반영을 마치면", "steps": [],
                        "outcome": "이용자가 대출 목록에서 반납 기한을 확인한다.", "status": "implemented"}],
        })
        self.model["groups"].append({
            "id": "loan-history", "title": "대출 기록 관리", "summary": "승인 내역을 대출 장부에 반영한다.",
            "flows": ["ledger"],
        })
        self.model["scenarios"][0]["routes"].append("ledger.posted")
        self.model["scenarios"].append({
            "id": "return", "title": "반려 사유 안내", "steps": ["관리자가 반려 사유를 등록한다."],
            "routes": ["review.returned"],
        })
        self.inventory["starts"].append({"id": "reflect", "action": "대출 반영", "mode": "internal"})
        self.audit["checks"][0]["starts"].append("reflect")
        self.audit["records"].append({
            "id": "reflect", "state": "traced", "flows": ["ledger"], "finding": "대출 장부 반영",
        })
        result, page = self.publish()
        self.assertEqual(result.returncode, 0, result.stderr)
        visible = page[page.index("<body>"):page.index("시스템 구성")]
        self.assertNotIn("관리자가 반려 사유를 등록한다.", visible)
        self.assertIn("관리자가 반려 사유를 등록한다.", page[page.index("AI용 상세 내용"):])
        self.assertIn("이용자가 대출 목록에서 반납 기한을 확인한다.", visible)
        self.assertIn("반려 사유 안내", visible)
        self.assertIn("신청자가 반려 사유를 확인할 수 있다.", visible)

    def test_group_highlight_must_point_to_a_route_in_that_group(self):
        self.model["groups"][0]["highlights"] = ["review.missing"]
        with self.assertRaisesRegex(ValueError, "highlights"):
            validate(self.model)

    def test_internal_database_label_uses_category(self):
        database = self.model["architecture"]["components"][1]
        database["technology"] = "SQLite 데이터베이스"
        with self.assertRaisesRegex(ValueError, "database category"):
            validate(self.model)

    def test_grouped_report_has_readable_routes_and_machine_data(self):
        page = render(self.model)
        body, appendix = page[page.index("<body>"):page.index("</main>")].split("AI용 상세 내용")
        self.assertIn('<b class="technology">관계형 DB</b>', body)
        self.assertNotIn("SQLite", body)
        self.assertIn('<h3>현재 구현</h3>', appendix)
        self.assertIn("SQLite", appendix)
        self.assertIn('<h3>도서 대출</h3>', appendix)
        self.assertIn('id="flow.review.route.returned"', appendix)
        self.assertIn("반려하면", appendix)
        model_block = re.search(r'<script id="workflow-model" type="application/json">(.*?)</script>', page)[1]
        self.assertEqual(json.loads(model_block), self.model)

    def test_version_2_remains_publishable(self):
        legacy = copy.deepcopy(self.model)
        legacy["version"] = 2
        del legacy["groups"]
        del legacy["scenarios"]
        for key in ("activation", "constraints", "table_result"):
            del legacy["flows"][0][key]
        for node in legacy["architecture"]["components"]:
            node.pop("technology", None)
            node.pop("implementation", None)
        del self.inventory["starts"][0]["mode"]
        reconcile(self.inventory, self.audit, legacy)
        self.assertIn('class="flow" id="flow.review"', render(legacy))

    def test_version_3_remains_publishable(self):
        self.model["version"] = 3
        del self.model["scenarios"]
        result, page = self.publish()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('id="flow.review.route.returned"', page)

    def test_version_4_remains_publishable(self):
        self.model["version"] = 4
        result, page = self.publish()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('id="scenario.book-checkout"', page)
        self.assertIn('href="#flow.review.route.approved"', page)
        self.assertIn('href="#flow.review.route.returned"', page)


if __name__ == "__main__":
    unittest.main()
