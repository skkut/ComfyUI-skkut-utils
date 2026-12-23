import concurrent.futures
import datetime
import os
import json
import random
import re
import numpy as np
from PIL import Image
import folder_paths

TEXT_PREVIEW_NODE = "SkutilsTextPreview"

# libwebp "method" controls compression effort. Pillow's default is 4, which
# takes ~30 s for a single 64 MP image; method 0 encodes the same image in
# ~2 s with only a few percent larger files.
WEBP_METHOD = 0
# Fast methods can overflow the VP8 512 KB first-partition limit on very
# large frames (Pillow raises ValueError "encoding error 6", seen at ~140 MP
# and up). Higher efforts pack modes more compactly, so a failed encode is
# retried with these before giving up.
WEBP_FALLBACK_METHODS = (2, 4)
_PARTITION0_OVERFLOW = "encoding error 6"
MAX_ENCODE_WORKERS = 8

DEFAULT_FILENAME_PREFIX = "ComfyUI_Weppy"
DEFAULT_FILENAME_TEMPLATE = "%p_%r"
# Same alphabet as download_name.py (sic — the pack has always skipped "w").
_RANDOM_ALPHABET = "abcdefghijklmnopqrstupvxyz"
_RANDOM_LEN = 5
# Stand-in for %n until the collision counter is known.
_COUNTER_MARKER = "__WEPPY_COUNTER__"
# Single-letter tokens: %p prefix, %r random, %d date, %t time, %n counter,
# %m model. Word tokens: %seed, %style, %prompt, plus %% literal percent.
# A token followed by a letter is left alone so ComfyUI's own %width%,
# %year%, %day%, %second% (expanded later by folder_paths) are not corrupted.
_FILENAME_TOKEN_RE = re.compile(
    r"%(seed|style|prompt)(?![A-Za-z])|%(p|r|d|t|n|m)(?![A-Za-z])|%%"
)
_MODEL_EXTENSIONS = {".safetensors", ".ckpt", ".pt", ".pth", ".bin", ".gguf", ".sft", ".onnx"}
_MODEL_KEYS = ("ckpt_name", "unet_name", "diffusion_model", "model", "model_name", "model_path")
_SEED_KEYS = ("seed", "noise_seed", "seed_value")
_MAX_TOKEN_LEN = 80


def _sanitize_token(text, max_len=_MAX_TOKEN_LEN):
    """Flatten text into a filename-safe slug of at most ``max_len`` chars."""
    slug = re.sub(r"[^A-Za-z0-9]+", "_", str(text)).strip("_")
    return slug[:max_len].rstrip("_")


def _token_kind(match):
    return match.group(1) or match.group(2) or "%"


def template_uses_counter(template):
    """Whether the template contains a real ``%n`` token."""
    if not isinstance(template, str) or not template:
        template = DEFAULT_FILENAME_TEMPLATE
    return any(_token_kind(m) == "n" for m in _FILENAME_TOKEN_RE.finditer(template))


def expand_filename_template(template, prefix, now=None, model="", seed="", style="",
                             prompt_text="", counter=None):
    """Expand ``filename_template`` tokens into a filename prefix.

    Tokens:
      %p      value of the ``filename_prefix`` input
      %r      5 random lowercase letters
      %d      local date, YYYYMMDD
      %t      local time, HHMMSS
      %n      5-digit counter (placeholder until the caller resolves it)
      %m      model name (stem of the prompt's loader checkpoint/UNet)
      %seed   sampler seed from the prompt
      %style  style name from a supported style-selector node
      %prompt sanitized prompt text (enhanced_prompt, else prompt graph)
      %%      a literal percent sign

    Any other text is kept as-is. ComfyUI's built-in %width%, %height%,
    %year%, %month%, %day%, %hour%, %minute%, %second% tokens are left for
    ``folder_paths.get_save_image_path`` to expand.
    """
    if not isinstance(template, str) or not template:
        template = DEFAULT_FILENAME_TEMPLATE
    if prefix is None:
        prefix = ""
    elif not isinstance(prefix, str):
        prefix = str(prefix)
    now = now or datetime.datetime.now()
    values = {
        "p": prefix,
        "r": "".join(random.choice(_RANDOM_ALPHABET) for _ in range(_RANDOM_LEN)),
        "d": now.strftime("%Y%m%d"),
        "t": now.strftime("%H%M%S"),
        "n": _COUNTER_MARKER if counter is None else f"{int(counter):05d}",
        "m": _sanitize_token(model),
        "seed": "" if seed is None else str(seed),
        "style": _sanitize_token(style),
        "prompt": _sanitize_token(prompt_text),
        "%": "%",
    }
    return _FILENAME_TOKEN_RE.sub(lambda m: values[_token_kind(m)], template)


