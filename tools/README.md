# Reorganize Styles (local tool)

A maintenance utility for the Skutils Style Selector's organisation (style
order, section order, pins, recategorization). `--target` selects which file
Save writes:

- **`user`** (default) — your `user_styles.json` under ComfyUI's user
  directory or, while that file does not exist, beside `styles.json`
  (gitignored). The bundled `skutils_style_selector/styles.json` is never
  written.
- **`internal`** — the bundled `skutils_style_selector/styles.json` itself.
  The editor still shows the merged library (so an existing user-layer order
  and pins are visible and get baked in when you save), but the user file is
  only read, never written. User-only styles and overrides stay in the user
  layer.

It is **not** part of the ComfyUI plugin: nothing in the repo imports it and it
is excluded from the Comfy Registry package by `.comfyignore`. It *is* tracked
on GitHub, so anyone cloning the repo can use it.

See also the feature docs: [Skutils Style Selector](../docs/skutils-style-selector.md).

## Run

```bash
python tools/reorganize_styles.py                     # edit the user layer
python tools/reorganize_styles.py --target internal   # edit the bundled styles.json
```

The script prints a URL containing a one-run access token and opens it in your
browser. It binds only to `127.0.0.1`.

It resolves the user file with the plugin's own logic: `folder_paths` when
importable, then `COMFYUI_USER_DIR` / `COMFYUI_PATH`, ComfyUI Desktop's
`config.json` (`basePath`), and finally the checkout layout. The
user-directory file wins when it exists. Otherwise an existing **package-local**
`skutils_style_selector/user_styles.json` beside `styles.json` is used
(gitignored, created on first save); if neither exists, a new file is created
in the user directory, or package-locally when no user directory was found.
The plugin applies the same precedence, so both always agree. In
`--target internal` mode this file is read for the merged view but is not
written, so it is fine for it to be absent.

A separate development checkout therefore needs no explicit path in the usual
Desktop/portable setup. To target another profile or file:

```bash
python tools/reorganize_styles.py \
  --user-styles "C:/Programs/ComfyDocs/user/default/skkut_style_selector/user_styles.json"
```

A blank `user_styles.json` beside `styles.json` is also fine to create by hand
(the tool and plugin accept it as an empty user layer).

Options:

| Option | Meaning |
|---|---|
| `--target user\|internal` | Where Save writes (default `user`). `internal` rewrites the bundled `styles.json` itself; `user` edits the user styles file. |
| `--port N` | Port on `127.0.0.1` (default `8765`; `0` picks a free port) |
| `--library PATH` | Bundled `styles.json` (default `skutils_style_selector/styles.json`); read in both modes, written only with `--target internal` |
| `--user-styles PATH` | User styles file; overrides auto-detection. Read in both modes; written only with `--target user`; created on the first save in `user` mode |
| `--no-browser` | Don't open the browser automatically |

## What it does

- **Reorder styles** inside a section — drag a row by its `⠿` grip, use the
  `↑` / `↓` buttons for single steps, or `⤒` / `⤓` to send a style to the top
  or bottom. The picker shows styles in the saved order within each section.
- **Pin styles to anchor them** — click `📌` on a row. Pinning never changes
  the row's position: pin something in the middle and it stays there. A
  pinned row itself cannot be moved (its grip, `↑`, `↓`, `⤒` and `⤓` are
  disabled). Pinned styles that form the block at the very top of a section
  stay on top: `⤒` on an unpinned style lands directly **below** that block,
  skipping over any anchored styles further down. Click `📌` again to unpin
  (the row stays where it is). Sections with pins show a `📌 N` badge. Pins
  are stored per style in the user file's `layout.order`.
- **Recategorize a style** — use the dropdown on its row. It lists every
  section in the library, plus **＋ New section…** to create one. In
  `--target user` moving a bundled style stores a `section` override; in
  `--target internal` the bundled entry's `section` is rewritten; moving a
  user style updates its entry in the user layer.
- **Search** by name, section, source, or prompt text, and filter to one
  section. Matches are highlighted (case-insensitively) in each result's
  name, source, prompt, and section header, as well as in the full-size
  preview. Reordering is disabled while a search is active (the visible
  order would be ambiguous); use the `↑` / `↓` buttons or clear the search.
  Editing a bundled style in the picker is shown here as `bundled · edited`.
- **See each style clearly** — every row shows a **300 px thumbnail** and the
  style's **full prompt text**, with no truncation. Click any thumbnail (or
  focus it and press Enter/Space) to open the **full-size preview** at the
  image's native 512 px; the preview also shows the complete prompt. Use
  `←` / `→` (or the side arrows) to browse the currently visible list, and
  `Esc`, the `×`, or the backdrop to close.

The organizer edits organisation only. Create styles and change prompts,
negatives, templates, or thumbnails in the picker's editor inside ComfyUI.

## Saving

**Save** (or Ctrl+S) writes the file selected by `--target`, atomically:

- **`user`** — writes **only** the active `user_styles.json`. Before each
  write, the old user file is copied to a `backups/` folder next to it as
  `user-styles-<timestamp>.json`; the newest 20 backups are kept. The bundled
  `styles.json` is never modified — open the file before and after a save and
  it is byte-for-byte identical.
- **`internal`** — rewrites the bundled `skutils_style_selector/styles.json`:
  the top-level `sections` order and each bundled entry's position, `section`
  and `pinned` flag. Prompts, negatives, templates, thumbnails, sources,
  `version` and `credits` are left byte-for-byte as they were. A timestamped
  copy is written first to `tools/backups/styles-<timestamp>.json` (newest 20
  kept). The user styles file is never touched in this mode.

In `user` mode, reopen the picker in ComfyUI to see the changes: it fetches
the merged library on every open and the node reads it on every execution, so
**no ComfyUI restart is needed**. In `internal` mode, restart ComfyUI: the
bundled library is cached once per process. Until it restarts, the picker
still shows the previous bundled contents (with the user layer applied over
them).

## Notes

- In `internal` mode the user layer still overlays the rewritten `styles.json`
  at runtime. If a `user_styles.json` contains a `layout.order`, that order
  wins over the bundled order in the picker; delete or edit that file if the
  bundled order should be the one users see.
- `scripts/build_style_library.py` rewrites the bundled `styles.json` from the
  source packs and discards any organisation saved there by this tool. Your
  user-layer order, pins, overrides and styles survive that rebuild; the
  bundled order they were based on may change.
- If only the legacy `custom_styles.json` exists, it is read as the user
  layer; the first save migrates everything into `user_styles.json` and leaves
  the legacy file untouched.
- A corrupt user file is reported and refused, never overwritten. Fix the JSON
  or restore a backup.
- Orphaned layout entries (for styles removed by a plugin update) are kept in
  the file but ignored.

## Safety

- Binds only to `127.0.0.1` (loopback); other machines cannot reach it.
- Every request needs the random token printed at startup, so other web pages
  cannot read or overwrite the library through your browser.
- The server validates that the save payload contains every merged style
  exactly once and only known sections; a malformed payload is rejected
  without writing.
- The bundled library is loaded through the same parser/merge code the plugin
  uses, but it is only ever read.
