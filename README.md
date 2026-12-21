# Page II Public: social content app for authors

> **Made with AI.** Page II Public was vibe coded: written with AI (Claude) by an author who doesn't code. Use it at your own risk.

> **Support.** Until about December 2027, I'm happy to take requests, bug reports and improvements on
> [GitHub Issues](https://github.com/thedappergentleman2026/PAGEIIPUBLIC/issues). Updates come in my own time, when I
> feel like it: I'm not paid for this. After that I won't be updating the app, and you'll need to fix and update your
> own copy. If you'd like to say thanks, there's my [Ko-fi](https://ko-fi.com/thedappergentleman).

A desktop app that helps an author plan and make social media posts from their own material, using a local AI model
on their own computer (nothing is sent to the internet, except posts you publish through Buffer).

- **Knowledge Base:** your books, chapters, characters and world notes as Markdown files. The chat finds the right notes
  for each question, and holds back spoilers until a chapter is released
- **Media library:** backgrounds, characters, covers, emblems and decorations; the AI writes a description of each picture
  for you to check, so it can pick the right ones
- **Chat, ideas and captions** in your own voice (Voice, Business, Caption and Brand look workshops)
- **Post pictures:** 10 plain starter layouts (4:5 feed), a designer to change anything, and your own layouts; the AI
  designs the picture and plans a short video from 20 video templates for Reels, Shorts and TikTok (you add the music)
- **Publishing:** Facebook, Instagram and TikTok through a free Buffer account (post now, schedule or save as a draft);
  YouTube Shorts by hand with the title and description ready to copy

## What you need
- Windows (the start-up check installs Python and Ollama for you if they are missing, after asking)
- [Ollama](https://ollama.com) with a model that can read pictures. The app is set up for
  `hf.co/bartowski/Qwen_Qwen3.5-9B-GGUF:Q4_K_M` (about 6 GB; change `model` in `user\config.json` for another one).
  Only one model runs at a time
- Optional: a free Buffer account (buffer.com) to publish from the app
- Optional, instead of Ollama: an API key for ChatGPT, Claude or Gemini (paid by use; see Settings below)

## Getting started
1. Download this folder and double-click `Start App.bat`. The first time, it checks for Python, pip, the app's packages
   and Ollama, and asks before installing anything missing
2. `ollama pull hf.co/bartowski/Qwen_Qwen3.5-9B-GGUF:Q4_K_M`
3. Start the app again. The first time it makes `user\config.json` and an empty `user\workspace`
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
  tests/              automated tests
  tools/              checking tools you run by hand (model comparison, speed and picture checks, descriptions list)
  docs/               project notes (project-notes.md)
```
Rule of thumb: if you made it or edit it, it belongs in `user/`. Updates to the app only ever touch `app/`, `tests/`, `tools/`, `docs/`
and the files at the top level.

## Commands are for PowerShell
Open PowerShell in the Social folder (in File Explorer: click the address bar, type `powershell`, press Enter).
PowerShell runs a file from the current folder only with `.\` in front, e.g. `.\run_tests.bat`.
A name with a space needs quotes and `&`: `& '.\Start App.bat'`. Double-clicking the .bat files in File Explorer also works.

## One-time setup (in PowerShell, in this folder)
1. Open the app with `Start App.bat`. The first time, its **start-up check** (`app\startup_check.ps1`) looks for
   Python 3.10 or newer, pip, the app's packages (`requirements.txt`) and Ollama. If any are missing, a window lists them
   and asks before installing anything: Python 3.13 and Ollama come through winget (Windows' own installer), pip with
   Python's own ensurepip, and the packages with pip. If you say No, or an install fails, a window says how to install
   them by hand and the app closes. When everything is there it saves the Python to use in `user\setup-ok.txt`, and
   later starts skip the check. If the app closes with an error, that file is removed so the check runs again next
   time. To run the check again yourself, delete `user\setup-ok.txt`.
   (By hand instead: `python -m pip install -r requirements.txt`.)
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
  (The app also does this by itself: whenever it finds new pictures (on opening, Rescan, and anything else that
  rescans) it describes every Pending picture in the background, one at a time. Other AI jobs go first. The left-hand
  panel shows "Describing new pictures: 2 of 5". If Ollama isn't answering, or 3 pictures in a row fail (e.g. the
  model can't read pictures), it stops and the panel says why; press Rescan to try again. Off with
  `"auto_describe": false` in `user\config.json`.)
- `python tools\show_descriptions.py` shows saved descriptions and writes user/workspace/.app_data/descriptions.md
- `& '.\Start App.bat'` (or double-click it, or `python app\main.py`)  opens the app
- `python app\install_kb.py "path\to\my-knowledge-base.zip"`  installs a new Knowledge Base (your old files are moved to `Output\Old Knowledge Base <date>`, not deleted)
- `python tools\chat_timing_test.py`  measures how fast the model reads/writes text (needed to design the Chat); run `python app\rescan.py` first
- `python tools\test_vision.py "C:\path\image.png"`  one-off model test
- `python tools\compare_models.py`  compares your Ollama models on your own questions (`user\compare_questions.txt`);
  the answers go to `user\compare_results.md`, with the models hidden until the end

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
- `hang_log.txt`  where every part of the program was if it crashes (rewritten at each launch). The every-10-seconds
  snapshot is off since 16 Dec (it crashed the app); to look for a freeze, start the app with
  `$env:SOCIAL_APP_HANG_LOG=1; python app\main.py`.

If something goes wrong or the window freezes: close the app, then look at (or send to whoever helps you) the last 40 lines of `errors.txt`,
and for a crash or freeze also the last 40 lines of `app.log` and the last 60 lines of `hang_log.txt`.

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
- Optional settings in `config.json`: `chat_kb_words` (700: how many words of notes per message), `chat_system_prompt`, `chat_temperature` (0.7), `chat_max_tokens` (600), `chat_max_tokens_thinking` (3000: thinking and answer share it), `chat_num_ctx` (4096), `chat_history_tokens` (2500), `chat_keep_alive` ("10m").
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

## Settings (under Set up)
- **AI service**: **Local** (Ollama on this computer: free, nothing leaves the computer, slow without a
  graphics card) or online: **ChatGPT** (OpenAI), **Claude** (Anthropic) or **Gemini** (Google). Online is much faster,
  but the service charges for what you use (an API key is separate from a ChatGPT, Claude or Gemini subscription), it
  needs the internet, and your notes, chapters and pictures are sent to that company. Paste the service's key and press
  **Save key**: it is kept only in `user\config.json` (`openai_api_key`, `anthropic_api_key`, `gemini_api_key`), never in
  GitHub or the logs, and only the last 4 characters are shown again. The model list then shows the chat models your key
  can use; pick one that can read pictures. Leaving Local unloads its model. The app uses the chosen service for
  everything (chat, captions, workshops, picture descriptions, designs)
- **AI model**: Local: the models Ollama has on this computer (name, size). Online: the models your key can use. Pick one and press **Use this model**: it is saved in
  `user\config.json` (`model`) and used for everything from then on; the old one is unloaded first. **Refresh** re-reads
  the list after `ollama pull <name>`. If Ollama isn't running, or the saved model isn't on this computer, it says so.
  The model needs to read pictures for the picture descriptions
- **AI settings**: Temperature, Reply length and Memory for each AI job (Chat, Workshops, Designs, Choosing pictures
  for a post, Picture descriptions), and CPU cores. Every box starts at the value the app used
  before (Chat 0.7 / 600 / 4096 and so on). Ranges: temperature 0 to 2, reply length 50 to 8000. Memory is a drop-down: 4096, 6144, 8192, 12288,
  16384, 24576 or 32768 (Designs start at 4096).
  An empty box for Picture descriptions = the model's own setting. Designs use more memory than their box if a long
  prompt needs it. CPU cores: the list goes up to the cores this computer has and starts at all of them; until it is
  saved, Ollama decides. **Save settings** checks the values and writes them to `user\config.json` (keys in
  `app\ai_settings.py`); they are used from the next answer on. **Undo changes** shows the saved values again

## Layouts tab (under Make)
- Every layout as a small preview filled with your approved pictures and your fonts, grouped by post type: Characters,
  Books and releases, Quotes and excerpts, Reader games, Author life and updates, Events and dates, and Your layouts.
  4:5 only (16 Dec: the 9:16 still is hidden). Previews are made once (the first time takes a little while) and kept in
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
  Each platform's caption comes out different: the AI is shown the captions already written for the other platforms
  and told not to reuse their lines. A platform with no section in your caption rules gets the app's own style
  (Facebook chattier and ends on a question, Instagram a hook first line and hashtags at the end, TikTok one to
  three short lines, YouTube a short description). A `## Facebook` (etc.) section in your rules replaces it.
- **Image** (one per post): **Suggest an image** finds your approved images that match the idea, and the model picks one
  and says why. Remove it, or swap it with **Use this** under **Other matches**. Only images whose description you approved are used.
- **Save post** writes `user\workspace\Output\Posts\<date time> <title>\post.md` (captions per platform, the image).
- **Saved posts** (Chat page): lists your saved posts, newest first ('sent' once something went to Buffer). Open fills
  the post draft again (title, idea, captions, picture, what was sent), so you can change it or design it. Saving an
  opened post updates that post; it doesn't make a copy.
  The image is referenced, not copied. Saved posts are not read by the AI.
- **Design the post picture**: the AI picks a layout, your pictures and the words, then the designer opens:
  - the picture you chose under **Image** goes into the design (a layout with a slot for it is preferred)
  - the AI reads the post without hashtags or your calls to action (`Branding\Captions\ctas.md`); pictures of the
    characters and books named in the post (by folder or file name) are offered first; it writes new words for every
    text box. Its answer is kept in `user\logs\last_compose_reply.txt`
  - in the layers list, drag a layer up or down to change what is in front (top of the list = in front)
  - drag a layer to move it, the corner dot to resize (Shift: free), the top dot to rotate; arrow keys nudge; Ctrl+Z undoes
  - for the selected layer: swap the picture, flip, fit, crop, brightness, contrast, fade, rotate, bring forward or send back,
    hide, delete; pictures can be cut to a shape (arch, circle, oval, rounded corners, torn paper) with a frame line; boxes
    can have round corners, be an outline only, have torn-paper edges, a paper texture and a drop shadow; ornaments (stars,
    ticks, dividers, sparkles, ring, book, crown, lock, play, heart, flag, blood drop, cross) can change colour and type; text turned 90 degrees runs down the side;
    for text: words, font (heading, accent, label, quote), size, colours, alignment, capitals, shadow
  - **Change background** (above the layers) swaps the picture at the back for any one in `Media\Backgrounds`.
    Your own layouts each start on a background of yours, the AI chooses from all your backgrounds, and
    **Save as layout** keeps the one you picked.
  - **Textured lettering** (on a text layer) and **Red edge glow** (on a picture layer) are tick boxes. Textured words
- Every video style uses the gothic look: your backgrounds, textured lettering, red edge glow on characters, a red logo and filigree corners. A video with no background chosen uses one of yours.
    have their own dark halo, so their colour is only changed below 2 to 1 contrast (plain text: 4.5 to 1).
  - **Add text** and **Add picture** add layers; the layout list switches layout and keeps words and pictures by slot
  - **Save picture** writes `Output\Composed\<date time> <title>\` with `post-4x5.png` and `design.json`,
    and makes the 4:5 picture the post's image
  - 16 Dec: the 9:16 still picture is hidden everywhere (it stays in the layout files, and **Save as layout** keeps it).
    Videos for Reels, Shorts and TikTok come from your video templates (see Video tab below)
  - **Save as layout** saves your own layout to `Branding\Layouts` (pictures become empty slots; the AI fills them next time)
  - **Swap picture** (19 Dec) opens on the layer's own folder, with buttons for every other folder (Background,
    Character, Book cover, Emblem, Element, Logo, Author photo) and **All**: any picture can go in any layer.
  - Very large pictures (over 60 million pixels) are no longer greyed out: the first time one is used, the app makes
    a smaller working copy (up to 6000 pixels long, see-through edges kept) in its own cache and uses that, in the
    designer and in videos. Your original file is never changed. The AI still doesn't choose them by itself.
    Your own layouts each start on a background of yours, the AI chooses from all your backgrounds, and
    **Save as layout** keeps the one you picked.
  - **New blank layout** (20 Dec, beside the layout list): a plain black canvas with nothing on it. Add a background
    (**Change background**), text and pictures, then **Save as layout** with a name and when the AI should use it. The
    Designer then switches to your new layout. The blank canvas itself is never offered to the AI
  - Fonts: the **Use** column of `Branding\Fonts\fonts.md` says which font is heading, accent, label or quote. Colours come
    from `Branding\Colours\colours.md`.
  - The starter layouts are in `app\layouts`: 10 plain layouts (character feature, two characters, book cover,
    new chapter, quote, this or that, pick one of three, author update, event, giveaway) in a neutral colour set.
    Change anything in the designer (its colour squares show your brand colours once the Brand look workshop has
    saved them) and use **Save as layout** to keep your own versions
  - The AI is shown the 12 layouts whose name and 'use for' line best match the post idea
  - 16 Dec, more variety: the AI is told layout names are only labels (any layout that fits the post's theme and mood
    and has room for its pictures and words is fine); close matches are shuffled each time; the layouts of the last 5
    AI designs go to the back of the list (kept in `user\cache\recent-layouts.json`; delete it to forget them)
  - 16 Dec, more freedom: as well as filling the layout, the AI may add up to 2 elements (from Media\Elements) and 2
    short lines of text, move or resize the layout's own pictures and text boxes (never the background) and change
    colours (your brand colours only). It names a spot (top-left ... bottom-right) and the app places it. Rules: nothing
    over a face; everything inside the edges; nothing it adds or moves goes over other text, your logo, covers, crests,
    author photos, elements or small boxes; added text never goes over a character. Something that breaks a rule goes
    to the nearest free spot or is left out. Added pieces are their own layers ('AI element' / 'AI text'): select one
    to move or delete it (`app\ai_extras.py`)
  - 16 Dec, readable in the Instagram grid (`app\readable.py`): in every AI design all text is at least 70 px (about
    9 pt in a grid tile on a phone). The AI is told how many characters fit in each box at that size. Words that don't
    fit run onto more lines: the box grows taller, then wider, into free space (never over other text, your logo,
    covers, crests, author photos, elements or characters), and a box behind it (e.g. a button) grows with it. Words
    are never cut: the designer says which text is still too long. Text that doesn't stand out from what's behind it
    (contrast under 4.5 to 1) switches to the brand colour that stands out most. Text the AI adds or moves stays inside
    the 3:4 part the grid shows (34 px in from the sides of a 4:5 post, 240 px in from the top and bottom of a 9:16 one)
  - The Author update layout uses your photo from `Branding\Author Photo` (approve its description like any other picture)
  - Emojis in text boxes are drawn in colour with Windows' emoji font (Segoe UI Emoji); the rest of the words stay
    in your fonts. If Pillow can't join emojis on this computer, a joined emoji (a skin tone, a person with a laptop)
    shows its main emoji only. Another emoji font: `"emoji_font"` in `user\config.json`. Videos: not yet
  - Only approved pictures are offered to the AI; characters must be cut-outs (see-through background). Images over
    60 megapixels are too heavy to use
- **Video tab** in the designer (16 Dec): the AI's answer also plans the post's video: one of your video templates,
  the pictures it shows in order, the book cover for the ending, the background behind cut-out art, its lines of words
  and a call to action. **Video** opens the video maker filled in with that plan; check it, add your music under Sound
  and press **Make video**. **Back to the post picture** returns to the design
- **Placing things in a video** (Edit this style > click a scene): drag the picture to line it up; on the book
  cover scene, drag the cover to move it and use Size to make it bigger or smaller. A scene's words show on the
  picture in a dashed box: drag them anywhere (Word position then says 'Where you dragged them'; pick Top, Middle
  or Bottom to go back)
- **All words are typed in the editor** (19 Dec, later): picking a style opens it in the editor (the timeline), and
  there is no Words section or call-to-action box any more. Click a scene and type its words under **Words in this
  scene** (the style's example shows greyed); type your call to action as the last scene's words. A post's video plan
  puts its words into the scenes for you (and its call to action on the last scene, or a short extra scene if that
  one already has words). Every timing (as arranged, or cut to the beat) uses the editor's scenes. **Close** hides
  the editor and keeps your changes; **Edit this style** shows it again
- **Quote, talking and narrated styles** start with example scenes: type each scene's words, and for talking styles
  **Who says it** (the first name uses picture 1, the second picture 2). **Add scene after** makes another line with
  the same look. Drag the words panel up or down. **Look of all lines** changes and saves the style's colours, speed
  and effects
- **Live preview** (19 Dec), beside the timeline: **Play** plays your timeline straight away with the music and sound
  effects; click the time ruler to jump there. Pictures, camera moves, cuts and words (with their effect: letter by
  letter, dripping, struck through and so on) are as in the made video; grain, glitch, smoke and rain, and the fancier
  scene changes (blinds, torn edge, smoke) are simplified or left out
- **Sound effects** (19 Dec): put your sound files (.mp3, .wav, .m4a, .ogg, .flac) in `Media\Sound Effects` (folders
  inside it are fine). In the timeline, move the playhead, pick a sound and press **Add at the playhead**; it shows on
  the Effects row. Drag it to move it; click it to set its time and volume, play it or remove it. They play whole and
  are mixed into the made video
- **The song** (19 Dec): after you choose it, its whole waveform shows under the player. Drag the gold lines to set
  where it starts and ends (drag between them to move both), and set fade in, fade out and song volume (up to 150%).
  The song stops, fading out, at the end you chose even if the video runs on
- **All my media** (19 Dec), the first choice above Add a picture: every Media folder in one list, grouped by
  folder. Pick a folder instead to see just that one
- **Let the AI choose again** makes a clearly different design: a different layout and video template (last time's
  are left out of its list), and different pictures (last time's go to the back of each list), except the characters
  and books the post is about
- The old moving video from the 9:16 still (drift, pulse, heartbeat, text effects) was removed on 16 Dec

## Publishing (Facebook, Instagram, TikTok through Buffer; YouTube by hand)
- Once: make a free Buffer account (buffer.com), connect your Facebook Page, Instagram and TikTok in Buffer, then make an API key at https://publish.buffer.com/settings/api. In the app: Settings > Buffer, paste the key, Save key. Check connection shows which accounts Buffer has.
- The key is kept only in `user\config.json` (never in GitHub or the logs). Don't paste it in chats or emails.
- **Publish page** (its own heading in the menu): pick a saved post (newest first; 'sent' once something went out). For
  each platform with a caption: tick it, choose the post picture or one of your latest videos (Facebook and Instagram
  videos go as Reels), and change the caption if you like. Then When and Send. What was sent, and Check status, are
  under the post. In a post draft, Save and go to Publish takes you there; Change it in the post draft takes you back.
- (From before the Publish page; still what Send does.) In a post: tick the platforms and write the captions, design the picture (and make a video if you want one), then open Publish. For each of Facebook, Instagram and TikTok: what to send (the post picture or one of your latest videos from Output\Videos). When: Save as a Buffer draft (you finish it in Buffer), Schedule (your time; Buffer posts it, the laptop can be off) or Post now (press Send twice to confirm).
- Pictures go as posts, videos as reels. Each platform shows Buffer's answer (draft, scheduled, posted, or Buffer's error). Check status asks Buffer again. What was sent is kept in the post's folder (published.json).
- YouTube Shorts: Publish shows the title and the YouTube caption with Copy buttons, and opens YouTube Studio and the video's folder.
- Buffer's free plan: 3 channels, 1 key, 600 requests a day.

## Tests (for development)
One-time setup: `pip install -r requirements-dev.txt` then `python -m playwright install chromium`.
- `.\run_tests.bat` (or double-click it) or `python -m pytest`: unit, system and UI tests, about 30 seconds. No Ollama needed: the model is faked,
  and each test uses a copy of a made-up workspace (`tests/fixtures/workspace`), never your real one.
- Every run writes `test-results\last-run.txt` (result, Python version, code version, and the details of anything that failed).
  A failed run is also kept as `test-results\failed <date time>.txt`: it has everything needed to debug it.
- `python -m pytest -m unit` (seconds), `-m system`, `-m ui`.
- The made-up workspace the tests use is generated at each run by `tests/fixtures/make_fixture_workspace.py`.
- Every new feature or fix comes with its tests; every bug becomes a failing test first.


## Licence
Copyright (c) 2026 TheDapperGentleman.
- You can use it for free.
- You can change it and share your changed version.
- You can use it to promote and sell your own books.
- You can't sell it, or a changed version of it.

The full terms are in `LICENSE`.
