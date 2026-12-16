#!/usr/bin/env python3
"""Import new base styles from the Style Atlas library.

Source: https://github.com/atlasimp/Style_Atlas
        ``style_atlas_library.xlsx``, sheet ``Styles``.

Only rows with ``Layer = Base Style`` and ``Subcategory != Artist`` are
considered (the same kind of entries imported previously from
Classified_Styles). Existing styles in ``skutils_style_selector/styles.json``
are never modified: rows whose name already exists are skipped, duplicates
within the sheet are kept once, and new entries are inserted at the end of
their mapped section in the bundled library.

New entries use the sheet's Short Version prompt (Long Version when Short is
blank), the leading ``<style name>:`` prefix stripped the same way as the
previous importer, the section-level baseline negative prompt, and the
``needs_regeneration.webp`` placeholder thumbnail until real previews are
generated. Entries are appended at the end of the ``styles`` array so every
existing entry stays byte-for-byte untouched; the picker still shows each new
style after the existing styles of its section.

Usage (from the repo root)::

    python scripts/import_style_atlas.py                 # dry run
    python scripts/import_style_atlas.py --apply         # append to styles.json
    python scripts/import_style_atlas.py --input style_atlas_library.xlsx --apply
"""

from __future__ import annotations

import argparse
import io
import json
import os
import re
import sys
import tempfile
import unicodedata
import urllib.request
import zipfile
from xml.etree import ElementTree as ET

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(SCRIPT_DIR)
DEFAULT_LIBRARY = os.path.join(REPO_ROOT, "skutils_style_selector", "styles.json")
THUMBS_DIR = os.path.join(REPO_ROOT, "skutils_style_selector", "assets", "thumbs")

SOURCE_REPO = "https://github.com/atlasimp/Style_Atlas"
SOURCE_URL = (
    "https://raw.githubusercontent.com/atlasimp/Style_Atlas/main/"
    "style_atlas_library.xlsx"
)
SOURCE_LABEL = "Style Atlas"
DEFAULT_PLACEHOLDER = "needs_regeneration.webp"

# Reuse the previous importer's prompt cleaning and baseline negatives so new
# entries match the existing Classified_Styles entries.
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)
from import_classified_styles import SECTION_NEGATIVES, clean_prompt  # noqa: E402

# Sections added after the Classified import keep using the baseline of the
# section their styles were originally assigned to.
EXTRA_SECTION_NEGATIVES = {
    "Watercolour": SECTION_NEGATIVES["Painting"],
    "Caricature": SECTION_NEGATIVES["Drawing"],
    "Special Effects": SECTION_NEGATIVES["Painting"],
}

REQUIRED_COLUMNS = (
    "ID",
    "Style Name",
    "Category",
    "Subcategory",
    "Short Version",
    "Long Version",
    "Layer",
)

# Category -> bundled section fallback.
CATEGORY_SECTIONS = {
    "3D": "3D Render",
    "Anime": "Anime",
    "Manga": "Anime",
    "Webtoon": "Anime",
    "Cartoon": "Cartoon",
    "Animation": "Cartoon",
    "Character Design": "Character & Creature Design",
    "Concept Art": "Illustration",
    "Comics": "Comics",
    "Cinema": "Photography",
    "Photography": "Photography",
    "Portrait": "Photography",
    "Printmaking": "Printmaking",
    "Drawing": "Drawing",
    "Game Art": "Video Games",
    "Illustration": "Illustration",
    "Painting": "Painting",
    "Digital & Mixed Media": "Design",
    "Graphic Design": "Design",
    "Graphic Design & Poster": "Design",
    "Product Design": "Design",
    "Vehicle Design": "Design",
    "Architectural Style": "Design",
    "Sculpture & Craft": "Sculpture & Toys",
    "Street Art": "Painting",
}

