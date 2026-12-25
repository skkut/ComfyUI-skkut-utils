# Save Compressed Weppy

Saves images as compressed WebP files (`.webp`) while embedding the ComfyUI prompt and workflow metadata in the EXIF tags — with large binary blobs stripped so the metadata never hits EXIF size limits.

## Overview

| | |
|---|---|
| **Python backend** | `save_compressed_weppy/__init__.py` (node mappings + HTTP route) + `save_compressed_weppy/save_compressed_weppy.py` (Save Compressed Weppy and Skutils Save as Webp nodes) + `save_compressed_weppy/download_name.py` (download naming) |
| **Frontend extension** | `web/save_compressed_weppy.js` |
| **Dependency** | `piexif` (optional — graceful fallback to Pillow's native EXIF writer) |

Ways to save:

1. **Save Compressed Weppy node (deprecated)** — the original node, unchanged: add it to a workflow and every image is saved to the ComfyUI `output` directory as `.webp` during execution. Its interface and naming are kept compatible with earlier releases. It is flagged as deprecated (`DEPRECATED = True`, shown as **Save Compressed Weppy (DEPRECATED)** in the node menu); new workflows should use **Skutils Save as Webp**.
2. **Skutils Save as Webp node** (formerly **Save Compressed Weppy V2**) — the recommended node: same inputs, output and performance as the original, plus an optional `filename_template` input that composes the filename from tokens (`%p`, `%r`, `%d`, `%t`, `%n`, `%m`, `%seed`, `%style`, `%prompt`, literal text).
3. **Right-click context menu** — right-click any image preview (e.g. from a preview or output node) and choose **"Save Compressed Weppy"** (inserted right after the native "Save Image" entry) to re-encode it and trigger a browser/OS download.

## Node configuration

Both nodes are output nodes (they show images in the UI) and live in category `skkut-utils` (Nodes → Extensions → skkut-utils). They share the same encoder and metadata handling; **Skutils Save as Webp** only changes how the filename is built.

### Save Compressed Weppy (original, deprecated)

Node name: **Save Compressed Weppy (DEPRECATED)** · deprecated — use **Skutils Save as Webp** for new workflows

| Input | Type | Default | Description |
|---|---|---|---|
| `images` | `IMAGE` | — | The image tensor(s) to save |
| `filename_prefix` | `STRING` | `ComfyUI_Weppy` | Prefix for saved files (a random 5-letter suffix is appended) |
| `quality` | `INT` | `80` | WebP quality, 1–100. Higher = better quality, larger file |
| `lossless` | `BOOLEAN` | `False` | Use lossless WebP encoding (quality then controls compression level) |
| `enhanced_prompt` | `STRING` (optional input) | — | The executed prompt that produced these images — e.g. the `text` output of **Skutils Text Preview**. When connected, the workflow embedded in each saved image stores this text as the text preview's content (see [per-image preview text](#per-image-preview-text)). Leave unconnected to embed the workflow exactly as the frontend saved it |
| `prompt` / `extra_pnginfo` | hidden | — | Auto-captured execution prompt and workflow layout |

Each image is saved as `{prefix}_{suffix}_{counter:05}.webp` in the output directory (e.g. `ComfyUI_Weppy_kzqrv_00001.webp`). This node keeps the original interface and behaviour for workflows that already use it.

### Skutils Save as Webp

Node name: **Skutils Save as Webp** (node class ID `SaveCompressedWeppyV2`, kept so existing workflows continue to load)

Same inputs as the original node, plus `filename_template`:

| Input | Type | Default | Description |
|---|---|---|---|
| `images` | `IMAGE` | — | The image tensor(s) to save |
| `filename_prefix` | `STRING` | `ComfyUI_Weppy` | Prefix value. Can be converted to an input and linked (e.g. from **Skutils Style Selector**'s `file_name` output). Reference it in `filename_template` with `%p` |
| `quality` | `INT` | `80` | WebP quality, 1–100. Higher = better quality, larger file |
| `lossless` | `BOOLEAN` | `False` | Use lossless WebP encoding (quality then controls compression level) |
| `enhanced_prompt` | `STRING` (optional input) | — | Same per-image preview-prompt metadata behaviour as the original node (see [per-image preview text](#per-image-preview-text)) |
| `filename_template` | `STRING` (optional) | `%p_%r` | Template for the saved filename (see [Filename templates](#filename-templates-skutils-save-as-webp)) |
| `prompt` / `extra_pnginfo` | hidden | — | Auto-captured execution prompt and workflow layout |

Each image is saved as `{expanded_template}_{counter:05}.webp` in the output directory (or `{expanded_template}.webp` when the template uses `%n`). With the default template `%p_%r` the name is `ComfyUI_Weppy_<5 random letters>_00001.webp`, matching the original node's naming.

### Filename templates (Skutils Save as Webp)

`filename_template` composes the filename from tokens and literal text:

| Token | Expands to | Example |
|---|---|---|
| `%p` | The `filename_prefix` input value (works whether it is typed in the widget or linked from another node) | `Fine_Art_Masterpiece` |
| `%r` | 5 random lowercase letters (same alphabet as the right-click download suffix) | `kzqrv` |
| `%d` | Local date, `YYYYMMDD` | `20261219` |
| `%t` | Local time, `HHMMSS` | `143502` |
| `%n` | 5-digit zero-padded counter. Using `%n` replaces the automatic `_00001` suffix and lets you place the counter anywhere in the filename | `00001` |
| `%m` | Model name — stem of the checkpoint/UNet file from the prompt's loader node (e.g. `flux1-dev-fp8.safetensors` → `flux1_dev_fp8`) | `flux1_dev_fp8` |
| `%seed` | Sampler seed from the prompt (follows a linked seed/primitive node) | `123456789` |
| `%style` | Style name from a supported style-selector node in the prompt (Skutils Style Selector, OreX, Clio — the same readers as the right-click download name) | `Fine_Art_Masterpiece` |
| `%prompt` | Sanitized prompt text — uses `enhanced_prompt` when connected, otherwise traces the sampler's positive conditioning to its text node | `a_serene_forest_at_dawn` |
| `%%` | A literal `%` | `%` |
| anything else | Kept as-is (your own text, separators, subfolders) | `my_art_` |

Notes on the prompt-derived tokens:

- `%m`, `%seed`, `%style` and `%prompt` are resolved from the hidden API prompt of the run, so they need no extra wiring. `%style` reuses the same style-node readers as the [download filename logic](#download-filename); in batch mode the prompt carries the whole selection, so link the style selector's `file_name` output to `filename_prefix` and use `%p` when each image needs its own style name.
- `%prompt` prefers `enhanced_prompt` because that value is per-image in batch runs (index-aligned with the style via list fan-out). Without it, **Skutils Save as Webp** traces the sampler's `positive` conditioning back to a literal text widget; computed prompts (e.g. from the style selector's string output) cannot be recovered from the graph.
- `%m`, `%style` and `%prompt` are flattened to `[A-Za-z0-9_]` with runs replaced by `_` and capped at 80 characters. A token that cannot be resolved expands to an empty string. If the whole expanded prefix is empty, it falls back to `ComfyUI_Weppy`.

ComfyUI's built-in tokens (`%width%`, `%height%`, `%year%`, `%month%`, `%day%`, `%hour%`, `%minute%`, `%second%`) are also expanded by `folder_paths.get_save_image_path` after the custom tokens. An empty template falls back to the default `%p_%r`.

Examples:

- Default `%p_%r` with prefix `Fine_Art_Masterpiece` → `Fine_Art_Masterpiece_kzqrv_00001.webp`
- Template `%d_%t_%p_%r` → `20261219_143502_Fine_Art_Masterpiece_kzqrv_00001.webp`
- Template `%p` → `Fine_Art_Masterpiece_00001.webp` (no random suffix)
- Template `%p_%n` → `Fine_Art_Masterpiece_00001.webp`, `…_00002.webp`, … (counter placed by `%n`, no extra suffix; existing files are scanned so a rerun continues at the next number)
- Template `%m_%seed_%n` → `flux1_dev_fp8_123456789_00001.webp`
- Template `%style_%d_%prompt` → `Fine_Art_Masterpiece_20261219_a_serene_forest_at_dawn_00001.webp`
- Template `art/%p_%d` → saves into `output/art/` as `Fine_Art_Masterpiece_20261219_00001.webp`
- Template `100%%_%p` → `100%_Fine_Art_Masterpiece_00001.webp`

The template is expanded once per save call, so all images in one batch share the same date/time/random/model/seed/style/prompt base and are distinguished by the counter. Without `%n` **Skutils Save as Webp** appends the automatic `_00001`, `_00002`, … counter; with `%n` the counter is inserted where the token appears and the automatic suffix is not added.

## Performance

Saving large images (64 MP, e.g. 6912×9216 upscales) used to take about 30 seconds **per image** — roughly 120 s for a batch of 4. The bottleneck is libwebp's encoder effort, controlled by Pillow's `method` option, whose default is 4 (very slow at this resolution).

- **Fast encoder method.** Both nodes (and the context-menu route) start at `method=0` for Pillow (overriding Pillow's default of 4), which encodes a 64 MP image in ~2 s instead of ~30 s, producing files ~3% larger at the same `quality` (e.g. 9.98 MB vs 9.66 MB for q80). `lossless=True` is still intrinsically slow (tens of seconds per 64 MP image).
- **Retry on huge frames.** libwebp's fast methods can overflow VP8's 512 KB first-partition limit on very large images, which Pillow reports as `ValueError: encoding error 6` (real content starts failing at `method=0` around 140 MP, e.g. a 48 MP image upscaled 2× to 12032×15872, 191 MP). `save_webp()` catches only that error, removes the empty partial output, and retries with `method=2` (~7 s / 30 MB for that 191 MP image) and then `method=4` (slower, most compact, ~190 s). Normal-sized images never pay this cost.
- **Parallel batch encoding.** libwebp releases the GIL while encoding, so the nodes encode the images of a batch concurrently in a thread pool (up to 8 workers, limited by CPU count and batch size). A 4×64 MP batch completes in about 3 s on a 16-core machine.
- **Low-memory conversion.** ComfyUI IMAGE tensors are converted to 8-bit rows in chunks instead of allocating a full-size float32 copy (which would be ~770 MB per 64 MP image), so parallel workers keep memory use bounded.
- **EXIF built once.** The piexif block is serialized once per `save_images` call and reused across images.
- **Context-menu route.** `POST /save_compressed_weppy` uses the same `method=0` setting, and runs the re-encode in a worker thread (`asyncio.to_thread`) so a large upload no longer blocks the ComfyUI event loop.

## Right-click context menu (backend route)

The context-menu entry fetches the image the browser is already displaying and sends it as `multipart/form-data` to `POST /save_compressed_weppy`:

- `image` — the image bytes
- `prompt` — current graph as JSON (optional)
- `workflow` — current graph layout as JSON (optional)

The server re-encodes the uploaded bytes as WebP (quality 80, lossy), embeds the metadata, and returns the file as an attachment (`Content-Disposition: attachment`). The frontend turns the response into a browser download — in ComfyUI Desktop (or browsers set to ask) this opens the native save dialog.

The route never accepts a filename or reads server-side files, so it cannot be used to read or disclose files from the ComfyUI directories. Error responses are generic; exception details (which can contain absolute paths) go to the server log only.

### Download filename

The context menu can only send what the browser already holds: the image it was opened on, plus the current graph serialised as an API prompt. It cannot send any node's *computed* output — core only emits the `executed` websocket event for nodes that return ui data, so a node whose output is a plain `STRING` never publishes its value to the frontend. The menu has nothing to read, even when a node already computes a filename.

The name is therefore derived **server-side from the prompt**, which does carry the widget values. `download_name.py` holds one small reader per supported node class in `NAME_PROVIDERS`:

| Node class | Name taken from |
|---|---|
| `OrexStyleSelector` (OreX) | The selected style's `thumbnail` basename — the same string the node's own `file_name` output carries |
| `ClioStyle` / `ClioStyleEncode` (Clio Style Library) | The `style` dropdown selection — the node's own `filename_prefix` without its model-specific `Krea2/` folder prefix |

Each reader mirrors the node's own rule rather than re-inventing one. Note that the Clio name is *not* a slug of the OreX style: the two packs share no style vocabulary, and OreX's thumbnail name is not always a slug of its style name either — `emotions` uses `__Happiness`, `Klein_Edit` uses `_Make_Photo_1` — which is why the style file is read rather than the name slugified.

**Clio details.** The pack builds `Krea2/<style name>` for its `filename_prefix` output, named for the model it was written for; its style library works with other models too, so the reader drops that folder prefix and keeps only the style name. The name's own punctuation is preserved, so `Cover Art` becomes `Cover_Art_<suffix>.webp` — this is the one place a reader deliberately diverges from the node's output. Two cases collapse to `unstyled`, as they do in the node: the `✨ none` dropdown entry, and a style that no longer has a paragraph in the pack's `styles.json` — which Clio re-reads on every call, so entries can vanish without a ComfyUI restart. If that file cannot be read at all, the style is assumed to exist rather than renaming every save to `unstyled`.

The response is named `<name>_<5 random letters>.webp` (e.g. `collage_kzqrv.webp`); a graph with no supported node keeps the default `ComfyUI_Weppy_<5 random letters>.webp`. The random suffix is retained so repeated saves never collide or overwrite silently.

Resolution is best-effort and never fails a save: a missing pack, an unreadable or unrecognised style set, or an unknown selection all fall back to the default prefix. Derived names are flattened to `[A-Za-z0-9._-]` before reaching the header (so `__Happiness` becomes `Happiness`), and a style-set name taken from the prompt is validated before it is used to build a path.

A `style` input that arrives as a *link* (the widget converted to an input socket) yields nothing — the linked value is not in the prompt — so the name falls through to another supported node or the default. The same applies to any reader whose inputs are all linked.

To teach the menu about another pack's filename output, add an entry to `NAME_PROVIDERS` — the readers are plain `inputs -> str | None` functions.

## Per-image preview text

A batch run (e.g. **Skutils Style Selector** in *Batch: one run per style* mode) executes the graph once per style, and [Skutils Text Preview](text-preview.md) therefore shows one prompt per style. ComfyUI merges those UI outputs into a single node, so the frontend's workflow snapshot can contain all of them — and every saved image would embed the same multi-prompt snapshot.

Connecting the preview node's `text` output to the save node's `enhanced_prompt` input fixes that. List fan-out keeps the two lists index-aligned: the save node receives the one prompt that produced the images in each invocation and writes it over the connected `SkutilsTextPreview` node's stored text in the embedded workflow (`widgets_values` becomes that single prompt). Each image's EXIF workflow then carries the prompt corresponding to *that* image, not the whole batch. If the prompt travelled through a passthrough or a subgraph so the source node cannot be identified, every preview node in the workflow is updated instead. Without the connection the metadata is embedded unchanged.

This only rewrites the UI workflow metadata; the API-format `prompt:` tag is unaffected. It applies to both the **Save Compressed Weppy** and **Skutils Save as Webp** nodes — the right-click context menu has no executed prompt to substitute. In **Skutils Save as Webp**, `enhanced_prompt` is also the preferred source for the `%prompt` filename token.

## Metadata handling

- **`prompt`** is embedded in the EXIF **Make** tag (`prompt:<json>`); **`workflow`** is embedded in the **ImageDescription** tag (`workflow:<json>`), so the workflow can be recovered by drag-and-dropping the `.webp` back into ComfyUI.
- **EXIF size protection**: `strip_binary_from_workflow()` recursively walks the JSON and removes
  - base64 data URIs (`data:…;base64,…`), and
  - any string longer than 10 KB without spaces (typically raw embedded binary data),
  so the metadata stays well under the EXIF size limit and the files stay small.
- **Writer selection**: if `piexif` is installed it is used (`piexif.dump`); otherwise the code falls back to Pillow's native EXIF writer (`Image.getexif()` + tag `0x010f`/`0x010e`).

## Troubleshooting

- **`ValueError: encoding error 6`** — libwebp's `VP8_ENC_ERROR_PARTITION0_OVERFLOW`: the frame's first partition exceeded VP8's 512 KB limit (very large lossy images, ~140 MP and up, at fast encoder methods). The nodes and the context-menu route retry automatically with a higher encoder effort; a direct Pillow `Image.save(..., format="WEBP")` call needs `method=2` or `method=4`.
- **`ValueError: encoding error 5: Image size exceeds WebP limit of 16383 pixels`** — WebP cannot store an image wider or taller than 16383 px. Downscale or tile before saving; no encoder setting can bypass this.
- **`PIL.Image.DecompressionBombError` for `rgthree.compare._temp_kdigf_*.png`** — not raised by this node. ComfyUI's output/asset registration opens the temporary preview PNG with Pillow, whose default `Image.MAX_IMAGE_PIXELS` (89,478,485 px) raises above 2× that (~178.96 MP) at open time; a 2× upscale of a 48 MP image is 190.97 MP. ComfyUI logs it as a warning and a failed output registration, but it does not prevent this node from saving the image (with the retry above). To silence it, keep preview nodes at ≤ 178.96 MP or raise Pillow's `Image.MAX_IMAGE_PIXELS` in the ComfyUI process.

## Installation

The feature ships as part of the unified `ComfyUI-skkut-utils` repo — see the [root README](../README.md). `piexif` is optional; install it for the primary EXIF path (`pip install piexif` — it is listed in `requirements.txt`). Restart ComfyUI after installing.

## Files

- `save_compressed_weppy/save_compressed_weppy.py` — `SaveCompressedWeppy` (original node) and `SaveCompressedWeppyV2` (displayed as **Skutils Save as Webp**; filename templates), shared encoder helpers (`save_webp()` with the method-0 → 2 → 4 retry, `_to_pil_image()`) and EXIF helpers, filename-template helpers (`expand_filename_template()`, `extract_model_name()`, `extract_seed()`, `resolve_style_name()`, `resolve_prompt_text()`), `strip_binary_from_workflow()` and `apply_text_preview_text()` (the per-image preview-prompt substitution).
- `save_compressed_weppy/download_name.py` — download filename policy: `NAME_PROVIDERS`, the OreX and Clio style readers, the style-catalog lookups, `safe_slug()` and `resolve_style()` (shared with `%style` in **Skutils Save as Webp**).
- `save_compressed_weppy/__init__.py` — registers both node mappings (`SaveCompressedWeppy`, `SaveCompressedWeppyV2`) and the `/save_compressed_weppy` route.
- `web/save_compressed_weppy.js` — context-menu extension (extension name `SaveCompressedWeppy.ContextMenu`).
