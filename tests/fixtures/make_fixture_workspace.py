"""Generates the fictional fixture workspace for the tests (shape and file lengths modelled on a real author KB).
Every fact here is invented. Filler sentences pad files to realistic lengths; key facts are written by hand."""
import random
import shutil
import sys
from pathlib import Path

OUT = Path(sys.argv[1])
if OUT.exists():
    shutil.rmtree(OUT)
rnd = random.Random(7)
FILL = [
    "Rain gathers along the slate roofs of the old quarter most evenings.",
    "The market stalls close early in the cold months.",
    "Barges carry salt and wool along the river towards the coast.",
    "Bells from the harbour tower mark every second hour.",
    "Most families keep a small garden of herbs behind the house.",
    "The north road is muddy for half of the year.",
    "Travellers trade news at the ferry crossing.",
    "Copper coins are stamped with a heron on one side.",
    "The library smells of dust, ink and beeswax.",
    "Winter fog rolls in from the marshes without warning.",
    "Fishermen mend their nets on the stone steps at dawn.",
    "The bakery on Gull Street sells honey bread on feast days.",
    "Children chalk games onto the cobbles of the square.",
    "The town council meets in a hall with a leaking roof.",
    "Old songs about the river are sung at weddings.",
    "Lamp oil is cheaper in summer, when the barges run often.",
]


def pad(n_words):
    out, n = [], 0
    while n < n_words:
        s = rnd.choice(FILL)
        out.append(s)
        n += len(s.split())
    return " ".join(out)


def write(rel, text):
    p = OUT / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text.strip() + "\n", encoding="utf-8")


def fm(**kw):
    return "---\n" + "\n".join(f"{k}: {v}" for k, v in kw.items()) + "\n---\n"


KB = "Knowledge Base"

# ---------- author ----------
write(f"{KB}/Author/Rowan Hale.md", fm(type="author", name="Rowan Hale", aliases="Rowan, the author") + f"""
# Rowan Hale

Fantasy author from a small coastal town. Writes about promises, grief and found family.

## Bio
Rowan Hale writes cosy-dark fantasy set around the river town of Wexmere. {pad(120)}

## Contact and links
- Website: https://example.com/rowan
- Newsletter: https://example.com/rowan/news

## Branding
- Tropes: found family, mentor and apprentice, promises with a price
- Mood: lantern light, fog, quiet rivers
{pad(80)}
""")

# ---------- books ----------
BOOKS = {
    "The Lantern Road": dict(aliases="Lantern Road, TLR", series="Book 1", status="published", released_up_to=""),
    "Ember Tide": dict(aliases="ET", series="Book 2", status="releasing", released_up_to="4"),
    "Before the Lamps": dict(aliases="BTL", series="Prequel", status="published", released_up_to=""),
}
BLURB = {
    "The Lantern Road": "Mira Vale inherits her aunt's lantern shop and a lantern that will not go out.",
    "Ember Tide": "A year later, the river rises and the Guild asks Mira for a promise she cannot keep.",
    "Before the Lamps": "Forty years earlier, young Orrin Thale and Wren Ashby light the first lamps of Wexmere.",
}
for b, meta in BOOKS.items():
    write(f"{KB}/Books/{b}/{b}.md", fm(type="book", name=b, **meta) + f"""
# {b}

## Quick facts
- **Genre:** Cosy-dark fantasy
- **Setting:** The river town of Wexmere
- **Point of view:** Third person

## Overview
{BLURB[b]} {pad(110)}

## Blurb
{BLURB[b]} {pad(40)}
""")

