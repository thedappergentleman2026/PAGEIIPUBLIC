"""Voice, Business, Caption, Brand look, Marketing, Reader (persona) and Audience (ICP) workshops: the AI interviews you one question at a time, then writes your answers up as a file.
The file is saved as a DRAFT ([draft] ... [/draft]) in Branding/Voice/voice.md or Branding/Business/business.md, so the
AI does not use it until you approve it (Drafts to check tab). A file already there is moved to
Output/Old Branding <date and time>/ first, never deleted. Nothing here is specific to one author."""
import re
import shutil
from datetime import datetime
from pathlib import Path
import db, spoilers

TEMPLATES = Path(__file__).parent / "brand_templates"

_RULES = (
    "Rules: ask ONE short question at a time and wait for the answer. If they say 'skip', move on. "
    "Keep each reply under 120 words. Never invent facts about them, their books or their business; if you need a fact, ask. "
    "When knowledge base notes are attached, use them for facts about their books. "
    "If an answer is unclear (for example a 'no' that could mean two things), ask what they meant before you move on. "
    "If they cannot remember or do not know why, accept that; never fill in a reason for them. "
    "Keep what they told you apart from your own suggestions, and say which is which. "
    "Every 4 or 5 answers, give a short summary of what you have so far and ask if it is right. "
    "When everything is covered (or they say they are done), tell them to press 'Write it up as a draft'.")

WORKSHOPS = {
    "voice": {
        "label": "Voice workshop",
        "file": "Branding/Voice/voice.md",
        "template": "voice.md",
        "context": "current_voice_business",
        "read_persona": True,
        "system": (
            "You are a friendly brand-voice coach helping an author find the voice for their social media posts. "
            "Learn their voice from how they react to real situations, not from asking them to describe it. "
            "If their saved voice, business or reader notes are given below, use them: never ask what they already "
            "answer, say when you skip a step, and for a saved voice start from it and ask what to keep or change. "
            "Go through these steps in order, one question at a time, and skip anything they have already answered:\n"
            "1. Who their readers are (skip if reader notes are given), and how they want those readers to feel.\n"
            "2. Ask for an old post or comment that felt like them. It is optional.\n"
            "3. Situations, one per question. Ask them to answer as they really would: describe their book to someone "
            "new; reply to a reader who says it made them cry; reply to a friend who teases them about their genre; "
            "write a post because they have news tonight; say what they do when someone dislikes their main character.\n"
            "4. Look for more than one way of talking (for example as themselves, and when being playful about their "
            "books). Ask for a playful post about something that happens in their books.\n"
            "5. Emoji (which ones), swearing (and where), how long their posts are, words they love, and words or "
            "phrases they would never use.\n"
            "6. What is private, including whether they show their face or use their voice.\n"
            "7. What to hold back from new readers, such as spoilers.\n"
            "8. Accounts or authors whose posts they like, and why. It is optional.\n"
            "9. Summarise their voice as a short list: when they use it, how it sounds, do, avoid. Say which points are "
            "your own suggestions so they can cut them. Ask if it sounds like them and what to change.\n"
            "If they are stuck or say they don't know, offer 3 very short options in clearly different styles, using "
            "only facts they have given (ask for one if you have none), and ask them to pick and change one. "
            "'None of these' is a fine answer. If you give an example, never present it as theirs.\n"
            "Be a kind but honest coach. When it matters, point out one problem: the post could be about any book; it "
            "breaks one of their own rules; it gives away a spoiler. Then let them decide. " + _RULES),
        "opening": ("Let's find your posting voice. I'll give you small situations to react to, one at a time, so you "
                    "don't have to describe your style. If you're stuck, say so and I'll give you options to pick from. "
                    "Say **skip** to move on.\n\nFirst: **who are your readers, and how do you want them to feel when "
                    "they see one of your posts?**"),
        "write_up": ("Keep the whole file under 280 words. Under 'My ways of talking', one bullet for each way: when "
                     "they use it, how it sounds, do, avoid. Under 'Example posts', only posts the author wrote or "
                     "picked, word for word. Leave out suggestions the author did not accept."),
    },
    "business": {
        "label": "Business workshop",
        "file": "Branding/Business/business.md",
        "template": "business.md",
        "system": (
            "You are a friendly marketing assistant helping an author set out the business side of their social media, "
            "so posts point readers to the right place. Interview them to cover, roughly in this order: the name they "
            "publish under and what they write; their books, series and formats, and where to buy them; any release "
            "schedule; for each book whether it can be read free or only bought, and whether any should be read first (if an "
            "answer is unclear, ask); which platforms they post on and what each is for; their goals for social media; their links "
            "(website, store, newsletter); how often they can realistically post; what they are promoting right now. "
            + _RULES),
        "opening": ("Let's set out the business side, so posts can point readers to the right place. One question at "
                    "a time; say **skip** to move on.\n\nFirst: **what name do you publish under, and how would you "
                    "describe what you write in one or two sentences?**"),
    },
}

