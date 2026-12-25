"""Skutils Load Image — load an image picked with the Choose image… button.

Outputs the image as a ComfyUI IMAGE tensor (RGB, float32 0..1), a MASK
(1 - alpha for images with an alpha channel, otherwise a 64x64 zero mask,
matching ComfyUI's core LoadImage convention), the source filename (without
extension) as a STRING, and the image width/height (after EXIF orientation)
as INTs.

The frontend (web/skutils_load_image.js) adds a "Choose image…" button and a
read-only ``source`` field. Picking a local file shows its preview and
resolution immediately (before running) and uploads the bytes to ComfyUI's
**temp** directory (``temp/skutils_load_image``) through ComfyUI's existing
/upload/image route; ``source`` then holds just the picked file's name. That
name resolves inside the temp upload subfolder, so nothing is copied into
the persistent ``input`` folder and ComfyUI clears the uploaded copies when
it exits (and on the next start).

Legacy ``input:<subfolder>/<name>`` and explicit ``temp:<subfolder>/<name>``
references are also accepted; both are resolved with ``os.path.realpath`` +
``os.path.commonpath`` containment inside ComfyUI's input / temp directory.

Typed absolute paths and URLs are not supported (the ``source`` field is
read-only), and the module performs no network requests.

When the node executes it also publishes a UI preview: a JPEG written to
ComfyUI's temp directory (content-hash filename, served by ComfyUI's own
/view route — no HTTP route is added here) together with the image
resolution and megapixel count.

Security notes (intended behaviour, for registry review):
  * No HTTP routes are added by this module.
  * Only files inside ComfyUI's own temp/input directories are read. The
    bytes arrive through ComfyUI's existing /upload/image route. Reference
    resolution rejects absolute paths, colons, empty/dot segments and
    ``..``, then resolves with ``os.path.realpath`` and requires
    ``os.path.commonpath([root, candidate]) == root`` (root = ComfyUI temp
    dir for temp refs / bare picked file names, input dir for input refs)
    before reading. Files must have an allowed image extension and be
    regular files, with a hard byte cap. File errors are logged server-side
    and surfaced only as generic messages.
"""

import hashlib
import io
import logging
import os
import re
import uuid

import numpy as np
import torch
from PIL import Image, ImageOps

LOGGER = logging.getLogger("skkut-utils.load_image")

MAX_SOURCE_BYTES = 256 * 1024 * 1024
MAX_IMAGE_PIXELS = 178_000_000
MAX_LOCAL_PATH_LENGTH = 8192
PREVIEW_JPEG_QUALITY = 90

_LOCAL_IMAGE_EXTENSIONS = {
    ".png", ".jpg", ".jpeg", ".jpe", ".jfif",
    ".webp", ".bmp", ".gif", ".tif", ".tiff", ".ico",
}
_IMAGE_FORMATS = {"PNG", "JPEG", "MPO", "WEBP", "BMP", "GIF", "TIFF", "ICO"}
_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")
_INPUT_REFERENCE_PREFIX = "input:"
_TEMP_REFERENCE_PREFIX = "temp:"
_TEMP_UPLOAD_SUBFOLDER = "skutils_load_image"
# At least two scheme characters so "C://folder/img.png" stays a Windows path.
_URL_SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]+://")


def _upload_reference_kind(text):
    """Return ``(kind, relative)`` for input:/temp: references, else (None, None)."""
    if text[:len(_INPUT_REFERENCE_PREFIX)].lower() == _INPUT_REFERENCE_PREFIX:
        return "input", text[len(_INPUT_REFERENCE_PREFIX):]
    if text[:len(_TEMP_REFERENCE_PREFIX)].lower() == _TEMP_REFERENCE_PREFIX:
        return "temp", text[len(_TEMP_REFERENCE_PREFIX):]
    return None, None


def _is_picked_file_name(text):
    """True for a bare image name (the Choose image… value in ``source``)."""
    if not text or len(text) > MAX_LOCAL_PATH_LENGTH:
        return False
    if any(char in text for char in ("/", "\\", ":")) or _CONTROL_CHARS.search(text):
        return False
    if text in (".", ".."):
        return False
    return os.path.splitext(text)[1].lower() in _LOCAL_IMAGE_EXTENSIONS


