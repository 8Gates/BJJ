# Working on the BJJ notes

`BJJNotes.html` is **generated**. Do not edit it directly — edit the small Markdown files in `data/`, then run `python build.py`.

`BJJ Notes.md` is the original scratch notes. Leave it alone; it is reference material, not an input to the build.

## Workflow

1. Edit the relevant file in `data/` (or create a new `NN-name.md` for a new category).
2. Run `python build.py --check` to validate, then `python build.py` to regenerate `BJJNotes.html`.
3. Verify the change in the browser if it is a layout/structure change.

`build.py` fails on duplicate section IDs, duplicate technique names within a section, missing image or video files, and malformed files. Fix those errors rather than editing the generated HTML.

## Data file format

One section per file. Filename order determines the order of sections and nav links on the page.

```md
// Comments start with // and are ignored.

# Guards & Sweeps
id: g&s
nav: Guards/Sweeps

## Lockdown to Old School Sweep
tags: Half Guard, Gi / No-Gi
setup: Thread inside leg over opponent's calf and figure-four your ankles.
grips: Pummel for double underhooks.
execution: Whip the legs to elevate the hips, then come up on top.
notes: Do not let your shoulders get flattened first.
notes: Another note can go on its own line.
links: https://www.youtube.com/watch?v=example
image: butterfly-ashi.png
video: arm-bar-sequence.mp4
alt: Description of the media for screen readers
caption: Figure 1: what the media shows.
```

Rules:

- `# Title` — section heading and the text of the expandable section header. Exactly one per file.
- `id:` — anchor used by the nav links. Keep existing IDs unchanged; breaking them breaks the links. Use lowercase words separated by spaces or hyphens.
- `nav:` — label in the top navigation. Omit it to leave the section out of the nav.
- `## Name` — one per technique. Creates an expandable technique card inside the section. Keep names unique within a section.
- `tags:` — comma-separated labels.
- `setup:`, `grips:`, `execution:`, `notes:` — rendered as labeled list items. Repeat `notes:` as often as needed. Plain text lines also become notes, so rough prose is safe.
- `links:` — URLs, comma- or space-separated; rendered as clickable links.
- `image:` — just a filename (e.g. `butterfly-ashi.png`). `build.py` finds it anywhere under `images/` and writes the full path into the HTML. If the same name exists in several folders, the folder matching this data file's name wins; otherwise the build fails with the candidate list. Full relative paths still work. Placeholder filenames are allowed.
- `video:` — just a filename (e.g. `arm-bar-sequence.mp4`), resolved anywhere under `videos/` the same way. Renders as an inline player with controls, sized like images. One video per technique; placeholder filenames are allowed. On a normal build, `build.py` overwrites referenced videos over 50 MB or with a codec other than H.264 with a 720p H.264 version; `--check` only reports what would be converted.
- `alt:` and `caption:` — optional; require `image:` or `video:`. `alt:` labels the image/video for screen readers. If both `image:` and `video:` are given, the image becomes the video's poster frame.
- Omit `image:`/`video:` entirely for techniques without media.
- Leave fields out rather than writing `setup:` with nothing after it.

Values must stay on **one line**. Text is HTML-escaped by `build.py`, so never put HTML tags in the data files.

## Adding a technique

Append a `## Name` block to the matching file and fill in whichever fields you know. Empty techniques are fine — leave unknown fields out and someone can fill them in later.

## Adding a category

Create `data/12-category-name.md` (pick the next number, or a number between two existing ones such as `03b` to insert earlier) with the `# Title`, `id:`, and `nav:` lines plus at least one technique block. Rebuild and confirm the new nav link works.