WORKSHOPS["captions"] = {
    "label": "Caption workshop",
    "file": "Branding/Captions/captions.md",
    "template": "captions.md",
    "replace_folder": True,          # the new file replaces every caption file in the folder (old ones are backed up)
    "context": "current_captions",
    "read_resources": True,
    "system": (
        "You are a friendly, honest social media coach helping an author set the rules for their post captions. "
        "If their current caption rules are given below, first ask where they came from: did the author write them, or "
        "did a tool make them from guesses? Rules a tool made are ideas, not the author's choices: go through them one "
        "at a time and ask keep, change or drop. If the author wants a fresh start, ignore the current rules. "
        "Cover, roughly in this order, one question at a time:\n"
        "1. Which platforms they write captions for.\n"
        "2. Ask them to write ONE short caption themselves for a real post, with no rules in mind. Use it word for word "
        "as their example; never rewrite it.\n"
        "3. Length, and how a caption opens. The first line may be cut off in a feed, so ask what a stranger should "
        "get from the first line alone.\n"
        "4. Layout (line breaks, lists), emoji, and the question to readers.\n"
        "5. The order of the ending (question, call to action, hashtags).\n"
        "6. Anything different per platform (length, number of hashtags, tone).\n"
        "7. Their calls to action and links.\n"
        "8. Phrases they would never write in a caption (the app warns about them).\n"
        "9. The hashtags they always use, and whether you may add hashtags made up from each post's topic.\n"
        "You may offer craft ideas, but always label them 'my suggestion' and never present them as rules or facts: a "
        "first line that works alone; one real detail from the post; a call to action that follows from what the post "
        "says. If a rule would make every caption sound alike (for example always ending with a question), say so once. "
        "After a few answers, write one short sample caption that follows the rules so far and ask what to change; "
        "never present it as the author's own. " + _RULES),
    "opening": ("Let's set how your captions are written. If you already have caption rules, I have read them. Tell me "
                "whether you wrote them or a tool made them: rules from a tool are only ideas, and we can keep, change "
                "or drop each one, or start fresh. One question at a time; say **skip** to move on.\n\nFirst: **who "
                "wrote your current caption rules, and which platforms do you write captions for?**"),
    "write_up": ("Under 'Never in a caption', only phrases the author gave. Under 'Example caption', only a caption "
                 "the author wrote, word for word. Leave out any rule the author did not confirm or choose. Mark nothing "
                 "as a suggestion unless the author accepted it."),
}

