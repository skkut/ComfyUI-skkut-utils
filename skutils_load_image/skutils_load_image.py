"""Skutils Load Image — load an image from a local/network path or http(s) URL.

Outputs the image as a ComfyUI IMAGE tensor (RGB, float32 0..1), a MASK
(1 - alpha for images with an alpha channel, otherwise a 64x64 zero mask,
matching ComfyUI's core LoadImage convention), and the source filename as a
STRING.

Security notes (intended behaviour, for registry review):
  * Local paths: absolute paths and UNC network paths (\\\\server\\share\\...)
    are the feature. Paths are required to be absolute without ".." segments,
    resolved with ``os.path.realpath``, restricted to image extensions, must
    be regular files, and are read with a hard byte cap. File errors are
    logged server-side and surfaced only as generic messages.
  * URLs: only http:// and https:// are accepted. The host is resolved and
    rejected when it points at loopback/private/link-local/reserved
    addresses unless the user explicitly enables ``allow_private_hosts``.
    Redirects are validated with the same rules, and requests are capped by
    timeout, redirect count and response size. Only image bytes are decoded;
    raw response text is never returned.
"""

import io
import ipaddress
import logging
import os
import re
import socket
import urllib.parse
import urllib.request

import numpy as np
import torch
from PIL import Image, ImageOps

LOGGER = logging.getLogger("skkut-utils.load_image")

MAX_SOURCE_BYTES = 256 * 1024 * 1024
MAX_IMAGE_PIXELS = 178_000_000
MAX_URL_LENGTH = 8192
MAX_LOCAL_PATH_LENGTH = 8192
URL_TIMEOUT_SECONDS = 30
MAX_REDIRECTS = 5
_READ_CHUNK = 1024 * 1024

_LOCAL_IMAGE_EXTENSIONS = {
    ".png", ".jpg", ".jpeg", ".jpe", ".jfif",
    ".webp", ".bmp", ".gif", ".tif", ".tiff", ".ico",
}
_IMAGE_FORMATS = {"PNG", "JPEG", "MPO", "WEBP", "BMP", "GIF", "TIFF", "ICO"}
_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")


def _prepare_local_path(source):
    """Validate and normalise a user-supplied local or UNC file path."""
    if len(source) > MAX_LOCAL_PATH_LENGTH:
        raise ValueError("Local image path is too long.")
    if _CONTROL_CHARS.search(source):
        raise ValueError("Local image path contains invalid characters.")
    path = os.path.expanduser(source)
    if ".." in re.split(r"[\\/]+", path):
        raise ValueError("Local image path must not contain '..' segments.")
    if path.startswith(("\\\\.\\", "//./")):
        raise ValueError("Device paths are not supported.")
    if not os.path.isabs(path):
        raise ValueError("Local image path must be absolute (or a UNC network path).")
    path = os.path.realpath(path)
    if os.path.splitext(path)[1].lower() not in _LOCAL_IMAGE_EXTENSIONS:
        raise ValueError("Unsupported image file extension.")
    if not os.path.isfile(path):
        raise ValueError("Local image file was not found.")
    return path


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


