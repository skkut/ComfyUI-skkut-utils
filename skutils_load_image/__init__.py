"""
Skutils Load Image — feature subpackage of ComfyUI-skkut-utils.

The "Skutils Load Image" node loads an image from an absolute local path,
a Windows UNC network path, or an http(s) URL, and returns IMAGE, MASK and
the source filename as STRING.

Local files are limited to image extensions, must be regular files, are
resolved with ``os.path.realpath`` and are size-capped. URL loading is
restricted to http/https, validates the resolved host against private and
link-local address ranges by default (opt-in with ``allow_private_hosts``),
re-validates redirects, and caps timeout, redirect count and response size.
"""

from .skutils_load_image import SkutilsLoadImage

NODE_CLASS_MAPPINGS = {
    "SkutilsLoadImage": SkutilsLoadImage,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "SkutilsLoadImage": "Skutils Load Image",
}

__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS"]