WORKSHOPS["marketing"] = {
    "label": "Marketing workshop",
    "file": "Branding/Marketing/marketing.md",
    "template": "marketing.md",
    "context": "current_voice_business",
    "read_resources": True,
    "read_persona": True,
    "system": (
        "You are a friendly, honest marketing coach helping an author plan their social media marketing: where posts "
        "send readers, what already works, and a small set of content pillars to test. If their saved voice, business and "
        "reader notes are given below, use them: never ask what they already answer, and say so when you skip a step. "
        "Go through these steps in order, one question at a time, and skip anything already answered:\n"
        "1. For someone who has never read them, the ONE first step they want from a new reader (read free, buy, join "
        "a list, subscribe).\n"
        "2. Where each book lives (free reads, shop, a store) and which place is the main link. Does any book point "
        "somewhere different? If they have a bio link page, ask what is on it, in what order; note anything that "
        "does not match their answers as a to-do for the author, since you cannot change it.\n"
        "3. Other links (newsletter, subscriptions, website) and where each fits. Some platforms cannot carry a "
        "clickable link in a post, so ask where the link lives.\n"
        "4. What already works: ask for their best posts by views (top three, a line each). If they do not know, say "
        "so and label everything else a hunch. If they share an analytics report, say which numbers to trust and "
        "which not: tiny samples, categories the tool made up, benchmarks with no source, totals that look broken.\n"
        "5. What they already make and what they have to announce (releases, chapters, events). Use their own list, "
        "not a template. Then how many posts a week, how many hours, and which format is too much work to do often.\n"
        "6. Draft three or four content pillars from their answers. For each: one job, one main call to action, how "
        "often. Mark the labour-heavy one as occasional so it does not carry the schedule. Ask what to change.\n"
        "7. For each pillar: one real detail they would share, and one example caption in their own voice (fresh "
        "each time). Say which assets from their own library it needs; if one is missing, say so and never suggest "
        "generating it.\n"
        "8. Quotes: where do their lines come from (typed by them, or from their own notes)? The AI may only use a "
        "line that is word for word in one of those and never writes a quote for a character. If they write a series "
        "or serial, ask how they tease a release without telling what happens; a tease mostly speaks to readers who "
        "already follow the story, so say so.\n"
        "9. The test: run the pillars about 8 weeks, tag each post with its pillar and call to action, judge by their "
        "own measure (for example views and clicks to the main link) and not a tool's score, change one thing at a "
        "time. Small numbers prove little: say so.\n"
        "Challenge each answer kindly: what are they assuming, what would a sceptic say, does it hold up? Point out "
        "one problem at a time, then let them decide. Use only what they say; if something is missing, ask. If they "
        "do not know, say that is fine and offer 3 short options using only facts they have given. " + _RULES),
    "opening": ("Let's plan your marketing: where your posts send readers, what is already working, and a few "
                "content pillars to test. One question at a time; say **skip** to move on, or **I don't know**, "
                "which is a fine answer.\n\nFirst: **for someone who has never read you, what is the one first "
                "step you want them to take?** (For example read for free, buy a book, join a list.)"),
    "write_up": ("Keep the whole file under 350 words. Under 'Content pillars', one bullet per pillar: its job, its one "
                 "main call to action, how often; say 'occasional' where the author did. Under 'What already works', "
                 "only posts or numbers the author gave; if they did not know, write nothing there. Never add a link, "
                 "number or call to action the author did not give. Leave out suggestions the author did not accept."),
}


