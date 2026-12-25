# ComfyUI-skkut-utils

## About

**ComfyUI-skkut-utils** is a single-repo collection of small, practical utilities for [ComfyUI](https://github.com/comfyanonymous/ComfyUI). Instead of maintaining a dozen tiny custom-node repos — each with its own clone-and-install step — every utility lives here, installs together.

What's inside:

- **Auto Dark mode** — [Auto Dark Mode](docs/auto-dark-mode.md) keeps ComfyUI's colour palette in sync with your OS light/dark setting, in the browser and in ComfyUI Desktop.
- **Timer while generating** — [Detailed Job Status](docs/detailed-jobstatus.md) adds a floating, draggable timer that shows how long a job has been running or ran (not queued), with final status colours.
- **One settings section for everything** — [Settings](docs/settings.md) puts the switches for the automatic utilities in a dedicated **skkut-utils** section of ComfyUI's Settings dialog, instead of burying them in General. Currently: Auto Dark Mode and the Job Status timer.
- **Compressed WebP with metadata** — [Save Compressed Weppy](docs/save-compressed-weppy.md) exports compressed WebP with the prompt and workflow embedded, so dragging the image back into ComfyUI recovers the workflow that made it.
- **Load local images with a preview** — [Skutils Load Image](docs/skutils-load-image.md) loads an image picked with its **Choose image…** file picker, showing the preview, resolution and megapixels before running. Picked files are uploaded to ComfyUI's temp folder (cleared on exit). Returns `IMAGE`, `MASK`, the source filename (without extension) as `STRING`, and `width`/`height` as `INT`.
- **High Resolution Aspect ration selector** — [Skutils Resolution Calculator](docs/resolution-calculator.md) turns an aspect-ratio preset and a megapixel target into exact width/height values for an Empty Latent Image, with 20 presets spanning the SD1.5, SDXL, SD3/Flux and video-model ladders and a megapixel dropdown that also accepts any typed value.
- **Resizing optional images** — [Skutils Scale Image](docs/scale-to-total-pixels.md) is the built-in *Scale Image to Total Pixels* node with an **optional** image input, output dimensions snapped to multiples of 8/16/32/64/128, and `width`/`height` INT outputs, so an image slot you may leave empty no longer blocks the whole workflow from queueing.
- **Text Preview that is saved in the workflow** — [Skutils Text Preview](docs/text-preview.md) shows any text output right on the node *and* stores it as part of the saved JSON workflow, so opening the workflow again in ComfyUI (or drag & drop the respective image) brings the text back — no re-run, no external file. The built-in text preview does not save this info.
- **Style picker for prompts** — [Skutils Style Selector](docs/skutils-style-selector.md) is a visual picker over a bundled 2000+ style library (curated Clio + OreX sets, u/Dear-Spend-2865, Style Atlas, plus custom added styles). Select one or many styles in a large searchable panel, combine them into one prompt or batch one run per style, and get finished positive/negative prompts plus a filename-ready style name. Add your own styles in the in-panel editor.

**Design principles:**

- **Install once, get everything** — one `git clone` or install from the [Comfy Registry](https://registry.comfy.org), restart, done. No build step, no config files.
- **Small and self-contained** — each utility is an independent subpackage with its own docs; use one, or use them all.
- **Zero-config by default** — features just work on startup; nothing is intrusive until you use it.

Compatible with ComfyUI in the browser and the ComfyUI Desktop app, on Windows, macOS and Linux. MIT-licensed.

## Installation

1. Navigate to your ComfyUI custom nodes directory:

   ```bash
   cd ComfyUI/custom_nodes/
   ```

2. Clone this repository:

   ```bash
   git clone https://github.com/skkut/ComfyUI-skkut-utils.git
   ```

   Or install from the [Comfy Registry](https://registry.comfy.org) via **ComfyUI Manager** (search for `skkut-utils`).

3. (Optional) Install the optional dependency for the Weppy EXIF writer:

   ```bash
   pip install -r requirements.txt
   ```

4. Restart ComfyUI.

No build step. Everything except the Weppy node is zero-config and activates on startup.

## Available utils

| Utils | What it does | How to use |
|---|---|---|
| 🎨 **Auto Dark Mode** | Switches the ComfyUI theme to match the OS Light/Dark colour-scheme, in real time (browser + ComfyUI Desktop) | Automatic — toggle in **Settings → skkut-utils** |
| ⏱ **Detailed Job Status** | Floating, draggable execution timer (MM:SS) in the UI, timed from actual execution start | Automatic — toggle in **Settings → skkut-utils** |
| 🖼 **Save Compressed Weppy** | Saves images as compressed WebP with embedded prompt/workflow metadata; the optional `enhanced_prompt` input stores the matching prompt per image in batch runs. **Skutils Save as Webp** (formerly **Save Compressed Weppy V2**) adds the same node plus a `filename_template` input for token-based filenames (`%d`, `%t`, `%n`, `%m`, `%seed`, `%style`, `%prompt`, …). The original **Save Compressed Weppy** node is deprecated | Add the **Skutils Save as Webp** node (recommended; the original is kept as **Save Compressed Weppy (DEPRECATED)**), or right-click any image → "Save Compressed Weppy" |
| 📐 **Skutils Resolution Calculator** | Width/height from 20 aspect-ratio presets + a short megapixel dropdown (10 prominent presets from 0.5–20.0 MP, or any value via **Custom…**) — like the built-in Resolution Selector, with more options | Add the **Skutils Resolution Calculator** node and feed `width`/`height` into an Empty Latent Image |
| 🔍 **Skutils Scale Image** | The built-in *Scale Image to Total Pixels* node with an **optional** image input, a `multiple` dropdown (8/16/32/64/128) snapping output dimensions to model-friendly multiples, and `width`/`height` INT outputs — leave `image` unconnected and the node outputs nothing instead of failing prompt validation | Add the **Skutils Scale Image** node wherever you resize a reference image that may not always be supplied, and pick the `multiple` your model needs |
| 🖼 **Skutils Load Image** | Loads an image picked with the **Choose image…** button (the `source` field is read-only); outputs `IMAGE`, `MASK`, the source **Filename** (without extension) as `STRING`, and `width`/`height` as `INT`. Picking a local file previews it instantly with resolution + megapixels before running and uploads it to ComfyUI's **temp** folder (cleared on exit — no copies left in `input`). No URL loading, typed paths or network requests | Click **Choose image…** on the **Skutils Load Image** node, then run |
| 📝 **Skutils Text Preview** | Shows text in the node and stores it in the saved workflow JSON — reloading the workflow brings the displayed text back (no re-run). Its `text` input is optional; a run with no text clears the preview | Add the **Skutils Text Preview** node, connect a `STRING` into its `text` port (or leave it unconnected), run once, then save the workflow |
| 🎭 **Skutils Style Selector** | 2000+ bundled styles in a searchable visual picker; multi-select, combine or batch-per-style, positive + negative output, custom styles | Add the **Skutils Style Selector** node, click **Choose styles…**, select styles, then connect its `positive`/`negative` outputs to your text encoder |

---

### 🎨 Auto Dark Mode

**Description.** Detects the OS colour-scheme (Windows / macOS / Linux) on server startup and applies it to ComfyUI instantly, using the same palette loader as the *Settings → Appearance → Color Palette* menu. A background poll (every 3 s) and WebSocket push keep the UI in sync when you change the OS theme while ComfyUI is open, and a `matchMedia` listener covers browser-driven changes.

**How to use.** Nothing to configure or click — it just works. To turn it off, use **Settings → skkut-utils → Features → Auto Dark Mode**; disabling stops all automatic palette changes (the palette currently applied stays until you pick another one in *Settings → Appearance → Color Palette*). Diagnostics: look for the `skkut-utils/auto-dark-mode` logger in the server log (`Detected OS theme: …`) and `[frontend]` lines for browser-side events.

---

### ⏱ Detailed Job Status

**Description.** Shows a small floating widget in the bottom-right corner displaying how long the current job has been **executing** (not queued), in `MM:SS`. It appears when a run starts, ticks every second, and stays with the final status when the job finishes: **Running** (white) → **Completed** (green), **Error** (red), or **Stopped** (orange).

**How to use.** Nothing to configure — the timer appears automatically when a job starts. Drag it anywhere with the mouse; its position is remembered per browser between sessions. Turn it off in **Settings → skkut-utils → Features → Job Status Indicator**.

---

### 🖼 Save Compressed Weppy

**Description.** Saves images as compressed `.webp` files while embedding the ComfyUI prompt and workflow in the EXIF metadata (large base64 blobs are stripped automatically so the metadata stays within EXIF size limits). Three ways to use it:

1. **Skutils Save as Webp node** (Nodes → Extensions → skkut-utils; formerly **Save Compressed Weppy V2**) — the recommended node: every generated image is saved to the output directory during execution. Inputs: `images`, `filename_prefix` (default `ComfyUI_Weppy`), `quality` (1–100, default 80), `lossless` (default off), optional `enhanced_prompt`, and `filename_template` (default `%p_%r`, which reproduces the original naming). The template composes filenames from `%p` (the `filename_prefix` value), `%r` (random 5 letters), `%d` (date `YYYYMMDD`), `%t` (time `HHMMSS`), `%n` (5-digit counter, replaces the automatic suffix when used), `%m` (model name), `%seed` (sampler seed), `%style` (style name), `%prompt` (sanitized prompt), `%%` (literal `%`) and your own text. The prompt/workflow are captured automatically via hidden inputs. Connect **Skutils Text Preview**'s `text` output into `enhanced_prompt` to embed the prompt that produced each image — in a batch run this keeps each saved image's workflow to its own prompt instead of all selected styles' prompts.
2. **Save Compressed Weppy node (deprecated)** (Nodes → Extensions → skkut-utils) — the original node, kept compatible with existing workflows and flagged deprecated (`DEPRECATED = True`, menu name **Save Compressed Weppy (DEPRECATED)**): every generated image is saved as `{prefix}_{suffix}_{counter:05}.webp`. Its inputs are the same minus `filename_template`.
3. **Right-click any image preview** → **"Save Compressed Weppy"** (right next to the native "Save Image" entry) — re-encodes that image and triggers a download. In ComfyUI Desktop this opens the native save dialog. The download is named after the graph when a supported node supplies one (the OreX style selector's selected style → `collage_kzqrv.webp`, the Clio Style Library's style → `Cover_Art_kzqrv.webp`, the Skutils Style Selector's selection → `Anime_Style_kzqrv.webp`), and `ComfyUI_Weppy_<random>` otherwise.

Saved files keep their metadata: drag a `.webp` back into ComfyUI to recover the workflow that generated it.

---

### 🖼 Skutils Load Image

**Description.** Loads an image picked with its **Choose image…** button. Outputs `image` (`IMAGE`), `mask` (`MASK`, `1 − alpha` when alpha is present, otherwise a zero mask like core Load Image), `filename` (`STRING`, the source basename without its extension), and `width`/`height` (`INT`, pixels after EXIF orientation). The `source` field is read-only and shows the picked file's name. URL loading and typed local paths are not supported — the node only reads ComfyUI's own temp/input directories and makes no network requests.

**How to use.** Add **Skutils Load Image** (Nodes → Extensions → skkut-utils). Click **Choose image…** to pick a local file — its preview and resolution readout (e.g. `2048 × 1536 · 3.15 MP`) appear immediately before running. The file is uploaded to ComfyUI's **temp** folder (`temp/skutils_load_image/`, cleared on exit) and `source` shows just the picked file's name; nothing is copied to the `input` folder. Supported formats: PNG, JPEG, WebP, BMP, GIF, TIFF, ICO. See [docs/skutils-load-image.md](docs/skutils-load-image.md) for details and security notes.

---

### 📐 Skutils Resolution Calculator

**Description.** Calculates `width` and `height` for your Empty Latent Image from an **aspect-ratio preset** and a **megapixel target** — the same idea as the built-in *Resolution Selector* node, but with **20 presets** (the built-in's 8, the SD1.5/SDXL/SD3-Flux/video ladders, and ultra-wide/ultra-tall tiers) and a short **megapixel dropdown** of 10 prominent points from `0.5 MP` to `20.0 MP` that also accepts **any positive value**: choose **Custom…** in the dropdown and type anything else (e.g. `1.5`, `3.75`, `24`).

**How to use.** Add the **Skutils Resolution Calculator** node (Nodes → Extensions → skkut-utils), pick a preset such as `16:9 (Widescreen)` and a megapixel value — or choose **Custom…** and enter any number — and connect the `width`/`height` outputs to an Empty Latent Image. Each preset is anchored to its canonical ~1 MP resolution (e.g. `16:9` → `1344×768`, the SDXL/Flux widescreen), so `1.0 MP` reproduces the familiar values exactly. The advanced `multiple` input is a dropdown (8/16/32/64/128, default 8) — 8 divides all the others, so it works for every model family; pick 16/32/64 for Flux or video models.

---

### 🔍 Skutils Scale Image

**Description.** The built-in *Scale Image to Total Pixels* node, with an **optional `image` input**, its `resolution_steps` widget replaced by a **`multiple`** dropdown (`8`/`16`/`32`/`64`/`128`, default `8`) that snaps the output dimensions to model-friendly multiples, and **`width`/`height` INT outputs**. The core `upscale_method` / `megapixels` widgets, their ranges, defaults and the resize arithmetic are the built-in node's; with nothing plugged into `image` it returns `None` for all outputs and the workflow still queues instead of being rejected. Old workflows saved with `resolution_steps` are migrated (8/16/32/64/128 is kept as `multiple`, anything else falls back to 8).

**Why it exists.** ComfyUI validates a prompt's required inputs *before* it runs anything, and that validation is not lazy-aware: a node with an unconnected required input fails the whole submission even when it sits on a branch nothing will ever execute — so a switch that selects the other side does not protect it. Because the built-in node's `image` is required (and its body has no `None` guard either), wiring it to an image slot you may leave empty makes the entire workflow unqueueable. A switch after the resize cannot help, and feeding it a dummy image silently changes the result. This node removes the constraint instead of working around it.

**How to use.** Add the **Skutils Scale Image** node (Nodes → Extensions → skkut-utils) anywhere you would use the built-in one, and connect `image`. Pick the **`multiple`** your model needs (8 works for every family; 16/32/64/128 for Flux and video models) — the node snaps the final output dimensions to that multiple and reports them on the `width`/`height` outputs. When the slot may be empty, leave `image` unconnected — the node then outputs `None` for image/width/height, which propagates like any other value, so put it at the *end* of an optional branch (autogrow image containers such as `TextEncodeQwenImage21`'s `images` accept `None`; a plain required `IMAGE` input will not). See [docs/scale-to-total-pixels.md](docs/scale-to-total-pixels.md) for the full problem statement and the worked example.

---

### 📝 Skutils Text Preview

**Description.** Displays **any connected value as text** right on the node — strings as-is, booleans/numbers as text, tensors as a compact shape/dtype summary, containers pretty-printed — and, unlike the built-in display-only text-preview nodes, **stores the displayed text in the saved workflow JSON**. The converted text is written into the node's regular widget (via a small frontend extension), so a workflow save serializes it into the `.json` and a workflow load restores it: reopen the file later and the text is still there, without re-running.

**How to use.** Add the **Skutils Text Preview** node (Nodes → Extensions → skkut-utils), connect **any output** into its `text` port — a `STRING`, `BOOLEAN`, number, `IMAGE`, `LATENT`, etc. — and run the workflow once; the converted value then appears in a read-only text area in the node body. From then on, **Ctrl+S** — the text is part of the saved JSON (also when the workflow is embedded in an image, e.g. via Save Compressed Weppy). The `text` port is **optional**: if it is left unconnected (or the upstream value is empty), the next run clears the node body instead of failing prompt validation. The node also outputs the displayed text as a `STRING` — connect it to **Save Compressed Weppy**'s `enhanced_prompt` input so a batch run's images each embed the prompt that produced them. Caveat: like every node's widget values, it is not included in *Save (API format)* JSON.

---

### 🎭 Skutils Style Selector

**Description.** A visual style picker that combines the best parts of the Clio Style Library and OreX selectors: a large searchable panel with **434 styles in 17 categories**, multi-select with drag-to-reorder, **positive and negative** prompt output, and OreX-style **batch mode** (one downstream run per selected style). The library is bundled with the repo — nothing is read from other custom-node packs — and has been curated: duplicate styles removed, names normalized, sections reorganized, and every style given its own negative prompt.

**How to use.** Add the **Skutils Style Selector** node (Nodes → Extensions → skkut-utils). Connect a text node to its `positive` input socket (and optionally a base prompt to `negative`), then click **Choose styles…** and pick one or more styles. In the default **Combine styles** mode every selected style becomes one prompt; enable `batch_mode` to emit one positive/negative pair per style, in selection order, so the graph runs once per style. The outputs are `positive`, `negative` and a filename-safe `file_name` — the same name the right-click *Save Compressed Weppy* download uses. **＋ New style** in the panel adds your own custom style (name, section, prompt, negative, optional template and image URL), stored in `user_styles.json` under ComfyUI's user directory (or, in a developer checkout, beside `styles.json`) and editable/deletable later; bundled entries can be cloned. The advanced `template` (`{name}`, `{style}`, `{prompt}`) controls how the prose is wrapped.

---

## Repository layout

```
__init__.py                    # Root aggregator (WEB_DIRECTORY, node mappings)
auto_dark_mode/                # Util: Auto Dark Mode (Python backend)
detailed_jobstatus/            # Util: Detailed Job Status (web-only)
save_compressed_weppy/         # Util: Save Compressed Weppy (node + route)
resolution_calculator/         # Util: Skutils Resolution Calculator (node)
scale_to_total_pixels/         # Util: Skutils Scale Image (node)
skutils_load_image/            # Util: Skutils Load Image (node)
text_preview/                  # Util: Skutils Text Preview (node + frontend)
skutils_style_selector/        # Util: Skutils Style Selector (node + library + routes)
web/                           # Frontend extensions, one file per util
scripts/                       # Dev-only generators (excluded from the registry package)
docs/                          # Per-util documentation
```

Each utility is documented in detail in [docs/](docs/):

- [docs/settings.md](docs/settings.md) — the dedicated **skkut-utils** settings section and its feature toggles
- [docs/auto-dark-mode.md](docs/auto-dark-mode.md) — how theme detection, injection and the WebSocket push work, plus troubleshooting
- [docs/detailed-jobstatus.md](docs/detailed-jobstatus.md) — event handling, completion detection, widget behaviour
- [docs/save-compressed-weppy.md](docs/save-compressed-weppy.md) — node inputs, context-menu flow, EXIF metadata strategy
- [docs/resolution-calculator.md](docs/resolution-calculator.md) — preset table, megapixel dropdown, calculation math
- [docs/scale-to-total-pixels.md](docs/scale-to-total-pixels.md) — the problem statement, why the built-in node's required input blocks optional slots, and how the `None` passthrough behaves
- [docs/skutils-load-image.md](docs/skutils-load-image.md) — the Choose image picker, temp uploads, validation and security policy, outputs and troubleshooting
- [docs/text-preview.md](docs/text-preview.md) — how the displayed text is stored in the workflow JSON, what is/isn't saved
- [docs/skutils-style-selector.md](docs/skutils-style-selector.md) — picker usage, composition and batch rules, custom-style schema/storage, bundled-library sources and credits

See [Agents.md](Agents.md) for the repo conventions (layout, docs rule, how to add a util).

## License

[MIT](LICENSE)