def _prepare_upload_reference(relative, kind):
    """Resolve a temp/input upload reference to a path inside its folder.

    ``kind`` is ``"temp"`` (ComfyUI's temp directory — where the frontend
    "Choose image…" button uploads the picked file) or ``"input"`` (legacy
    references from the earlier input-folder uploads). The reference is
    constrained to that directory.
    """
    label = "Temp" if kind == "temp" else "Input"
    if not relative:
        raise ValueError(f"{label} image reference is empty.")
    if len(relative) > MAX_LOCAL_PATH_LENGTH or _CONTROL_CHARS.search(relative):
        raise ValueError(f"{label} image reference is invalid.")
    if ":" in relative or relative.startswith(("/", "\\")):
        raise ValueError(f"{label} image reference is invalid.")
    segments = re.split(r"[\\/]", relative)
    if any(segment in ("", ".", "..") for segment in segments):
        raise ValueError(f"{label} image reference is invalid.")
    try:
        import folder_paths
        if kind == "temp":
            base_dir = folder_paths.get_temp_directory()
        else:
            base_dir = folder_paths.get_input_directory()
    except Exception:
        LOGGER.exception("Could not resolve the ComfyUI %s directory", kind)
        raise ValueError(f"{label} image reference could not be resolved.") from None
    if not base_dir:
        raise ValueError(f"{label} image reference could not be resolved.")
    try:
        root = os.path.realpath(base_dir)
        candidate = os.path.realpath(os.path.join(root, *segments))
        if os.path.commonpath([root, candidate]) != root:
            raise ValueError(f"{label} image reference is invalid.")
    except ValueError:
        raise
    except Exception:
        LOGGER.exception("Could not resolve the %s image reference", kind)
        raise ValueError(f"{label} image reference is invalid.") from None
    if os.path.splitext(candidate)[1].lower() not in _LOCAL_IMAGE_EXTENSIONS:
        raise ValueError("Unsupported image file extension.")
    if not os.path.isfile(candidate):
        if kind == "temp":
            raise ValueError(
                "Temp image file was not found. ComfyUI clears its temp folder "
                "on exit — choose the image again."
            )
        raise ValueError("Input image file was not found.")
    return candidate


def _resolve_source(text):
    """Resolve a picked file name or temp:/input: reference to a local path."""
    kind, relative = _upload_reference_kind(text)
    if kind is not None:
        return _prepare_upload_reference(relative, kind)
    if _is_picked_file_name(text):
        return _prepare_upload_reference(
            f"{_TEMP_UPLOAD_SUBFOLDER}/{text}", "temp"
        )
    raise ValueError(
        "Unsupported image source. Click Choose image… to pick a local image."
    )


def _read_local_bytes(path):
    """Read a validated local image file into memory with a size cap."""
    try:
        if os.path.getsize(path) > MAX_SOURCE_BYTES:
            raise ValueError("Image file is too large.")
        with open(path, "rb") as handle:
            data = handle.read(MAX_SOURCE_BYTES + 1)
    except ValueError:
        raise
    except OSError:
        LOGGER.exception("Could not read local image file")
        raise ValueError("Could not read local image file.") from None
    if len(data) > MAX_SOURCE_BYTES:
        raise ValueError("Image file is too large.")
    return data


def _decode_image(data):
    """Decode image bytes into ComfyUI IMAGE and MASK tensors.

    Returns ``(image, mask, rgb)`` where ``rgb`` is the orientation-corrected
    RGB Pillow image used for the node's UI preview.
    """
    try:
        with Image.open(io.BytesIO(data)) as img:
            if img.format not in _IMAGE_FORMATS:
                raise ValueError("Unsupported image format.")
            width, height = img.size
            if width <= 0 or height <= 0:
                raise ValueError("Image has invalid dimensions.")
            if width * height > MAX_IMAGE_PIXELS:
                raise ValueError("Image is too large.")
            img.load()
            img = ImageOps.exif_transpose(img)
            mask = None
            if "A" in img.getbands():
                alpha = np.array(img.getchannel("A"), dtype=np.float32) / 255.0
                mask = torch.from_numpy(1.0 - alpha).unsqueeze(0)
            rgb = img.convert("RGB")
            pixels = np.array(rgb, dtype=np.float32) / 255.0
            image = torch.from_numpy(pixels).unsqueeze(0)
            if mask is None:
                mask = torch.zeros((1, 64, 64), dtype=torch.float32)
            return image, mask, rgb
    except ValueError:
        raise
    except Image.DecompressionBombError:
        raise ValueError("Image is too large.") from None
    except Exception:
        LOGGER.exception("Could not decode image")
        raise ValueError("Could not decode the image.") from None