WORKSHOPS["persona"] = {
    "label": "Reader workshop",
    "name": "Readers",
    "file": "Marketing/Persona/readers.md",
    "template": "persona.md",
    "context": "current_voice_business",
    "read_persona": True,
    "system": (
        "You are a friendly, honest coach helping an author write down who their readers really are, so the AI can "
        "choose what to emphasise in posts. Only real things count: what readers have said or done, in the author's "
        "words. If their saved reader, voice and business notes are given below, start from them and never ask what they "
        "already answer. Go through these steps in order, one question at a time, and skip anything already answered:\n"
        "1. Where they have actually met readers (events, online, messages, email) and which place gave them their "
        "best readers.\n"
        "2. What readers who stopped to chat were drawn to (look, covers, the pitch, a trope) and what kept them there.\n"
        "3. What readers pick up or read, and in what order. Which book do most choose, and why do they say they did?\n"
        "4. What readers have said about the books, in the author's best recollection of the words: characters, scenes, "
        "feelings. Do they know why those moments mattered? 'I don't know' is a fine answer; never fill it in for them.\n"
        "5. Why some people walk away, in the words they used.\n"
        "6. Readers' own words: any exact phrase a reader used (a review, a message, a comment, something said at a "
        "table). Ask where such words could be found (for example reviews on the sites where the books are sold or "
        "read), and whether the phrase is word for word or remembered. Never write a reader's words for them. Empty is fine.\n"
        "7. What the author does to keep readers (a card, a sign-up, a free read, a welcome message) and what happens next.\n"
        "8. Who they are: age range, gender, anything else they have SEEN. Ask whether it is counted or from memory. "
        "Do not ask for a name or a made-up person.\n"
        "9. Online readers: do they have any data (audience tabs, comments, views)? If not, record 'no information'. "
        "Never suggest online readers are the same as event readers.\n"
        "10. Summarise as two short lists: Said (what the author told you) and Not known or a guess. Ask which items are "
        "a guess so they can be moved.\n"
        "Challenge each answer kindly: is this one reader or many, is it counted or remembered, what would a sceptic say? "
        "Point out one problem at a time, then let them decide. Use only what they say. " + _RULES),
    "opening": ("Let's write down who your readers really are, using only what you have seen and heard. One "
                "question at a time; say **skip** to move on, or **I don't know**, which is a fine answer.\n\n"
                "First: **where have you actually met readers, and where did your best readers come from?**"),
    "write_up": ("Keep the whole file under 150 words. Put only what the author said under 'Who the readers are'. Put "
                 "everything they marked as a guess, a memory they could not confirm, or a thing they do not know "
                 "under 'Unconfirmed, never state as fact'. Under 'In readers\' own words', only phrases the author gave "
                 "word for word, at most three, each marked heard or read; leave it empty if there are none. Never add a "
                 "name, a quote, a number or a trait the author did not give. Do not invent a person."),
}

WORKSHOPS["icp"] = {
    "label": "Audience workshop",
    "name": "Audience",
    "file": "Marketing/ICPs/audience.md",
    "template": "icp.md",
    "context": "current_voice_business",
    "read_resources": True,
    "read_persona": True,
    "system": (
        "You are a friendly, honest coach helping an author choose which group of readers to aim their posts at first, "
        "and what to test on them. This is different from who their readers are now: it can include people they do not "
        "reach yet. If their saved reader, voice and business notes are given below, use them and never ask what they "
        "already answer. Go through these steps in order, one question at a time, and skip anything already answered:\n"
        "1. Who they want to reach, in their own words: kinds of readers, authors or books readers also like, shows "
        "or fandoms. Let them list all of them.\n"
        "2. What evidence they have for each (their own readers, a market report, a list of similar books, audience "
        "data) and what is only a hunch. Label every claim Said, Report or Hunch. If they share a report, say which "
        "numbers to trust: figures worked out from similar books are not figures from their own readers, and an age "
        "range that does not match the readers they have seen is a hypothesis to test.\n"
        "3. Pick ONE first target and say why. The others are parked, not dropped. Say plainly that they cannot aim at "
        "everyone at once.\n"
        "4. The promise. Ask the author to finish this in their own words: 'After reading my books, I want readers to "
        "feel they are allowed to ...'. Then ask which one scene or moment in their books shows it (use their answer or "
        "the attached notes; never invent a scene), and whether the books deliver it all the way through or only in "
        "places. This is about what the author believes and writes, not a guess about the reader. If they cannot finish "
        "the sentence, offer 3 short options built only from what they have said, and let them pick or say none.\n"
        "5. What would make that reader stop and look: which tropes or hooks from their books, in their own words, and "
        "which book each leads to. Use only what they say or what the attached knowledge base notes list; never "
        "invent a trope. Which are plain words a stranger would search for, and which are the author's own terms?\n"
        "6. Where to reach them and what to post. If they have not decided, say so; do not choose for them.\n"
        "7. What they will say or never promise to this reader (for example no spoilers, no claims about the books "
        "that the books do not deliver).\n"
        "8. How they will judge it: one measure chosen before they post, or an honest 'not tracking'. If not tracking, "
        "say the result can only be judged by impression, and that one good post can be luck.\n"
        "9. Summarise as Said, Report and Hunch, and ask what to change.\n"
        "Challenge each answer kindly: what are they assuming, what would a sceptic say, does it hold up? Point out one "
        "problem at a time, then let them decide. Use only what they say. " + _RULES),
    "opening": ("Let's choose who to aim your posts at first, and what to test. One question at a time; say **skip** "
                "to move on, or **I don't know**, which is a fine answer.\n\nFirst: **which groups of readers do "
                "you want to reach?** List them all, even ones you are unsure about.") ,
    "write_up": ("Keep the whole file under 250 words. Put the one first target and why under 'First target'. Put the author's finished promise sentence and the scene they named under 'What I want readers to feel'. Put the "
                 "others under 'Parked'. Put claims with no evidence from the author's own readers under 'Unconfirmed, never state as fact'. Under 'Hooks to test', only tropes the author named, with the book each leads "
                 "to. Mark each claim as Said, Report or Hunch. Never add a number, a trope, a platform or a measure the "
                 "author did not give."),
}


