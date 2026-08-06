from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
LINTER = ROOT / "scripts" / "lint_article.py"
FIXTURES = ROOT / "tests" / "fixtures"


def run_linter(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(LINTER), *args],
        text=True,
        capture_output=True,
        check=False,
    )


class LinterTests(unittest.TestCase):
    def test_strict_technical_fixture_passes(self) -> None:
        result = run_linter(
            "--strict",
            "--mode",
            "technical",
            "--truth",
            "factual",
            str(FIXTURES / "pass_technical.md"),
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("PASS", result.stdout)

    def test_blocking_and_repeated_pivot_fail(self) -> None:
        result = run_linter(
            "--json",
            "--mode",
            "wechat",
            str(FIXTURES / "fail_template.md"),
        )
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        payload = json.loads(result.stdout)
        codes = {
            item["code"]
            for findings in payload["results"].values()
            for item in findings
        }
        self.assertIn("BLOCKING_PHRASE", codes)
        self.assertIn("PIVOT_STACK", codes)
        self.assertIn("METAPHOR_HEADING", codes)

    def test_warning_only_fails_in_strict_mode(self) -> None:
        path = str(FIXTURES / "warn_style.md")
        normal = run_linter("--mode", "general", path)
        strict = run_linter("--strict", "--mode", "general", path)
        self.assertEqual(normal.returncode, 0, normal.stdout + normal.stderr)
        self.assertEqual(strict.returncode, 1, strict.stdout + strict.stderr)
        self.assertIn("TEMPLATE_PHRASE", normal.stdout)

    def test_truth_mode_controls_personal_claim_warning(self) -> None:
        path = str(FIXTURES / "personal_claim.md")
        factual = run_linter("--json", "--truth", "factual", path)
        fiction = run_linter("--json", "--truth", "fiction", path)
        factual_payload = json.loads(factual.stdout)
        fiction_payload = json.loads(fiction.stdout)
        factual_codes = {
            item["code"]
            for findings in factual_payload["results"].values()
            for item in findings
        }
        fiction_codes = {
            item["code"]
            for findings in fiction_payload["results"].values()
            for item in findings
        }
        self.assertIn("VERIFY_PERSONAL_CLAIM", factual_codes)
        self.assertNotIn("VERIFY_PERSONAL_CLAIM", fiction_codes)

    def test_moments_mode_warns_about_heading(self) -> None:
        result = run_linter(
            "--strict", "--mode", "moments", str(FIXTURES / "moments_heading.md")
        )
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("MODE_HEADING", result.stdout)

    def test_html_headings_use_the_same_policy(self) -> None:
        result = run_linter(
            "--json", "--mode", "technical", str(FIXTURES / "fail_heading.html")
        )
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        payload = json.loads(result.stdout)
        codes = {
            item["code"]
            for findings in payload["results"].values()
            for item in findings
        }
        self.assertIn("METAPHOR_HEADING", codes)

    def test_custom_config_extends_policy(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path = Path(temp_dir) / "custom.json"
            article_path = Path(temp_dir) / "article.txt"
            config_path.write_text(
                json.dumps(
                    {"lexicon": {"blocking_phrases": ["团队自定义套话"]}},
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            article_path.write_text("团队自定义套话。\n", encoding="utf-8")
            result = run_linter(
                "--config", str(config_path), "--mode", "general", str(article_path)
            )
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("BLOCKING_PHRASE", result.stdout)

    def test_code_and_urls_are_masked(self) -> None:
        result = run_linter(
            "--strict", "--mode", "technical", str(FIXTURES / "pass_masking.md")
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_non_chinese_input_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            article_path = Path(temp_dir) / "article.txt"
            article_path.write_text("No Chinese prose here.\n", encoding="utf-8")
            result = run_linter("--json", str(article_path))
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("NO_CHINESE", result.stdout)

    def test_all_documented_modes_exist(self) -> None:
        result = run_linter("--list-modes")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        names = {line.split("\t", 1)[0] for line in result.stdout.splitlines()}
        self.assertEqual(
            names, {"technical", "wechat", "book", "moments", "general"}
        )


if __name__ == "__main__":
    unittest.main()