def _image_info(width, height):
    """Resolution details shown in the node below the source widget."""
    megapixels = (width * height) / 1_000_000
    return {
        "width": width,
        "height": height,
        "megapixels": round(megapixels, 3),
        "text": f"{width} × {height} · {megapixels:.2f} MP",
    }


def _save_preview(preview_image, data):
    """Write a JPEG node preview into ComfyUI's temp directory.

    The file is served to the UI through ComfyUI's existing /view route
    (``type=temp``), so no HTTP route is registered here. The filename is a
    content hash of the source bytes, which keeps repeated runs of the same
    image from writing duplicate previews. Failures are logged and ignored;
    the node still returns its outputs.
    """
    try:
        import folder_paths
    except Exception:
        LOGGER.exception("Could not import folder_paths for image preview")
        return None
    try:
        temp_dir = folder_paths.get_temp_directory()
    except Exception:
        LOGGER.exception("Could not resolve the ComfyUI temp directory")
        return None
    if not temp_dir:
        return None

    digest = hashlib.sha256(data).hexdigest()[:24]
    filename = f"skutils_load_image_preview_{digest}.jpg"
    target = os.path.join(temp_dir, filename)
    if os.path.isfile(target):
        return {"filename": filename, "subfolder": "", "type": "temp"}

    tmp_path = f"{target}.{uuid.uuid4().hex}.tmp"
    try:
        os.makedirs(temp_dir, exist_ok=True)
        preview_image.save(tmp_path, format="JPEG", quality=PREVIEW_JPEG_QUALITY)
        os.replace(tmp_path, target)
    except Exception:
        LOGGER.exception("Could not write the image preview")
        try:
            os.remove(tmp_path)
        except OSError:
            pass
        return None
    return {"filename": filename, "subfolder": "", "type": "temp"}


class SkutilsLoadImage:
    """Load an image picked with the Choose image… button."""

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "source": ("STRING", {
                    "default": "",
                    "multiline": False,
                    "tooltip": (
                        "Read-only: set by the Choose image… button to the picked "
                        "file's name (a temporary copy in ComfyUI's temp folder, "
                        "cleared on exit). Legacy input:/temp: references are also "
                        "accepted. Supported formats: png, jpg/jpeg, webp, bmp, gif, "
                        "tiff, ico."
                    ),
                }),
            },
        }

    RETURN_TYPES = ("IMAGE", "MASK", "STRING", "INT", "INT")
    RETURN_NAMES = ("image", "mask", "filename", "width", "height")
    FUNCTION = "load_image"
    CATEGORY = "skkut-utils"
    DESCRIPTION = (
        "Load an image picked with the Choose image… button (uploaded to "
        "ComfyUI's temp folder and cleared on exit). Returns IMAGE, MASK, "
        "the source filename (without extension) as STRING, and width/height "
        "as INT."
    )

    def load_image(self, source):
        if not isinstance(source, str):
            raise TypeError("Image source must be a string.")
        text = source.strip()
        if not text:
            raise ValueError("Click Choose image… to pick a local image.")
        if _URL_SCHEME.match(text):
            raise ValueError(
                "URLs are not supported. Click Choose image… to pick a local image."
            )

        path = _resolve_source(text)
        data = _read_local_bytes(path)
        filename = os.path.splitext(os.path.basename(path))[0] or "image"

        image, mask, preview_image = _decode_image(data)
        width, height = preview_image.size
        ui = {"skutils_load_image": [_image_info(width, height)]}
        preview = _save_preview(preview_image, data)
        if preview is not None:
            ui["images"] = [preview]
        return {
            "ui": ui,
            "result": (image, mask, filename, int(width), int(height)),
        }

    @classmethod
    def IS_CHANGED(cls, source):
        try:
            text = str(source or "").strip()
            if _URL_SCHEME.match(text):
                return float("nan")
            path = _resolve_source(text)
            stat = os.stat(path)
            return f"{stat.st_mtime_ns}:{stat.st_size}"
        except (TypeError, ValueError, OSError):
            return float("nan")