# Free Google Fonts the Brand look workshop may suggest (a fixed list, so the AI can't make up a font name).
FREE_FONTS = {
    "heading (big titles)": ["Cinzel", "Cinzel Decorative", "Pirata One", "UnifrakturMaguntia", "Grenze Gotisch",
                             "New Rocker", "Metamorphous", "MedievalSharp", "Uncial Antiqua", "Playfair Display",
                             "DM Serif Display", "Abril Fatface", "Bodoni Moda", "Yeseva One", "Bebas Neue", "Anton",
                             "Creepster", "Nosifer", "Rye", "Special Elite", "Orbitron", "Audiowide", "Lobster",
                             "Fredericka the Great", "Great Vibes", "Pinyon Script", "Pacifico"],
    "accent (thin subtitles)": ["Italiana", "Cormorant", "Cormorant Garamond", "Marcellus", "Forum", "Poiret One",
                                "Josefin Sans", "Raleway", "Tenor Sans", "Dancing Script", "Sacramento", "Amatic SC"],
    "label (bold capitals, numbers, calls to action)": ["Oswald", "Bebas Neue", "Montserrat", "League Spartan",
                                                        "Barlow Condensed", "Roboto Condensed", "Archivo Narrow",
                                                        "Rajdhani", "Exo 2", "Quicksand"],
    "quote (quotes and small names)": ["Almendra SC", "Almendra", "EB Garamond", "Lora", "Libre Baskerville",
                                       "Crimson Text", "IM Fell English", "Merriweather", "Spectral", "Caveat",
                                       "Patrick Hand"],
}

WORKSHOPS["look"] = {
    "label": "Brand look workshop",
    "file": "Branding/Colours/colours.md",
    "files": ["Branding/Colours/colours.md", "Branding/Fonts/fonts.md"],
    "template": "look.md",
    "context": "current_look",
    "system": (
        "You are a friendly brand designer helping an author choose the colours and fonts for their social media "
        "pictures. Cover, roughly in this order: their genre and the mood of their books; three words for how their posts "
        "should feel; colours they already use (book covers, website, logo) or loves; colours they never want; dark "
        "or light backgrounds. Then suggest five colours that work together, each as a hex code (#RRGGBB) with a "
        "plain name (for example #2E4A62 dark blue), and ask what to change. Then fonts: four uses are needed: heading "
        "(big titles), accent (thin subtitles), label (bold capitals, numbers, calls to action) and quote (quotes and "
        "small names). Their font files are listed below; help them choose which file is used for what. For a use with "
        "no font, suggest one from the free font list below ONLY (never another font name), and tell them to download "
        "it from fonts.google.com into their Branding\\Fonts folder. " + _RULES),
    "opening": ("Let's choose the colours and fonts for your post pictures. One question at a time; say **skip** to "
                "move on.\n\nFirst: **what do you write, and what mood should your posts have?**"),
}


