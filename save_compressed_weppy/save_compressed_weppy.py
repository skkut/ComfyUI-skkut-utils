import concurrent.futures
import os
import json
import random
import numpy as np
from PIL import Image
import folder_paths

TEXT_PREVIEW_NODE = "SkutilsTextPreview"

# libwebp "method" controls compression effort. Pillow's default is 4, which
# takes ~30 s for a single 64 MP image; method 0 encodes the same image in
# ~2 s with only a few percent larger files.
WEBP_METHOD = 0
MAX_ENCODE_WORKERS = 8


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
            img.save(full_path, format="WEBP", exif=exif, quality=quality,
                     lossless=lossless, method=WEBP_METHOD)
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
