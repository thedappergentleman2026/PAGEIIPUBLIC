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
