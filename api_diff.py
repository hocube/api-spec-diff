#!/usr/bin/env python3
"""OpenAPI 명세(json · yaml) 두 버전을 비교해 바뀐 API 를 Markdown 리포트로 만든다.

처음 한 번:   python3 api_diff.py --init        # 설정 파일(config.json) 만들기
새 명세 반영:  python3 api_diff.py --update      # 명세 커밋 + 빠진 리포트 생성 (+ 리포트 커밋)
비교만:       python3 api_diff.py --save        # 최근 두 버전 비교 → 리포트 폴더에 저장
파일 두 개:   python3 api_diff.py --old a.json --new b.json

자세한 내용은 README.md 참고. 명세 파일과 git 기록만 읽고, 외부로 아무것도 보내지 않는다.
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_CONFIG = Path(os.environ.get("API_SPEC_DIFF_CONFIG") or HERE / "config.json")
METHODS = ("get", "post", "put", "patch", "delete")
REPORT_PREFIX = "API명세변경_"
DEFAULT_TODO_TITLE = "코드에서 할 일"
MAX_DEPTH = 15  # 스키마를 펼칠 최대 깊이 (서로 참조하는 스키마 대비)

# 설정값. main() 에서 config.json · 명령 옵션으로 채운다.
REPO: Path | None = None       # 명세를 보관하는 git 저장소
SPEC = ""                      # 저장소 안 명세 파일 경로 (예: shop-api.json)
REPORTS = Path("reports")      # 리포트 폴더
SERVICES: dict[str, str] = {}  # API 태그 → 서비스 이름
TODO_TITLE = DEFAULT_TODO_TITLE  # Claude 가 쓰는 할 일 섹션 제목 (## 뒤)


def die(msg):
    sys.exit(f"오류: {msg}")


def expand(p) -> Path:
    return Path(os.path.expandvars(str(p))).expanduser()


# ---------------------------------------------------------------- 설정

def load_config(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        die(f"설정 파일이 올바른 JSON 이 아님: {path} ({e})")


def code_dirs(cfg: dict) -> dict:
    """서비스 → 코드 폴더 목록. 예전 키 이름 frontend 도 읽는다."""
    return dict(cfg.get("code_dirs") or cfg.get("frontend") or {})


def apply_config(cfg: dict, repo_opt=None, spec_opt=None, reports_opt=None):
    global REPO, SPEC, REPORTS, SERVICES, TODO_TITLE
    repo = repo_opt or cfg.get("spec_repo")
    REPO = expand(repo).resolve() if repo else None
    SPEC = spec_opt or cfg.get("spec_file") or ""
    rep = expand(reports_opt or cfg.get("reports_dir") or "api-spec-reports")
    REPORTS = rep if rep.is_absolute() or REPO is None else REPO / rep
    SERVICES = {k: v for k, v in (cfg.get("services") or {}).items() if v}
    TODO_TITLE = (cfg.get("todo_title") or DEFAULT_TODO_TITLE).strip().lstrip("#").strip()


def need_repo():
    if REPO is None or not SPEC:
        die("명세 저장소와 파일이 정해지지 않음.\n"
            "  처음이면: python3 api_diff.py --init\n"
            "  또는:    python3 api_diff.py --repo <명세 git 폴더> --spec <파일 이름>")
    if not (REPO / ".git").exists():
        die(f"{REPO} 는 git 저장소가 아님. 그 폴더에서 `git init` 을 먼저 실행함.")


# ---------------------------------------------------------------- git · 파일

def git(*args):
    r = subprocess.run(["git", "-C", str(REPO), *args], capture_output=True, text=True)
    if r.returncode != 0:
        die(f"git {' '.join(args)} 실패: {r.stderr.strip()}")
    return r.stdout


def parse_spec(text: str, name: str) -> dict:
    if name.lower().endswith((".yaml", ".yml")):
        try:
            import yaml  # type: ignore
        except ImportError:
            die("yaml 명세를 읽으려면 PyYAML 이 필요함: python3 -m pip install pyyaml")
        return yaml.safe_load(text)
    return json.loads(text)


def is_spec(d) -> bool:
    return isinstance(d, dict) and ("openapi" in d or "swagger" in d) and "paths" in d


def load_file(path) -> dict:
    p = expand(path)
    if not p.exists():
        die(f"파일 없음: {p}")
    try:
        return parse_spec(p.read_text(encoding="utf-8"), p.name)
    except ValueError as e:
        die(f"명세를 읽을 수 없음: {p} ({e})")


def spec_revs():
    """명세 파일을 바꾼 커밋들 (최신 순). 커밋이 하나도 없으면 빈 목록."""
    r = subprocess.run(["git", "-C", str(REPO), "log", "--format=%H", "--", SPEC], capture_output=True, text=True)
    return r.stdout.split() if r.returncode == 0 else []


def load_rev(rev):
    return parse_spec(git("show", f"{rev}:{SPEC}"), SPEC)


# ---------------------------------------------------------------- 버전 이름표 (MMDD)

def mmdd(text):
    """글자 속 날짜(2026-12-04, (1204) 등)를 MMDD 로. 없으면 None."""
    m = re.search(r"\d{4}-(\d{2})-(\d{2})", text)
    if m:
        return m.group(1) + m.group(2)
    m = re.search(r"(?<!\d)(\d{2})(\d{2})(?!\d)", text)
    return m.group(1) + m.group(2) if m else None


def rev_day(rev):
    """명세 버전 날짜(MMDD). 커밋 메시지 속 날짜 → 없으면 커밋 날짜."""
    subject, date = git("log", "-1", "--format=%s%n%ad", "--date=short", rev).strip().split("\n")
    return mmdd(subject) or mmdd(date)


_IDS = None


def version_ids():
    """명세 커밋마다 이름표. 같은 날 여러 번 바뀌면 1209, 1209-2, 1209-3 …"""
    global _IDS
    if _IDS is None:
        _IDS, seen = {}, {}
        for h in spec_revs()[::-1]:
            d = rev_day(h)
            seen[d] = seen.get(d, 0) + 1
            _IDS[h] = d if seen[d] == 1 else f"{d}-{seen[d]}"
    return _IDS


def rev_short(rev):
    h = git("log", "-1", "--format=%H", rev, "--", SPEC).strip() or git("rev-parse", rev).strip()
    return version_ids().get(h) or rev_day(h)


def next_id(day):
    """아직 커밋 안 한 명세의 이름표 (그날 이미 커밋된 버전이 있으면 -2, -3 …)"""
    n = sum(1 for v in version_ids().values() if v == day or v.startswith(day + "-"))
    return day if n == 0 else f"{day}-{n + 1}"


def rev_label(rev):
    """'2026-12-04 명세 (커밋 7129f72 · 커밋 메시지)'. 날짜는 커밋 메시지 속 날짜, 없으면 커밋 날짜."""
    out = git("log", "-1", "--format=%h%n%ad%n%s", "--date=short", rev, "--", SPEC).strip()
    if not out:
        return rev
    h, date, subject = out.split("\n", 2)
    m = re.search(r"\d{4}-\d{2}-\d{2}", subject)
    return f"{m.group(0) if m else date} 명세 (커밋 `{h}` · {subject})"


# ---------------------------------------------------------------- 명세 펼치기

def deref(node, doc, seen=()):
    """'$ref'(같은 문서 안 #/...) 를 따라간 실제 객체. 이미 지나온 ref 면 None (순환 방지)."""
    while isinstance(node, dict) and "$ref" in node:
        ref = node["$ref"]
        if ref in seen or not str(ref).startswith("#/"):
            return None, seen
        seen = seen + (ref,)
        target = doc
        for part in ref[2:].split("/"):
            part = part.replace("~1", "/").replace("~0", "~")
            target = target.get(part, {}) if isinstance(target, dict) else {}
        node = target
    return node, seen


def field_info(schema, required=False, description=None):
    return {
        "type": schema.get("type"),
        "nullable": bool(schema.get("nullable", False)),
        "required": required,
        "enum": tuple(schema["enum"]) if "enum" in schema else None,
        "format": schema.get("format"),
        "description": (description if description is not None else schema.get("description") or "").strip(),
    }


def flatten_schema(schema, prefix, out, doc, required=False, seen=(), depth=0):
    """스키마를 '필드경로 → 속성 요약' 사전으로 편다."""
    schema, seen = deref(schema, doc, seen)
    if not isinstance(schema, dict) or depth > MAX_DEPTH:
        return
    for key in ("allOf", "oneOf", "anyOf"):
        for i, sub in enumerate(schema.get(key, [])):
            # allOf 는 합쳐지는 것이므로 같은 경로에 펼친다
            p = prefix if key == "allOf" else f"{prefix}<{key}{i}>"
            flatten_schema(sub, p, out, doc, False, seen, depth + 1)
    if prefix and (prefix not in out or schema.get("type")):
        out[prefix] = field_info(schema, required)
    req = set(schema.get("required", []))
    for name, sub in (schema.get("properties") or {}).items():
        flatten_schema(sub, f"{prefix}.{name}" if prefix else name, out, doc, name in req, seen, depth + 1)
    if "items" in schema:
        flatten_schema(schema["items"], f"{prefix}[]", out, doc, False, seen, depth + 1)


def op_fields(op, doc):
    """operation 하나를 비교 가능한 덩어리로 정리."""
    fields = {}
    for p in op.get("parameters", []):
        p, _ = deref(p, doc)
        if not isinstance(p, dict):
            continue
        if p.get("in") == "body":  # swagger 2.0 본문
            flat = {}
            flatten_schema(p.get("schema", {}), "", flat, doc)
            fields.update({f"body:{k}": v for k, v in flat.items()})
            continue
        sch, _ = deref(p.get("schema") or p, doc)  # swagger 2.0 은 schema 없이 type 을 바로 가짐
        sch = sch or {}
        fields[f"param:{p.get('in')}:{p.get('name')}"] = field_info(sch, p.get("required", False), p.get("description") or "")
    body, _ = deref(op.get("requestBody") or {}, doc)
    for c in ((body or {}).get("content") or {}).values():
        flat = {}
        flatten_schema(c.get("schema", {}), "", flat, doc)
        fields.update({f"body:{k}": v for k, v in flat.items()})
    for code, r in (op.get("responses") or {}).items():
        r, _ = deref(r, doc)
        r = r or {}
        fields[f"response:{code}"] = {"type": None, "nullable": False, "required": False, "enum": None,
                                      "format": None, "description": (r.get("description") or "").strip()}
        schemas = [c.get("schema", {}) for c in (r.get("content") or {}).values()]
        if "schema" in r:  # swagger 2.0
            schemas.append(r["schema"])
        for s in schemas:
            flat = {}
            flatten_schema(s, "", flat, doc)
            fields.update({f"response:{code}:{k}": v for k, v in flat.items()})
    return fields


def operations(spec):
    """'GET /orders' → operation. 경로 공통 parameters 도 합친다."""
    ops = {}
    for path, item in (spec.get("paths") or {}).items():
        item, _ = deref(item, spec)
        if not isinstance(item, dict):
            continue
        for m in METHODS:
            if m in item:
                op = dict(item[m])
                merged = {}
                for p in item.get("parameters", []) + op.get("parameters", []):
                    q, _ = deref(p, spec)
                    q = q or {}
                    merged[(q.get("in"), q.get("name"))] = p
                op["parameters"] = list(merged.values())
                ops[f"{m.upper()} {path}"] = op
    return ops


# ---------------------------------------------------------------- 리포트 글자

def service(tag):
    if not SERVICES:
        return None
    return SERVICES.get(tag, f"{tag} (서비스 확인 필요)")


def heading(tag):
    s = service(tag)
    return f"{s} · {tag}" if s else tag


def short(s, n=80):
    s = " ".join(s.split())
    return s if len(s) <= n else s[: n - 1] + "…"


def text_change(a, b, n=70):
    """두 문장에서 바뀐 부분만 앞뒤 조금 붙여 보여 준다."""
    a, b = " ".join(a.split()), " ".join(b.split())
    i = 0
    while i < min(len(a), len(b)) and a[i] == b[i]:
        i += 1
    j = 0
    while j < min(len(a), len(b)) - i and a[-1 - j] == b[-1 - j]:
        j += 1
    s0 = max(0, i - 15)

    def cut(t):
        mid = t[s0: len(t) - j + 15 if j > 15 else len(t)]
        mid = mid if len(mid) <= n else mid[: n - 1] + "…"
        return ("…" if s0 else "") + mid + ("…" if j > 15 else "")
    return f"“{cut(a)}” → “{cut(b)}”"


def describe_change(old, new):
    parts = []
    if old["type"] != new["type"]:
        parts.append(f"타입 `{old['type']}` → `{new['type']}`")
    if old["format"] != new["format"]:
        parts.append(f"format `{old['format']}` → `{new['format']}`")
    if old["required"] != new["required"]:
        parts.append("필수 → 선택" if old["required"] else "선택 → **필수**")
    if old["nullable"] != new["nullable"]:
        parts.append("null 허용 → 불가" if old["nullable"] else "**null 허용**")
    if old["enum"] != new["enum"]:
        o, n = set(old["enum"] or ()), set(new["enum"] or ())
        add = [x for x in (new["enum"] or ()) if x not in o]
        rem = [x for x in (old["enum"] or ()) if x not in n]
        bits = []
        if add:
            bits.append("추가 " + ", ".join(f"`{x}`" for x in add))
        if rem:
            bits.append("삭제 " + ", ".join(f"`{x}`" for x in rem))
        parts.append("**enum** " + (" / ".join(bits) if bits else "순서 변경"))
    desc = text_change(old["description"], new["description"]) if old["description"] != new["description"] else ""
    return "; ".join(parts), desc


def where(key):
    """'response:200:data.status' → ('응답 · 성공(200)', 'data.status')"""
    kind, _, rest = key.partition(":")
    if kind == "param":
        loc, _, name = rest.partition(":")
        return {"query": "요청 · 쿼리", "path": "요청 · 경로", "header": "요청 · 헤더",
                "cookie": "요청 · 쿠키"}.get(loc, f"요청 · {loc}"), name
    if kind == "body":
        return "요청 · 본문", rest
    code, _, field = rest.partition(":")
    label = f"응답 · 성공({code})" if code.startswith("2") else f"응답 · {code}"
    return label, field or "(응답 설명)"


def cell(t):
    return str(t).replace("|", "\\|").replace("\n", " ")


def first_tag(op):
    return (op.get("tags") or ["(태그 없음)"])[0]


def diff(old_spec, new_spec, old_label, new_label, title="API 명세 변경 비교"):
    oo, no = operations(old_spec), operations(new_spec)
    added = sorted(set(no) - set(oo))
    removed = sorted(set(oo) - set(no))
    changed = {}
    for key in sorted(set(oo) & set(no)):
        a, b = oo[key], no[key]
        rows = []  # (위치, 필드, 변경, 설명 문구 변경)
        if a.get("summary") != b.get("summary"):
            rows.append(("API 설명", "요약", "✏️ 요약 변경", f"“{a.get('summary')}” → “{b.get('summary')}”"))
        if (a.get("description") or "").strip() != (b.get("description") or "").strip():
            rows.append(("API 설명", "설명", "✏️ 설명 변경",
                         text_change(a.get("description") or "", b.get("description") or "", 120)))
        if a.get("deprecated") != b.get("deprecated"):
            rows.append(("API 설명", "deprecated", f"✏️ {a.get('deprecated', False)} → **{b.get('deprecated', False)}**", ""))
        fa, fb = op_fields(a, old_spec), op_fields(b, new_spec)
        for k in sorted(set(fb) - set(fa)):
            v = fb[k]
            extra = f", enum {', '.join(f'`{x}`' for x in v['enum'])}" if v["enum"] else ""
            req = " **필수**" if v["required"] else ""
            rows.append((*where(k), f"➕ 추가 `{v['type']}`{req}{extra}", short(v["description"], 60)))
        for k in sorted(set(fa) - set(fb)):
            rows.append((*where(k), "➖ 삭제", ""))
        for k in sorted(set(fa) & set(fb)):
            if fa[k] != fb[k]:
                main_change, desc = describe_change(fa[k], fb[k])
                rows.append((*where(k), "✏️ " + main_change if main_change else "✏️ 설명만", desc))
        if rows:
            changed[key] = first_tag(b), rows

    out = [
        f"# {title}",
        "",
        f"- 이전: {old_label}",
        f"- 이후: {new_label}",
        f"- API 수: {len(oo)} → {len(no)} · 추가 {len(added)} · 삭제 {len(removed)} · 변경 {len(changed)}",
    ]
    if changed:
        cnt = {}
        for tag, _ in changed.values():
            cnt[tag] = cnt.get(tag, 0) + 1
        ranked = sorted(cnt.items(), key=lambda x: (-x[1], x[0]))
        if SERVICES:
            out += ["", "| 서비스 | API 태그 | 바뀐 API 수 |", "| --- | --- | --- |"]
            out += [f"| {service(t)} | {t} | {n} |" for t, n in ranked]
        else:
            out += ["", "| API 태그 | 바뀐 API 수 |", "| --- | --- |"]
            out += [f"| {t} | {n} |" for t, n in ranked]
    out.append("")
    if added:
        out += ["## 추가된 API", "", "| API | 태그 | 요약 |", "| --- | --- | --- |"]
        out += [f"| `{k}` | {first_tag(no[k])} | {cell(no[k].get('summary', ''))} |" for k in added]
        out.append("")
    if removed:
        out += ["## 삭제된 API", "", "| API | 태그 | 요약 |", "| --- | --- | --- |"]
        out += [f"| `{k}` | {first_tag(oo[k])} | {cell(oo[k].get('summary', ''))} |" for k in removed]
        out.append("")
    if changed:
        out += ["## 변경된 API (태그별)", ""]
        by_tag = {}
        for k, (tag, lines) in changed.items():
            by_tag.setdefault(tag, []).append((k, lines))
        for tag in sorted(by_tag):
            out += [f"### {heading(tag)}", ""]
            out += ["| API | 요청/응답 | 필드 | 변경 | 설명 문구 변경 |", "| --- | --- | --- | --- | --- |"]
            for k, rows in by_tag[tag]:
                for i, (loc, field, change, desc) in enumerate(rows):
                    api = f"`{k}`" if i == 0 else ""
                    out.append(f"| {api} | {loc} | `{cell(field)}` | {cell(change)} | {cell(desc)} |")
            out.append("")
    if not (added or removed or changed):
        out.append("변경 없음.")
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------- 저장

def report_path(oid, nid, old_label):
    """<리포트 폴더>/API명세변경_<oid>→<nid>.md. 같은 이름에 다른 비교가 이미 있으면 _2, _3 …"""
    REPORTS.mkdir(parents=True, exist_ok=True)
    n = 1
    while True:
        path = REPORTS / f"{REPORT_PREFIX}{oid}→{nid}{'' if n == 1 else f'_{n}'}.md"
        if not path.exists() or f"- 이전: {old_label}\n" in path.read_text(encoding="utf-8"):
            return path
        n += 1


def is_todo_head(line):
    return line.startswith("## ") and (line[3:].startswith(TODO_TITLE) or "할 일" in line)


def keep_ai_section(path, text):
    """기존 문서에 AI가 쓴 할 일 섹션이 있으면 새 결과의 요약 바로 아래에 다시 넣는다.
    설정한 제목(todo_title)이나 '할 일' 이 들어간 ## 제목을 그 섹션으로 본다 (제목을 바꿔도 예전 리포트가 보존되도록)."""
    p = Path(path)
    if not p.exists():
        return text
    old = p.read_text(encoding="utf-8").split("\n")
    start = next((i for i, l in enumerate(old) if is_todo_head(l)), None)
    if start is None:
        return text
    end = next((i for i in range(start + 1, len(old)) if old[i].startswith("## ")), len(old))
    section = "\n".join(old[start:end]).rstrip() + "\n"
    new = text.split("\n")
    at = next((i for i, l in enumerate(new) if l.startswith("## ")), len(new))
    return "\n".join(new[:at]) + "\n" + section + "\n" + "\n".join(new[at:])


def make_all():
    """git 에 있는 모든 명세 버전의 이웃끼리 리포트를 만든다. 이미 있으면 건너뜀. 새로 만든 경로 목록을 돌려줌."""
    revs = spec_revs()[::-1]  # 오래된 순
    made = []
    for prev, cur in zip(revs, revs[1:]):
        oid, nid = rev_short(prev), rev_short(cur)
        path = report_path(oid, nid, rev_label(prev))
        if path.exists():
            print(f"있음: {path.name}")
            continue
        path.write_text(diff(load_rev(prev), load_rev(cur), rev_label(prev), rev_label(cur),
                             f"API 명세 변경 ({oid} → {nid})"), encoding="utf-8")
        print(f"저장: {path}")
        made.append(path)
    print(f"새로 만든 리포트 {len(made)}개 · 명세 버전 {len(revs)}개")
    return made


def update(cfg):
    """명세가 마지막 커밋과 다르면 ① 명세 커밋 ② 빠진 리포트 생성 ③ 리포트 커밋. push 는 하지 않음."""
    gitdir = Path(git("rev-parse", "--absolute-git-dir").strip())
    if (gitdir / "MERGE_HEAD").exists() or (gitdir / "rebase-merge").exists() or (gitdir / "rebase-apply").exists():
        print("merge/rebase 진행 중이라 건너뜀")
        return
    spec = REPO / SPEC
    if not spec.exists():
        die(f"명세 파일 없음: {spec}")
    tracked = subprocess.run(["git", "-C", str(REPO), "ls-files", "--error-unmatch", SPEC],
                             capture_output=True).returncode == 0
    has_head = subprocess.run(["git", "-C", str(REPO), "rev-parse", "--verify", "-q", "HEAD"],
                              capture_output=True).returncode == 0
    if tracked and has_head and subprocess.run(["git", "-C", str(REPO), "diff", "--quiet", "HEAD", "--", SPEC]).returncode == 0:
        print("명세 변경 없음 (마지막 커밋과 같음)")
        make_all()
        return
    try:
        ok = is_spec(parse_spec(spec.read_text(encoding="utf-8"), SPEC))
    except ValueError:
        ok = False
    if not ok:
        die("명세 파일이 올바른 OpenAPI 문서가 아님 (openapi/swagger 와 paths 가 있어야 함). 커밋하지 않음.")

    date = datetime.date.fromtimestamp(spec.stat().st_mtime).isoformat()  # 명세 날짜 = 파일을 바꾼 날
    git("add", "--", SPEC)
    git("commit", "-q", "-m", f"Docs: update API spec to {date} version", "--", SPEC)
    print("명세 커밋: " + git("log", "-1", "--format=%h %s").strip())

    global _IDS
    _IDS = None
    made = make_all()
    if not made:
        print("새 리포트 없음 (첫 버전이면 다음 명세부터 비교됨)")
        return
    try:
        rel = REPORTS.resolve().relative_to(REPO)
    except ValueError:
        print(f"리포트 폴더가 저장소 밖이라 리포트는 커밋하지 않음: {REPORTS}")
        return
    if not cfg.get("commit_reports", True):
        print("설정(commit_reports=false)에 따라 리포트는 커밋하지 않음")
        return
    latest = made[-1]
    summary = next((l[len("- API 수: "):] for l in latest.read_text(encoding="utf-8").splitlines()
                    if l.startswith("- API 수: ")), "")
    git("add", "--", str(rel))
    git("commit", "-q", "-m", f"Docs: add API spec diff report {latest.stem[len(REPORT_PREFIX):]}",
        "-m", summary, "--", str(rel))
    print("리포트 커밋: " + git("log", "-1", "--format=%h %s").strip())


# ---------------------------------------------------------------- 처음 설정 (--init)

def ask(q, default=""):
    try:
        s = input(f"{q}" + (f" [{default}]" if default else "") + ": ").strip()
    except (EOFError, KeyboardInterrupt):
        die("\n입력을 멈춰서 설정을 저장하지 않음")
    return s or default


def init(path: Path):
    if not sys.stdin.isatty():
        die(f"대화형 입력이 안 되는 환경임. config.example.json 을 {path} 로 복사해 직접 고침.")
    cfg = load_config(path)
    print(f"api-spec-diff 설정을 만듭니다 → {path}\n엔터만 누르면 [ ] 안의 값을 씀.\n")

    print("1) 명세 파일을 보관할 git 폴더. 버전 기록은 이 폴더의 git 커밋으로 남음.")
    print("   예: ~/work/shop-api-specs  (코드 저장소 안의 docs 폴더처럼 기존 저장소를 써도 됨)")
    repo = expand(ask("   폴더", cfg.get("spec_repo", "")))
    if not str(repo):
        die("폴더를 입력해야 함")
    if not repo.exists() and ask(f"   {repo} 가 없음. 만들까요? (y/n)", "y").lower() == "y":
        repo.mkdir(parents=True)
    if not (repo / ".git").exists():
        if ask("   git 저장소가 아님. 여기서 git init 할까요? (y/n)", "y").lower() != "y":
            die("명세 폴더는 git 저장소여야 함")
        subprocess.run(["git", "init", "-q", str(repo)], check=True)

    found = sorted(p.relative_to(repo).as_posix() for ext in ("json", "yaml", "yml")
                   for p in repo.glob(f"*.{ext}") if p.is_file())
    print("\n2) 명세 파일 이름 (폴더 안 경로). 새 명세를 받으면 항상 이 이름으로 덮어씀.")
    print("   예: shop-api.json")
    if found:
        print("   폴더에 있는 파일: " + ", ".join(found))
    spec = ask("   파일 이름", cfg.get("spec_file") or (found[0] if len(found) == 1 else ""))
    if not spec:
        die("파일 이름을 입력해야 함")

    print("\n3) 리포트를 저장할 폴더. 명세 폴더 안 경로 또는 절대 경로.")
    reports = ask("   폴더", cfg.get("reports_dir", "api-spec-reports"))
    commit = ask("   리포트도 git 에 자동 커밋할까요? (y/n)", "y" if cfg.get("commit_reports", True) else "n").lower() == "y"

    services, dirs = dict(cfg.get("services") or {}), code_dirs(cfg)
    sp = repo / spec
    if sp.exists():
        try:
            doc = parse_spec(sp.read_text(encoding="utf-8"), spec)
            tags = sorted({first_tag(op) for op in operations(doc).values()})
        except ValueError:
            tags = []
        if tags:
            print("\n4) (선택) API 태그를 우리 팀이 부르는 서비스 이름으로 연결. 엔터 = 건너뜀(태그 이름 그대로 표시).")
            for t in tags:
                v = ask(f"   태그 '{t}' → 서비스", services.get(t, ""))
                if v:
                    services[t] = v
    else:
        print("\n4) 명세 파일이 아직 없어 서비스 연결은 건너뜀. 나중에 --init 을 다시 실행하거나 config.json 을 고침.")
    if services:
        print("\n5) (선택) 서비스별로 이 API 를 쓰는 내 코드 폴더 (웹 · 앱 · 다른 서버 무엇이든).")
        print("   Claude 스킬이 할 일을 쓸 때 이 폴더를 검색함.")
        for s in sorted(set(services.values())):
            cur = dirs.get(s, [])
            v = ask(f"   '{s}' 코드 폴더 (여러 개면 쉼표)", ", ".join(cur) if isinstance(cur, list) else cur)
            if v:
                dirs[s] = [x.strip() for x in v.split(",") if x.strip()]

    print("\n6) Claude 가 리포트에 쓰는 할 일 섹션의 제목. 예: 프론트에서 할 일, 앱에서 할 일, 주문 서버에서 할 일")
    todo = ask("   제목", cfg.get("todo_title") or DEFAULT_TODO_TITLE).lstrip("#").strip() or DEFAULT_TODO_TITLE

    cfg.update({"spec_repo": str(repo).replace(str(Path.home()), "~", 1), "spec_file": spec,
                "reports_dir": reports, "commit_reports": commit, "services": services,
                "code_dirs": dirs, "todo_title": todo})
    cfg.pop("frontend", None)
    path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"\n저장: {path}\n다음: 새 명세를 {repo / spec} 에 덮어쓰고 `python3 {Path(__file__).name} --update`")