CHAPTERS = {
    "The Lantern Road": [("0", "Prologue", "Aunt Sela Vale lights a lantern with a promise on the night she dies."),
                         ("1", "Chapter 1", "Mira Vale opens her late aunt Sela's lantern shop and finds the lantern that will not go out."),
                         ("2", "Chapter 2", "A traveller, Corwin Ash, offers a bag of silver for the lantern. Mira refuses."),
                         ("3", "Chapter 3", "Orrin Thale, the old Keeper of the Lamplighters' Guild, visits the shop and warns Mira about Corwin."),
                         ("4", "Chapter 4", "Mira learns that ever-lanterns go dark only when a promise is broken."),
                         ("5", "Chapter 5", "Ilsa Thorne of House Thorne befriends Mira at the river market."),
                         ("6", "Chapter 6", "Shades gather at the edge of town when the fog comes in."),
                         ("7", "Chapter 7", "Corwin Ash breaks into the shop; Pip the ferry boy raises the alarm."),
                         ("8", "Chapter 8", "Orrin teaches Mira to read the Ledger of Wexmere."),
                         ("epilogue", "Epilogue", "Mira takes the Guild oath and keeps the lantern lit.")],
    "Ember Tide": [("0", "Prologue", "The River Wex rises higher than anyone remembers."),
                   ("1", "Chapter 1", "Mira runs the shop alone a year later; the Guild sends Brother Hollis with a request."),
                   ("2", "Chapter 2", "In a vision, Mira meets Wren Ashby as a ghost. Wren is still dead; she speaks only inside the vision."),
                   ("3", "Chapter 3", "Ilsa Thorne and Mira search the old flood tunnels."),
                   ("4", "Chapter 4", "Orrin admits he once broke a promise to Wren."),
                   ("5", "Chapter 5", "SPOILER-CH5: Corwin Ash returns and reveals he is Orrin's son."),
                   ("6", "Chapter 6", "SPOILER-CH6: Dace, a lamp-eater, is unleashed from the tunnels."),
                   ("7", "Chapter 7", "SPOILER-CH7: Mira breaks her Guild oath to save Ilsa."),
                   ("8", "Chapter 8", "SPOILER-CH8: The First Lamp is relit under the river."),
                   ("epilogue", "Epilogue", "SPOILER-EPILOGUE: Mira leaves Wexmere on the barge road.")],
    "Before the Lamps": [("0", "Prologue", "Young Orrin Thale arrives in Wexmere with nothing but a flint."),
                         ("", "The Ferry", "Orrin meets Wren Ashby at the ferry crossing."),
                         ("", "First Light", "Orrin and Wren light the first lamps along the river."),
                         ("", "The Promise", "Orrin promises Wren he will never leave Wexmere."),
                         ("", "The Fog", "Wren Ashby dies in the great fog, shielding Orrin from the Shades."),
                         ("", "The Keeper", "Orrin becomes Keeper of the new Lamplighters' Guild.")],
}
for b, chs in CHAPTERS.items():
    for order, (ch, title, summary) in enumerate(chs):
        num = "99" if ch == "epilogue" else f"{order:02d}"
        write(f"{KB}/Books/{b}/Chapters/{num} {title}.md",
              fm(type="chapter", book=b, chapter=ch, order=order, title=title, release_date="") +
              f"\n# {b}: {title}\n\n## Summary\n{summary} {pad(rnd.randint(50, 110))}\n")


# ---------- characters ----------
def character(name, quick, overview, personality=None, bybook=None, rel=None, abilities=None, extra="",
              draft_personality=None, **meta):
    base = dict(type="character", name=name, aliases=meta.pop("aliases", ""), books=meta.pop("books", ""),
                species=meta.pop("species", "Human"), group=meta.pop("group", ""), status=meta.pop("status", ""),
                spoiler=meta.pop("spoiler", ""))
    t = fm(**base) + f"\n# {name}\n\n## Quick facts\n" + "\n".join("- " + q for q in quick) + "\n\n"
    t += f"## Overview\n{overview}\n\n"
    if personality:
        t += "## Personality\n" + "\n".join("- " + p for p in personality) + "\n\n"
    if draft_personality:
        t += "## Personality\n[draft]\n" + "\n".join("- " + p for p in draft_personality) + "\n[/draft]\n\n"
    if bybook:
        t += "## By book\n" + "".join(f"### {k}\n{v}\n\n" for k, v in bybook.items())
    if rel:
        t += "## Relationships\n" + "\n".join("- " + r for r in rel) + "\n\n"
    if abilities:
        t += "## Abilities\n" + "\n".join("- " + a for a in abilities) + "\n\n"
    t += extra
    write(f"{KB}/Characters/{name}.md", t)


character("Mira Vale", ["**Book(s):** The Lantern Road, Ember Tide", "**Species:** Human",
                        "Runs the lantern shop in Wexmere.", "Not to be confused with Wren Ashby (Before the Lamps, dead)."],
          f"Practical, stubborn and curious lamplighter's apprentice. {pad(150)}",
          personality=["Stubborn: refuses Corwin's silver. (The Lantern Road, ch 2)",
                       "Curious about every lamp in town. (The Lantern Road, ch 4)"],
          bybook={"The Lantern Road": f"Inherits the shop and the lantern that will not go out. {pad(90)}",
                  "Ember Tide": "Runs the shop alone and searches the flood tunnels with Ilsa.\n"
                                "[spoiler: Ember Tide, chapter 7]\nSPOILER-MIRA-CH7: breaks her Guild oath to save Ilsa.\n[/spoiler]\n"
                                "[spoiler: Ember Tide, epilogue]\nSPOILER-MIRA-EPILOGUE: leaves Wexmere on the barge road.\n[/spoiler]"},
          rel=["**Orrin Thale** — her mentor", "**Ilsa Thorne** — her closest friend", "**Sela Vale** — her late aunt"],
          abilities=["Can read the Ledger of Wexmere."],
          aliases="Mira", books="The Lantern Road, Ember Tide")