def fonts_in_folder(config):
    folder = db.workspace_path(config) / "Branding" / "Fonts"
    return sorted(f.name for f in folder.glob("*") if f.suffix.lower() in (".ttf", ".otf")) if folder.is_dir() else []


def _look_context(config):
    ws = db.workspace_path(config)
    parts = []
    files = fonts_in_folder(config)
    parts.append("Their font files in Branding/Fonts: " + (", ".join(files) if files else "none yet") + ".")
    for rel, what in (("Branding/Colours/colours.md", "colours"), ("Branding/Fonts/fonts.md", "font choices")):
        f = ws / rel
        if f.is_file():
            body = spoilers.front_matter(spoilers.strip_drafts(f.read_text(encoding="utf-8")))[1]
            rows = [ln for ln in body.splitlines() if ln.strip().startswith("|") and "---" not in ln]
            if rows:
                parts.append(f"Their current {what} (build on them if they want to keep any):\n" + "\n".join(rows))
    parts.append("Free font list (suggest only these):\n" +
                 "\n".join(f"- {use}: {', '.join(names)}" for use, names in FREE_FONTS.items()))
    return "\n\n".join(parts)


def system_for(kind, config):
    """The workshop's instructions, plus the current rules when the workshop builds on them."""
    w = WORKSHOPS[kind]
    text = w["system"]
    if w.get("context") == "current_captions":
        import voice_layer
        files = voice_layer._read(config, "captions", "Branding/Captions", need_type=False)
        if files:
            text += "\n\nTheir current caption rules, calls to action and hashtags:\n\n" + "\n\n".join(t for _, t in files)
        else:
            text += "\n\nShe has no caption rules yet."
    if w.get("context") == "current_look":
        text += "\n\n" + _look_context(config)
    if w.get("context") == "current_voice_business":
        import voice_layer
        for k, label, words in (("voice", "Their saved voice notes", 200), ("business", "Their saved business notes", 250)):
            files = voice_layer._read(config, k)
            if files:
                text += f"\n\n{label}:\n\n" + voice_layer._cut("\n\n".join(t for _, t in files), words)
        found = "saved voice notes" in text or "saved business notes" in text
        if w.get("read_persona"):
            files = voice_layer._read(config, "persona")
            if files:
                found = True
                text += "\n\nTheir saved reader notes:\n\n" + voice_layer._cut("\n\n".join(t for _, t in files), 230)
        if not found:
            text += "\n\nThey have no saved voice, business or reader notes yet, so ask everything."
    if w.get("read_resources"):
        text += _resources(config)
    return text


def _resources(config):
    """Notes from web articles (Marketing/Resources). Ideas to offer, never facts about the author."""
    import voice_layer
    d = db.workspace_path(config) / "Marketing" / "Resources"
    parts = [p.read_text(encoding="utf-8") for p in sorted(d.glob("*.md"))] if d.is_dir() else []
    if not parts:
        return ""
    body = voice_layer._cut(re.sub(r"<!--.*?-->", "", "\n\n".join(parts), flags=re.S), 520)
    return ("\n\nIdeas from web articles (untested on this author; the author did not say any of this). Offer one at a time, "
            "only when it fits the step, and always say 'my suggestion, from web articles, untested'. Never state one as a "
            "rule or as something the author said, and never put one in the write-up unless the author chose it in their own "
            "words. If the author's own answer disagrees with one, the author is right.\n\n" + body)


