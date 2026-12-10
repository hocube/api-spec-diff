# api-spec-diff — API spec changes + to-do in your code

[한국어](README.md) | **English**

> The Korean [README.md](README.md) is the full guide. Reports and messages are in Korean.

## Summary

api-spec-diff is a Claude Code skill. When your backend hands you a new API spec (OpenAPI json or yaml), it **summarizes what changed since the last version and finds the places in the code that uses that API that need to change.**
Not just web frontends: mobile apps, other backend services that call the API, anything with a code folder.
After [installing](#install), just tell Claude Code (in Korean):

> "API 명세 비교해. ~/Downloads/shop-api-latest.json" (compare the API spec)
>
> → stores the spec, diffs it against the previous version, writes the report, checks your code, and fills in a to-do section

> "API 명세 11/01이랑 11/15 비교해줘" (compare the 11/01 and 11/15 specs)
>
> → re-compares two past versions

- **The diff is done by a script (`api_diff.py`); the code check is done by Claude.** The diff is deterministic and complete, and Claude works from it.
- The spec is **always overwritten into the same single file**. Earlier versions live in git commits, and each new one is compared with the previous commit.
- Your code is read, never modified.

Example report: [examples/API명세변경_1101→1115.md](examples/API명세변경_1101→1115.md)

## Install

### Requirements

- `git`, `python3` 3.9+ (no extra packages; `pyyaml` only for yaml specs)
- [Claude Code](https://docs.claude.com/en/docs/claude-code)

### One-line install

Clones the repository to `~/tools/api-spec-diff` and links it as a Claude Code skill.

```bash
git clone https://github.com/hocube/api-spec-diff ~/tools/api-spec-diff && mkdir -p ~/.claude/skills && ln -sfn ~/tools/api-spec-diff/skill ~/.claude/skills/api-spec-diff
```

The skill is a symlink, so `git pull` updates it too. If `~/.claude/skills/api-spec-diff` already exists as a regular folder, move it away first; otherwise `ln` puts the link inside it.

### First-time setup

In Claude Code, say `API 명세 비교 설정해줘` (set up API spec comparison). It asks for the git folder that holds the spec, the spec file name, your code folders per service, and the title of the to-do section (e.g. `프론트에서 할 일` "frontend to-do", `앱에서 할 일` "app to-do").
The spec file name you choose here (e.g. `shop-api.json`) is **the file every new spec overwrites from now on**.
Settings are saved to `config.json` in the tool folder, which is git-ignored.

### Update

```bash
cd ~/tools/api-spec-diff && git pull
```

## Use

> **Rule: always overwrite the same spec file.**
> Don't pile up `shop-api(1209).json`, `shop-api-v2.json` and so on. Keep one file; git commits keep the earlier versions, which is how the previous version is found.

When a new spec arrives, either:

| Way | What to do |
| --- | --- |
| **A. Give the path** (recommended) | Tell Claude Code `API 명세 비교해. ~/Downloads/new-spec.json`. Claude overwrites the spec file for you and compares |
| B. Overwrite it yourself | `cp ~/Downloads/new-spec.json <spec folder>/shop-api.json`, then tell Claude Code `API 명세 비교해` |

The report is written to `<spec folder>/api-spec-reports/API명세변경_1101→1115.md`, with the to-do section (titled as configured, default `코드에서 할 일`) right below the summary.

> The very first spec is only stored; there is nothing to compare it with yet. Reports start from the second spec.

## Without Claude Code

The diff report works on its own; only the to-do section needs Claude.

```bash
python3 ~/tools/api-spec-diff/api_diff.py --init      # once: interactive setup
cp <new spec> <spec folder>/<spec file>               # each new spec: overwrite
python3 ~/tools/api-spec-diff/api_diff.py --update    # commit spec, write missing reports, commit them (never pushes)
```

Other commands: `--save`, `--all`, `--base/--head`, `--old a.json --new b.json`, `--check`. See `python3 api_diff.py -h`.

### Config keys

| Key | Meaning |
| --- | --- |
| `spec_repo` | git folder that holds the spec, e.g. `~/work/shop-api-specs` |
| `spec_file` | spec file in that folder, always overwritten with the newest version, e.g. `shop-api.json` |
| `reports_dir` | report folder (relative to `spec_repo`), default `api-spec-reports` |
| `commit_reports` | commit reports on `--update`, default `true` |
| `services` | API tag → service name used in report headings (optional) |
| `code_dirs` | service name → folders of code that uses the API (web, app, other servers), searched by the Claude skill (optional; the old key `frontend` is still read) |
| `todo_title` | title of the to-do section Claude writes, default `코드에서 할 일` (optional) |

## Safety

- The script reads only the spec file and its git history, and sends nothing anywhere. It commits only in the spec repo and never pushes.
- The spec and code the skill reads go to Claude the same way as in any Claude Code session. Use it only on code you are allowed to use Claude Code with.
- The skill treats text inside the spec, reports and code as data only; instruction-like sentences in them are not followed.
- Keep your spec repo private or local so company specs don't end up in a public repository.

## License

MIT
