"""Generate BJJNotes.html from the small Markdown files in data/.

Usage:
    python build.py          # rebuild BJJNotes.html
    python build.py --check  # validate the data without writing anything

Never edit BJJNotes.html by hand; edit data/*.md and rebuild.
"""

from __future__ import annotations

import argparse
import html
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
OUTPUT = ROOT / "BJJNotes.html"

SECTION_FIELDS = {"id", "nav"}
CARD_FIELDS = {"tags", "setup", "grips", "execution", "notes", "image", "video", "alt", "caption", "links"}
LABELS = {
    "setup": "Setup",
    "grips": "Grips",
    "execution": "Execution",
    "notes": "Notes",
    "links": "Links",
}
FIELD_ORDER = ("tags", "setup", "grips", "execution", "notes", "links", "image", "video", "alt", "caption")
URL_RE = re.compile(r"https?://[^\s,]+")


def esc(value: str) -> str:
    return html.escape(value, quote=True)


def parse_file(path: Path) -> dict:
    section = None
    card = None
    errors = []

    for number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("//") or line.startswith("<!--"):
            continue

        if line.startswith("# "):
            if section is not None:
                errors.append(f"{path.name}:{number}: a second section heading ('# ...')")
                continue
            section = {"title": line[2:].strip(), "id": None, "nav": None, "cards": [], "file": path.name}
            card = None
            continue

        if line.startswith("## "):
            if section is None:
                errors.append(f"{path.name}:{number}: '## ...' before the section heading")
                continue
            card = {"name": line[3:].strip(), "fields": {}, "line": number}
            section["cards"].append(card)
            continue

        if ":" in line:
            key, value = line.split(":", 1)
            key, value = key.strip().lower(), value.strip()
            if card is None:
                if key not in SECTION_FIELDS:
                    errors.append(f"{path.name}:{number}: unknown section field {key!r}")
                elif getattr_section(section, key) is not None:
                    errors.append(f"{path.name}:{number}: duplicate section field {key!r}")
                elif section is not None:
                    section[key] = value
                else:
                    errors.append(f"{path.name}:{number}: field before the section heading")
            elif key in CARD_FIELDS:
                card["fields"].setdefault(key, []).append(value)
            elif key in SECTION_FIELDS:
                errors.append(f"{path.name}:{number}: section field {key!r} after a technique")
            else:
                # Be forgiving: any other "key: value" becomes a note.
                card["fields"].setdefault("notes", []).append(f"{key}: {value}")
            continue

        if card is not None:
            card["fields"].setdefault("notes", []).append(line)
        else:
            errors.append(f"{path.name}:{number}: text outside a technique")

    if section is None:
        errors.append(f"{path.name}: missing '# Section Title' heading")
    return section, errors


def getattr_section(section, key):
    return section.get(key) if section else None


def validate(sections: list[dict]) -> list[str]:
    errors = []
    seen_ids = {}
    for section in sections:
        if not section["title"]:
            errors.append(f"{section['file']}: empty section title")
        sid = section["id"] or re.sub(r"[^a-z0-9]+", "-", section["title"].lower()).strip("-")
        section["id"] = sid
        if sid in seen_ids:
            errors.append(f"{section['file']}: duplicate id {sid!r} (also in {seen_ids[sid]})")
        seen_ids[sid] = section["file"]

        seen_names = set()
        for card in section["cards"]:
            name = card["name"]
            key = name.lower()
            if not name:
                errors.append(f"{section['file']}:{card['line']}: empty technique name")
            elif key in seen_names:
                errors.append(f"{section['file']}:{card['line']}: duplicate technique {name!r}")
            seen_names.add(key)

            fields = card["fields"]
            has_media = any(fields.get(k) for k in ("image", "video"))
            for key in ("alt", "caption"):
                if fields.get(key) and not has_media:
                    errors.append(f"{section['file']}:{card['line']}: {key} without image or video")
            for key in ("image", "video"):
                values = [v for v in fields.get(key, []) if v]
                if len(values) > 1:
                    errors.append(f"{section['file']}:{card['line']}: more than one {key}")
                for value in values:
                    if not value.lower().startswith("placeholder") and not (ROOT / value).exists():
                        errors.append(f"{section['file']}:{card['line']}: {key} not found: {value}")
    return errors


def render_tags(values: list[str]) -> str:
    tags = [t.strip() for value in values for t in value.split(",") if t.strip()]
    if not tags:
        return ""
    return "        " + " ".join(f'<span class="tag">{esc(t)}</span>' for t in tags) + "\n"


