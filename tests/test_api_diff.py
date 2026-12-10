"""api_diff.py 테스트. 실행: python3 -m unittest discover -s tests

임시 폴더에 가짜 명세 저장소를 만들어 --update · --save · --check 흐름을 확인한다.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOOL = ROOT / "api_diff.py"
EX = ROOT / "examples"


def run(*args, cwd=None, check=True):
    r = subprocess.run([sys.executable, str(TOOL), *args], cwd=cwd, capture_output=True, text=True)
    if check and r.returncode != 0:
        raise AssertionError(f"실패: {args}\n{r.stdout}\n{r.stderr}")
    return r


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True).stdout


class ApiDiffTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.repo = self.tmp / "shop-api-specs"
        self.repo.mkdir()
        git(self.repo, "init", "-q")
        git(self.repo, "config", "user.name", "Tester")
        git(self.repo, "config", "user.email", "tester@example.com")
        self.cfg = self.tmp / "config.json"
        self.cfg.write_text(json.dumps({
            "spec_repo": str(self.repo), "spec_file": "shop-api.json",
            "reports_dir": "api-spec-reports", "services": {"주문": "쇼핑몰 웹"},
        }, ensure_ascii=False))

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def put_spec(self, name, day):
        dst = self.repo / "shop-api.json"
        shutil.copy(EX / name, dst)
        t = time.mktime(time.strptime(day, "%Y-%m-%d")) + 12 * 3600
        os.utime(dst, (t, t))

    def test_file_compare(self):
        out = run("--config", str(self.cfg), "--old", str(EX / "shop-api-1101.json"),
                  "--new", str(EX / "shop-api-1115.json")).stdout
        self.assertIn("API 수: 6 → 6 · 추가 1 · 삭제 1 · 변경 4", out)
        self.assertIn("| 쇼핑몰 웹 | 주문 | 3 |", out)
        self.assertIn("회원 (서비스 확인 필요)", out)          # 연결 안 된 태그
        self.assertIn("**enum** 추가 `PREPARING`", out)       # $ref 로 연결된 enum
        self.assertIn("`addressId` | ➕ 추가 `string` **필수**", out)

    def test_no_config_file_compare(self):
        out = run("--config", str(self.tmp / "없음.json"), "--old", str(EX / "shop-api-1101.json"),
                  "--new", str(EX / "shop-api-1115.json")).stdout
        self.assertIn("| API 태그 | 바뀐 API 수 |", out)      # 서비스 연결 없으면 태그만
        self.assertNotIn("서비스 확인 필요", out)

    def test_update_flow(self):
        c = ("--config", str(self.cfg))
        self.put_spec("shop-api-1101.json", "2026-11-01")
        r = run(*c, "--update")
        self.assertIn("명세 커밋", r.stdout)
        self.assertIn("새 리포트 없음", r.stdout)               # 첫 버전은 비교 대상 없음

        self.put_spec("shop-api-1115.json", "2026-11-15")
        r = run(*c, "--update")
        self.assertIn("리포트 커밋", r.stdout)
        report = self.repo / "api-spec-reports" / "API명세변경_1101→1115.md"
        self.assertTrue(report.exists())
        log = git(self.repo, "log", "--format=%s")
        self.assertIn("Docs: update API spec to 2026-11-15 version", log)
        self.assertIn("Docs: add API spec diff report 1101→1115", log)
        self.assertEqual(git(self.repo, "status", "--porcelain"), "")

        # 같은 명세면 아무것도 커밋하지 않음
        self.assertIn("명세 변경 없음", run(*c, "--update").stdout)

        # AI 가 쓴 섹션은 다시 저장해도 남음
        text = report.read_text(encoding="utf-8")
        at = text.index("## 추가된 API")
        report.write_text(text[:at] + "## 프론트에서 할 일\n\n- 테스트 메모\n\n" + text[at:], encoding="utf-8")
        run(*c, "--save")
        self.assertIn("- 테스트 메모", report.read_text(encoding="utf-8"))

        # 설정한 제목(todo_title)의 섹션도 남음 ('할 일' 이 없는 제목이어도)
        cfg = json.loads(self.cfg.read_text(encoding="utf-8"))
        cfg["todo_title"] = "앱 영향"
        self.cfg.write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
        text = report.read_text(encoding="utf-8")
        s, e = text.index("## 프론트에서 할 일"), text.index("## 추가된 API")
        report.write_text(text[:s] + "## 앱 영향\n\n- 앱 메모\n\n" + text[e:], encoding="utf-8")
        run(*c, "--save")
        self.assertIn("- 앱 메모", report.read_text(encoding="utf-8"))
        self.assertIn("## 앱 영향", run(*c, "--check").stdout)

    def test_check_and_missing_config(self):
        self.assertIn("명세 저장소", run("--config", str(self.cfg), "--check").stdout)
        r = run("--config", str(self.tmp / "없음.json"), "--save", check=False)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("--init", r.stderr)

    def test_invalid_spec_not_committed(self):
        (self.repo / "shop-api.json").write_text("{\"hello\": 1}")
        r = run("--config", str(self.cfg), "--update", check=False)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("OpenAPI", r.stderr)


if __name__ == "__main__":
    unittest.main()