def next_counter_for_pattern(folder, filename_with_marker):
    """Next counter for a filename containing the ``%n`` marker."""
    marker = re.escape(_COUNTER_MARKER)
    escaped = r"(\d+)".join(re.escape(filename_with_marker).split(marker))
    flags = re.IGNORECASE if os.name == "nt" else 0
    pattern = re.compile(rf"^{escaped}\.webp$", flags)
    highest = 0
    try:
        names = os.listdir(folder)
    except OSError:
        names = []
    for name in names:
        match = pattern.match(name)
        if not match:
            continue
        try:
            highest = max(highest, int(match.group(1)))
        except (TypeError, ValueError):
            continue
    return highest + 1


def _resolve_prompt_input(prompt, value, keys, depth=0):
    """Return a literal widget value, following API-prompt links when needed."""
    if isinstance(value, str):
        return value
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return value
    if depth < 3 and isinstance(value, (list, tuple)) and len(value) == 2:
        node = prompt.get(str(value[0]))
        if isinstance(node, dict):
            inputs = node.get("inputs")
            if isinstance(inputs, dict):
                for key in keys:
                    if key in inputs:
                        resolved = _resolve_prompt_input(prompt, inputs[key], keys, depth + 1)
                        if resolved is not None:
                            return resolved
    return None


def extract_model_name(prompt):
    """Best-effort model name from the prompt's loader node(s)."""
    if not isinstance(prompt, dict):
        return ""
    resolve_keys = _MODEL_KEYS + ("value", "name", "string")
    for key in _MODEL_KEYS:
        for node in prompt.values():
            if not isinstance(node, dict):
                continue
            class_type = str(node.get("class_type") or "").lower()
            if any(part in class_type for part in ("vae", "lora", "clip", "controlnet", "upscale")):
                continue
            inputs = node.get("inputs")
            if not isinstance(inputs, dict) or key not in inputs:
                continue
            raw = _resolve_prompt_input(prompt, inputs[key], resolve_keys)
            if not isinstance(raw, str) or not raw.strip():
                continue
            base = os.path.basename(raw.strip().replace("\\", "/"))
            stem, ext = os.path.splitext(base)
            if ext.lower() in _MODEL_EXTENSIONS:
                base = stem
            slug = _sanitize_token(base)
            if slug:
                return slug
    return ""


def extract_seed(prompt):
    """Best-effort sampler seed from the prompt (as a string), or ''."""
    if not isinstance(prompt, dict):
        return ""
    resolve_keys = _SEED_KEYS + ("value", "int", "number")

    def find(prefer_samplers):
        for node in prompt.values():
            if not isinstance(node, dict):
                continue
            inputs = node.get("inputs")
            if not isinstance(inputs, dict):
                continue
            class_type = str(node.get("class_type") or "").lower()
            samplerish = any(part in class_type for part in ("sampler", "noise", "guider"))
            if prefer_samplers and not samplerish:
                continue
            for key in _SEED_KEYS:
                if key not in inputs:
                    continue
                value = _resolve_prompt_input(prompt, inputs[key], resolve_keys)
                if isinstance(value, bool):
                    continue
                if isinstance(value, (int, float)):
                    return str(int(value))
                if isinstance(value, str) and value.strip().lstrip("-").isdigit():
                    return value.strip()
        return ""

    return find(True) or find(False)


def resolve_style_name(prompt):
    """Style name from a supported style-selector node in the prompt, or ''."""
    try:
        from .download_name import resolve_style
    except ImportError:
        return ""
    try:
        return resolve_style(prompt) or ""
    except Exception:
        return ""


def _linked_prompt_node(prompt, link):
    if isinstance(link, (list, tuple)) and len(link) == 2 and isinstance(link[0], (str, int)):
        node = prompt.get(str(link[0]))
        if isinstance(node, dict):
            return node
    return None


