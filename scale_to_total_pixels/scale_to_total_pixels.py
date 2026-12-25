"""
Skutils Scale Image — node implementation.

A replacement for ComfyUI's core "Scale Image to Total Pixels"
(``comfy_extras/nodes_post_processing.py``) with three differences: the
``image`` input is **optional**, the core's free-form ``resolution_steps``
rounding widget is replaced by a fixed ``multiple`` dropdown (8, 16, 32, 64
or 128), and the node outputs the final ``width`` and ``height`` as INTs.
The core resize arithmetic and the ``upscale_method`` / ``megapixels``
widgets and ranges are kept.

Problem statement
-----------------
Why a second node is needed at all.

**1. ComfyUI validates a prompt's inputs statically, and that validation is
not lazy-aware.**  Before a single node executes, every node in the prompt
is checked, and a *required* link-only input with nothing plugged into it
fails the whole submission with ``Prompt outputs failed validation``.  It
does not matter that the node sits on a branch nothing will ever request —
for example behind a ``lazy`` switch that selects the other side.  "The
branch is never taken" is not a defence, because the check happens before
execution begins.

**2. The core node's ``image`` is required, and its execute body has no
``None`` guard.**  It opens with ``samples = image.movedim(-1, 1)``, so an
absent image is an immediate ``AttributeError`` as well as a validation
failure.  The practical effect: a workflow that offers optional image slots
— "plug in image_1 and, if you have one, image_2" — cannot be queued at all
unless *every* slot is filled.  The resize that exists to *support* the
optional slot is precisely what makes that slot impossible to leave empty.

**3. The available workarounds are worse than the problem.**

- *Feed the resize a dummy image.*  Keeps validation happy, but the graph
  now resizes and carries an image nobody asked for; anything downstream
  that consumes it produces a silent wrong result, and the run pays for an
  extra encode.
- *Put a switch after the resize.*  No effect at all: validation runs
  before the switch is ever evaluated, so the required input is still
  missing and the prompt is still rejected.
- *Use ``LayerUtility: ImageScaleByAspectRatio V2``* (comfyui_layerstyle).
  Its ``image`` is genuinely optional and it does return ``None`` when
  nothing is plugged in, which solves the validation problem — but it is a
  *different node*: an eleven-widget aspect-ratio tool whose budget is in
  kilo-pixels, whose rounding rounds **up** instead of to nearest, and
  whose filter list starts elsewhere.  Dropping it in for the core node
  changes the resulting dimensions, so it is a workaround, not a
  replacement.

**So this node removes the constraint instead of working around it.**  It
keeps the core node's resize arithmetic and its ``upscale_method`` /
``megapixels`` widgets and ranges, replaces the core's free-form
``resolution_steps`` rounding with a model-friendly ``multiple`` dropdown
(8/16/32/64/128), adds ``width``/``height`` outputs, and makes ``image``
optional: nothing connected in, ``None`` out.  A resize nobody asked for
then costs nothing and blocks nothing.

Behaviour
---------
``image`` connected
    Uses the core node's arithmetic (with integer rounding), snaps the
    resulting width and height to the selected ``multiple`` (8, 16, 32, 64
    or 128; default 8) and returns the final dimensions as ``width``/
    ``height`` INTs.
``image`` absent
    Returns ``None`` for image, width and height and queues cleanly.  The
    ``None`` then propagates like any other value, so whatever consumes the
    output must tolerate it.  An autogrow image container such as
    ``TextEncodeQwenImage21``'s ``images`` does; a plain required ``IMAGE``
    input does not, and will fail validation in its turn — put this node at
    the *end* of an optional branch, not in the middle of one that must
    always produce an image.

Compatibility notes
-------------------
- Because ``image`` is optional, ComfyUI renders its port *below* the
  widgets rather than above them.  That is the frontend's rendering rule
  for the optional section.
- ``upscale_method`` is declared with an explicit default of
  ``nearest-exact``, which is the first entry of the core node's option
  list and therefore the value its UI starts on.
- The core's ``resolution_steps`` widget was removed (replaced by
  ``multiple``).  Workflows saved with the old widget migrate in
  ``web/scale_to_total_pixels.js``: the old step value is kept as
  ``multiple`` when it is one of 8/16/32/64/128, otherwise it falls back to
  the default 8.  API prompts carrying an extra ``resolution_steps`` input
  are ignored by ComfyUI's input validation.
- ``multiple`` is optional in ``INPUT_TYPES`` so prompts/workflows that omit
  it default to 8.
"""

