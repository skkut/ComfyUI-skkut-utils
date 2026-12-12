"""
Save Compressed Weppy — feature subpackage of ComfyUI-skkut-utils.

Saves images as compressed WebP files (`.webp`) while maintaining the
prompt / workflow metadata (stripped of large base64 blobs to stay within
EXIF size limits).  Two entry points:

  * The "Save Compressed Weppy" custom node (category: image) — saves every
    generated image to the ComfyUI output directory during execution.
  * A POST endpoint `/save_compressed_weppy` — used by the right-click
    context menu entry (web/save_compressed_weppy.js) to re-encode any
    displayed image and trigger a browser download.
"""

from .download_name import build as build_download_name
from .save_compressed_weppy import SaveCompressedWeppy, strip_binary_from_workflow

import io
import json
import logging
from server import PromptServer
from aiohttp import web
from PIL import Image

LOGGER = logging.getLogger("skkut-utils.save_compressed_weppy")


def _json_field(value):
    """Parse a JSON-encoded form field, treating malformed input as absent."""
    if not isinstance(value, str) or not value:
        return None
    try:
        return json.loads(value)
    except ValueError:
        return None

NODE_CLASS_MAPPINGS = {
    "SaveCompressedWeppy": SaveCompressedWeppy
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "SaveCompressedWeppy": "Save Compressed Weppy"
}

__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS"]

@PromptServer.instance.routes.post("/save_compressed_weppy")
async def save_compressed_weppy_endpoint(request):
    # The browser posts the image it already displays, so this route never
    # touches the filesystem and cannot disclose server-side files.
    try:
        post = await request.post()
    except Exception:
        LOGGER.exception("Could not read image upload")
        return web.json_response(
            {"status": "error", "message": "Invalid upload."}, status=400
        )

    image_field = post.get("image")
    image_file = getattr(image_field, "file", None)
    if image_file is None:
        return web.json_response(
            {"status": "error", "message": "An image is required."}, status=400
        )

    prompt = _json_field(post.get("prompt"))
    workflow = _json_field(post.get("workflow"))

    try:
        img = Image.open(io.BytesIO(image_file.read()))
        exif_bytes = b""

        exif_dict = {"0th": {}, "Exif": {}, "GPS": {}, "1st": {}, "thumbnail": None}
        try:
            import piexif
            if prompt is not None:
                exif_dict["0th"][piexif.ImageIFD.Make] = ("prompt:" + json.dumps(strip_binary_from_workflow(prompt))).encode("utf-8")
            if workflow is not None:
                exif_dict["0th"][piexif.ImageIFD.ImageDescription] = ("workflow:" + json.dumps(strip_binary_from_workflow(workflow))).encode("utf-8")
            exif_bytes = piexif.dump(exif_dict)
        except ImportError:
            exif_bytes = img.getexif()
            if prompt is not None:
                exif_bytes[0x010f] = ("prompt:" + json.dumps(strip_binary_from_workflow(prompt))).encode("utf-8")
            if workflow is not None:
                exif_bytes[0x010e] = ("workflow:" + json.dumps(strip_binary_from_workflow(workflow))).encode("utf-8")

        name = build_download_name(prompt)

        buf = io.BytesIO()
        img.save(buf, format="WEBP", exif=exif_bytes, quality=80, lossless=False)
        buf.seek(0)

        return web.Response(
            body=buf.getvalue(),
            content_type="image/webp",
            headers={"Content-Disposition": f'attachment; filename="{name}"'}
        )
    except Exception:
        # Never echo exception text: PIL/OS errors include absolute paths.
        LOGGER.exception("Could not re-encode image")
        return web.json_response(
            {"status": "error", "message": "Could not process image."}, status=500
        )
