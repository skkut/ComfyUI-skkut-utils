# Agents.md

Instructions for Claude Code (and other agents) working in this repository.

## Repo purpose

`ComfyUI-skkut-utils` is a **single unified ComfyUI custom node repo** that
collects small utilities that previously lived in separate repos
(`ComfyUI-Auto-DarkMode`, `ComfyUI-detailed-jobstatus`,
`ComfyUI-SaveCompressed-Weppy`). New utilities belong here, not in new repos.

## Repository layout

```
__init__.py                        # Root aggregator — the ONLY file ComfyUI imports
pyproject.toml                     # Comfy Registry package metadata ([tool.comfy])
.comfyignore                       # Files excluded from the registry package
.github/workflows/publish_action.yml  # Auto-publish to the Comfy Registry
auto_dark_mode/__init__.py         # Feature: OS theme detection + theme switching (Python backend)
detailed_jobstatus/__init__.py     # Feature: execution timer (web-only placeholder subpackage)
save_compressed_weppy/             # Feature: WebP saving (node + HTTP route)
    __init__.py                    #   registers node mapping + /save_compressed_weppy route
    save_compressed_weppy.py       #   node implementation
resolution_calculator/             # Feature: Skutils Resolution Calculator (node)
    __init__.py                    #   registers node mapping
    resolution_calculator.py       #   node implementation
skutils_style_selector/            # Feature: Skutils Style Selector (node + data + routes)
    __init__.py                    #   registers node mapping + guarded routes
    skutils_style_selector.py      #   node implementation
    library.py                     #   bundled/custom library, lookups, custom CRUD
    routes.py                      #   /skutils_style_selector/* endpoints
    styles.json                    #   GENERATED + hand-curated bundled library (committed)
    assets/thumbs/*.webp           #   bundled style thumbnails (committed)
    user_styles.json               #   dev-only user layer fallback (gitignored, never packaged)
web/                               # Single WEB_DIRECTORY: one JS file per feature
    auto_dark_mode.js
    jobTimer.js
    save_compressed_weppy.js
    skutils_style_selector.js
scripts/                           # Dev-only generators (excluded from the package)
tools/                             # Dev-only utilities (excluded from the package)
    reorganize_styles.py           #   visual editor for style layout (user layer by default; --target internal rewrites styles.json)
    README.md                      #   usage for the tools above
    backups/                       #   generated save backups (gitignored)
docs/                              # One markdown file per feature (see rule below)
Agents.md
README.md
requirements.txt
```

- Each feature is a **self-contained subpackage** at the repo root, named
  `snake_case`. The root `__init__.py` imports every feature subpackage so
  its import-time side effects (route registration, threads) run.
- All frontend extensions live in `web/`, one file per feature. The root
  `__init__.py` sets `WEB_DIRECTORY = "./web"` — this is the only
  WEB_DIRECTORY in the repo; feature subpackages must NOT declare their own.
- The root `__init__.py` owns `NODE_CLASS_MAPPINGS` /
  `NODE_DISPLAY_NAME_MAPPINGS` (aggregated from features), `WEB_DIRECTORY`
  and `__all__`.

## Documentation rule (mandatory)

**Every feature gets its own documentation file in `docs/`, named after the
feature in kebab-case** (`docs/<feature-name>.md`). When you add or
materially change a feature, create or update its doc file.

Doc content should cover: overview, how it works (architecture / data
flow), configuration, the files that implement it, and troubleshooting.
Link back to the root README for install instructions.

## Adding a new feature (checklist)

1. Create `new_feature/__init__.py` (Python backend, if any) and
   `web/new_feature.js` (frontend extension, if any).
2. Wire it up in the root `__init__.py` (`from . import new_feature` and,
   if it registers nodes, import its mappings).
3. Write `docs/new-feature.md` per the documentation rule above.
4. Update the feature list in the root `__init__.py` docstring and the root
   `README.md` (feature table + link to the new doc).
5. If the feature needs a Python package not already in `requirements.txt`,
   add it there (keep optional deps commented as optional).
6. Review the feature against the **Comfy security practices** below: no
   `subprocess` / `os.environ` / network calls in packaged code, no
   request-supplied file paths, and no paths or raw exception text in HTTP
   responses.

## Releasing to the Comfy Registry

Publishing is fully automated via GitHub Actions
(`.github/workflows/publish_action.yml`, using `Comfy-Org/publish-node-action`).
No local `comfy node publish` needed.

**Release flow:**

1. Bump `version` in `pyproject.toml` (semver `X.Y.Z`). Versions are immutable
   once published — never re-push an unchanged version.
2. Commit and push to `main`. The workflow fires only when `pyproject.toml`
   changes (or run manually via `workflow_dispatch`).

**Rules to remember:**

- Only git-tracked files get packaged — commit new files (feature subpackages,
  `web/` files) before releasing, or they are silently missing from the
  published package.
- `.comfyignore` excludes `docs/` and `Agents.md` from the package (they stay
  on GitHub).
- The action uses the `REGISTRY_ACCESS_TOKEN` repository secret (the publisher
  API key for `skkut`).
- Publisher ID `skkut` and package name `skkut-utils` are immutable — renaming
  either means a new registry package.
- A failed workflow run usually means the version was already published (did
  you bump?) or the token is missing.
- Before bumping the version, run the security pre-flight checks in **Comfy
  security practices** below.

## Comfy security practices (mandatory)

