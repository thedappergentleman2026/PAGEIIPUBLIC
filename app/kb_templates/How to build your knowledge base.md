# How to build your knowledge base

Your knowledge base (KB) is what the AI knows about your books. It is a folder of plain text (markdown) files.
One file per character, per book, per chapter and per topic. Small files keep the AI accurate.

## Folders
```
Knowledge Base/
  Author/        you (bio, links, branding)
  Books/
    <Book title>/
      <Book title>.md      the book: quick facts, blurb, release status
      Chapters/            one file per chapter
  Characters/    one file per character
  Groups/        families, houses, teams, organisations (any folder name works)
  World/         species, magic systems, places, how your world works
  Lore/          history, legends, artefacts, prophecies
```
The folder names are only for you. What matters to the app is the `type:` line at the top of each file.

## Making a file
In the app: Library tab, open the folder you want (inside Knowledge Base), press **New from template**, pick a template and type the name.
Without the app: copy a file from the Templates folder and fill it in.

## The block at the top (front matter)
Every file starts with a block between two `---` lines:
```
---
type: character
name: Elias Ashcombe
aliases: Elias, the Duke
books: Sunset, Sunrise
---
```
- `type`: character, book, chapter, group, world, lore, author or notes.
- Other fields (books, species, group, status) are notes for you and the AI; add your own the same way.
- `name`: the name the AI matches on.
- `aliases`: other names, separated by commas. The AI recognises these too.
- Leave a field empty if you do not know it yet. Never guess.
- `ai: no` keeps a file away from the AI (for your own working notes).

## Sections
Use `## ` headings for sections. The standard ones:
- **Quick facts**: 3 to 6 short lines the AI must always know (alive or dead, which books, things people mix up). Attached every time the name comes up.
- **Overview**: who or what it is, in one paragraph.
- **By book**: one `### Book title` per book. Facts that change between books go here.
- **Personality**: temperament, voice, drives, flaws, humour. This is what makes chat answers and captions sound like your character.
- **Relationships**, **Abilities**: one line each.
You can add any other `## ` heading. Text inside `<!-- -->` is help text: the AI never sees it.

## Spoilers
Anything you have not released yet can be marked so the AI never uses it in posts or captions.

**Chapters** are handled automatically. In the book file:
```
status: releasing
released_up_to: 10
```
Chapters after 10 are held back. Change the number (or use the app's **Books & spoilers** tab) when a new chapter comes out.
A chapter file can also have `release_date: 2026-12-19`: from that day it counts as released.
`status: published` means everything is out. `status: unreleased` means nothing is.

**Text inside other files** (a character's later arc, a twist in a lore file): put a tag line before and after it.
```
[spoiler: Book title, chapter 12]
She learns the truth about her parents.
[/spoiler]
```
- `[spoiler: Book title, epilogue]` for the epilogue.
- `[spoiler: Book title]` when you are not sure which chapter: held back until the whole book is published.
- `[spoiler]` on its own: never shared (plans for books you have not written yet).
- A whole file: put `spoiler: Book title, chapter 12` in its top block.
In the app, select the text in the editor and press **Mark as spoiler**.

What the AI does with spoilers:
- Captions and posts: never uses them.
- Chat: holds them back and says that part is not released yet. Tick **Include spoilers** in the chat when you (the author) want to brainstorm with them; the AI then marks them UNRELEASED.

## Drafts
Text between a `[draft]` line and a `[/draft]` line is hidden from the AI. Use it for anything not checked yet
(for example text the AI drafted for you). In the app, the **Drafts to check** tab lists them: edit, then press Approve
(it removes the two tag lines). Without the app, delete the two tag lines yourself.

## Tips
- Write facts, not opinions. Say which book a fact comes from when it changes later.
- If the AI gets something wrong, fix the file (or add a line to Quick facts), then press Rescan.
- Keep a `Corrections and canon notes` file for rules that apply everywhere.