# (Category, Subcategory) -> bundled section overrides.
SUBCATEGORY_SECTIONS = {
    ("Drawing", "Caricature"): "Caricature",
    ("Painting", "Digital Painting"): "Digital Painting",
    ("Illustration", "Digital Painting"): "Digital Painting",
    ("Painting", "Watercolor"): "Watercolour",
    ("Graphic Design", "Magazine Cover"): "Cover Art",
    ("Graphic Design", "Playing Cards"): "Special Effects",
    ("Graphic Design & Poster", "Posters"): "Cover Art",
    ("Portrait", "Painted & Illustrated Portrait"): "Illustration",
    ("Digital & Mixed Media", "Collage & Mixed Media"): "Craft & Collage",
    ("Digital & Mixed Media", "Street Art"): "Painting",
    ("Sculpture & Craft", "Stop Motion & Puppets"): "Stop-Motion & Puppetry",
    ("Sculpture & Craft", "Paper Craft"): "Craft & Collage",
    ("Sculpture & Craft", "Textile, Fiber & Other Craft"): "Craft & Collage",
    ("Sculpture & Craft", "Mosaic, Glass & Enamel"): "Craft & Collage",
    ("Sculpture & Craft", "Sculpture & Ceramics"): "Sculpture & Toys",
    ("Sculpture & Craft", "Toys & Collectibles"): "Sculpture & Toys",
}

CRAFT_NAME_RE = re.compile(r"\b(?:stained glass|marquetry|inlay)\b")
CARD_NAME_RE = re.compile(r"\btarot\b|\bplaying card\b|\bjoker card\b")
COVER_NAME_RE = re.compile(
    r"\b(?:posters?|covers?|cover art|album art|magazine covers?)\b"
)
PHOTO_NAME_RE = re.compile(r"\b(?:photograph|photography|photo)\b")


def name_key(name: str) -> str:
    """Case/accent/punctuation-insensitive key for duplicate detection."""
    text = unicodedata.normalize("NFKD", name).casefold()
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text).split())


# ---------------------------------------------------------------------------
# Minimal xlsx reader (stdlib only)
# ---------------------------------------------------------------------------

_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_REL_NS = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"


def _col_index(ref: str) -> int:
    match = re.match(r"([A-Z]+)", ref or "A1")
    index = 0
    for char in match.group(1):
        index = index * 26 + (ord(char) - 64)
    return index - 1


def read_xlsx(data: bytes) -> dict[str, list[dict[str, str]]]:
    """Read every sheet of a workbook into a list of row dictionaries."""
    archive = zipfile.ZipFile(io.BytesIO(data))
    shared: list[str] = []
    if "xl/sharedStrings.xml" in archive.namelist():
        root = ET.fromstring(archive.read("xl/sharedStrings.xml"))
        for item in root.findall(_NS + "si"):
            shared.append("".join(node.text or "" for node in item.iter(_NS + "t")))

    workbook = ET.fromstring(archive.read("xl/workbook.xml"))
    rels = ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
    relmap = {rel.attrib["Id"]: rel.attrib["Target"] for rel in rels}

    sheets: dict[str, list[dict[str, str]]] = {}
    for sheet in workbook.find(_NS + "sheets"):
        name = sheet.attrib["name"]
        target = relmap[sheet.attrib[_REL_NS + "id"]]
        if not target.startswith("xl/"):
            target = "xl/" + target.lstrip("/")
        root = ET.fromstring(archive.read(target))

        rows: list[list[str]] = []
        for row in root.iter(_NS + "row"):
            cells: dict[int, str] = {}
            for cell in row.findall(_NS + "c"):
                cell_type = cell.attrib.get("t")
                value = cell.find(_NS + "v")
                if cell_type == "inlineStr":
                    text = "".join(
                        node.text or "" for node in cell.iter(_NS + "t")
                    )
                elif value is None:
                    text = ""
                elif cell_type == "s":
                    text = shared[int(value.text)]
                else:
                    text = value.text or ""
                cells[_col_index(cell.attrib.get("r", "A1"))] = text
            rows.append(
                [cells.get(i, "") for i in range(max(cells) + 1)] if cells else []
            )

        if not rows:
            sheets[name] = []
            continue
        header = rows[0]
        sheets[name] = [
            {header[i]: (row[i] if i < len(row) else "") for i in range(len(header))}
            for row in rows[1:]
            if any(str(value).strip() for value in row)
        ]
    return sheets


