# Skutils Load Image

Loads an image picked with the **Choose image…** button and outputs it as a ComfyUI `IMAGE` together with a `MASK`, the source **Filename** (without extension) as a `STRING`, and the image `width`/`height` as `INT`s.

Picked files are uploaded to ComfyUI's **temp** folder (`temp/skutils_load_image/`), which ComfyUI clears on exit and on the next start — nothing is copied into the persistent `input` folder. The `source` field is read-only: it displays the picked file's name and cannot be typed into. URL loading and typed local paths are not supported.

## Overview

| | |
|---|---|
| **Python backend** | `skutils_load_image/__init__.py` + `skutils_load_image/skutils_load_image.py` |
| **Frontend extension** | `web/skutils_load_image.js` — **Choose image…** local file button with instant browser-side preview + resolution, read-only `source` field, preview restore on workflow load, and the in-node resolution readout (executed previews are rendered by ComfyUI from `ui.images`) |
| **Dependencies** | none beyond ComfyUI's own Pillow / NumPy / PyTorch |

Node name: **Skutils Load Image** · Category: `skkut-utils` (Nodes → Extensions → skkut-utils)

## Inputs and outputs

| Input | Type | Default | Description |
|---|---|---|---|
| `source` | `STRING` (read-only) | `""` | Set by **Choose image…** to the picked file's name (resolved inside `temp/skutils_load_image/`). Explicit `temp:<subfolder>/<name>` and legacy `input:<subfolder>/<name>` references are also accepted when loading saved workflows. The field is disabled in the UI |

| Output | Type | Description |
|---|---|---|
| `image` | `IMAGE` | `[1, H, W, 3]` float32 tensor, RGB, values 0–1. EXIF orientation is applied |
| `mask` | `MASK` | `[1, H, W]` float32: `1 − alpha` when the image has an alpha channel, otherwise a `1×64×64` zero mask (the same convention as ComfyUI's core **Load Image**) |
| `filename` | `STRING` | Basename of the loaded source **without its extension** (e.g. `photo` for `photo.png`; `archive.tar` for `archive.tar.gz`), falling back to `image` when there is no usable name |
| `width` | `INT` | Image width in pixels after EXIF orientation is applied (matches the `image` tensor width) |
| `height` | `INT` | Image height in pixels after EXIF orientation is applied (matches the `image` tensor height) |

Supported image formats: PNG, JPEG (incl. MPO), WebP, BMP, GIF, TIFF, ICO. The first frame is loaded for animated files.

## Preview and resolution readout

The node displays the loaded image **below its widgets** and a **resolution** line with the pixel size and megapixel count (e.g. `2048 × 1536 · 3.15 MP`).

### Picked files — instant preview before running

Click the **Choose image…** button on the node and pick a local image file. The browser shows the preview and resolution/MP readout immediately, before any run:

1. The frontend creates a temporary `blob:` URL for the picked file, reads its dimensions with an `<img>` element, and displays it in the node (Vue renderer: `LivePreview`; canvas renderer: the node image preview).
2. The file's bytes (never its filesystem path) are uploaded through ComfyUI's existing `POST /upload/image` route with `type=temp` and `subfolder=skutils_load_image`, so the file lands in `temp/skutils_load_image/`. Nothing is written to the `input` folder. ComfyUI clears its temp folder when it exits (and at the next start), so these copies do not accumulate across sessions. Duplicate content reuses the existing temp file; a name clash with different content gets ComfyUI's automatic `name (1).ext` rename.
3. The read-only `source` widget is set to the picked file's name (e.g. `photo.png`). The backend resolves a bare picked file name **only inside `temp/skutils_load_image/`** when the node runs. (If the upload response doesn't fit that shorthand, the frontend falls back to an explicit `temp:<subfolder>/<name>` reference.)
4. Saving the workflow keeps that file name/reference; reloading the workflow while the temp file still exists restores the preview and resolution/MP before running, using ComfyUI's existing `/view?type=temp` route (with a server-side WebP conversion fallback for formats the browser cannot display, e.g. TIFF). After ComfyUI exits the temp file is gone, so a saved workflow needs the image re-picked.
5. Legacy `input:<subfolder>/<name>` references (from earlier versions that uploaded to the `input` folder) are still resolved inside ComfyUI's `input` directory, so existing workflows keep working as long as that file exists.

