# api-spec-diff — API 명세 변경 정리 + 내 코드에서 할 일 찾기

**한국어** | [English](README.en.md)

## 요약

api-spec-diff 는 Claude Code 스킬임. 백엔드에서 새 API 명세(OpenAPI json · yaml)를 받으면 **이전 버전과 바뀐 점을 정리하고, 그 API 를 쓰는 내 코드에서 고쳐야 할 곳까지 찾아 줌.**
프론트 웹뿐 아니라 모바일 앱, 이 API 를 호출하는 다른 서버 등 코드 폴더만 있으면 무엇이든 대조할 수 있음.
[설치](#설치)한 뒤 Claude Code 에 이렇게 말하면 됨:

> "API 명세 비교해. ~/Downloads/shop-api-latest.json"
>
> → 명세 저장 · 직전 버전과 비교 · 리포트 생성 · 내 코드 대조 · "할 일" 작성까지 한 번에

> "API 명세 비교해. 12/04 명세야"
>
> → 명세 날짜를 12/04 로 기록하고 비교

> "API 명세 11/01이랑 11/15 비교해줘"
>
> → 지난 버전끼리 다시 비교

- **바뀐 점 정리는 스크립트(`api_diff.py`)가, 코드 대조는 Claude 가** 맡음. 비교 결과는 매번 같고 빠짐이 없으며, Claude 는 그 결과를 바탕으로 코드를 찾음.
- 명세는 **항상 같은 파일 하나에 덮어씀**. 이전 버전은 git 커밋으로 남고, 직전 커밋과 비교함.
- 대조하는 코드는 읽기만 하고 고치지 않음. 명세 저장소에 커밋만 하고 push 는 하지 않음.

결과 예시: [examples/API명세변경_1101→1115.md](examples/API명세변경_1101→1115.md)

## 설치

### 준비물

- `git`, `python3` (3.9 이상, 추가 패키지 없음. yaml 명세만 `pyyaml` 필요)
- [Claude Code](https://docs.claude.com/en/docs/claude-code)

### 한 줄 설치

저장소를 `~/tools/api-spec-diff` 에 받고, Claude Code 스킬로 연결함.

```bash
git clone https://github.com/hocube/api-spec-diff ~/tools/api-spec-diff && mkdir -p ~/.claude/skills && ln -sfn ~/tools/api-spec-diff/skill ~/.claude/skills/api-spec-diff
```

| 부분 | 하는 일 |
| --- | --- |
| `git clone …` | 도구를 `~/tools/api-spec-diff` 로 내려받음 |
| `mkdir -p ~/.claude/skills` | Claude Code 스킬 폴더를 만듦 (이미 있으면 그대로) |
| `ln -sfn …` | 스킬 폴더에 이 도구로 가는 바로가기를 만듦. 복사가 아니라서 `git pull` 하면 스킬도 같이 최신이 됨 |

> `~/.claude/skills/api-spec-diff` 가 이미 일반 폴더로 있으면 `ln` 이 그 안에 링크를 만들어 버림. 먼저 옮기거나 지운 뒤 실행함.

### 처음 설정

Claude Code 에서:

```text
API 명세 비교 설정해줘
```

명세를 보관할 git 폴더, 명세 파일 이름, 서비스별 코드 폴더, 할 일 섹션 제목(예: `프론트에서 할 일`, `앱에서 할 일`)을 물어봄. 답하면 끝.
여기서 정한 **명세 파일 이름(예: `shop-api.json`)이 앞으로 새 명세를 계속 덮어쓸 파일**임.
설정은 도구 폴더의 `config.json` 에 저장되고 git 에 올라가지 않음. 자세한 항목은 [설정 자세히](#설정-자세히).

### 업데이트

```bash
cd ~/tools/api-spec-diff && git pull
```

## 사용법

> **규칙: 명세는 항상 같은 파일 하나에 덮어씀.**
> `shop-api(1209).json`, `shop-api-v2.json` 처럼 새 이름으로 쌓지 않음. 파일은 하나로 두고, 이전 버전은 git 커밋으로 남음. 그래서 "직전 버전" 을 찾아 비교할 수 있음.

새 명세를 받으면 둘 중 하나로 함.

| 방법 | 하는 것 |
| --- | --- |
| **A. 경로를 같이 말하기** (추천) | Claude Code 에 `API 명세 비교해. ~/Downloads/받은-명세.json` → Claude 가 그 파일을 명세 파일에 대신 덮어쓰고 비교함 |
| B. 직접 덮어쓰고 말하기 | `cp ~/Downloads/받은-명세.json <명세 폴더>/shop-api.json` 으로 덮어쓴 뒤 Claude Code 에 `API 명세 비교해` |

리포트가 `<명세 폴더>/api-spec-reports/API명세변경_1101→1115.md` 로 생기고, 요약 바로 아래에 **할 일 섹션**(제목은 설정한 대로, 기본 `코드에서 할 일`)이 채워짐.

> 맨 처음 넣은 명세는 저장만 되고 리포트는 나오지 않음. 비교할 이전 버전이 없어서이고, 다음 명세부터 리포트가 나옴.

아래는 필요할 때 찾아보는 참고 내용임.

- [리포트 읽는 법](#리포트-읽는-법)
- [Claude Code 에게 하는 말](#claude-code-에게-하는-말)
- [설정 자세히](#설정-자세히)
- [Claude Code 없이 터미널로 쓰기](#claude-code-없이-터미널로-쓰기)
- [문제 해결](#문제-해결)
- [참고](#참고) (비교 범위와 한계, 안전, 폴더 구성)

---

## 리포트 읽는 법

### 파일 이름

`API명세변경_<이전 날짜>→<이후 날짜>.md` 형식이고, 날짜는 월일 4자리임. 예: `API명세변경_1101→1115.md` = 11/01판 → 11/15판.
같은 날 명세가 여러 번 바뀌면 `1115`, `1115-2`, `1115-3` 으로 구분함.

| 날짜를 가져오는 곳 | 설명 |
| --- | --- |
| 커밋끼리 비교할 때 | 커밋 메시지 속 날짜 (`--update` 가 `Docs: update API spec to 2026-11-15 version` 형식으로 넣어 줌). 없으면 커밋한 날 |
| 커밋과 지금 파일을 비교할 때 | `--date` 값. 없으면 오늘 날짜 + `(작업중)` |
| 파일 두 개를 비교할 때 | 파일 이름 속 날짜 (`shop-api-1115.json` → `1115`). 없으면 파일 이름 |

### 리포트 순서

**요약 → 할 일 (Claude Code 가 작성) → 추가된 API → 삭제된 API → 변경된 API**

변경된 API 는 서비스별 표로 나오고, 표 한 줄에 바뀐 필드 하나씩임.

| 칸 | 내용 |
| --- | --- |
| 요청/응답 | `요청 · 쿼리`(주소의 `?` 뒤), `요청 · 경로`(주소 중간), `요청 · 본문`(body), `응답 · 성공(200)`, `API 설명`(요약 · 설명 문장) |
| 필드 | 바뀐 필드의 경로. `items[].status` = `items` 배열 안의 `status` |
| 변경 | ➕ 추가 · ➖ 삭제 · ✏️ 변경 (타입, format, 필수 여부, null 허용, enum). `✏️ 설명만` = 규칙은 그대로이고 설명 문장만 바뀜 |
| 설명 문구 변경 | 설명 문장에서 바뀐 부분만 앞뒤로 잘라서 보여 줌 |

같은 비교를 다시 실행하면 리포트를 새로 쓰지만, 할 일 섹션은 그대로 남겨 둠.

---

## Claude Code 에게 하는 말

| 하고 싶은 것 | 말 |
| --- | --- |
| 새 명세 비교 (평소) | `API 명세 비교해` |
| 덮어쓰지 않고 파일 경로로 주기 | `API 명세 비교해. ~/Downloads/shop-api-latest.json` |
| 명세 날짜를 덮어쓴 날과 다르게 | `API 명세 비교해. 12/04 명세야` |
| 지난 버전끼리 다시 보기 | `API 명세 11/01이랑 11/15 비교해줘` |
| 처음 설정 · 설정 바꾸기 | `API 명세 비교 설정해줘` |

---

## 설정 자세히

설정은 도구 폴더에 있는 `config.json` 한 파일에 저장됨. 명세 위치와 서비스 구성은 사람마다 다르므로 각자 만듦.
이 파일은 `.gitignore` 에 들어 있어서 저장소에 올라가지 않음.

### 설정 방법 (셋 중 하나)

| 방법 | 하는 법 |
| --- | --- |
| Claude Code 에게 말하기 | `API 명세 비교 설정해줘` → 필요한 것을 물어본 뒤 설정 파일을 만들어 줌 |
| 터미널에서 대화형으로 | `python3 ~/tools/api-spec-diff/api_diff.py --init` |
| 직접 쓰기 | `config.example.json` 을 `config.json` 으로 복사해서 고침 |

`--init` 이 묻는 순서:

```text
1) 명세 파일을 보관할 git 폴더    : ~/work/shop-api-specs     (없으면 만들고 git init 까지 해 줌)
2) 명세 파일 이름                 : shop-api.json
3) 리포트를 저장할 폴더           : api-spec-reports           (엔터 = 기본값)
   리포트도 git 에 자동 커밋?     : y
4) (선택) 태그 '주문' → 서비스    : 쇼핑몰 웹
5) (선택) '쇼핑몰 웹' 코드 폴더   : ~/work/shop-web
6) 할 일 섹션 제목                : 프론트에서 할 일          (엔터 = 코드에서 할 일)
```

### 설정 항목

```json
{
  "spec_repo": "~/work/shop-api-specs",
  "spec_file": "shop-api.json",
  "reports_dir": "api-spec-reports",
  "commit_reports": true,
  "services": { "주문": "쇼핑몰 웹", "회원": "회원 앱" },
  "code_dirs": { "쇼핑몰 웹": ["~/work/shop-web"], "회원 앱": ["~/work/member-app"] },
  "todo_title": "프론트에서 할 일"
}
```

| 항목 | 뜻 | 비워 두면 |
| --- | --- | --- |
| `spec_repo` | 명세를 보관하는 **git 폴더**. 명세 전용 폴더를 새로 만들어도 되고, 기존 저장소(예: 코드 저장소의 `docs/`)를 써도 됨 | 필수 |
| `spec_file` | 그 폴더 안의 명세 파일 경로. 새 명세는 **항상 이 이름으로 덮어씀** (예: `shop-api.json`, `docs/openapi.yaml`) | 필수 |
| `reports_dir` | 리포트 폴더. 상대 경로로 적으면 `spec_repo` 기준 | `api-spec-reports` |
| `commit_reports` | `--update` 할 때 리포트도 커밋할지 | `true` |
| `services` | API 태그 → 팀에서 부르는 서비스 이름. 리포트의 요약 표와 소제목에 쓰임 | 태그 이름을 그대로 표시 |
| `code_dirs` | 서비스 → 이 API 를 쓰는 코드 폴더 목록 (웹 · 앱 · 다른 서버 무엇이든). Claude 가 할 일을 쓸 때 검색하는 곳. 예전 이름 `frontend` 도 읽음 | Claude 가 물어봄 |
| `todo_title` | Claude 가 리포트에 쓰는 할 일 섹션 제목. 예: `프론트에서 할 일`, `앱에서 할 일`, `주문 서버에서 할 일` | `코드에서 할 일` |

### 설정 확인

```bash
python3 ~/tools/api-spec-diff/api_diff.py --check
```

폴더 · 파일 · 코드 폴더가 실제로 있는지 하나씩 보여 줌.

---

## Claude Code 없이 터미널로 쓰기

비교 리포트는 Claude Code 없이도 만들 수 있음. 단 할 일 섹션은 채워지지 않음.

```bash
python3 ~/tools/api-spec-diff/api_diff.py --init      # 처음 한 번: 설정
cp ~/Downloads/받은-명세.json <명세 폴더>/<명세 파일>   # 명세를 받을 때마다: 덮어쓰고
python3 ~/tools/api-spec-diff/api_diff.py --update    #                      비교
```

`--update` 는 명세가 마지막 커밋과 다를 때만 ① 명세 커밋 ② 빠진 리포트 생성 ③ 리포트 커밋(설정으로 끌 수 있음)을 함. push 는 하지 않음.

### 터미널 명령 전체

명령 앞의 `python3 ~/tools/api-spec-diff/` 는 생략함.

| 구분 | 하고 싶은 것 | 명령 |
| --- | --- | --- |
| 기본 | 새 명세 커밋 + 리포트 생성 | `api_diff.py --update` |
| 기본 | 설정 확인 | `api_diff.py --check` |
| 기본 | 처음 설정 | `api_diff.py --init` |
| 저장 방식 | 최근 두 버전 비교를 리포트 폴더에 저장 | `api_diff.py --save` |
| 저장 방식 | 저장하지 않고 화면에만 출력 | `api_diff.py` |
| 저장 방식 | 원하는 경로로 저장 | `api_diff.py -o 경로.md` |
| 비교 대상 | 빠진 리포트 전부 만들기 | `api_diff.py --all` |
| 비교 대상 | 특정 커밋끼리 | `api_diff.py --base <이전 커밋> --head <이후 커밋> --save` |
| 비교 대상 | git 없이 파일 두 개 | `api_diff.py --old a.json --new b.json --save` |
| 날짜 | 커밋 전 명세에 날짜 붙이기 | `api_diff.py --save --date 2026-12-04` |
| 설정 바꾸기 | 다른 설정 파일 쓰기 | `api_diff.py --config 경로.json` (또는 환경변수 `API_SPEC_DIFF_CONFIG`) |
| 설정 바꾸기 | 이번 한 번만 설정값 바꾸기 | `--repo`, `--spec`, `--reports` |

---

## 문제 해결

| 증상 | 해결 |
| --- | --- |
| `명세 저장소와 파일이 정해지지 않음` | 설정이 없음. `--init` 을 실행하거나 Claude Code 에 `API 명세 비교 설정해줘` |
| `… 는 git 저장소가 아님` | 명세 폴더에서 `git init` |
| `이전 버전이 git 에 없음` / 리포트가 안 나옴 | 명세가 아직 한 버전뿐임. 다음 명세를 받으면 비교됨. 예전 파일이 있으면 그 파일을 먼저 넣고 `--update`, 그다음 최신 파일로 `--update` |
| 리포트에 `(서비스 확인 필요)` 가 나옴 | 처음 보는 태그임. `config.json` 의 `services` 에 추가 |
| `올바른 OpenAPI 문서가 아님` | 파일에 `openapi`(또는 `swagger`)와 `paths` 가 있는지 확인. 다운로드가 덜 됐거나 HTML 오류 페이지가 저장됐을 수 있음 |
| yaml 명세에서 오류 | `python3 -m pip install pyyaml` |
| 명세 날짜가 틀림 | 파일을 바꾼 날짜가 들어감. `touch -t 202612041200 shop-api.json` 으로 날짜를 맞춘 뒤 `--update` |
| 스킬 연결 후 Claude Code 가 도구를 못 찾음 | `~/.claude/skills/api-spec-diff` 가 링크인지 확인 (`ls -l ~/.claude/skills`). 일반 폴더면 지우고 다시 `ln -sfn` |

---

## 참고

### 비교 범위와 한계

- `get / post / put / patch / delete` API 와 그 파라미터 · 요청 본문 · 응답 스키마를 비교함. OpenAPI 3 과 Swagger 2.0 을 모두 읽음.
- 같은 문서 안의 `$ref`(`#/components/...`)는 따라가서 펼침. 서로 참조하는 스키마는 한 번만 펼침. 다른 파일을 가리키는 `$ref` 는 따라가지 않음.
- `components` 의 공통 스키마가 바뀐 것은 따로 보여 주지 않음. 대신 그 스키마를 쓰는 API 마다 바뀐 필드로 보여 줌.

### 안전

- 스크립트(`api_diff.py`)는 명세 파일과 명세 저장소의 git 기록만 읽고, 외부로 아무것도 보내지 않음.
- Claude 스킬이 읽은 명세와 코드는 평소 Claude Code 를 쓸 때와 같은 방식으로 Claude 에 전달됨. 회사 정책상 Claude Code 사용이 허용된 코드에만 씀.
- 명세 저장소에 커밋만 하고 push 는 하지 않음.
- Claude 스킬은 코드를 읽기만 하고 고치지 않음. `.env*` 파일은 읽지 않음.
- Claude 스킬은 명세 · 리포트 · 코드 안의 문장을 데이터로만 다룸. 명세 설명에 지시처럼 보이는 문장이 섞여 있어도 따르지 않음.
- 회사 명세가 공개 저장소에 올라가지 않도록, 명세 저장소는 팀의 비공개 저장소나 로컬 폴더를 씀.

### 폴더 구성

```text
api-spec-diff/
├── api_diff.py           비교 도구 (이 파일 하나로 동작)
├── config.example.json   설정 예시 → config.json 으로 복사해서 씀 (config.json 은 저장소에 올라가지 않음)
├── skill/SKILL.md        Claude Code 스킬
├── examples/             가짜 쇼핑몰 명세 두 버전과 결과 리포트
└── tests/                테스트: python3 -m unittest discover -s tests
```

### 라이선스

MIT