def fetch_source(url: str, input_path: str | None) -> bytes:
    if input_path:
        with open(input_path, "rb") as handle:
            return handle.read()
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": (
                "ComfyUI-skkut-utils style importer "
                "(+https://github.com/skkut/ComfyUI-skkut-utils)"
            ),
            "Accept-Encoding": "identity",
        },
    )
    with urllib.request.urlopen(request, timeout=120) as response:
        return response.read()


# ---------------------------------------------------------------------------
# Section mapping
# ---------------------------------------------------------------------------

def assign_section(row: dict[str, str], prompt: str) -> str:
    """Map one Style Atlas row to an existing bundled section."""
    category = row.get("Category", "").strip()
    subcategory = row.get("Subcategory", "").strip()
    name = row.get("Style Name", "").strip()
    low = name.lower()

    if "caricature" in low:
        return "Caricature"
    if "watercolor" in low or "watercolour" in low or subcategory == "Watercolor":
        return "Watercolour"
    if CARD_NAME_RE.search(low):
        return "Special Effects"
    if category == "Sculpture & Craft":
        if PHOTO_NAME_RE.search(low):
            return "Photography"
        if CRAFT_NAME_RE.search(low):
            return "Craft & Collage"
    if category == "Portrait" and subcategory == "Portrait Photography":
        head = prompt[:140].lower()
        if "oil painting" in head:
            return "Painting"
        if "digital portrait" in head:
            return "Digital Painting"
    if category == "Illustration" and COVER_NAME_RE.search(low):
        return "Cover Art"

    override = SUBCATEGORY_SECTIONS.get((category, subcategory))
    if override:
        return override
    section = CATEGORY_SECTIONS.get(category)
    if section:
        return section
    raise ValueError(
        f"no section mapping for {category!r} / {subcategory!r} (style {name!r})"
    )


# ---------------------------------------------------------------------------
# Build new entries
# ---------------------------------------------------------------------------

def build_new_styles(
    rows: list[dict[str, str]],
    existing_names: set[str],
    placeholder: str,
) -> tuple[list[dict[str, str]], dict[str, int]]:
    """Return the new style entries and import statistics."""
    negatives = {**SECTION_NEGATIVES, **EXTRA_SECTION_NEGATIVES}
    stats = {
        "existing_skipped": 0,
        "duplicates_skipped": 0,
        "artists_skipped": 0,
        "modifiers_skipped": 0,
    }
    seen = set(existing_names)
    new_styles: list[dict[str, str]] = []

    for row in rows:
        if row.get("Layer", "").strip() != "Base Style":
            stats["modifiers_skipped"] += 1
            continue
        if row.get("Subcategory", "").strip() == "Artist":
            stats["artists_skipped"] += 1
            continue
        name = row.get("Style Name", "").strip()
        if not name:
            continue
        key = name_key(name)
        if key in seen:
            if key in existing_names:
                stats["existing_skipped"] += 1
            else:
                stats["duplicates_skipped"] += 1
            continue
        seen.add(key)

        raw_prompt = row.get("Short Version", "").strip() or row.get(
            "Long Version", ""
        ).strip()
        if not raw_prompt:
            raise ValueError(f"style {name!r} has no prompt")
        prompt = clean_prompt(name, raw_prompt)
        section = assign_section(row, prompt)
        if section not in negatives:
            raise ValueError(f"no baseline negative for section {section!r}")

        new_styles.append(
            {
                "name": name,
                "section": section,
                "source": SOURCE_LABEL,
                "prompt": prompt,
                "negative": negatives[section],
                "template": None,
                "thumb": placeholder,
            }
        )
    return new_styles, stats


# ---------------------------------------------------------------------------
# Placeholder thumbnail
# ---------------------------------------------------------------------------

