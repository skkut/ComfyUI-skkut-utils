#!/usr/bin/env python3
"""Apply generated previews to the Style Atlas styles.

Reads the images saved by the Krea 2 Thumbs workflow (``<style slug>_<id>_00001.webp``
in the given folder), re-encodes each to the bundled 512 px WebP format with no
embedded metadata, writes them to ``skutils_style_selector/assets/thumbs/``
named after the style, and updates the ``thumb`` field of every style that
still points at ``needs_regeneration.webp``.

Usage (from the repo root)::

    python scripts/apply_style_atlas_thumbs.py \
        --input-dir "C:/Programs/ComfyDocs/output/Thumbs2"          # dry run
    python scripts/apply_style_atlas_thumbs.py \
        --input-dir "C:/Programs/ComfyDocs/output/Thumbs2" --apply  # write
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import sys
import tempfile

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(SCRIPT_DIR)
DEFAULT_LIBRARY = os.path.join(REPO_ROOT, "skutils_style_selector", "styles.json")
THUMBS_DIR = os.path.join(REPO_ROOT, "skutils_style_selector", "assets", "thumbs")
PLACEHOLDER = "needs_regeneration.webp"

IMAGE_EXTENSIONS = (".webp", ".png", ".jpg", ".jpeg")
GENERATED_SUFFIX_RE = re.compile(r"^(.*)_[A-Za-z0-9]{5}_\d{5}$")

THUMBS_CREDIT = (
    "Style Atlas styles have 512 px WebP previews named after the style, "
    "generated with the Krea 2 Thumbs workflow from 992 px sources and "
    "re-encoded with metadata stripped."
)


def _load_library_module():
    path = os.path.join(REPO_ROOT, "skutils_style_selector", "library.py")
    spec = importlib.util.spec_from_file_location("skutils_style_library", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Could not load the style library module at {path}.")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


LIBRARY = _load_library_module()


def source_slug(filename: str) -> str:
    """Strip the workflow's ``_xxxxx_00001`` suffix from a generated name."""
    stem = os.path.splitext(filename)[0]
    match = GENERATED_SUFFIX_RE.match(stem)
    return match.group(1) if match else stem


def collect_sources(input_dir: str) -> dict[str, str]:
    if not os.path.isdir(input_dir):
        raise ValueError(f"input folder not found: {input_dir}")
    sources: dict[str, str] = {}
    for entry in sorted(os.listdir(input_dir)):
        full = os.path.join(input_dir, entry)
        if not os.path.isfile(full):
            continue
        if os.path.splitext(entry)[1].lower() not in IMAGE_EXTENSIONS:
            continue
        slug = source_slug(entry)
        if slug in sources:
            raise ValueError(
                f"two generated files map to slug {slug!r}: "
                f"{os.path.basename(sources[slug])} and {entry}"
            )
        sources[slug] = full
    return sources


def encode_thumb(source: str, destination: str, size: int, quality: int) -> int:
    """Re-encode one generated image as a metadata-free 512 px WebP."""
    from PIL import Image, ImageOps

    with Image.open(source) as image:
        image = ImageOps.exif_transpose(image)
        if image.mode not in ("RGB", "L"):
            background = Image.new("RGB", image.size, (255, 255, 255))
            if image.mode == "RGBA":
                background.paste(image, mask=image.getchannel("A"))
            else:
                background.paste(image.convert("RGB"))
            image = background
        elif image.mode == "L":
            image = image.convert("RGB")
        image.thumbnail((size, size), Image.LANCZOS)
        # Copy to a clean image so no EXIF/workflow metadata is carried over.
        clean = Image.new("RGB", image.size)
        clean.paste(image)
        clean.save(destination, "WEBP", quality=quality, method=6)
    return os.path.getsize(destination)