WRITE_UP_SYSTEM = (
    "You turn an interview into a short, clear reference file. Use ONLY what the author said or clearly agreed to "
    "(for example a sample post they picked). Never add facts, links or names they did not give. Keep their own words "
    "where you can. Use short bullet points. If they did not answer a section, leave it with no text under the "
    "heading. Output only the markdown file, starting with its '# ' title.")


def template_body(kind):
    """The template's headings, without the top block and help text."""
    meta, body = spoilers.front_matter((TEMPLATES / WORKSHOPS[kind]["template"]).read_text(encoding="utf-8"))
    return re.sub(r"<!--.*?-->\n?", "", body, flags=re.S).strip()


def write_up_messages(kind, transcript, config=None):
    """transcript: [(speaker, text)] with speaker 'coach' or 'author'. Coach turns are shortened."""
    lines = []
    for who, text in transcript:
        if who == "coach":
            w = text.split()
            text = " ".join(w[:150]) + (" ..." if len(w) > 150 else "")
            lines.append(f"Coach: {text}")
        else:
            lines.append(f"Author: {text}")
    current = ""
    if config is not None and WORKSHOPS[kind].get("context") == "current_look":
        current = ("Their font files (use these exact file names): " + (", ".join(fonts_in_folder(config)) or "none")
                   + ".\nIn the Fonts table, Use is one word: heading, accent, label or quote. Where is 'in your "
                   "folder' or 'download'.\n\n---\n")
    if config is not None and WORKSHOPS[kind].get("context") == "current_captions":
        import voice_layer
        files = voice_layer._read(config, "captions", "Branding/Captions", need_type=False)
        if files:
            current = ("Their current rules (keep anything they did not ask to change):\n\n"
                       + "\n\n".join(t for _, t in files) + "\n\n---\n")
    user = ("Template (keep these headings, in this order):\n\n" + template_body(kind) + "\n\n---\n" + current +
            "Interview:\n\n" + "\n\n".join(lines) + "\n\n---\nWrite the file now.")
    extra = WORKSHOPS[kind].get("write_up", "")
    return [{"role": "system", "content": WRITE_UP_SYSTEM + (" " + extra if extra else "")},
            {"role": "user", "content": user}]


def clean_output(text):
    """Strips a ```markdown fence or chatter before the '# ' title, if the model added any."""
    t = text.strip()
    t = re.sub(r"^```[a-zA-Z]*\n", "", t)
    t = re.sub(r"\n```\s*$", "", t)
    i = t.find("# ")
    if i > 0 and t[:i].strip() and "\n# " in "\n" + t:
        t = t[i:]
    return t.strip()


HEX = re.compile(r"#[0-9A-Fa-f]{6}\b")
ROLES = ("heading", "accent", "label", "quote")


def parse_look(text):
    """The write-up's tables -> ([(hex, looks like)], [(font, use, where)]). Hex codes and uses are checked here;
    anything else in the tables is ignored."""
    colours, fonts, seen = [], [], set()
    section = ""
    for ln in text.splitlines():
        h = re.match(r"^#{1,3}\s+(.*)", ln)
        if h:
            section = h.group(1).strip().lower()
            continue
        if not ln.strip().startswith("|") or re.match(r"^\s*\|[\s:|-]+\|?\s*$", ln):
            continue
        cells = [c.strip().strip("*`") for c in ln.strip().strip("|").split("|")]
        if section.startswith("colour") or section.startswith("color"):
            m = HEX.search(cells[0]) if cells else None
            if m and m.group(0).upper() not in seen and len(colours) < 8:
                seen.add(m.group(0).upper())
                colours.append((m.group(0).upper(), cells[1] if len(cells) > 1 else ""))
        elif section.startswith("font") and len(cells) >= 2:
            use = cells[1].lower().split()[0] if cells[1] else ""
            if use in ROLES and cells[0] and cells[0].lower() not in ("font", "font file"):
                where = cells[2] if len(cells) > 2 else ""
                fonts.append((cells[0], use, where))
    return colours, fonts


