"""Generate index.html from the small Markdown files in data/.

Usage:
    python build.py          # rebuild index.html
    python build.py --check  # validate the data without writing anything

Never edit index.html by hand; edit data/*.md and rebuild.
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
OUTPUT = ROOT / "index.html"
MEDIA_DIRS = {"image": ROOT / "images", "video": ROOT / "videos"}

SECTION_FIELDS = {"id", "nav"}
CARD_FIELDS = {"tags", "setup", "grips", "execution", "notes", "image", "video", "alt", "caption", "links", "sequence"}
LABELS = {
    "setup": "Setup",
    "grips": "Grips",
    "execution": "Execution",
    "notes": "Notes",
    "sequence": "Sequence",
    "links": "Links",
}
FIELD_ORDER = ("tags", "setup", "grips", "execution", "notes", "sequence", "links", "image", "video", "alt", "caption")
URL_RE = re.compile(r"https?://[^\s,]+")

# Videos larger than this are awkward for GitHub (50 MB is where it starts warning).
MAX_VIDEO_BYTES = 50 * 1024 * 1024
# Keep the aspect ratio, letterbox to a fixed 720p canvas, and cap the frame rate.
VIDEO_FILTER = "scale=1280:720:force_original_aspect_ratio=decrease,pad=1280:720:(ow-iw)/2:(oh-ih)/2,fps=30"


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


def resolve_media(kind: str, value: str, section: dict | None) -> tuple[str | None, str | None]:
    """Resolve a short media filename (or explicit path) to an HTML src."""
    if not value:
        return None, None
    if value.lower().startswith("placeholder"):
        return value, None

    # Explicit paths (the old style) keep working.
    if "/" in value or "\\" in value or Path(value).is_absolute():
        candidate = ROOT / value
        if not candidate.exists():
            return None, f"{kind} not found: {value}"
        try:
            return candidate.resolve().relative_to(ROOT).as_posix(), None
        except ValueError:
            return value, None

    base = MEDIA_DIRS[kind]
    needle = value.casefold()
    matches = [p for p in base.rglob("*") if p.is_file() and p.name.casefold() == needle]
    if not matches:
        return None, f"{kind} {value!r} not found (looked in {base.name}/)"
    if len(matches) > 1 and section:
        # Prefer the folder matching the data file, e.g. 08-ashi-garami.md -> images/08-ashi-garami/.
        preferred = [p for p in matches if p.parent.name == Path(section["file"]).stem]
        if len(preferred) == 1:
            matches = preferred
    if len(matches) > 1:
        found = ", ".join(p.relative_to(ROOT).as_posix() for p in sorted(matches))
        return None, f"ambiguous {kind} {value!r}; found in: {found}"
    return matches[0].relative_to(ROOT).as_posix(), None


def mb(size: int) -> str:
    value = size / 1024 / 1024
    return f"{value:.0f} MB" if value >= 10 else f"{value:.1f} MB"


def probe_video(path: Path) -> dict:
    """Read the video codec with ffprobe. Returns {} if unavailable."""
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        return {}
    result = subprocess.run(
        [ffprobe, "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=codec_name", "-of", "json", str(path)],
        capture_output=True, text=True,
    )
    if result.returncode != 0:
        return {}
    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError:
        return {}
    return {"codec": ((data.get("streams") or [{}])[0]).get("codec_name", "")}


def video_needs_reformat(path: Path) -> tuple[bool, str]:
    """Videos that are too big or use a codec browsers cannot play get converted."""
    size = path.stat().st_size
    if size > MAX_VIDEO_BYTES:
        return True, mb(size)
    codec = probe_video(path).get("codec", "")
    if codec and codec != "h264":
        return True, f"codec {codec}"
    return False, ""


def ffmpeg_command(ffmpeg: str, source: Path, target: Path, audio: str) -> list[str]:
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-i", str(source),
           "-vf", VIDEO_FILTER, "-c:v", "libx264", "-preset", "medium", "-crf", "22",
           "-pix_fmt", "yuv420p", "-profile:v", "high", "-level", "4.0"]
    cmd += ["-c:a", "copy"] if audio == "copy" else ["-c:a", "aac", "-b:a", "128k"]
    cmd += ["-movflags", "+faststart", "-y", str(target)]
    return cmd


def reformat_video(path: Path) -> int:
    """Transcode in place to 720p H.264, returning the new size in bytes."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg is not on PATH")
    fd, temp_name = tempfile.mkstemp(prefix=path.stem + "-", suffix=".tmp.mp4", dir=path.parent)
    os.close(fd)
    temp = Path(temp_name)
    try:
        result = subprocess.run(ffmpeg_command(ffmpeg, path, temp, "copy"),
                                capture_output=True, text=True)
        if result.returncode != 0:
            # Some source audio formats cannot be copied into MP4; re-encode it.
            result = subprocess.run(ffmpeg_command(ffmpeg, path, temp, "aac"),
                                    capture_output=True, text=True)
        if result.returncode != 0:
            raise RuntimeError(result.stderr.strip() or "ffmpeg failed")
        os.replace(temp, path)
    finally:
        if temp.exists():
            temp.unlink()
    return path.stat().st_size