import math

# Copied verbatim from the core node so the two offer identical choices in
# identical order.
UPSCALE_METHODS = ["nearest-exact", "bilinear", "area", "bicubic", "lanczos"]

# Model-friendly output-multiple dropdown (same choices and default as
# Skutils Resolution Calculator).
MULTIPLE_OPTIONS = [8, 16, 32, 64, 128]


class SkutilsScaleImageToTotalPixels:
    """Scale an image so its total pixel count reaches ``megapixels``.

    Uses the core "Scale Image to Total Pixels" resize math, replacing its
    ``resolution_steps`` rounding with a fixed ``multiple`` dropdown
    (8/16/32/64/128, default 8).  ``image`` is optional (nothing connected
    -> all outputs are ``None`` and the workflow still queues), and the
    final ``width``/``height`` are returned as INT outputs.
    """

    DESCRIPTION = (
        "Core 'Scale Image to Total Pixels' resize math with the image input "
        "optional: leave it unconnected and the node outputs nothing instead "
        "of failing prompt validation. Output width/height are snapped to "
        "multiples of 8/16/32/64/128 and returned as INT outputs alongside "
        "the image."
    )

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "upscale_method": (
                    UPSCALE_METHODS,
                    {"default": "nearest-exact",
                     "tooltip": "Resampling filter — the same list, in the same order, as the core node."},
                ),
                "megapixels": (
                    "FLOAT",
                    {"default": 1.0, "min": 0.01, "max": 16.0, "step": 0.01,
                     "tooltip": "Target total pixel count in megapixels (1 MP = 1024×1024 px). The image is scaled by sqrt(target / actual), exactly as the core node does."},
                ),
            },
            "optional": {
                "multiple": (
                    MULTIPLE_OPTIONS,
                    {"default": 8,
                     "tooltip": "Snap the output width and height to a multiple of this. 8 divides 16/32/64, so it works for every model family; use 16/32/64/128 for Flux and video models."},
                ),
                "image": (
                    "IMAGE",
                    {"tooltip": "Optional. Leave unconnected to skip the resize and output nothing."},
                ),
            },
        }

    RETURN_TYPES = ("IMAGE", "INT", "INT")
    RETURN_NAMES = ("image", "width", "height")
    FUNCTION = "scale"
    CATEGORY = "skkut-utils"

    def scale(self, upscale_method, megapixels, image=None, multiple=8):
        # Imported here rather than at module scope: comfy.utils only
        # resolves inside ComfyUI's process, and the repo keeps every module
        # importable outside it.
        import comfy.utils

        if image is None:
            # Nothing to resize.  Returning None is what keeps the
            # surrounding workflow queueable — see the module docstring.
            return (None, None, None)

        # Core arithmetic from comfy_extras/nodes_post_processing.py, with
        # integer rounding (the source node's resolution_steps = 1 case).
        samples = image.movedim(-1, 1)
        total = megapixels * 1024 * 1024
        scale_by = math.sqrt(total / (samples.shape[3] * samples.shape[2]))
        width = round(samples.shape[3] * scale_by)
        height = round(samples.shape[2] * scale_by)
        # Snap the core dimensions to the selected model-friendly multiple.
        step = int(multiple)
        if step > 1:
            width = max(step, round(width / step) * step)
            height = max(step, round(height / step) * step)
        s = comfy.utils.common_upscale(samples, int(width), int(height), upscale_method, "disabled")
        s = s.movedim(1, -1)
        out_height = int(s.shape[1])
        out_width = int(s.shape[2])
        return (s, out_width, out_height)