def check(cfg, path):
    print(f"도구 폴더: {HERE}")
    print(f"설정 파일: {path} ({'있음' if path.exists() else '없음 → --init 필요'})")
    print(f"명세 저장소: {REPO} ({'git 저장소' if REPO and (REPO / '.git').exists() else '확인 필요'})")
    sp = REPO / SPEC if REPO and SPEC else None
    print(f"명세 파일: {sp} ({'있음' if sp and sp.exists() else '없음'})")
    if sp and (REPO / ".git").exists():
        print(f"git 에 커밋된 명세 버전: {len(spec_revs())}개")
    print(f"리포트 폴더: {REPORTS}")
    print(f"할 일 섹션 제목: ## {TODO_TITLE}")
    print(f"서비스 연결: {len(SERVICES)}개 · 코드 폴더: {len(code_dirs(cfg))}개")
    for s, paths in code_dirs(cfg).items():
        for p in (paths if isinstance(paths, list) else [paths]):
            print(f"  - {s}: {p} ({'있음' if expand(p).exists() else '없음'})")


# ---------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(description="OpenAPI 명세 두 버전을 비교해 Markdown 리포트를 만든다. 자세한 내용은 README.md")
    ap.add_argument("--init", action="store_true", help="설정 파일을 대화형으로 만든다 (처음 한 번)")
    ap.add_argument("--check", action="store_true", help="설정과 경로가 맞는지 확인")
    ap.add_argument("--update", action="store_true", help="새 명세 커밋 + 빠진 리포트 생성 (+ 리포트 커밋)")
    ap.add_argument("--all", action="store_true", help="git 의 모든 명세 버전 이웃끼리 빠진 리포트를 만든다")
    ap.add_argument("--base", help="이전 버전 커밋")
    ap.add_argument("--head", help="이후 버전 커밋 (없으면 지금 파일)")
    ap.add_argument("--old", help="이전 명세 파일 (git 없이 파일 두 개 비교)")
    ap.add_argument("--new", help="이후 명세 파일")
    ap.add_argument("-o", "--output", help="이 경로로 저장")
    ap.add_argument("-s", "--save", action="store_true", help="리포트 폴더에 자동 이름으로 저장")
    ap.add_argument("--date", help="커밋 전 명세의 날짜 YYYY-MM-DD (없으면 오늘 + (작업중))")
    ap.add_argument("--config", help=f"설정 파일 경로 (기본 {DEFAULT_CONFIG})")
    ap.add_argument("--repo", help="명세 git 폴더 (설정 파일보다 우선)")
    ap.add_argument("--spec", help="명세 파일 이름 (설정 파일보다 우선)")
    ap.add_argument("--reports", help="리포트 폴더 (설정 파일보다 우선)")
    a = ap.parse_args()

    cfg_path = expand(a.config) if a.config else DEFAULT_CONFIG
    if a.init:
        init(cfg_path)
        return
    cfg = load_config(cfg_path)
    apply_config(cfg, a.repo, a.spec, a.reports)
    if a.check:
        check(cfg, cfg_path)
        return

    if a.old or a.new:
        if not (a.old and a.new):
            die("--old 와 --new 를 함께 줘야 함")
        old, new = load_file(a.old), load_file(a.new)
        ol, nl = a.old, a.new
        oid, nid = (mmdd(Path(x).stem) or Path(x).stem for x in (a.old, a.new))
        if REPO is None and not a.reports and not cfg.get("reports_dir"):
            globals()["REPORTS"] = Path.cwd() / "api-spec-reports"
    else:
        need_repo()
        if a.update:
            update(cfg)
            return
        if a.all:
            make_all()
            return
        today = f"{datetime.date.today():%m%d}(작업중)"
        if a.date:
            today = next_id(mmdd(a.date)) if mmdd(a.date) else a.date
        work_label = (f"{a.date} 명세 (작업 중인 파일, 아직 커밋 안 함)" if a.date else "작업 중인 파일 (아직 커밋 안 함)")
        work = REPO / SPEC
        if a.base:
            old, ol, oid = load_rev(a.base), rev_label(a.base), rev_short(a.base)
            if a.head:
                new, nl, nid = load_rev(a.head), rev_label(a.head), rev_short(a.head)
            else:
                new, nl, nid = load_file(work), work_label, today
        else:
            revs = spec_revs()
            tracked = bool(revs)
            changed = tracked and subprocess.run(["git", "-C", str(REPO), "diff", "--quiet", "HEAD", "--", SPEC]).returncode != 0
            if changed:
                old, ol, oid = load_rev("HEAD"), rev_label("HEAD"), rev_short("HEAD")
                new, nl, nid = load_file(work), work_label, today
            else:
                if len(revs) < 2:
                    die(f"{SPEC} 의 이전 버전이 git 에 없음. 비교하려면 명세 버전이 두 개 이상 커밋돼 있어야 함.")
                old, ol, oid = load_rev(revs[1]), rev_label(revs[1]), rev_short(revs[1])
                new, nl, nid = load_rev(revs[0]), rev_label(revs[0]), rev_short(revs[0])

    for d, name in ((old, ol), (new, nl)):
        if not is_spec(d):
            die(f"OpenAPI 문서가 아님 (openapi/swagger 와 paths 필요): {name}")
    text = diff(old, new, ol, nl, f"API 명세 변경 ({oid} → {nid})")
    if a.save and not a.output:
        a.output = str(report_path(oid, nid, ol))
    if a.output:
        Path(a.output).write_text(keep_ai_section(a.output, text), encoding="utf-8")
        print(f"저장: {a.output}")
    else:
        print(text)


if __name__ == "__main__":
    main()
