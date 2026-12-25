"""
Skutils Load Image — feature subpackage of ComfyUI-skkut-utils.

The "Skutils Load Image" node loads an image picked with the frontend
"Choose image…" button and returns IMAGE, MASK, the source filename (without
extension) as STRING, and the image width/height (after EXIF orientation)
as INTs. The frontend half (web/skutils_load_image.js)
previews a picked local file immediately (before running) and uploads its
bytes through ComfyUI's existing /upload/image route with ``type=temp``;
``source`` is read-only and shows the picked file's name, which the backend
resolves inside ``temp/skutils_load_image/``. ComfyUI clears its temp folder
on exit, so picked copies do not persist. Explicit ``temp:<subfolder>/<name>``
and legacy ``input:<subfolder>/<name>`` references are also resolved (each
confined to its ComfyUI directory). On execution the node also publishes a
node UI preview (a JPEG in ComfyUI's temp directory served by the existing
/view route) and the image resolution/megapixel info.

Only files inside ComfyUI's temp/input directories are read, limited to
image extensions, must be regular files, are resolved with
``os.path.realpath`` and are size-capped. No HTTP routes are added; URL
loading is not supported and the module performs no network requests.
"""

from .skutils_load_image import SkutilsLoadImage

NODE_CLASS_MAPPINGS = {
    "SkutilsLoadImage": SkutilsLoadImage,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "SkutilsLoadImage": "Skutils Load Image",
}

__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS"]