def write_library(path: str, data: dict) -> None:
    directory = os.path.dirname(os.path.abspath(path))
    handle, temporary = tempfile.mkstemp(
        prefix=".styles-", suffix=".json", dir=directory
    )
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as stream:
            json.dump(data, stream, ensure_ascii=False, indent=1)
            stream.write("\n")
        os.replace(temporary, path)
    except BaseException:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--input-dir",
        required=True,
        help="Folder with the generated Krea 2 Thumbs images",
    )
    parser.add_argument(
        "--library", default=DEFAULT_LIBRARY, help="styles.json to update"
    )
    parser.add_argument("--size", type=int, default=512, help="Thumbnail size")
    parser.add_argument("--quality", type=int, default=82, help="WebP quality")
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Write the thumbnails and update styles.json (default: dry run)",
    )
    args = parser.parse_args(argv)

    try:
        with open(args.library, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError) as error:
        print(f"error: could not read {args.library}: {error}", file=sys.stderr)
        return 1

    styles = data.get("styles")
    if not isinstance(styles, list):
        print("error: styles.json has no styles list", file=sys.stderr)
        return 1
    pending = [style for style in styles if style.get("thumb") == PLACEHOLDER]
    if not pending:
        print("No styles need thumbnails; nothing to do.")
        return 0

    try:
        sources = collect_sources(args.input_dir)
    except ValueError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1

    existing_files: dict[str, str] = {}
    for style in styles:
        thumb = style.get("thumb")
        if isinstance(thumb, str) and thumb and thumb != PLACEHOLDER:
            existing_files.setdefault(thumb, style["name"])

    plan: list[tuple[dict, str, str]] = []
    missing: list[tuple[str, str]] = []
    used_slugs: dict[str, str] = {}
    collisions: list[str] = []
    for style in pending:
        name = style["name"]
        slug = LIBRARY.filename_slug(name)
        if slug in used_slugs:
            collisions.append(f"{name!r} and {used_slugs[slug]!r} both map to {slug!r}")
            continue
        used_slugs[slug] = name
        filename = f"{slug}.webp"
        if filename in existing_files:
            collisions.append(
                f"{name!r} maps to existing thumbnail {filename!r} "
                f"(used by {existing_files[filename]!r})"
            )
            continue
        source = sources.get(slug)
        if source is None:
            missing.append((name, slug))
            continue
        plan.append((style, source, filename))
    if collisions:
        print("error: filename collisions:", file=sys.stderr)
        for line in collisions:
            print(f"  {line}", file=sys.stderr)
        return 1
    if missing:
        print(f"error: {len(missing)} style(s) have no generated image:", file=sys.stderr)
        for name, slug in missing[:20]:
            print(f"  {name!r} (expected slug {slug!r})", file=sys.stderr)
        if len(missing) > 20:
            print(f"  ... and {len(missing) - 20} more", file=sys.stderr)
        return 1

    extra = sorted(set(sources) - set(used_slugs))
    print(f"styles using {PLACEHOLDER}: {len(pending)}")
    print(f"matched generated images: {len(plan)}")
    if extra:
        print(f"generated images not matched to a style: {len(extra)} (ignored)")
        for slug in extra[:5]:
            print(f"  {os.path.basename(sources[slug])}")

    if not args.apply:
        print(f"Dry run — pass --apply to write {len(plan)} thumbnails")
        return 0

    try:
        from PIL import Image  # noqa: F401 - fail early with a clear message
    except ImportError:
        print("error: Pillow is required (pip install pillow)", file=sys.stderr)
        return 1

    os.makedirs(THUMBS_DIR, exist_ok=True)
    sizes: list[int] = []
    for style, source, filename in plan:
        destination = os.path.join(THUMBS_DIR, filename)
        try:
            sizes.append(encode_thumb(source, destination, args.size, args.quality))
        except Exception as error:  # noqa: BLE001 - report and stop cleanly
            print(f"error: could not process {source}: {error}", file=sys.stderr)
            return 1
        style["thumb"] = filename

    credits = data.setdefault("credits", {})
    credits["style_atlas_thumbnails"] = THUMBS_CREDIT
    write_library(args.library, data)

    print(
        f"wrote {len(plan)} thumbnails to {THUMBS_DIR} "
        f"({sum(sizes) / (1024 * 1024):.1f} MiB, "
        f"{min(sizes) // 1024}-{max(sizes) // 1024} KiB each)"
    )
    print(f"updated {args.library}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