character("Orrin Thale", ["**Book(s):** Before the Lamps, The Lantern Road, Ember Tide", "**Species:** Human (very old, kept alive by a promise)",
                          "Keeper of the Lamplighters' Guild."],
          f"Gruff, patient mentor who carries guilt over Wren Ashby. {pad(220)}",
          personality=["Patient teacher. (The Lantern Road, ch 8)", "Carries guilt over a broken promise. (Ember Tide, ch 4)"],
          bybook={"Before the Lamps": f"Arrives with a flint, meets Wren, lights the first lamps. {pad(120)}",
                  "The Lantern Road": f"Warns Mira about Corwin and teaches her the Ledger. {pad(100)}",
                  "Ember Tide": "Admits he broke a promise to Wren.\n[spoiler: Ember Tide, chapter 5]\n"
                                "SPOILER-ORRIN-CH5: Corwin Ash is his son.\n[/spoiler]"},
          rel=["**Wren Ashby** — the love he lost", "**Mira Vale** — his apprentice"],
          abilities=["Can light an ever-lantern with a promise.", "Knows every lamp in Wexmere by name."],
          extra=f"## Origin (Before the Lamps)\n{pad(260)}\n",
          aliases="Orrin, the Keeper", books="Before the Lamps, The Lantern Road, Ember Tide", group="The Lamplighters' Guild")
character("Wren Ashby", ["**Book(s):** Before the Lamps, Ember Tide", "**Species:** Human",
                         "She DIED in Before the Lamps, shielding Orrin in the great fog.",
                         "In Ember Tide she appears only as a ghost in a vision. She is still dead."],
          f"Bold ferry girl who lit the first lamps with Orrin. {pad(120)}",
          bybook={"Before the Lamps": "Meets Orrin at the ferry; dies in the great fog.", "Ember Tide": "Appears as a ghost in a vision (ch 2)."},
          aliases="Wren", books="Before the Lamps, Ember Tide", status="dead")
character("Corwin Ash", ["**Book(s):** The Lantern Road, Ember Tide", "**Species:** Human"],
          f"Smooth-talking traveller who wants the lantern. {pad(90)}",
          bybook={"The Lantern Road": "Offers silver for the lantern, then breaks into the shop.",
                  "Ember Tide": "[spoiler: Ember Tide, chapter 5]\nSPOILER-CORWIN-CH5: returns and reveals he is Orrin's son.\n[/spoiler]"},
          draft_personality=["DRAFT-CORWIN: charming and patient when he wants something."],
          aliases="Corwin", books="The Lantern Road, Ember Tide")
character("Ilsa Thorne", ["**Book(s):** The Lantern Road, Ember Tide", "**Species:** Human", "Heir of House Thorne."],
          f"Cheerful and brave; Mira's closest friend. {pad(110)}",
          aliases="Ilsa", books="The Lantern Road, Ember Tide", group="House Thorne")
character("Sela Vale", ["**Book(s):** The Lantern Road", "**Species:** Human", "Mira's aunt; died in the Prologue of The Lantern Road."],
          f"Lamp-maker who left Mira the shop. {pad(60)}", aliases="Aunt Sela, Sela", books="The Lantern Road", status="dead")
character("Brother Hollis", ["**Book(s):** Ember Tide", "**Species:** Human"], f"Guild messenger. {pad(50)}",
          aliases="Hollis", books="Ember Tide", group="The Lamplighters' Guild")
character("Pip", ["**Book(s):** The Lantern Road", "**Species:** Human"], f"The ferry boy who raises the alarm. {pad(40)}",
          books="The Lantern Road")
character("Dace", ["**Book(s):** Ember Tide", "**Species:** Lamp-eater"], "SPOILER-DACE: a lamp-eater unleashed from the tunnels.",
          books="Ember Tide", spoiler="Ember Tide, chapter 6")
character("The Wexmere townsfolk", ["**Book(s):** The Lantern Road"],
          "Mrs. Penn the baker, Old Tam the ferryman, and Lea the gossip.",
          aliases="Mrs. Penn, Mrs Penn, Old Tam, Lea", books="The Lantern Road")