def prepare_videos(sections: list[dict], check_only: bool) -> tuple[list[str], list[str]]:
    """Convert referenced videos that are too large or use unsupported codecs.

    --check only reports what would happen; a real build performs the conversion.
    Video fields have already been resolved to project-relative paths by validate().
    """
    info, errors = [], []
    paths = {
        ROOT / value
        for section in sections
        for card in section["cards"]
        for value in card["fields"].get("video", [])
        if value and not value.lower().startswith("placeholder")
    }
    for path in sorted(paths):
        if not path.exists():
            continue  # validate() reports missing files
        needs, reason = video_needs_reformat(path)
        if not needs:
            continue
        name = path.relative_to(ROOT).as_posix()
        if check_only:
            info.append(f"note: {name} would be reformatted to 720p H.264 ({reason})")
            continue
        if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
            errors.append(f"{name}: needs reformatting ({reason}) but ffmpeg/ffprobe is not on PATH")
            continue
        try:
            before = path.stat().st_size
            after = reformat_video(path)
            info.append(f"reformatted {name}: {reason}, {mb(before)} -> {mb(after)}")
        except Exception as exc:
            errors.append(f"{name}: could not reformat video: {exc}")
    return info, errors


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
                resolved, ok = [], True
                for value in values:
                    path, problem = resolve_media(key, value, section)
                    if problem:
                        errors.append(f"{section['file']}:{card['line']}: {problem}")
                        ok = False
                    elif path:
                        resolved.append(path)
                if ok:
                    fields[key] = resolved
    return errors


def render_tags(values: list[str]) -> str:
    tags = [t.strip() for value in values for t in value.split(",") if t.strip()]
    if not tags:
        return ""
    return "        " + " ".join(f'<span class="tag">{esc(t)}</span>' for t in tags) + "\n"


def render_notes(card: dict) -> str:
    out = []
    for key in ("setup", "grips", "execution", "notes", "sequence"):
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
    info, media_errors = prepare_videos(sections, args.check)
    errors.extend(media_errors)

    if errors:
        print("Validation failed:", file=sys.stderr)
        for error in errors:
            print(f"  - {error}", file=sys.stderr)
        return 1

    for line in info:
        print(line)

    cards = sum(len(s["cards"]) for s in sections)
    if args.check:
        print(f"OK: {len(sections)} sections, {cards} techniques in {len(paths)} data files.")
        return 0

    OUTPUT.write_text(render(sections), encoding="utf-8", newline="\r\n")
    print(f"Wrote {OUTPUT.name}: {len(sections)} sections, {cards} techniques.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