Every published version is scanned by the Comfy Registry and may also be
reviewed manually. **A single finding — even `severity: info` — marks the
version `NodeVersionStatusFlagged`**, and published versions are immutable, so
a fix always requires a new version. `comfy node validate` only runs ruff and
does not predict the registry scans. ComfyUI-Manager's `security_level`
setting only changes local install policy; it does not change registry status
or which code ComfyUI loads.

### Keep out of packaged code

Packaged code is every git-tracked file not excluded by `.comfyignore`
(`docs/`, `scripts/`, `tools/`, `Agents.md` are excluded). Grep the packaged
files before every release:

- **No process execution or dynamic code**: `subprocess`, `os.system`,
  `os.popen`, `os.exec*`, `eval`, `exec`, runtime package installs. Flagged as
  `python_command_injection_risk` / `any-code-execute`.
- **No environment-variable reads**: `os.environ`, `os.environ.get`,
  `os.getenv`. Reads are flagged as well as writes
  (`python_environment_manipulation`, tags `any-folder-access` /
  `system-modification`). Use `folder_paths`, fixed OS preference files,
  `os.path.expanduser`, or an explicit option instead.
- **No network calls** (`urllib`, `requests`, `socket`, ...) unless the
  feature truly needs them; if so, pin the host/scheme and document it for
  review (`python_network_operations`, `ssrf`). Watch for false positives in
  bundled JS (e.g. `.bind(`) and vendored dependency scans.
- **No obfuscation or scanner evasion.** Fix the design; do not hide calls
  with string tricks, `getattr`, base64, or similar.

### HTTP routes (manual review)

Routes registered on `PromptServer.instance.routes` are unauthenticated by
default — treat every route as externally reachable.

- **Never open a request-supplied path.** Prefer accepting the bytes directly
  (see `/save_compressed_weppy`, which takes the displayed image as a
  multipart upload). If a path is unavoidable, validate types, reject
  absolute paths, resolve with `os.path.realpath`, and require
  `os.path.commonpath([root, candidate]) == root` before reading; fail with a
  generic 404. Past flags: `arbitrary-file-read`, `path-traversal`.
- **Never return absolute paths or raw exception text.** Catch `OSError`,
  `UserLibraryError`, PIL errors, etc., log details server-side with
  `LOGGER.exception(...)`, and return a fixed message (e.g.
  `"Could not process image."`). Never put `str(e)` or path-bearing exception
  messages in an HTTP response — this is the `information-disclosure` policy.
- **Do not expose user data over unauthenticated routes.** User styles and
  overrides are user data; keep routes limited to what the UI needs and avoid
  new endpoints that return user files or private data.
- **Confine writes** to fixed plugin/user directories with validated input.
- **Keep backend and frontend in sync.** Route protocol changes require a
  matching `web/` change and a browser hard refresh; cached JS may still send
  the previous format.

### Registry status and review

- Check the registry (the undocumented `include_status_reason=true` exposes
  finding details):
  `curl -s "https://api.comfy.org/nodes/skkut-utils/versions?include_status_reason=true"`
- `Pending` resolves to `Active` (checks passed) or `Flagged`; a reviewer can
  add manual `policy-vX: <issue>` tags with no scanner findings (seen:
  `arbitrary-file-read`, `information-disclosure`, `reflag-pending-review`,
  `ssrf`). Flagged versions never auto-clear; fix, bump, and publish a new
  version. Old versions stay flagged permanently.
- Scans normally take ~90 minutes; manual review can take days. If a version
  is pending for more than ~2 hours or carries a manual policy tag without
  findings, request review in Comfy Org Discord `#security-review-council`
  and/or open a `Comfy-Org/registry-backend` issue with node ID, version,
  status reason, and the exact fix. Do not keep publishing versions hoping to
  clear a queue.
- `.comfyignore` keeps dev-only tooling (`scripts/`, `tools/`) out of the
  package. Dev/test scripts commonly contain `subprocess` / `urllib` /
  `os.environ`; never ship them, and add new dev-only files to `.comfyignore`.

### Current design constraints (from past findings)

- `/save_compressed_weppy` accepts the browser's displayed image as a
  multipart upload — no filename/path lookup and no server file reads. Do not
  reintroduce `filename` / `subfolder` file access.
- `auto_dark_mode` reads OS preferences directly (Windows registry, macOS
  plist, Gio/GTK/KDE config files) — no `subprocess`, no `os.environ`.
- `skutils_style_selector` resolves the user directory through `folder_paths`
  / Desktop `config.json` / checkout-relative paths — no env vars;
  `--user-styles` is the explicit override.
- Route errors are generic; exception details belong in server logs only.

## Conventions

- **Stable route/event names.** HTTP routes and WebSocket event names that
  pair Python with the frontend (e.g. `/auto-dark-mode/inject.js`,
  `auto-dark-mode.theme-changed`, `/save_compressed_weppy`) must be kept in
  sync between the backend and `web/`. Renaming one side breaks the other.
- **Do not rely on paths from the old separate repos** — everything has
  been consolidated here (e.g. `js/` dirs are now `web/`).
- **Dependencies**: only `piexif` (optional — code has a Pillow fallback).
  All other libraries (`aiohttp`, `PIL`, `numpy`, `folder_paths`, `server`)
  are ComfyUI's own or come with ComfyUI's environment.
- Frontend extensions use `import { app } from "../../scripts/app.js"`
  (browser) / `import { api } from "../../scripts/api.js"` — keep this
  relative path style for files in `web/`.
- Keep the repo installable by git-cloning into `ComfyUI/custom_nodes/`
  and restarting ComfyUI — no build step.
- Python code runs inside ComfyUI's process: import `server.PromptServer`,
  `folder_paths` etc. lazily or guarded (`try/except`) where a feature is
  optional.
