# Skutils Scale Image

ComfyUI's built-in **Scale Image to Total Pixels** node with an **optional** `image` input, its free-form `resolution_steps` rounding replaced by a `multiple` dropdown (8/16/32/64/128) that snaps the output dimensions to model-friendly multiples, and `width`/`height` INT outputs — same core resize math, but with nothing plugged in it outputs nothing instead of failing prompt validation.

## Overview

| | |
|---|---|
| **Python backend** | `scale_to_total_pixels/__init__.py` (node mapping) + `scale_to_total_pixels/scale_to_total_pixels.py` (node) |
| **Frontend extension** | `web/scale_to_total_pixels.js` — migrates the removed `resolution_steps` widget value from older workflows |
| **Dependency** | none beyond ComfyUI itself |

Node name: **Skutils Scale Image** · Category: `skkut-utils` (Nodes → Extensions → skkut-utils)

## The problem this node solves

This node exists for one reason: **ComfyUI validates a prompt's required inputs before it executes anything, and that validation is not lazy-aware.**

### 1. Validation is static — a switch does not protect a broken branch

When you queue a prompt, every node in it is checked up front. A node with a *required* link-only input and nothing plugged into it fails the entire submission with:

```
Prompt outputs failed validation
```

It makes no difference that the node sits on a branch nothing will ever request — behind a `lazy` switch that selects the other side, for example. The check runs **before** execution begins, so "that branch is never taken" is not a defence. The workflow is rejected outright.

### 2. The built-in node makes optional image slots impossible

The built-in node's `image` input is required, and its own body opens with `samples = image.movedim(-1, 1)` — so there is no `None` guard either; an absent image would be an immediate `AttributeError` on top of the validation failure.

That produces a specific, common dead end. You want a workflow that offers optional image slots:

> *"Plug in `image_1`. If you also have a second reference, plug in `image_2` and it gets resized to the same pixel budget."*

The moment an `ImageScaleToTotalPixels` node is wired to `image_2`, **the workflow can no longer be queued at all** unless `image_2` is filled. The resize that exists to *support* the optional slot is exactly what makes that slot impossible to leave empty. And it is not conditional on any setting — a `custom_size` boolean upstream does not help, because validation does not evaluate booleans either.

### 3. The workarounds are worse than the problem

| Workaround | Why it fails |
|---|---|
| **Feed the resize a dummy image** | Validation passes, but the graph now resizes and carries an image nobody asked for. Anything downstream that consumes it produces a silent wrong result, and the run pays for an extra encode. |
| **Put a switch after the resize** | No effect. Validation runs before the switch is evaluated, so the required input is still missing and the prompt is still rejected. |
| **Use `LayerUtility: ImageScaleByAspectRatio V2`** (comfyui_layerstyle) | Its `image` really is optional, so it does solve the validation problem — but it is a *different node*: an eleven-widget aspect-ratio tool whose budget is in **kilo-pixels**, whose rounding rounds **up** rather than to nearest, and whose filter list starts elsewhere. Different dimensions come out. It is a workaround, not a replacement. |

### The fix: remove the constraint instead of working around it

This node keeps the built-in node's core widgets, ranges and arithmetic, makes `image` optional, adds a `multiple` dropdown that snaps the output dimensions to multiples of 8/16/32/64/128, and exposes the final `width`/`height` as INT outputs. Nothing connected in, `None` out. A resize nobody asked for then costs nothing and blocks nothing — and the numbers, when it *is* asked for, follow the built-in node's arithmetic before the multiple snap.

## Node configuration

| Input | Type | Default | Section | Description |
|---|---|---|---|---|
| `upscale_method` | COMBO | `nearest-exact` | required | Resampling filter: `nearest-exact` / `bilinear` / `area` / `bicubic` / `lanczos` — the built-in node's list, in its order |
| `megapixels` | FLOAT | `1.0` | required | Target total pixel count, `0.01`–`16.0` in `0.01` steps |
| `multiple` | COMBO | `8` | optional | Snap the final width and height to a multiple of `8` / `16` / `32` / `64` / `128` — the same choices and default as [Skutils Resolution Calculator](resolution-calculator.md), replacing the core node's `resolution_steps` widget. 8 divides 16/32/64; use 16/32/64/128 for Flux and video models |
| `image` | IMAGE | *(unconnected)* | **optional** | The image to scale. Leave it unconnected to skip the resize and output nothing |

Outputs: **`image`** (`IMAGE`), **`width`** (`INT`), **`height`** (`INT`) — the final output dimensions after the `multiple` snap. When the input was not connected, all three are `None`.

The `upscale_method` and `megapixels` widgets keep the built-in node's defaults and ranges. Old workflows that saved the removed `resolution_steps` widget are migrated by `web/scale_to_total_pixels.js`: an old step value of `8/16/32/64/128` is kept as `multiple`; any other value falls back to the default `8`. New workflows lacking `multiple` also default to `8`.

## How it works

With an image connected, the resize arithmetic is the core node's (`comfy_extras/nodes_post_processing.py`), followed by the `multiple` snap:

```
samples   = image.movedim(-1, 1)
total     = megapixels × 1024 × 1024
scale_by  = sqrt(total / (width × height))
new_width = round(width  × scale_by)          # core math with resolution_steps = 1
new_height= round(height × scale_by)
step      = multiple  # 8, 16, 32, 64 or 128 (default 8)
new_width = max(step, round(new_width  / step) * step)
new_height= max(step, round(new_height / step) * step)
out       = common_upscale(samples, new_width, new_height, upscale_method, "disabled")
width_out = out width;  height_out = out height   # returned as INT outputs
```

The `multiple` snap rounds each dimension to the nearest multiple of the selected step (with a floor of `step`, so a dimension never collapses to 0). The output `width`/`height` are read from the actual result tensor.

Note this is a **1024-based** megapixel (1 MP = 1,048,576 px), unlike the decimal megapixel used by [Skutils Resolution Calculator](resolution-calculator.md). The two are deliberately different: the scale math matches the built-in resize node's arithmetic.

With **no image connected**, the node returns `None` for image, width and height and stops there — no resize is attempted and no error is raised.

### What happens to the `None`

`None` propagates like any other value, so whatever consumes the output has to tolerate it:

- **Tolerates `None`** — an autogrow image container such as `TextEncodeQwenImage21`'s `images`, and `ComfySwitchNode`'s `on_false` / `on_true` inputs (both are optional, so an absent branch is fine).
- **Does not tolerate `None`** — a plain required `IMAGE` input. It will fail validation in its turn.

So place this node at the **end** of an optional branch, not in the middle of one that must always produce an image.

## Example

`image_2` is an optional reference image, resized only when the upstream `custom_size` boolean is on:

```
                       ┌─────────────────────────────────┐
 image_2 ──────────────┤ Skutils Scale Image             ├──────► on_true
   │                   │ (megapixels 3, multiple 8)      │
   │                   └─────────────────────────────────┘        ┌──────────────┐
   │                                                              │ ComfySwitch  │
   └──────────────────────────────────────────────────────────────► on_false     │
                                                                  │              │
                                            custom_size ─────────►│ switch       │
                                                                  └──────┬───────┘
                                                                         ▼
                                                     TextEncodeQwenImage21.images.image_2
```

Leave `image_2` unconnected and the whole graph still queues: the resize node returns `None`, the switch selects whichever branch `custom_size` names, and the encoder's image slot accepts a `None` either way.

That is the shape this node exists to make possible. Swap the *built-in* Scale Image to Total Pixels into the same position and the workflow stops queueing entirely — `image_2` unconnected is a validation failure, and `custom_size` cannot rescue it, because validation does not evaluate the boolean.

## Troubleshooting

**The node outputs nothing / the image is missing downstream.**
That is the optional path working as designed — either `image` is unconnected, or whatever feeds it produced `None`. Check the upstream slot first.

**A downstream node now fails validation where it used to pass.**
The `None` reached a required `IMAGE` input. Only some node types tolerate `None` (see *What happens to the `None`* above); move this node to the end of the optional branch, or interpose a switch that selects a real image on the other side.

**`multiple` produces surprising dimensions.**
`multiple` snaps each dimension to the nearest multiple of 8/16/32/64/128, which can move dimensions by up to half the chosen multiple (for example, a 1000×1500 image at 1 MP with `multiple=128` lands on 896×1280). The built-in node rounds to the **nearest** multiple of `resolution_steps`, while `LayerUtility: ImageScaleByAspectRatio V2` rounds **up**; expect differences up to one step.

**The `image` port sits below the widgets, unlike the built-in node.**
Expected. ComfyUI renders every `optional` input after the `required` ones, and making `image` optional is the entire point of this node. It is a rendering rule, not a behavioural difference; the `upscale_method` / `megapixels` names, types and settings are the built-in node's.

**Very large images with a tiny `megapixels` can round a dimension to 0 in the core formula.**
The `multiple` snap floors each dimension at the selected multiple (at least 8), so the output remains valid even when the core formula would round to 0. Raise `megapixels` if the result is too small.

**An old workflow's `resolution_steps` is gone / its dimensions changed.**
`resolution_steps` was removed in favour of `multiple`. On load, an old step value of 8/16/32/64/128 is kept as `multiple`; any other value falls back to 8.

**`width`/`height` outputs are `None`.**
The `image` input was not connected, so the node returns `None` for all outputs (same optional path as `image`).

## Files

- `scale_to_total_pixels/scale_to_total_pixels.py` — node implementation: `UPSCALE_METHODS`, `MULTIPLE_OPTIONS`, `SkutilsScaleImageToTotalPixels` (the module docstring carries the full problem statement).
- `scale_to_total_pixels/__init__.py` — registers the node mapping.
- `web/scale_to_total_pixels.js` — frontend migration that normalises `multiple` when loading workflows saved with the removed `resolution_steps` widget.

## Installation

The feature ships as part of the unified `ComfyUI-skkut-utils` repo — see the [root README](../README.md). Restart ComfyUI after installing.