def _trace_conditioning_text(prompt, node, depth=0):
    if depth > 6 or not isinstance(node, dict):
        return None
    inputs = node.get("inputs")
    if not isinstance(inputs, dict):
        return None
    for key in ("text", "text_g", "text_l", "prompt", "value", "string"):
        value = inputs.get(key)
        if isinstance(value, str) and value.strip():
            return value
        linked = _linked_prompt_node(prompt, value)
        if linked is not None:
            found = _trace_conditioning_text(prompt, linked, depth + 1)
            if found:
                return found
    for key in ("positive", "conditioning", "conditioning_1", "conditioning_to", "conditioning_from"):
        linked = _linked_prompt_node(prompt, inputs.get(key))
        if linked is not None:
            found = _trace_conditioning_text(prompt, linked, depth + 1)
            if found:
                return found
    return None


def _prompt_text_from_graph(prompt):
    if not isinstance(prompt, dict):
        return ""
    nodes = [node for node in prompt.values() if isinstance(node, dict)]
    preferred = [
        node for node in nodes
        if any(part in str(node.get("class_type") or "").lower() for part in ("sampler", "guider"))
    ]
    for group in (preferred, nodes):
        for node in group:
            inputs = node.get("inputs")
            if not isinstance(inputs, dict) or "positive" not in inputs:
                continue
            linked = _linked_prompt_node(prompt, inputs.get("positive"))
            text = _trace_conditioning_text(prompt, linked)
            if text:
                return text
    for node in nodes:
        inputs = node.get("inputs")
        if not isinstance(inputs, dict):
            continue
        if "cliptextencode" not in str(node.get("class_type") or "").lower():
            continue
        for key in ("text", "text_g", "text_l"):
            value = inputs.get(key)
            if isinstance(value, str) and value.strip():
                return value
    return ""


def resolve_prompt_text(prompt, enhanced_prompt):
    """Prompt text for %prompt: executed prompt if given, else graph text."""
    if enhanced_prompt is not None:
        text = enhanced_prompt if isinstance(enhanced_prompt, str) else str(enhanced_prompt)
        if text.strip():
            return text
    return _prompt_text_from_graph(prompt)


