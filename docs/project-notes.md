# Project notes

## Where this app came from (12 Dec 2026)
- Made as a clean, generic copy of a private author app, then separated: this folder is now its own project with its own history
- Changes made here are not copied anywhere else, and changes made in the private app do not come here
- What it starts with: 10 plain starter layouts (app\layouts, also used by the tests in tests\fixtures\layouts), empty workspace folders with 'What goes here.txt' notes, blank starter captions, hashtags, tagline and audience notes, a neutral colour set, and generic wording (Emblems, groups, 'the author')
- What is never part of it: anyone's Knowledge Base, pictures, fonts, colours, settings or logs (everything in user\ except the empty folders and notes is ignored by git)

## Decisions
- GitHub: a private repository, shared by inviting people (Settings > Collaborators)

## Update from the private app (18 Dec 2026)
- Brought over (same rules as 12 Dec: neutral colours, Emblems, 10 plain layouts, made-up example names, nothing from user\): start-up check that installs what's missing after asking; AI settings per job (temperature, reply length, memory, CPU cores); new pictures described in the background; Marketing, Reader and Audience workshops; release tease lines; captions that learn from your edits; more varied AI designs (added elements and text, moves, colours); text readable in the Instagram grid; Video tab with 20 video templates planned by the AI; 'Let the AI choose again'; publishing through Buffer (Facebook, Instagram, TikTok) and YouTube by hand; checking tools in tools\
- Removed: ComfyUI (New element, docs\comfyui-setup.md), the 9:16 still picture and the old moving video made from it
- Left out on purpose: the private app's check that every built-in layout uses the author's own backgrounds (the public layouts are plain)
- 405 tests pass (1 skipped: the personal-words check, which needs a private word list)

## Second update from the private app (18 Dec 2026, evening)
- Brought over (same rules): the app's name, Page II Public; Stop in the Chat works straight away, even while the model is still reading; emojis on post pictures in colour; AI designs keep the post's own message, also when choosing again; saved posts can be opened again; Publish is its own page in the menu (saved posts, a row per platform with picture or video, Facebook and Instagram videos as Reels, editable captions, what was sent); in the video timeline the book cover can be moved and resized and the words dragged anywhere
- Left out on purpose: publishing through Marky (the private app can choose Buffer or Marky; this copy is Buffer only)
- 421 tests pass (1 skipped, as before)

## Different caption per platform (19 Dec 2026)
- Each caption request is shown the captions already written for the other platforms and told to write a different opening line and different sentences
- A platform with no section in the caption rules gets the app's own style (Facebook chattier, ending on a question; Instagram a hook first line, hashtags at the end; TikTok one to three short lines; YouTube a short description). A `## Facebook` (etc.) section in the rules replaces it
- Video maker: the picture kind says Emblems (it said Coats of arms)
- 424 tests pass (1 skipped)

## Update from the private app (20 Dec 2026)
- Brought over: every video style opens in the editor, where all words are typed (no Words section; quote and talking styles start with example scenes); the live preview (plays the timeline with music, sound effects and word effects); sound effects from Media\Sound Effects on the timeline; the song editor (start and end on the waveform, fades, volume); All my media when adding pictures; Swap picture can use any folder; very large pictures get a smaller working copy; New blank layout in the Designer; Pillow warnings fixed
- Rule from now on: every update to the private app also comes here (Buffer only, no personal content)
- 453 tests pass (1 skipped)

