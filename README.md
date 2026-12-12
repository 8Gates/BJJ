# BJJ Notes

A single-page, expandable reference of techniques. `BJJNotes.html` is generated — you write notes in small text files, then rebuild the page.

## Where to write notes

- **`data/*.md`** — the source of truth for the page. One file per category. Add or edit techniques here.
- **`BJJ Notes.md`** — a scratch pad for quick, unstructured notes as you train. The page does not read this file directly; it is material for you (or an agent) to turn into cards.

## How to write a technique

Open the relevant file in `data/` and add a block like this:

```md
## Zipper choke
tags: Gi, Side Control
setup: Cross grips while in side control.
execution: Lower grip pulls down on the lapel; near grip pulls back and up.
notes: Keep your weight on their shoulder.
links: https://www.youtube.com/watch?v=example
```

Only write the fields you know — leave the rest out. `tags:`, `setup:`, `grips:`, `execution:`, `notes:`, `links:`, `image:`, `alt:` and `caption:` are recognized. `notes:` can be repeated. Each field must fit on one line. Unknown lines become notes, so rough prose is fine. To start a new category, copy a `data/` file and give it the next number (e.g. `12-new-category.md`).

## Build the page

```powershell
python build.py --check    # validate your notes
python build.py            # regenerate BJJNotes.html
```

Then open `BJJNotes.html` in a browser. Click a category header to expand it, then click a technique to read its notes.

## Instructing an agent

Point the agent at `AGENTS.md` (it has the full file format rules) and give it a task like:

> Read `BJJ Notes.md` and the files in `data/`. For every technique in my notes that isn't already a card, add a `## Technique Name` block to the matching `data/` file with whatever setup/execution details my notes contain. Fill in empty fields on existing cards where my notes have information. Do not edit `BJJNotes.html` directly. Run `python build.py --check`, then `python build.py`, and tell me what you added.

If you want a specific category or technique handled, name it in the prompt, e.g. *"Only update `data/03-chokes.md` from my notes."*
