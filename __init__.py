"""
ComfyUI-skkut-utils — a collection of small utilities for ComfyUI.

Features
--------
- auto_dark_mode        — detects the OS colour-scheme and switches the
  ComfyUI theme to match in real time (browser + ComfyUI Desktop).
- detailed_jobstatus    — floating execution timer (MM:SS) shown while a
  job runs, from actual execution start (web-only feature).
- settings              — a dedicated "skkut-utils" section in ComfyUI's
  Settings dialog; currently houses the Auto Dark Mode and Job Status
  toggles and the Style Selector's section order (implemented in the web/
  feature extensions).
- save_compressed_weppy — saves images as compressed WebP with embedded
  prompt/workflow metadata: the original "Save Compressed Weppy" node, a
  "Skutils Save as Webp" node (formerly "Save Compressed Weppy V2") adding
  filename templates, plus a right-click "Save Compressed Weppy"
  context-menu entry.
- resolution_calculator — "Skutils Resolution Calculator" node: aspect-ratio
  preset (20 options) + megapixel dropdown (10 prominent presets, 0.5–20.0
  MP, or any positive value via the dropdown's "Custom…" entry) → width/height.
- scale_to_total_pixels — "Skutils Scale Image" node: the core
  "Scale Image to Total Pixels" resize node with an optional image input,
  a multiple dropdown (8/16/32/64/128) snapping output dimensions, and
  width/height INT outputs, so it can guard an image slot that may be left
  empty.
- skutils_load_image — "Skutils Load Image" node: loads an image picked with
  its Choose image… button (instant preview + resolution/MP; uploaded to
  ComfyUI's temp folder, cleared on exit). The source field is read-only;
  returns IMAGE, MASK, the source filename without extension, and
  width/height as INT. No HTTP routes, typed paths, URL loading or network
  requests.
- text_preview — "Skutils Text Preview" node: converts any connected
  value to text, shows it in the node and stores it in the saved
  workflow JSON (unlike the built-in display-only text-preview nodes).
- skutils_style_selector — "Skutils Style Selector" node: a visual picker
  over a bundled 434-style library (curated Clio + OreX sets plus a
  hand-added style), emitting
  positive / negative prompts and a filename-friendly style name, in combine
  or per-style batch mode, with an in-panel editor for custom styles.

Layout
------
- Each feature is a self-contained subpackage (e.g. auto_dark_mode/).
- Frontend extensions live in web/ (one file per feature) and are exposed
  to ComfyUI via the single WEB_DIRECTORY below.
- Per-feature documentation: docs/<feature>.md
"""

from . import auto_dark_mode  # noqa: F401  (registers HTTP routes, starts theme polling)
from . import detailed_jobstatus  # noqa: F401  (web-only feature)
from . import save_compressed_weppy  # noqa: F401  (registers node + /save_compressed_weppy route)
from . import resolution_calculator  # noqa: F401  (registers node mapping)
from . import scale_to_total_pixels  # noqa: F401  (registers node mapping)
from . import skutils_load_image  # noqa: F401  (registers node mapping)
from . import text_preview  # noqa: F401  (registers node mapping; frontend half in web/text_preview.js)
from . import skutils_style_selector  # noqa: F401  (registers node + /skutils_style_selector/* routes)

from .save_compressed_weppy import (
    NODE_CLASS_MAPPINGS as _SAVE_COMPRESSED_WEPPY_CLASS_MAPPINGS,
    NODE_DISPLAY_NAME_MAPPINGS as _SAVE_COMPRESSED_WEPPY_DISPLAY_MAPPINGS,
)
from .resolution_calculator import (
    NODE_CLASS_MAPPINGS as _RESOLUTION_CALCULATOR_CLASS_MAPPINGS,
    NODE_DISPLAY_NAME_MAPPINGS as _RESOLUTION_CALCULATOR_DISPLAY_MAPPINGS,
)
from .scale_to_total_pixels import (
    NODE_CLASS_MAPPINGS as _SCALE_TO_TOTAL_PIXELS_CLASS_MAPPINGS,
    NODE_DISPLAY_NAME_MAPPINGS as _SCALE_TO_TOTAL_PIXELS_DISPLAY_MAPPINGS,
)
from .skutils_load_image import (
    NODE_CLASS_MAPPINGS as _SKUTILS_LOAD_IMAGE_CLASS_MAPPINGS,
    NODE_DISPLAY_NAME_MAPPINGS as _SKUTILS_LOAD_IMAGE_DISPLAY_MAPPINGS,
)
from .text_preview import (
    NODE_CLASS_MAPPINGS as _TEXT_PREVIEW_CLASS_MAPPINGS,
    NODE_DISPLAY_NAME_MAPPINGS as _TEXT_PREVIEW_DISPLAY_MAPPINGS,
)
from .skutils_style_selector import (
    NODE_CLASS_MAPPINGS as _STYLE_SELECTOR_CLASS_MAPPINGS,
    NODE_DISPLAY_NAME_MAPPINGS as _STYLE_SELECTOR_DISPLAY_MAPPINGS,
)

NODE_CLASS_MAPPINGS = {
    **_SAVE_COMPRESSED_WEPPY_CLASS_MAPPINGS,
    **_RESOLUTION_CALCULATOR_CLASS_MAPPINGS,
    **_SCALE_TO_TOTAL_PIXELS_CLASS_MAPPINGS,
    **_SKUTILS_LOAD_IMAGE_CLASS_MAPPINGS,
    **_TEXT_PREVIEW_CLASS_MAPPINGS,
    **_STYLE_SELECTOR_CLASS_MAPPINGS,
}
NODE_DISPLAY_NAME_MAPPINGS = {
    **_SAVE_COMPRESSED_WEPPY_DISPLAY_MAPPINGS,
    **_RESOLUTION_CALCULATOR_DISPLAY_MAPPINGS,
    **_SCALE_TO_TOTAL_PIXELS_DISPLAY_MAPPINGS,
    **_SKUTILS_LOAD_IMAGE_DISPLAY_MAPPINGS,
    **_TEXT_PREVIEW_DISPLAY_MAPPINGS,
    **_STYLE_SELECTOR_DISPLAY_MAPPINGS,
}

WEB_DIRECTORY = "./web"

__all__ = ["WEB_DIRECTORY", "NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS"]
