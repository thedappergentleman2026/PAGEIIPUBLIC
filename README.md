# Social Content App for authors

A desktop app that helps an author plan and make social media posts from their own material, using a local AI model
on their own computer (nothing is sent to the internet).

- **Knowledge Base:** your books, chapters, characters and world notes as Markdown files. The chat finds the right notes
  for each question, and holds back spoilers until a chapter is released
- **Media library:** backgrounds, characters, covers, emblems and decorations; the AI writes a description of each picture
  for you to check, so it can pick the right ones
- **Chat, ideas and captions** in your own voice (Voice, Business, Caption and Brand look workshops)
- **Post pictures:** 10 plain starter layouts in two sizes (4:5 feed and 9:16 tall), a designer to change anything,
  and your own layouts; short looping videos with particles and text effects for Reels, Shorts and TikTok (you add the music)
- **Optional:** missing decorations made with ComfyUI

## What you need
- Windows, Python 3.12 or newer
- [Ollama](https://ollama.com) with a model that can read pictures. The app is set up for
  `hf.co/bartowski/Qwen_Qwen3.5-9B-GGUF:Q4_K_M` (about 6 GB; change `model` in `user\config.json` for another one).
  Only one model runs at a time
- Optional: ComfyUI Desktop for making missing decorations (see `docs\comfyui-setup.md`)

## Getting started
1. Download this folder. In PowerShell, in the folder: `pip install -r requirements.txt`
2. `ollama pull hf.co/bartowski/Qwen_Qwen3.5-9B-GGUF:Q4_K_M`
3. Double-click `Start App.bat`. The first time it makes `user\config.json` and an empty `user\workspace`
4. Optional: `python app\install_starter_content.py` copies example caption rules, calls to action, hashtags, a tagline
   and audience notes into your workspace for you to change
5. Put your Knowledge Base notes (Library tab > **New from template** helps), pictures, fonts and logo in the empty
   folders in `user\workspace` (each has a 'What goes here.txt' note), press Rescan, then check the picture descriptions
   in **Review descriptions**
6. Run the **Brand look workshop** (Workshops) to choose your colours and fonts. The starter layouts use a neutral colour set

Everything you add lives in `user\`, which is never part of the program and never replaced by updates.

---


## What is where
```
Social/
  Start App.bat       double-click to open the app
  run_tests.bat       double-click to run the automated tests
  README.md           this file
  user/               YOUR FILES. Everything you add, edit or keep lives here. Never in git.
    config.json         your settings (model, paths)
    workspace/          Knowledge Base, Media, Branding, Marketing, Output (+ .app_data: the app's database)
    KnowledgeBase/      your original Obsidian copy (import source)
    logs/               what the app writes when something goes wrong
  app/                PROGRAM CODE. Do not edit; app updates change these.
  tests/              automated tests (see docs/test-plan.md)
  docs/               setup guides (comfyui-setup.md)
```
Rule of thumb: if you made it or edit it, it belongs in `user/`. Updates to the app only ever touch `app/`, `tests/`, `docs/`
and the files at the top level.

## Commands are for PowerShell
Open PowerShell in the Social folder (in File Explorer: click the address bar, type `powershell`, press Enter).
PowerShell runs a file from the current folder only with `.\` in front, e.g. `.\run_tests.bat`.
A name with a space needs quotes and `&`: `& '.\Start App.bat'`. Double-clicking the .bat files in File Explorer also works.

## One-time setup (in PowerShell, in this folder)
1. `pip install -r requirements.txt`
2. `user/config.json` is created from `config.example.json` the first time the app runs. Edit `source_dir` there if your
   Obsidian Knowledge Base copy is somewhere else (relative paths are inside `user/`).

## The workspace (`user/workspace/`)
```
workspace/
  Knowledge Base/   your .md files
  Media/            Backgrounds, Characters, Elements, Book Covers, Emblems/<group name> ...
  Branding/         Voice/ and Business/ (used for writing requests), Captions/ (caption rules, CTAs, hashtags), Fonts, Logo, Author Photo
  Marketing/        Persona, ICPs, Content Pillars, Wildcard (your .md notes; the AI uses them to decide what to post)
  Output/           finished posts, saved chats, backups of replaced files
```
Add, change or remove files in these folders any time, then press Rescan (the app also rescans when it opens).

## Commands
- `python app\rescan.py`           pick up files you added, changed or removed
- `python app\describe_assets.py`  model describes pending images (`--limit 3`, `--category Backgrounds`)
- `python app\show_descriptions.py` shows saved descriptions and writes user/workspace/.app_data/descriptions.md
- `& '.\Start App.bat'` (or double-click it, or `python app\main.py`)  opens the app
- `python app\install_kb.py "path\to\my-knowledge-base.zip"`  installs a new Knowledge Base (your old files are moved to `Output\Old Knowledge Base <date>`, not deleted)
- `python app\chat_timing_test.py`  measures how fast the model reads/writes text (needed to design the Chat); run `python app\rescan.py` first
- `python app\test_vision.py "C:\path\image.png"`  one-off model test

Changed images are flagged pending so they get a new description; removed files are dropped from the database.
After import you can delete the old `library` folder.

Moving a file to another folder is fine: rescan keeps its description (matched by file name and size).

## The app window
Menu down the left side. Gothic theme; its fonts and icon licences are in `app/fonts` (works offline).
- **Workshops:** pick a workshop on the left; the panel on the right shows what is saved in its file.
- **Library tab:** browse the workspace, New folder, Add files (copies into the current folder; images/fonts for Media and Branding, .md for Knowledge Base, anything for Output), Open in Explorer. Click a .md file to read/edit it. New images are registered and queued for description automatically. There is no delete button on purpose: delete in File Explorer, then press Rescan.
- **Review tab:** pick an asset, edit its description, Save / Approve and next / Send back to model. The list starts on "Generated (to review)".
- Both the app and `describe_assets.py` can be open at the same time.

## If the app window is slow or freezes
Add this line to `user/config.json` (inside the braces, with a comma on the line before) to turn thumbnails off:
`"show_thumbnails": false`

## Logs (in `user/logs`)
- `errors.txt`  anything that goes wrong, from the app window and from every script, with date, time, which program, and the full error. Kept between runs (rotates at 1 MB).
- `app.log`  every request the window makes and how long it took (rewritten at each launch).
- `hang_log.txt`  what every part of the program is doing, every 10 seconds (rewritten at each launch).

If something goes wrong or the window freezes: close the app, then look at (or send to whoever helps you) the last 40 lines of `errors.txt`,
and for a freeze also the last 40 lines of `app.log` and the last 60 lines of `hang_log.txt`.

## Search (Build Step 5)
The Search tab searches your Knowledge Base and Marketing notes (split into small pieces by heading) and all image descriptions.
Click a note to open it, or an image to open it in Review. Notes are re-indexed automatically when changed; run `python app\rescan.py` once after updating to index your existing notes.

## Chat (stage 2: plain conversation + Knowledge Base notes)
A normal conversation with the model, like ChatGPT or Claude. For each message the app looks at your Knowledge Base and attaches the right notes, so the model understands what you are talking about.
- **How it finds the right notes:** your KB files are split into entities (characters, covens, books, lore and world topics) from their headings. When your message names one (Elias, Mara, House Ashcombe, blood magic, the Accord...), that entity's quick facts and key sections are attached whole, with a label for where they came from. Questions about a relationship (e.g. Elias and Mara) also pull in the sections that mention each other. A small "who is who" lists other names that appear in the notes.
- **Follow-ups:** "how did she die?", "what about him?", "tell me more about that" refer to the names in your last exchange (she/her picks female characters, he/him male ones).
- **Normal chat stays normal:** if your message is not about the books, nothing is attached ("No notes attached" shows under the answer).
- **See what the model was given:** under every answer, open "Notes used" to see every note that was attached. The same prompt is in `user\logs\last_prompt.txt`.
- **Use my Knowledge Base notes** tick box: untick it for a plain conversation.
- **Quick facts:** the `## Quick facts` section of a character, book or topic file. Always attached first for that name.
- **Other names:** the `aliases:` line at the top of a file (e.g. `aliases: Elias, the Duke`). The older ways still work: an `Also called:` line, or `Knowledge Base\aliases.md`.
- **Chapters:** "what happens in chapter 9 of NWE?" attaches that chapter. "and chapter 10?" uses the book you were just talking about.
- **Include spoilers** tick box (off by default): see Spoilers below.
- Everything else from before: streaming with a live timer, markdown display, Think it through, Copy answer, Continue, Stop, New conversation, Save conversation, Unload model.
- Optional settings in `config.json`: `chat_kb_words` (700: how many words of notes per message), `chat_system_prompt`, `chat_temperature` (0.7), `chat_max_tokens` (600), `chat_max_tokens_thinking` (1200), `chat_num_ctx` (4096), `chat_history_tokens` (2500), `chat_keep_alive` ("10m").
- After changing a KB file, run `python app\rescan.py` (or press Rescan in the app) so the notes are re-read.

## Starter content
- `python app\install_starter_content.py` copies the streamlined voice, business overview, caption rules, CTAs, hashtags, audience and tagline (in the `starter_content` folder) into the workspace. It keeps any file you have changed and tells you; `--overwrite` replaces them with the starter versions. Then run `python app\rescan.py`.
- The starter notes are not used by the Chat yet (they come back as layers later).

## Knowledge Base layout (one file per character, book, chapter and topic)
```
Knowledge Base/
  Author/  Books/<Book>/<Book>.md  Books/<Book>/Chapters/<NN> Chapter N.md
  Characters/  Covens/  World/  Lore/  Corrections and canon notes.md  _Notes/ (not read by the AI)
```
Every file starts with a block between two `---` lines (`type`, `name`, `aliases`, ...). The `type` decides how the app reads it,
the folder names are only for you. Full guide: Library tab > **Template guide** (the same text is in `kb_templates\How to build your knowledge base.md`).
Older files without that block (one `# ` heading per entity) still work.

## Templates
Library tab > **New from template**: Character, Book, Chapter, Group, World topic, Lore topic, Author. The file is made in the
Knowledge Base folder you have open (or the standard folder) and opened for editing. Text inside `<!-- -->` is help text the AI never sees.
The templates are in `kb_templates\`. A separate download for other authors: `Knowledge Base Template Pack.zip`.

## Spoilers
- Each book file has `status:` (published / releasing / unreleased) and `released_up_to:` (last chapter out). Change them in the
  **Books & spoilers** tab when a chapter comes out. A chapter can also get a release date: it counts as released from that day.
- Text in any other file can be tagged: select it in the editor, press **Mark as spoiler**, pick the book and chapter, Save.
  It becomes `[spoiler: Night Without End, chapter 12]` ... `[/spoiler]`. No chapter = held back until the book is published.
  "Never share" = `[spoiler]`, for plans that are in no book yet.
- Chat: unreleased notes are held back, the model is told not to guess, and "Spoilers held back: ..." shows under the answer.
  Tick **Include spoilers** to brainstorm with them (they are marked UNRELEASED). Press New conversation after turning it off.
- Captions and posts (later) will never use unreleased notes.
- The Search tab shows everything, including spoilers (it is for you only).

## Drafts to check
Text between a `[draft]` line and a `[/draft]` line is never read by the AI. The **Drafts to check** tab lists every draft:
Open to edit it, then Approve (removes the two tag lines).
An approved `## Personality` section is attached with the overview whenever a character is the main subject of a question.

## Layer 2: your voice and business (writing requests only)
- Attached only when you ask for writing (caption, post, hook, blurb, tagline, newsletter, write, draft, rewrite...).
  "Used your voice and business notes" shows under the answer. Other questions stay as before.
- Read from `Branding\Voice` and `Branding\Business`: only files with `type: voice` / `type: business` in their top block,
  and never drafts. Old files without that line are ignored.
- Writing requests never use spoilers, even with Include spoilers ticked.
- **Voice workshop / Business workshop** (Workshops tab): the AI interviews you one question at a time (say "skip" to move on).
  Press **Write it up as a draft**: it is saved to `Branding\Voice\voice.md` or `Branding\Business\business.md` as a draft
  (a file already there is moved to `Output\Old Branding <date>`). Check it in **Drafts to check**, then Approve.
  The workshop uses a bigger memory (`workshop_num_ctx`, 8192) so it keeps the whole interview; the write-up takes a few minutes.
- Blank templates for writing them by hand: `brand_templates\`.

## Layer 3: caption rules (caption and post requests only)
- Attached when you ask for a caption or a post, or name a platform (Instagram, Facebook, TikTok...). "Used your caption rules" shows under the answer.
- Reads every file in `Branding\Captions` (your caption-rules, ctas and hashtags files, or the one the Caption workshop writes). Never drafts.
- Per platform: a `## Facebook` / `## Instagram` / `## TikTok` section holds rules for that platform only, sent when you name it.
  If you have platform sections and don't name one, the model asks which platform first.
- Hashtags: your lists, plus topic hashtags only if your rules allow them (your hashtags file does). No trending lookups.
- **Caption workshop** (Workshops tab): starts from your current rules and asks what to keep or change, including per platform.
  The draft is saved as `Branding\Captions\captions.md`; your old caption files are moved to `Output\Old Branding <date>`
  at that moment, so caption rules are off until you approve the draft.
- Blank template: `brand_templates\captions.md`.

## Brand look workshop (colours and fonts for post pictures)
- **Brand look workshop** (Workshops tab): the AI asks about your genre and mood, suggests five colours (hex codes) and
  helps choose which font is heading, accent, label and quote. It sees the font files in `Branding\Fonts`; for a use
  with no font it suggests a free Google Font from a fixed list (so it can't make up a name): download it from
  fonts.google.com into `Branding\Fonts` and it is used straight away (found by its name)
- **Write it up as a draft** saves `Branding\Colours\colours.md` and `Branding\Fonts\fonts.md` as drafts (old ones moved to
  `Output\Old Branding <date>`); the app checks the hex codes and uses itself. Drafts to check shows the colours as squares
- The designer ignores colours and fonts in a draft, so until you approve them it uses the app's own

## Layouts tab (under Make)
- Every layout as a small preview filled with your approved pictures and your fonts, grouped by post type: Characters,
  Books and releases, Quotes and excerpts, Reader games, Author life and updates, Events and dates, and Your layouts.
  Switch between 4:5 feed and 9:16 tall. Previews are made once (the first time takes a little while) and kept in
  `user\cache\layouts`; they are made again when a layout, picture or font changes
- **Favourite** (star): once any layout is a favourite, the AI only uses favourites (still the best 12 of them for each
  idea). Untick every star to let it use all layouts again. Saved in `Branding\Layouts\favourites.md`
- **Use** opens a new post draft with the designer on that layout, filled with your pictures

## Designer (in the menu, under Make)
- Opens the picture designer without a post: it starts on the first layout filled with your pictures; pick any layout
  from the list at the top. Type a name, then **Save picture**: both sizes go to `Output\Composed\<date time> <name>`
- No 'Let the AI choose again' here (there is no post idea); from a post, the designer works as before

## Create a post (in the Chat)
Under any chat answer, press **Make this a post**. A post draft opens beside the chat:
- **Idea**: the answer (or, if you asked for a caption for a platform, your request). Edit it to the one idea you want.
- **Captions**: tick the platforms. If the answer was a caption for a platform, it is already in that box. **Write empty captions**
  writes the rest one after another (each is a full model run: a few minutes each on the laptop). Edit any caption freely.
  Captions use your Knowledge Base notes, voice and caption rules for that platform, and never unreleased chapters or drafts.
- **Image** (one per post): **Suggest an image** finds your approved images that match the idea, and the model picks one
  and says why. Remove it, or swap it with **Use this** under **Other matches**. Only images whose description you approved are used.
- **Save post** writes `user\workspace\Output\Posts\<date time> <title>\post.md` (captions per platform, the image).
  The image is referenced, not copied. Saved posts are not read by the AI.
- **Design the post picture**: the AI picks a layout, your pictures and the words, then the designer opens:
  - drag a layer to move it, the corner dot to resize (Shift: free), the top dot to rotate; arrow keys nudge; Ctrl+Z undoes
  - for the selected layer: swap the picture, flip, fit, crop, brightness, contrast, fade, rotate, bring forward or send back,
    hide, delete; pictures can be cut to a shape (arch, circle, oval, rounded corners, torn paper) with a frame line; boxes
    can have round corners, be an outline only, have torn-paper edges, a paper texture and a drop shadow; ornaments (stars,
    ticks, dividers, sparkles, ring, book, crown, lock, play, heart, flag, blood drop, cross) can change colour and type; text turned 90 degrees runs down the side;
    for text: words, font (heading, accent, label, quote), size, colours, alignment, capitals, shadow
  - **Add text** and **Add picture** add layers; **4:5 feed** and **9:16 tall** switch size (words and pictures are shared,
    positions are separate); the layout list switches layout and keeps words and pictures by slot
  - **Save picture** writes `Output\Composed\<date time> <title>\` with `post-4x5.png`, `post-9x16.png` and `design.json`,
    and makes the 4:5 picture the post's image
  - **Save as layout** saves your own layout to `Branding\Layouts` (pictures become empty slots; the AI fills them next time)
  - Fonts: the **Use** column of `Branding\Fonts\fonts.md` says which font is heading, accent, label or quote. Colours come
    from `Branding\Colours\colours.md`.
  - The starter layouts are in `app\layouts`: 10 plain layouts (character feature, two characters, book cover,
    new chapter, quote, this or that, pick one of three, author update, event, giveaway) in a neutral colour set.
    Change anything in the designer (its colour squares show your brand colours once the Brand look workshop has
    saved them) and use **Save as layout** to keep your own versions
  - The AI is shown the 12 layouts whose name and 'use for' line best match the post idea
  - The Author update layout uses your photo from `Branding\Author Photo` (approve its description like any other picture)
  - Only approved pictures are offered to the AI; characters must be cut-outs (see-through background). Images over
    60 megapixels are too heavy to use
- **Video (9:16)** in the designer: **Make video** turns the tall version into a moving MP4 in `Output\Videos\`.
  Characters always stay still; the scene moves in a seamless 10-second loop, repeated to 15, 30 or 60 seconds:
  background slow zoom or drift, up to two effects (embers, dust, rose petals, snow, rain, ash, fireflies, sparkles,
  bats, mist, blood drops, black feathers, glowing runes; each in its natural colour or your own), flickering light,
  heartbeat, red glow pulse, and per text box (select it on the 9:16 size, **In videos**): how it arrives (fades in, letters one by one,
  drips in, blurry to sharp, burns in, or straight away) and one effect all through (glitch, candle flicker, blood dripping,
  shadow drifting); and any element you
  set to drift, fade in and out, or flicker (select the element, **In videos**). Add music yourself. Stop cancels it.
  Needs ffmpeg once: in PowerShell `python -m pip install imageio-ffmpeg`, then restart the app
- **New element (ComfyUI)**: one new decor piece for the post (never characters or backgrounds). **Write element prompt**
  (Qwen writes it from the idea; edit it freely), then **Make element**: the app unloads Qwen, sends your workflow to ComfyUI,
  waits, saves the picture to `Output\Generated` (with a .txt of the prompt and seed) and tells ComfyUI to free its memory.
  The ComfyUI app must be open. Stop cancels it. Your workflow file is never changed.
  Setup: `docs\comfyui-setup.md`. Settings in `config.json`: `comfy_url` (default `http://127.0.0.1:8188`),
  `comfy_workflow` (only needed if `user\comfyui` holds more than one workflow), `comfy_text_encoder_device`
  (default `cpu`: the text reader runs on the processor, the image on ComfyUI's normal device; set `""` to leave the workflow's own setting).

## Tests (for development)
One-time setup: `pip install -r requirements-dev.txt` then `python -m playwright install chromium`.
- `.\run_tests.bat` (or double-click it) or `python -m pytest`: unit, system and UI tests, about 30 seconds. No Ollama needed: the model is faked,
  and each test uses a copy of a made-up workspace (`tests/fixtures/workspace`), never your real one.
- Every run writes `test-results\last-run.txt` (result, Python version, code version, and the details of anything that failed).
  A failed run is also kept as `test-results\failed <date time>.txt`: it has everything needed to debug it.
- `python -m pytest -m unit` (seconds), `-m system`, `-m ui`.
- The made-up workspace the tests use is generated at each run by `tests/fixtures/make_fixture_workspace.py`.
- Every new feature or fix comes with its tests; every bug becomes a failing test first.