def _to_pil_image(image):
    """Convert a ComfyUI IMAGE tensor (H, W, C float 0..1) to a PIL image.

    Rows are processed in chunks so the temporary float32 buffer stays small
    instead of duplicating the full image (which would be ~770 MB at 64 MP).
    """
    array = np.asarray(image.cpu().numpy(), dtype=np.float32)
    out = np.empty(array.shape, dtype=np.uint8)
    row_elems = max(1, array.shape[1] * array.shape[2])
    step = max(1, (1 << 21) // row_elems)
    for y in range(0, array.shape[0], step):
        chunk = array[y:y + step] * np.float32(255.0)
        np.clip(chunk, 0, 255, out=chunk)
        out[y:y + step] = chunk.astype(np.uint8)
    return Image.fromarray(out)


def _discard_failed_target(target, is_path):
    """Remove a partial/empty output left behind by a failed encode."""
    if is_path:
        try:
            os.remove(target)
        except OSError:
            pass
        return
    try:
        target.seek(0)
        target.truncate(0)
    except (AttributeError, OSError, ValueError):
        pass


def save_webp(img, target, *, exif, quality, lossless):
    """Encode ``img`` to WebP at ``target`` (a path or binary file object).

    Tries the fast :data:`WEBP_METHOD` first. If libwebp reports a VP8
    first-partition overflow ("encoding error 6"), which can happen on very
    large images at low-effort methods, retries with each entry of
    :data:`WEBP_FALLBACK_METHODS`. Other errors propagate immediately.
    """
    is_path = isinstance(target, (str, bytes, os.PathLike))
    methods = (WEBP_METHOD,) + tuple(
        method for method in WEBP_FALLBACK_METHODS if method != WEBP_METHOD
    )
    for index, method in enumerate(methods):
        try:
            img.save(
                target,
                format="WEBP",
                exif=exif,
                quality=quality,
                lossless=lossless,
                method=method,
            )
            return
        except ValueError as exc:
            _discard_failed_target(target, is_path)
            if _PARTITION0_OVERFLOW not in str(exc) or index == len(methods) - 1:
                raise


def _build_exif_bytes(prompt_metadata, workflow_metadata):
    """Build EXIF bytes once with piexif, or return None if unavailable."""
    try:
        import piexif
    except ImportError:
        return None
    exif_dict = {"0th": {}, "Exif": {}, "GPS": {}, "1st": {}, "thumbnail": None}
    if prompt_metadata is not None:
        exif_dict["0th"][piexif.ImageIFD.Make] = prompt_metadata.encode("utf-8")
    if workflow_metadata is not None:
        exif_dict["0th"][piexif.ImageIFD.ImageDescription] = workflow_metadata.encode("utf-8")
    return piexif.dump(exif_dict)


def _fallback_exif(img, prompt_metadata, workflow_metadata):
    """Pillow-native EXIF used when piexif is not installed."""
    exif = img.getexif()
    if prompt_metadata is not None:
        exif[0x010f] = prompt_metadata.encode("utf-8")
    if workflow_metadata is not None:
        exif[0x010e] = workflow_metadata.encode("utf-8")
    return exif


def strip_binary_from_workflow(value):
    if isinstance(value, dict):
        return {k: strip_binary_from_workflow(v) for k, v in value.items()}
    elif isinstance(value, list):
        return [strip_binary_from_workflow(v) for v in value]
    elif isinstance(value, str):
        if value.startswith("data:") and ";base64," in value:
            return ""
        if len(value) > 10240 and " " not in value:
            return ""
    return value


def preview_source_id(prompt, unique_id):
    """Node id feeding the save node's ``enhanced_prompt`` input, if any.

    The API-format prompt keeps the link for a node's inputs, so the save
    node can tell which preview node the executed text came from.
    """
    if not isinstance(prompt, dict) or unique_id is None:
        return None
    node = prompt.get(str(unique_id))
    inputs = node.get("inputs") if isinstance(node, dict) else None
    link = inputs.get("enhanced_prompt") if isinstance(inputs, dict) else None
    if isinstance(link, (list, tuple)) and link:
        return str(link[0])
    return None


def _apply_text_preview_text(value, text, node_id):
    """Recursive worker for :func:`apply_text_preview_text`.

    Returns ``(new_value, matched)``; only preview nodes whose id equals
    ``node_id`` (or every preview node when it is ``None``) are changed.
    """
    if isinstance(value, dict):
        matched = False
        result = {}
        for key, item in value.items():
            new_item, item_matched = _apply_text_preview_text(item, text, node_id)
            result[key] = new_item
            matched = matched or item_matched
        if result.get("type") == TEXT_PREVIEW_NODE or result.get("class_type") == TEXT_PREVIEW_NODE:
            if node_id is None or str(result.get("id")) == node_id:
                # Batch runs end with one display widget per style; keep
                # only the prompt that belongs to the image being saved.
                result["widgets_values"] = [text]
                named = result.get("widgets_values_named")
                if isinstance(named, dict) and "text" in named:
                    named = dict(named)
                    named["text"] = text
                    result["widgets_values_named"] = named
                matched = True
        return result, matched
    if isinstance(value, list):
        matched = False
        result = []
        for item in value:
            new_item, item_matched = _apply_text_preview_text(item, text, node_id)
            result.append(new_item)
            matched = matched or item_matched
        return result, matched
    return value, False


def apply_text_preview_text(value, text, node_id=None):
    """Deep-copy a workflow with a SkutilsTextPreview's text replaced.

    In batch mode the preview node runs once per selected style and ComfyUI
    merges all those UI outputs into one node, so the saved workflow would
    otherwise carry one displayed prompt per style.  The save node receives
    the executed prompt for the images it is saving (list fan-out keeps it
    index-aligned with the style) and swaps it into the embedded workflow.

    ``node_id`` selects the preview node the prompt came from.  If that id
    cannot be found in the workflow (e.g. the prompt travelled through a
    passthrough or a subgraph), every preview node is updated instead.
    """
    if node_id is not None:
        patched, matched = _apply_text_preview_text(value, text, node_id)
        if matched:
            return patched
    patched, _ = _apply_text_preview_text(value, text, None)
    return patched


class SaveCompressedWeppy:
    def __init__(self):
        self.output_dir = folder_paths.get_output_directory()
        self.type = "output"
        self.prefix_append = "_" + ''.join(random.choice("abcdefghijklmnopqrstupvxyz") for _ in range(5))

    @classmethod
    def INPUT_TYPES(s):
        return {"required":
                    {"images": ("IMAGE", ),
                     "filename_prefix": ("STRING", {"default": "ComfyUI_Weppy"}),
                      "quality": ("INT", {"default": 80, "min": 1, "max": 100, "step": 1}),
                      "lossless": ("BOOLEAN", {"default": False}),
                      },
                "optional": {
                    "enhanced_prompt": ("STRING", {
                        "forceInput": True,
                        "tooltip": (
                            "Optional: the executed prompt that produced these "
                            "images (e.g. the Skutils Text Preview output). When "
                            "connected, the workflow embedded in each saved image "
                            "stores this text as the text preview's content, so "
                            "batch runs save the prompt for that image instead of "
                            "every selected style's prompt."
                        ),
                    }),
                },
                "hidden": {
                    "prompt": "PROMPT",
                    "extra_pnginfo": "EXTRA_PNGINFO",
                    "unique_id": "UNIQUE_ID",
                },
                }

    RETURN_TYPES = ()
    FUNCTION = "save_images"
    OUTPUT_NODE = True
    CATEGORY = "skkut-utils"
    DEPRECATED = True

    def save_images(self, images, filename_prefix="ComfyUI_Weppy", quality=80, lossless=False,
                    prompt=None, extra_pnginfo=None, enhanced_prompt=None, unique_id=None):
        filename_prefix += self.prefix_append
        full_output_folder, filename, counter, subfolder, filename_prefix = folder_paths.get_save_image_path(filename_prefix, self.output_dir, images[0].shape[1], images[0].shape[0])

        prompt_metadata = None
        if prompt is not None:
            prompt_metadata = "prompt:" + json.dumps(strip_binary_from_workflow(prompt))

        workflow_metadata = None
        if extra_pnginfo is not None and "workflow" in extra_pnginfo:
            workflow = extra_pnginfo["workflow"]
            if enhanced_prompt is not None:
                if not isinstance(enhanced_prompt, str):
                    enhanced_prompt = str(enhanced_prompt)
                source_id = preview_source_id(prompt, unique_id)
                workflow = apply_text_preview_text(workflow, enhanced_prompt, source_id)
            workflow_metadata = "workflow:" + json.dumps(strip_binary_from_workflow(workflow))

        # Build the EXIF block once instead of once per image. None means
        # piexif is missing and each worker builds Pillow-native EXIF.
        exif_bytes = _build_exif_bytes(prompt_metadata, workflow_metadata)

        jobs = []
        for offset, image in enumerate(images):
            file = f"{filename}_{counter + offset:05}.webp"
            full_path = os.path.join(full_output_folder, file)
            jobs.append((image, full_path, file))

        def encode(job):
            image, full_path, file = job
            img = _to_pil_image(image)
            exif = exif_bytes
            if exif is None:
                exif = _fallback_exif(img, prompt_metadata, workflow_metadata)
            # WebP encoding releases the GIL, so batches encode in parallel.
            save_webp(img, full_path, exif=exif, quality=quality,
                      lossless=lossless)
            return {
                "filename": file,
                "subfolder": subfolder,
                "type": self.type,
            }

        workers = min(len(jobs), os.cpu_count() or 1, MAX_ENCODE_WORKERS)
        if workers <= 1:
            results = [encode(job) for job in jobs]
        else:
            with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
                results = list(pool.map(encode, jobs))

        return { "ui": { "images": results } }


class SaveCompressedWeppyV2:
    """Save Compressed Weppy V2 — same as the original node plus filename templates.

    The original :class:`SaveCompressedWeppy` node keeps its exact interface,
    naming and behaviour; template-based naming lives here instead so existing
    workflows are untouched.
    """

    def __init__(self):
        self.output_dir = folder_paths.get_output_directory()
        self.type = "output"

    @classmethod
    def INPUT_TYPES(s):
        return {"required":
                    {"images": ("IMAGE", ),
                     "filename_prefix": ("STRING", {
                         "default": DEFAULT_FILENAME_PREFIX,
                         "tooltip": (
                             "Filename prefix value. Can be converted to an input "
                             "and linked (e.g. from Skutils Style Selector's "
                             "file_name output). Use %p in filename_template to "
                             "place it in the filename."
                         ),
                     }),
                      "quality": ("INT", {"default": 80, "min": 1, "max": 100, "step": 1}),
                      "lossless": ("BOOLEAN", {"default": False}),
                      },
                "optional": {
                    "enhanced_prompt": ("STRING", {
                        "forceInput": True,
                        "tooltip": (
                            "Optional: the executed prompt that produced these "
                            "images (e.g. the Skutils Text Preview output). When "
                            "connected, the workflow embedded in each saved image "
                            "stores this text as the text preview's content, so "
                            "batch runs save the prompt for that image instead of "
                            "every selected style's prompt."
                        ),
                    }),
                    "filename_template": ("STRING", {
                        "default": DEFAULT_FILENAME_TEMPLATE,
                        "tooltip": (
                            "Filename template. Tokens: %p = filename_prefix value, "
                            "%r = random 5 letters, %d = date (YYYYMMDD), "
                            "%t = time (HHMMSS), %n = 5-digit counter (replaces the "
                            "automatic _00001 suffix), %m = model name, %seed = "
                            "sampler seed, %style = style name from a style selector "
                            "node, %prompt = sanitized prompt (uses enhanced_prompt "
                            "when connected), %% = literal %. Other text is kept "
                            "as-is; ComfyUI's %width%/%height%/%year%/%month%/%day%/"
                            "%hour%/%minute%/%second% tokens also work. Without %n a "
                            "5-digit counter (_00001) is appended automatically. "
                            "Example: %d_%t_%style_%seed_%n"
                        ),
                    }),
                },
                "hidden": {
                    "prompt": "PROMPT",
                    "extra_pnginfo": "EXTRA_PNGINFO",
                    "unique_id": "UNIQUE_ID",
                },
                }

    RETURN_TYPES = ()
    FUNCTION = "save_images"
    OUTPUT_NODE = True
    CATEGORY = "skkut-utils"

    def save_images(self, images, filename_prefix=DEFAULT_FILENAME_PREFIX, quality=80, lossless=False,
                    filename_template=DEFAULT_FILENAME_TEMPLATE, prompt=None,
                    extra_pnginfo=None, enhanced_prompt=None, unique_id=None):
        uses_counter = template_uses_counter(filename_template)
        expanded_prefix = expand_filename_template(
            filename_template,
            filename_prefix,
            model=extract_model_name(prompt),
            seed=extract_seed(prompt),
            style=resolve_style_name(prompt),
            prompt_text=resolve_prompt_text(prompt, enhanced_prompt),
        )
        if not expanded_prefix or not expanded_prefix.strip("_ "):
            expanded_prefix = DEFAULT_FILENAME_PREFIX
        full_output_folder, filename, counter, subfolder, filename_prefix = folder_paths.get_save_image_path(expanded_prefix, self.output_dir, images[0].shape[1], images[0].shape[0])
        if uses_counter:
            counter = next_counter_for_pattern(full_output_folder, filename)

        prompt_metadata = None
        if prompt is not None:
            prompt_metadata = "prompt:" + json.dumps(strip_binary_from_workflow(prompt))

        workflow_metadata = None
        if extra_pnginfo is not None and "workflow" in extra_pnginfo:
            workflow = extra_pnginfo["workflow"]
            if enhanced_prompt is not None:
                if not isinstance(enhanced_prompt, str):
                    enhanced_prompt = str(enhanced_prompt)
                source_id = preview_source_id(prompt, unique_id)
                workflow = apply_text_preview_text(workflow, enhanced_prompt, source_id)
            workflow_metadata = "workflow:" + json.dumps(strip_binary_from_workflow(workflow))

        # Build the EXIF block once instead of once per image. None means
        # piexif is missing and each worker builds Pillow-native EXIF.
        exif_bytes = _build_exif_bytes(prompt_metadata, workflow_metadata)

        jobs = []
        for offset, image in enumerate(images):
            number = counter + offset
            if uses_counter:
                stem = filename.replace(_COUNTER_MARKER, f"{number:05d}")
            else:
                stem = f"{filename}_{number:05d}"
            file = f"{stem}.webp"
            full_path = os.path.join(full_output_folder, file)
            jobs.append((image, full_path, file))

        def encode(job):
            image, full_path, file = job
            img = _to_pil_image(image)
            exif = exif_bytes
            if exif is None:
                exif = _fallback_exif(img, prompt_metadata, workflow_metadata)
            # WebP encoding releases the GIL, so batches encode in parallel.
            save_webp(img, full_path, exif=exif, quality=quality,
                      lossless=lossless)
            return {
                "filename": file,
                "subfolder": subfolder,
                "type": self.type,
            }

        workers = min(len(jobs), os.cpu_count() or 1, MAX_ENCODE_WORKERS)
        if workers <= 1:
            results = [encode(job) for job in jobs]
        else:
            with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
                results = list(pool.map(encode, jobs))

        return { "ui": { "images": results } }