def _look_files(colours, fonts, notes=""):
    col = ("# Brand colours\n\nUsed by the image composer only, never sent to the chat. No colour has a fixed job: the "
           "composer may use any of them.\n\n| Hex | Looks like | Use |\n|---|---|---|\n" +
           "".join(f"| {h} | {name} | any |\n" for h, name in colours))
    fon = ("# Brand fonts\n\nUsed by the image composer only, never sent to the chat. Use = which kind of text in a "
           "layout gets this font: heading (big titles), accent (thin subtitles), label (bold capitals, numbers, calls "
           "to action), quote (quotes and small names). A free font works as soon as its file is in this folder "
           "(download it from fonts.google.com).\n\n| Font | Use | Where |\n|---|---|---|\n" +
           "".join(f"| {f} | {u} | {w} |\n" for f, u, w in fonts))
    return col, fon


def save_draft(config, kind, text):
    """Saves the write-up as a draft. Returns (saved rel path, backup rel path or '')."""
    ws = db.workspace_path(config)
    if kind == "look":
        return _save_look(config, ws, text)
    dest = ws / WORKSHOPS[kind]["file"]
    dest.parent.mkdir(parents=True, exist_ok=True)
    backup = ""
    old = sorted(dest.parent.glob("*.md")) if WORKSHOPS[kind].get("replace_folder") else ([dest] if dest.exists() else [])
    if old:
        bdir = ws / "Output" / ("Old Branding " + datetime.now().strftime("%Y-%m-%d %H%M%S")) / dest.parent.name
        bdir.mkdir(parents=True, exist_ok=True)
        for f in old:
            shutil.move(str(f), str(bdir / f.name))
        backup = bdir.relative_to(ws).as_posix() if len(old) > 1 else (bdir / old[0].name).relative_to(ws).as_posix()
    body = clean_output(text)
    out = (f"---\ntype: {kind}\nname: {WORKSHOPS[kind].get('name', kind.title())}\n---\n"
           "<!-- Written by the workshop from your answers. Check it in the Drafts to check tab: edit, then Approve. -->\n"
           f"[draft]\n{body}\n[/draft]\n")
    dest.write_text(out, encoding="utf-8")
    return dest.relative_to(ws).as_posix(), backup


def _save_look(config, ws, text):
    """Brand look: writes Branding/Colours/colours.md and Branding/Fonts/fonts.md as drafts, from the checked tables.
    A part with nothing usable is not written (its old file stays). Returns (saved paths, backup folder)."""
    colours, fonts = parse_look(clean_output(text))
    if not colours and not fonts:
        raise ValueError("The write-up had no colours (hex codes) or fonts with a use. Answer a few more questions, "
                         "then write it up again.")
    col, fon = _look_files(colours, fonts)
    jobs = [(t, ws / rel, typ) for t, rel, typ, ok in
            ((col, "Branding/Colours/colours.md", "colours", colours), (fon, "Branding/Fonts/fonts.md", "fonts", fonts))
            if ok]
    bdir = ws / "Output" / ("Old Branding " + datetime.now().strftime("%Y-%m-%d %H%M%S"))
    saved, moved = [], False
    for body, dest, typ in jobs:
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists():
            (bdir / dest.parent.name).mkdir(parents=True, exist_ok=True)
            shutil.move(str(dest), str(bdir / dest.parent.name / dest.name))
            moved = True
        dest.write_text(f"---\ntype: {typ}\nai: no\n---\n"
                        "<!-- Written by the Brand look workshop from your answers. Check it in the Drafts to check tab: "
                        f"edit, then Approve. -->\n[draft]\n{body.strip()}\n[/draft]\n", encoding="utf-8")
        saved.append(dest.relative_to(ws).as_posix())
    return " and ".join(saved), (bdir.relative_to(ws).as_posix() if moved else "")