def _load_font(size: int):
    from PIL import ImageFont

    candidates = (
        r"C:\Windows\Fonts\segoeuib.ttf",
        r"C:\Windows\Fonts\arialbd.ttf",
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
        "/Library/Fonts/Arial Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    )
    for candidate in candidates:
        if os.path.isfile(candidate):
            try:
                return ImageFont.truetype(candidate, size)
            except OSError:
                continue
    return ImageFont.load_default()


def write_placeholder(path: str) -> None:
    """Create the unmistakable 'regenerate thumbnail' placeholder image."""
    from PIL import Image, ImageDraw

    size = 512
    image = Image.new("RGB", (size, size), "#FFD43B")
    draw = ImageDraw.Draw(image)

    stripe = 40
    yellow = (255, 212, 59)
    black = (26, 28, 34)
    for offset in range(-size * 2, size * 2, stripe * 2):
        draw.polygon(
            [
                (offset, 0),
                (offset + stripe, 0),
                (offset + stripe + size, size),
                (offset + size, size),
            ],
            fill=yellow,
        )
        draw.polygon(
            [
                (offset + stripe, 0),
                (offset + stripe * 2, 0),
                (offset + stripe * 2 + size, size),
                (offset + stripe + size, size),
            ],
            fill=black,
        )

    draw.rounded_rectangle(
        (20, 46, size - 20, size - 46),
        radius=22,
        fill=(17, 19, 25),
        outline=yellow,
        width=8,
    )

    cx, cy = size // 2, 145
    triangle = [(cx, cy - 62), (cx + 70, cy + 58), (cx - 70, cy + 58)]
    draw.polygon(triangle, fill=yellow, outline=(17, 19, 25), width=6)
    draw.rounded_rectangle(
        (cx - 9, cy - 32, cx + 9, cy + 18), radius=6, fill=(17, 19, 25)
    )
    draw.ellipse((cx - 10, cy + 28, cx + 10, cy + 48), fill=(17, 19, 25))

    big = _load_font(58)
    small = _load_font(22)

    def centered(text: str, y: int, font, fill) -> None:
        box = draw.textbbox((0, 0), text, font=font)
        draw.text(((size - (box[2] - box[0])) / 2, y), text, font=font, fill=fill)

    centered("REGENERATE", 232, big, yellow)
    centered("THUMBNAIL", 300, big, (255, 255, 255))
    centered("new style - no preview yet", 382, small, (176, 184, 198))

    os.makedirs(os.path.dirname(path), exist_ok=True)
    image.save(path, "WEBP", quality=88, method=6)


# ---------------------------------------------------------------------------
# Merge and write
# ---------------------------------------------------------------------------

def merge_into_library(
    data: dict,
    new_styles: list[dict[str, str]],
    library_version: str,
) -> None:
    """Append new styles after every existing entry, updating credits."""
    styles = data.get("styles")
    sections = data.get("sections")
    if not isinstance(styles, list) or not isinstance(sections, list):
        raise ValueError("styles.json has no styles/sections lists")

    known = set(sections)
    for entry in new_styles:
        if entry["section"] not in known:
            raise ValueError(
                f"mapped section {entry['section']!r} is missing from styles.json"
            )

    styles.extend(new_styles)
    data.setdefault("credits", {}).update(
        {
            "style_atlas_texts": (
                "Additional style descriptions are from Style Atlas "
                f"({SOURCE_REPO.removeprefix('https://')}), "
                f"style_atlas_library.xlsx (library {library_version}), Styles "
                "sheet. No license is stated for the library; these texts are "
                "bundled here with attribution only."
            ),
            "style_atlas_source": (
                f"{SOURCE_REPO} (style_atlas_library.xlsx, Styles sheet, "
                f"Short Version, library {library_version})"
            ),
            "style_atlas_cleaning": (
                "The leading '<style name>:' prefix and any short leading "
                "restatement of the style name were removed from each prompt; "
                "wording is otherwise unchanged. Rows without a Short Version "
                "use the Long Version."
            ),
            "style_atlas_filtering": (
                "Only Layer = Base Style rows whose Subcategory is not Artist "
                "are imported. Names already present in the library "
                "(case-insensitive) and duplicate names within the sheet are "
                "skipped."
            ),
            "style_atlas_sections": (
                "Sheet Category/Subcategory were mapped to the existing "
                "library sections; no sections were added."
            ),
            "style_atlas_negatives": (
                "New styles carry the section-level baseline negative prompt "
                "(same baselines as the previous import); negatives are not "
                "individually curated per style."
            ),
            "style_atlas_thumbnails": (
                f"New styles point at {DEFAULT_PLACEHOLDER} until their real "
                "thumbnails are generated."
            ),
            "style_atlas_generator": "scripts/import_style_atlas.py",
        }
    )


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
        "--input",
        default=None,
        help="Local style_atlas_library.xlsx (default: download from GitHub)",
    )
    parser.add_argument(
        "--library", default=DEFAULT_LIBRARY, help="styles.json to update"
    )
    parser.add_argument(
        "--placeholder",
        default=DEFAULT_PLACEHOLDER,
        help=f"Thumbnail filename for new styles (default: {DEFAULT_PLACEHOLDER})",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Write the changes to styles.json (default: dry run)",
    )
    args = parser.parse_args(argv)

    try:
        with open(args.library, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError) as error:
        print(f"error: could not read {args.library}: {error}", file=sys.stderr)
        return 1
    existing_styles = list(data.get("styles") or [])
    existing_names = {name_key(style["name"]) for style in existing_styles}

    try:
        workbook = read_xlsx(fetch_source(SOURCE_URL, args.input))
    except Exception as error:  # noqa: BLE001 - report a clear message
        print(f"error: could not read Style Atlas workbook: {error}", file=sys.stderr)
        return 1
    if "Styles" not in workbook:
        print("error: workbook has no 'Styles' sheet", file=sys.stderr)
        return 1
    missing = [
        column
        for column in REQUIRED_COLUMNS
        if column not in (workbook["Styles"][0] if workbook["Styles"] else {})
    ]
    if missing:
        print(
            f"error: Styles sheet is missing columns: {', '.join(missing)}",
            file=sys.stderr,
        )
        return 1

    settings = {row.get("Key", ""): row.get("Value", "") for row in workbook.get("Settings", [])}
    library_version = settings.get("Library_Version", "unknown").strip() or "unknown"

    try:
        new_styles, stats = build_new_styles(
            workbook["Styles"], existing_names, args.placeholder
        )
    except ValueError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1

    counts: dict[str, int] = {}
    for style in new_styles:
        counts[style["section"]] = counts.get(style["section"], 0) + 1

    print(f"Style Atlas library version: {library_version}")
    print(
        f"new styles: {len(new_styles)} | skipped existing: "
        f"{stats['existing_skipped']} | duplicates in sheet: "
        f"{stats['duplicates_skipped']} | artists ignored: "
        f"{stats['artists_skipped']} | modifiers ignored: "
        f"{stats['modifiers_skipped']}"
    )
    if counts:
        for section in data.get("sections", []):
            if counts.get(section):
                print(f"  {section:30} +{counts[section]}")

    if not new_styles:
        print("Everything is already imported; nothing to do.")
        return 0

    original_entries = list(existing_styles)
    merge_into_library(data, new_styles, library_version)
    added_entries = data["styles"]
    expected = len(original_entries) + len(new_styles)
    if (
        added_entries[: len(original_entries)] != original_entries
        or len(added_entries) != expected
    ):
        print("error: existing styles changed unexpectedly; aborting", file=sys.stderr)
        return 1

    if not args.apply:
        print(f"Dry run — pass --apply to write {args.library}")
        return 0

    placeholder_path = os.path.join(THUMBS_DIR, args.placeholder)
    if not os.path.isfile(placeholder_path):
        try:
            write_placeholder(placeholder_path)
            print(f"wrote thumbnail placeholder {placeholder_path}")
        except ImportError:
            print(
                f"error: missing {placeholder_path} and Pillow is not installed",
                file=sys.stderr,
            )
            return 1

    write_library(args.library, data)
    print(f"wrote {args.library} ({len(added_entries)} styles)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
