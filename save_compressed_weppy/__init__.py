"""
Save Compressed Weppy — feature subpackage of ComfyUI-skkut-utils.

Saves images as compressed WebP files (`.webp`) while maintaining the
prompt / workflow metadata (stripped of large base64 blobs to stay within
EXIF size limits).  Entry points:

  * The "Save Compressed Weppy" custom node — saves every generated image
    to the ComfyUI output directory during execution.  A second node,
    "Save Compressed Weppy V2", keeps the original interface intact while
    adding filename templates.
  * A POST endpoint `/save_compressed_weppy` — used by the right-click
    context menu entry (web/save_compressed_weppy.js) to re-encode any
    displayed image and trigger a browser download.
"""

from .download_name import build as build_download_name
from .save_compressed_weppy import (
    WEBP_METHOD,
    SaveCompressedWeppy,
    SaveCompressedWeppyV2,
    _build_exif_bytes,
    _fallback_exif,
    strip_binary_from_workflow,
)

import asyncio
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
    "SaveCompressedWeppy": SaveCompressedWeppy,
    "SaveCompressedWeppyV2": SaveCompressedWeppyV2,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "SaveCompressedWeppy": "Save Compressed Weppy (DEPRECATED)",
    "SaveCompressedWeppyV2": "Save Compressed Weppy V2",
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

    def _encode(image_bytes, prompt, workflow):
        img = Image.open(io.BytesIO(image_bytes))
        prompt_metadata = None
        if prompt is not None:
            prompt_metadata = "prompt:" + json.dumps(strip_binary_from_workflow(prompt))
        workflow_metadata = None
        if workflow is not None:
            workflow_metadata = "workflow:" + json.dumps(strip_binary_from_workflow(workflow))
        exif_bytes = _build_exif_bytes(prompt_metadata, workflow_metadata)
        if exif_bytes is None:
            exif_bytes = _fallback_exif(img, prompt_metadata, workflow_metadata)
        buf = io.BytesIO()
        img.save(buf, format="WEBP", exif=exif_bytes, quality=80, lossless=False,
                 method=WEBP_METHOD)
        return buf.getvalue(), build_download_name(prompt)

    try:
        body, name = await asyncio.to_thread(_encode, image_file.read(), prompt, workflow)
        return web.Response(
            body=body,
            content_type="image/webp",
            headers={"Content-Disposition": f'attachment; filename="{name}"'}
        )
    except Exception:
        # Never echo exception text: PIL/OS errors include absolute paths.
        LOGGER.exception("Could not re-encode image")
        return web.json_response(
            {"status": "error", "message": "Could not process image."}, status=500
        )
