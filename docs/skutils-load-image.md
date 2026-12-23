# Skutils Load Image

Loads an image from a local computer path, a UNC network path, or an http(s) URL, and outputs it as a ComfyUI `IMAGE` together with a `MASK` and the source **Filename** as a `STRING`.

## Overview

| | |
|---|---|
| **Python backend** | `skutils_load_image/__init__.py` + `skutils_load_image/skutils_load_image.py` |
| **Frontend extension** | none (plain node widgets) |
| **Dependencies** | none beyond ComfyUI's own Pillow / NumPy / PyTorch |

Node name: **Skutils Load Image** · Category: `skkut-utils` (Nodes → Extensions → skkut-utils)

## Inputs and outputs

| Input | Type | Default | Description |
|---|---|---|---|
| `source` | `STRING` | `""` | Absolute local image path (e.g. `C:\Users\me\Pictures\photo.png`), UNC network path (e.g. `\\server\share\photo.png`), or an `http(s)://` URL |
| `allow_private_hosts` | `BOOLEAN` (optional) | `False` | Allow URL hosts that resolve to localhost or private/link-local addresses. Off by default (SSRF protection). Local and UNC paths are unaffected |

| Output | Type | Description |
|---|---|---|
| `image` | `IMAGE` | `[1, H, W, 3]` float32 tensor, RGB, values 0–1. EXIF orientation is applied |
| `mask` | `MASK` | `[1, H, W]` float32: `1 − alpha` when the image has an alpha channel, otherwise a `1×64×64` zero mask (the same convention as ComfyUI's core **Load Image**) |
| `filename` | `STRING` | Basename of the loaded source (e.g. `photo.png`). For URLs, the basename of the URL path with query/fragment removed and percent-encoding decoded; falls back to `image` when there is no usable path |

Supported image formats: PNG, JPEG (incl. MPO), WebP, BMP, GIF, TIFF, ICO. The first frame is loaded for animated files.

## How it works

1. `source` is trimmed. If it contains `://` it is treated as a URL; otherwise it is treated as a local / UNC path.
2. **Local path** — the string must be absolute (or a UNC path) with no `..` segments, no control characters and no `\\.\` device prefix. `~` is expanded (`os.path.expanduser`), the path is resolved with `os.path.realpath`, the extension must be in the image allowlist, and the target must be a regular file. The file bytes are read with a hard 256 MiB cap.
3. **URL** — only `http://` and `https://` are accepted. The host is resolved and every resolved address is checked with `ipaddress`; loopback, private, link-local, multicast, reserved, unspecified and non-global addresses are rejected unless `allow_private_hosts` is enabled. Redirects are re-validated with the same policy (the redirect handler refuses non-http(s) targets and private targets by default). Requests time out after 30 s, allow at most 5 redirects, and are read with a 256 MiB cap (including a `Content-Length` pre-check).
4. The bytes are decoded with Pillow, checked against an image-format allowlist and a pixel-count cap, converted to a float32 RGB tensor, and the alpha channel (if present) becomes the inverted mask.
5. `file://`, `ftp://` and other URL schemes are rejected with a clear error and are never passed to `urllib`.

`IS_CHANGED` returns the file's `mtime_ns:size` for local paths (so an unchanged local file keeps ComfyUI's cache), and `NaN` for URLs (always re-runs so the latest remote image is fetched).

### Security / registry review notes

This feature intentionally reads a user-supplied local path and optionally fetches a user-supplied URL; those are the node's purpose, not request-driven file access from an HTTP route. Mitigations:

- **No HTTP routes are added.** Nothing in this feature is reachable over the network except the outbound URL fetch performed when the node executes.
- **Local reads are constrained**: absolute/UNC path required, no `..` traversal segments, no `\\.\` device paths, `realpath` normalisation, image-extension allowlist, regular-file check, 256 MiB cap, and only image decoders are invoked. Errors are logged server-side; node errors are generic fixed messages without raw exception text or paths.
- **URL reads are constrained**: http/https only; resolved hosts must be public addresses unless the user explicitly opts in with `allow_private_hosts`; redirects are re-validated; timeout, redirect count and response size are capped. Response bodies are only handed to Pillow's image decoder — raw response text is never returned as output.
- The only network-capable modules used are Python's standard library `socket` (DNS resolution for the host check) and `urllib.request`/`urllib.parse` (HTTP fetch); no `requests`, no environment-variable reads (`os.environ`/`os.getenv`), and no subprocess calls.

## Configuration and tips

- **Local/UNC paths must be absolute.** Use `C:\path\to\image.png`, `\\server\share\folder\image.png`, or `/path/to/image.png`. Relative paths are rejected; `~/Pictures/image.png` is accepted.
- **LAN / localhost URLs** (e.g. `http://192.168.1.20/preview.png`) require enabling `allow_private_hosts`. Public internet URLs work with the default.
- **Filename output** is just the basename, not the full path or URL — convenient for feeding into filename-template tokens in **Save Compressed Weppy V2**.
- **Alpha masks**: a transparent PNG yields a `1 − alpha` mask (transparent = 1.0), like core Load Image. Images without alpha output a zero `64×64` mask.

## Troubleshooting

| Symptom | Cause / fix |
|---|---|
| `Local image path must be absolute (or a UNC network path).` | Use a full path starting with a drive letter, `/`, or `\\server\share` |
| `Unsupported image file extension.` | The file extension is not in the supported list; convert the file or use a supported extension |
| `Image URL host is a local or private network address.` | The URL resolves to a private/local IP. Enable `allow_private_hosts` if you trust it |
| `Could not resolve the image URL host.` | DNS failed or the host does not exist |
| `Could not download the image from the URL.` | HTTP error, timeout, blocked redirect, or connection failure — check the server log for the detailed exception |
| `Image is too large.` | File/response exceeds 256 MiB or dimensions exceed the pixel cap |
| `Could not decode the image.` | The bytes are not a valid image in a supported format |

## Files

- `skutils_load_image/__init__.py` — registers the node mapping (`SkutilsLoadImage` → **Skutils Load Image**).
- `skutils_load_image/skutils_load_image.py` — node implementation, local-path validation, URL validation/fetch, image decode, `IS_CHANGED`.

See the [root README](../README.md) for installation instructions.