def _validate_remote_url(url, allow_private_hosts):
    """Validate scheme, syntax, DNS resolution and host address policy."""
    if len(url) > MAX_URL_LENGTH or _CONTROL_CHARS.search(url):
        raise ValueError("Image URL is invalid.")
    try:
        parts = urllib.parse.urlsplit(url)
        port = parts.port
    except ValueError:
        raise ValueError("Image URL is invalid.") from None
    scheme = parts.scheme.lower()
    if scheme not in ("http", "https"):
        raise ValueError("Only http:// and https:// image URLs are supported.")
    host = parts.hostname
    if not host:
        raise ValueError("Image URL must include a host name.")

    target_port = port or (443 if scheme == "https" else 80)
    try:
        infos = socket.getaddrinfo(host, target_port, type=socket.SOCK_STREAM)
    except OSError:
        LOGGER.info("Could not resolve image URL host")
        raise ValueError("Could not resolve the image URL host.") from None
    addresses = []
    for info in infos or []:
        if len(info) > 4 and info[4]:
            addresses.append(str(info[4][0]).split("%", 1)[0])
    if not addresses:
        raise ValueError("Could not resolve the image URL host.")
    if allow_private_hosts:
        return

    for raw in addresses:
        try:
            ip = ipaddress.ip_address(raw)
        except ValueError:
            raise ValueError("Could not verify the image URL host.") from None
        candidates = [ip]
        if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
            candidates.append(ip.ipv4_mapped)
        for candidate in candidates:
            if (candidate.is_private or candidate.is_loopback
                    or candidate.is_link_local or candidate.is_multicast
                    or candidate.is_reserved or candidate.is_unspecified
                    or not candidate.is_global):
                raise ValueError(
                    "Image URL host is a local or private network address. "
                    "Enable allow_private_hosts to load it."
                )


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Re-validate every redirect target with the same URL policy."""

    max_redirections = MAX_REDIRECTS
    max_repeats = 3

    def __init__(self, allow_private_hosts=False):
        super().__init__()
        self.allow_private_hosts = allow_private_hosts

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _validate_remote_url(newurl, self.allow_private_hosts)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _fetch_url_bytes(url, allow_private_hosts):
    """Download an image URL with scheme/host/redirect/size/timeout limits."""
    _validate_remote_url(url, allow_private_hosts)
    opener = urllib.request.build_opener(_SafeRedirectHandler(allow_private_hosts))
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "skkut-utils-load-image/1.0",
            "Accept": "image/*,*/*;q=0.8",
        },
    )
    response = None
    try:
        response = opener.open(request, timeout=URL_TIMEOUT_SECONDS)
        raw_length = response.headers.get("Content-Length")
        if raw_length is not None:
            try:
                declared = int(raw_length)
            except (TypeError, ValueError):
                declared = None
            if declared is not None and declared > MAX_SOURCE_BYTES:
                raise ValueError("Image source is too large.")
        chunks = []
        total = 0
        while True:
            chunk = response.read(_READ_CHUNK)
            if not chunk:
                break
            total += len(chunk)
            if total > MAX_SOURCE_BYTES:
                raise ValueError("Image source is too large.")
            chunks.append(chunk)
        return b"".join(chunks)
    except ValueError:
        raise
    except Exception:
        LOGGER.exception("Could not download image URL")
        raise ValueError("Could not download the image from the URL.") from None
    finally:
        if response is not None:
            try:
                response.close()
            except OSError:
                pass


def _url_filename(url):
    """Best-effort filename (basename) from a URL path."""
    try:
        path = urllib.parse.urlsplit(url).path
    except ValueError:
        path = ""
    name = urllib.parse.unquote(path).replace("\\", "/").rstrip("/")
    name = os.path.basename(name)
    name = _CONTROL_CHARS.sub("", name).strip()
    return name[:255] or "image"


def _decode_image(data):
    """Decode image bytes into ComfyUI IMAGE and MASK tensors."""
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
            return image, mask
    except ValueError:
        raise
    except Image.DecompressionBombError:
        raise ValueError("Image is too large.") from None
    except Exception:
        LOGGER.exception("Could not decode image")
        raise ValueError("Could not decode the image.") from None


class SkutilsLoadImage:
    """Load an image from a local path, UNC network path, or http(s) URL."""

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "source": ("STRING", {
                    "default": "",
                    "multiline": False,
                    "tooltip": (
                        "Absolute local image path (e.g. C:\\Users\\me\\Pictures\\photo.png), "
                        "UNC network path (e.g. \\\\server\\share\\photo.png), or an "
                        "http(s) URL. Supported formats: png, jpg/jpeg, webp, bmp, gif, "
                        "tiff, ico."
                    ),
                }),
            },
            "optional": {
                "allow_private_hosts": ("BOOLEAN", {
                    "default": False,
                    "tooltip": (
                        "Allow http(s) URLs whose host resolves to localhost or a "
                        "private/link-local network address. Off by default to prevent "
                        "SSRF. Local and UNC paths are unaffected."
                    ),
                }),
            },
        }

    RETURN_TYPES = ("IMAGE", "MASK", "STRING")
    RETURN_NAMES = ("image", "mask", "filename")
    FUNCTION = "load_image"
    CATEGORY = "skkut-utils"
    DESCRIPTION = (
        "Load an image from an absolute local path, a UNC network path, or an "
        "http(s) URL. Returns IMAGE, MASK and the source filename as STRING."
    )

    def load_image(self, source, allow_private_hosts=False):
        if not isinstance(source, str):
            raise TypeError("Image source must be a string.")
        text = source.strip()
        if not text:
            raise ValueError("Set a local image path, network path, or http(s) URL.")

        if "://" in text:
            scheme = text.split("://", 1)[0].lower()
            if scheme not in ("http", "https"):
                raise ValueError("Only http:// and https:// image URLs are supported.")
            data = _fetch_url_bytes(text, bool(allow_private_hosts))
            filename = _url_filename(text)
        else:
            path = _prepare_local_path(text)
            data = _read_local_bytes(path)
            filename = os.path.basename(path) or "image"

        image, mask = _decode_image(data)
        return (image, mask, filename)

    @classmethod
    def IS_CHANGED(cls, source, allow_private_hosts=False):
        try:
            text = str(source or "").strip()
            if "://" in text:
                return float("nan")
            path = _prepare_local_path(text)
            stat = os.stat(path)
            return f"{stat.st_mtime_ns}:{stat.st_size}"
        except (TypeError, ValueError, OSError):
            return float("nan")