# ---------- groups, world, lore ----------
def topic(folder, typ, name, aliases, intro, sections, spoiler=""):
    t = fm(type=typ, name=name, aliases=aliases, spoiler=spoiler) + f"\n# {name}\n\n{intro}\n\n"
    t += "".join(f"## {h}\n{b}\n\n" for h, b in sections)
    write(f"{KB}/{folder}/{name}.md", t)


topic("Groups", "group", "The Lamplighters' Guild", "Guild, Lamplighters", f"The order that keeps Wexmere's lamps. {pad(80)}",
      [("Known members", "- **Orrin Thale** — Keeper\n- **Brother Hollis** — messenger\n- **Mira Vale** — sworn in at the end of The Lantern Road"),
       ("Activities", pad(110))])
topic("Groups", "group", "House Thorne", "Thorne family", f"Old merchant family of Wexmere. {pad(90)}",
      [("Known members", "- **Ilsa Thorne** — heir"), ("Activities", pad(70))])
topic("World", "world", "Ever-lanterns", "ever-lantern, the lantern", "Lanterns that never go out once lit with a promise.",
      [("How it works", f"An ever-lantern goes dark only if the promise is broken. {pad(200)}"),
       ("Rules and limits", "- Only a Guild member can light one.\n[spoiler]\nNEVER-SHARE: in book 3 one is broken on purpose.\n[/spoiler]"),
       ("History", pad(180))])
topic("World", "world", "Shades", "shade", f"Fog creatures drawn to unlit streets. {pad(60)}",
      [("How it works", pad(250)), ("Rules and limits", "- Shades cannot cross lamplight.")])
topic("World", "world", "The River Wex", "River Wex, the river, Wex", f"The river that runs through Wexmere. {pad(60)}",
      [("Geography", pad(300)), ("Floods", pad(150))])
topic("World", "world", "Promise magic", "promises, promise", f"Magic bound by spoken promises. {pad(80)}",
      [("How it works", pad(260)), ("Cost", "- A broken promise costs the promiser a year of life.")])
topic("Lore", "lore", "The Ledger of Wexmere", "the Ledger, Ledger", "A book listing every promise made in Wexmere.",
      [("What it is", pad(200)), ("Where it appears", "The Lantern Road, ch 8.")])
topic("Lore", "lore", "The Broken Promise", "the prophecy", f"An old prophecy about a lamp that fails. {pad(70)}",
      [("Text", pad(150)), ("Where it appears", "Before the Lamps; Ember Tide.")])
topic("Lore", "lore", "The First Lamp", "First Lamp", "SPOILER-FIRSTLAMP: the lamp under the river.",
      [("What it is", pad(150))], spoiler="Ember Tide, chapter 8")

write(f"{KB}/Corrections and canon notes.md", fm(type="notes", name="Corrections and canon notes", aliases="corrections") + """
# Corrections and canon notes

## Canon corrections
- Wren Ashby is dead from Before the Lamps onward; in Ember Tide she is a ghost in a vision.

## Open questions
- Is Pip's surname ever given?
""")
write(f"{KB}/_Notes/KB change history.md", fm(type="notes", name="KB change history", ai="no") +
      "\n# KB change history\n\nHIDDEN-NOTES: housekeeping only; the AI must not read this.\n")

# ---------- branding ----------
write("Branding/Voice/voice.md", fm(type="voice", name="Voice") + """
# Voice

## My voice in three words
- Warm, wry, candid

## Words and phrases I never use
- "Unleash"

## Unanswered heading

[draft]
## Example posts that sound like me
- DRAFT-VOICE: an example not approved yet.
[/draft]
""")
write("Branding/Voice/old-starter-voice.md", "# Voice\n\nUNTYPED-VOICE: an old file without a type line; must be ignored.\n")
write("Branding/Business/business.md", fm(type="business", name="Business") + """
# Business

## Links
- Website: https://example.com/rowan

## Promoting right now
- Ember Tide, a new chapter every second Friday
""")
write("Branding/Captions/caption-rules.md", """
# Caption rules

**Length:** 50-150 words.

**Ending order:** a question, then a call to action, then hashtags.

## Instagram
- PLATFORM-IG: up to 10 hashtags.

## TikTok
- PLATFORM-TT: one line and 3 hashtags.
""")
write("Branding/Captions/hashtags.md", "# Core hashtags\n\n#RowanHale #CosyFantasy #Wexmere\n\nAdd topic-specific hashtags per post.\n")
write("Branding/Captions/ctas.md", "# Calls to action\n\n- Read the new chapter\n- Join the newsletter\n")
print("written", sum(1 for _ in OUT.rglob("*.md")), "files")