### Preview on execution

When the node executes (for bare picked names, `temp:…` and legacy `input:…` references):

- **Image preview** — the backend decodes the image once (with EXIF orientation applied), saves a JPEG copy into ComfyUI's `temp` directory under a content-hash filename (`skutils_load_image_preview_<hash>.jpg`), and returns it in the node's `ui.images` output. ComfyUI's existing `/view` route serves that file and the frontend renders it in the node (canvas and Vue node renderers both support `ui.images`). Re-running the same image reuses the existing preview file. The JPEG is preview-only — the `image`/`mask` outputs are still the full-resolution decoded data.
- **Resolution readout** — the backend also returns `ui.skutils_load_image` with `width`, `height`, `megapixels` (1 MP = 1,000,000 pixels, matching **Skutils Resolution Calculator**) and a formatted `text`. `web/skutils_load_image.js` shows it in a read-only, non-serialised `resolution` widget (it is not stored in the workflow JSON and not sent to the server as an input). Resolution is measured after EXIF orientation is applied, so it matches the `image` output.
- **Timing** — the live pick preview is replaced by the executed output preview when the node runs; the backend readout refreshes the same resolution widget.

## How it works

1. `source` is trimmed. A string that starts with a URL scheme (`http://`, `https://`, `file://`, …) is rejected with a clear message — URL loading is not supported.
2. **Upload references** — `temp:<subfolder>/<name>` (ComfyUI temp directory) and `input:<subfolder>/<name>` (ComfyUI input directory, legacy), both case-insensitive prefixes, must be relative paths with no empty/dot/`..` segments, no colons and no leading slash. A bare picked file name (no `/`, `\` or `:`, image extension in the allowlist) is shorthand for `temp:skutils_load_image/<name>`. The path is joined to the relevant directory (`folder_paths.get_temp_directory()` / `folder_paths.get_input_directory()`), resolved with `os.path.realpath`, and required to satisfy `os.path.commonpath([root, candidate]) == root`. The extension must be in the image allowlist and the target must be a regular file. A missing temp file produces a clear "temp cleared on exit — choose the image again" error.
3. Anything else (typed absolute/UNC paths, relative paths, URLs) is rejected with `Unsupported image source. Click Choose image… to pick a local image.`
4. The file bytes are read with a hard 256 MiB cap, decoded with Pillow, checked against an image-format allowlist and a pixel-count cap, converted to a float32 RGB tensor, and the alpha channel (if present) becomes the inverted mask. `filename` is the basename without its extension.
5. A JPEG preview is written to ComfyUI's temp directory (content-hash filename, reused on repeat runs) and returned together with the resolution/megapixel info in the node's `ui` output. Preview write failures are logged and ignored — they never fail the node.

`IS_CHANGED` returns the file's `mtime_ns:size` for upload references (so an unchanged file keeps ComfyUI's cache), and `NaN` when the source is invalid or missing.

### Security / registry review notes

- **No HTTP routes are added** by this feature. The after-run preview is served by ComfyUI's existing `/view` route; the **Choose image…** picker uploads browser bytes through ComfyUI's existing `/upload/image` route with `type=temp` (no path is sent from the browser); preview-before-run for picked files uses a browser `blob:` URL or `/view?type=temp`. Legacy input references use `/view?type=input`.
- **No network calls.** The module never contacts a URL, resolves hosts or opens sockets — `socket`, `urllib`, `ipaddress` and `requests` are not imported; there are no environment-variable reads (`os.environ`/`os.getenv`) and no subprocess calls.
- **Only ComfyUI's own temp/input directories are read.** Upload references are confined to `folder_paths.get_temp_directory()` / `get_input_directory()`: absolute paths, colons, empty/dot/`..` segments and leading slashes are rejected before joining, then `os.path.realpath` + `os.path.commonpath` containment rejects symlink escapes. The file must pass the image-extension and regular-file checks; reads are capped at 256 MiB; only Pillow image decoders are invoked. Errors are logged server-side; node errors are generic fixed messages without raw exception text or paths. Arbitrary local paths (absolute/UNC) are not accepted.

## Configuration and tips

- **Use the Choose image… button** to load an image; the `source` field is read-only and only shows what the button (or a saved workflow) set.
- **Nothing persists in `input`:** picked files live in ComfyUI's temp folder and are cleared when ComfyUI exits (and on the next start). Re-pick the image after a restart if a saved workflow relied on it. Re-picking identical content within a session reuses the existing temp file.
- **Old input-folder copies:** `input:skutils_load_image/...` references from earlier versions still resolve inside ComfyUI's `input` folder. Re-pick the image to switch a node to temp, then you can delete the old files in `input/skutils_load_image/`.
- **Filename output** is the basename without its extension — convenient for feeding into filename-template tokens in **Skutils Save as Webp**.
- **Alpha masks**: a transparent PNG yields a `1 − alpha` mask (transparent = 1.0), like core Load Image. Images without alpha output a zero `64×64` mask.

## Troubleshooting

| Symptom | Cause / fix |
|---|---|
| Can't type a path/URL in `source` | By design: the field is read-only. Use **Choose image…** to pick a local file |
| `Unsupported image source. Click Choose image… to pick a local image.` | The saved/API `source` is a typed path or other unsupported value — pick the image again with **Choose image…** |
| `URLs are not supported. Click Choose image… to pick a local image.` | A saved/API `source` starts with a URL scheme — download the image and use **Choose image…** |
| `Unsupported image file extension.` | The file extension is not in the supported list; convert the file or use a supported extension |
| `Image is too large.` | File exceeds 256 MiB or dimensions exceed the pixel cap |
| `Could not decode the image.` | The bytes are not a valid image in a supported format |
| `Temp image file was not found. ComfyUI clears its temp folder on exit — choose the image again.` | The picked file was removed when ComfyUI exited/restarted (temp folder cleanup) — pick the image again with **Choose image…** |
| `Temp image reference is invalid.` / `Temp image reference is empty.` | A malformed `temp:…` reference (leading `/`, `..`, `:`, empty segment) — pick the file again with **Choose image…** |
| `Temp image reference could not be resolved.` | ComfyUI's temp directory could not be determined; check the server log |
| `Input image reference is invalid.` / `Input image reference is empty.` | The legacy `input:…` reference has a bad segment (leading `/`, `..`, `:`, empty segment) — pick the file again with **Choose image…** |
| `Input image reference could not be resolved.` | ComfyUI's input directory could not be determined; check the server log |
| `Input image file was not found.` | A legacy `input:…` reference points to a file that no longer exists in ComfyUI's input folder — pick the image again |
| `Preview unavailable` in the resolution line | A saved temp/input reference could not be loaded (e.g. the temp file was cleared on exit, or the format is unreadable) — pick the image again with **Choose image…** |
| Upload failed toast after choosing a file | The browser could not reach ComfyUI's `/upload/image` route (server stopped/restarted, or temp subfolder not writable) — check the server log and try again |
| Browser cannot preview a picked file (e.g. TIFF) | The node falls back to ComfyUI's `/view` WebP conversion; if that also fails, the image still loads when the node runs |
| No preview / resolution line yet | Pick a file with **Choose image…** for an instant preview, or run the node. If the node ran and only the image is missing, check the server log for `Could not write the image preview` (temp directory permissions/space) |
| `filename` has no extension | By design — the output is the source basename without its extension |

## Files

- `skutils_load_image/__init__.py` — registers the node mapping (`SkutilsLoadImage` → **Skutils Load Image**).
- `skutils_load_image/skutils_load_image.py` — node implementation, temp/input-reference validation, image decode, preview/info `ui` output, `IS_CHANGED` (no network code, no HTTP routes).
- `web/skutils_load_image.js` — frontend extension: the **Choose image…** file picker (instant local preview + resolution, temp upload through `/upload/image?type=temp`, bare file name in read-only `source`, preview restore on workflow load) and the read-only, non-serialised resolution/megapixel widget from `ui.skutils_load_image`.

See the [root README](../README.md) for installation instructions.