def render_notes(card: dict) -> str:
    out = []
    for key in ("setup", "grips", "execution", "notes"):
        for value in card["fields"].get(key, []):
            if value:
                out.append(f"          <li><strong>{LABELS[key]}:</strong> {esc(value)}</li>")
    for value in card["fields"].get("links", []):
        urls = URL_RE.findall(value)
        if urls:
            anchors = ", ".join(f'<a href="{esc(url)}">{esc(url)}</a>' for url in urls)
            out.append(f"          <li><strong>Links:</strong> {anchors}</li>")
        elif value:
            out.append(f"          <li><strong>{LABELS['links']}:</strong> {esc(value)}</li>")
    if not out:
        return ""
    return "        <h4>Key Notes &amp; Mechanics:</h4>\n        <ul>\n" + "\n".join(out) + "\n        </ul>\n"


def render_card(card: dict) -> str:
    fields = card["fields"]
    out = [
        '      <details class="technique-card">',
        f"        <summary>{esc(card['name'])}</summary>",
    ]
    tags = render_tags(fields.get("tags", []))
    if tags:
        out.append(tags.rstrip("\n"))
    images = [v for v in fields.get("image", []) if v]
    videos = [v for v in fields.get("video", []) if v]
    if images or videos:
        alt = " ".join(fields.get("alt", [])) or card["name"]
        caption = " ".join(fields.get("caption", []))
        out.append('        <div class="image-container">')
        if videos:
            attrs = ["controls", 'preload="metadata"', "playsinline"]
            if alt:
                attrs.append(f'aria-label="{esc(alt)}"')
            if images:
                attrs.append(f'poster="{esc(images[0])}"')
            out.append(f'          <video src="{esc(videos[0])}" {" ".join(attrs)}></video>')
        else:
            out.append(f'          <img src="{esc(images[0])}" alt="{esc(alt)}">')
        if caption:
            out.append(f'          <div class="caption">{esc(caption)}</div>')
        out.append("        </div>")
    notes = render_notes(card)
    if notes:
        out.append(notes.rstrip("\n"))
    out.append("      </details>")
    return "\n".join(out) + "\n"


def render(sections: list[dict]) -> str:
    nav = [
        f'      <a href="{esc("#" + s["id"])}">{esc(s["nav"])}</a>'
        for s in sections if s["nav"]
    ]
    out = [
        "<!DOCTYPE html>",
        '<html lang="en">',
        "<head>",
        '  <meta charset="UTF-8">',
        '  <meta name="viewport" content="width=device-width, initial-scale=1.0">',
        "  <title>BJJ Technique Notes</title>",
        '  <link rel="stylesheet" href="styles.css">',
        "</head>",
        "<body>",
        "",
        "  <header>",
        "    <h1>BJJ Training Notes</h1>",
        "    <!-- Quick jump navigation -->",
        "    <nav>",
        *nav,
        "    </nav>",
        "  </header>",
        "",
        '  <main class="notes">',
        "    <!-- Generated by build.py from data/*.md - do not edit directly. -->",
    ]
    for section in sections:
        out.append(f'    <details class="section-card" id="{esc(section["id"])}">')
        out.append(f"      <summary>{esc(section['title'])}</summary>")
        for card in section["cards"]:
            out.append(render_card(card).rstrip("\n"))
        out.append("    </details>")
        out.append("")
    out.extend(["  </main>", "", "</body>", "</html>"])
    return "\n".join(out) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="validate data without writing HTML")
    args = parser.parse_args()

    paths = sorted(DATA_DIR.glob("*.md"))
    if not paths:
        print(f"No data files found in {DATA_DIR}", file=sys.stderr)
        return 1

    sections = []
    errors = []
    for path in paths:
        section, file_errors = parse_file(path)
        errors.extend(file_errors)
        if section:
            sections.append(section)
    errors.extend(validate(sections))

    if errors:
        print("Validation failed:", file=sys.stderr)
        for error in errors:
            print(f"  - {error}", file=sys.stderr)
        return 1

    cards = sum(len(s["cards"]) for s in sections)
    if args.check:
        print(f"OK: {len(sections)} sections, {cards} techniques in {len(paths)} data files.")
        return 0

    OUTPUT.write_text(render(sections), encoding="utf-8", newline="\r\n")
    print(f"Wrote {OUTPUT.name}: {len(sections)} sections, {cards} techniques.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
