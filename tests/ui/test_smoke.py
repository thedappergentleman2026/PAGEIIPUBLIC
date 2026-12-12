"""Smoke tests for the window: every tab opens without JavaScript errors, and one main flow per tab works.
Kept thin on purpose: behaviour is tested at the Api level in tests/system."""
import pytest

TABS = ["library", "review", "search", "chat", "layouts", "books", "drafts", "workshops"]


@pytest.mark.parametrize("tab", TABS)
def test_tab_opens_without_errors(page, tab):
    page.click(f"#tab-{tab}")
    page.wait_for_timeout(300)
    assert page.is_visible(f"#view-{tab}")


def test_chat_sends_and_shows_answer_and_notes(page):
    page.click("#tab-chat")
    page.fill("#cmsg", "Who is Mira?")
    page.click("#cinput >> text=Send")
    page.wait_for_selector(".bubble.assistant >> text=Fake answer.", timeout=10000)
    assert "Mira Vale" in page.inner_text("#thread")          # the 'Notes used' list


def test_books_tab_saves_released_chapter(page):
    page.click("#tab-books")
    page.wait_for_selector(".bookcard")
    i = page.evaluate("[...document.querySelectorAll('.bookcard b')].findIndex(e => e.textContent === 'Ember Tide')")
    page.fill(f"#bu{i}", "5")
    page.click(f".bookcard >> nth={i} >> button.primary")
    page.wait_for_function(f"document.querySelectorAll('.bookcard')[{i}].innerText.includes('6 released')", timeout=10000)


def test_drafts_tab_approves_a_draft(page):
    page.click("#tab-drafts")
    page.wait_for_selector(".draft")
    n = page.locator(".draft").count()
    page.locator(".draft").first.locator("button.good").click()
    page.wait_for_function(f"document.querySelectorAll('.draft').length === {n - 1}", timeout=10000)


def test_new_from_template_opens_editor(page):
    page.click("#tab-library")
    page.click("text=New from template")
    page.select_option("#tplid", "character")
    page.fill("#tplname", "Nell Brook")
    page.click("text=Create and open")
    page.wait_for_selector("#editor", state="visible")
    assert "Nell Brook" in page.input_value("#edtext")


def test_voice_workshop_writes_a_draft(page):
    page.click("#tab-workshops")
    page.click("[data-testid=workshop-voice]")
    page.wait_for_selector("#wsbar", state="visible")
    page.fill("#cmsg", "Readers of cosy fantasy")
    page.click("#cinput >> text=Send")
    page.wait_for_selector(".bubble.assistant >> text=Fake answer.", timeout=10000)
    page.click("text=Write it up as a draft")
    page.wait_for_selector("text=Saved as a draft: Branding/Voice/voice.md", timeout=10000)
    page.wait_for_selector("#wsfile pre >> text=Fake answer.", timeout=10000)     # the panel shows the new draft


def test_workshop_conversation_survives_switching_tabs(page):
    page.click("#tab-workshops")
    page.click("[data-testid=workshop-voice]")
    page.fill("#cmsg", "Readers of cosy fantasy")
    page.click("#cinput >> text=Send")
    page.wait_for_selector(".bubble.assistant >> text=Fake answer.", timeout=10000)
    page.click("#tab-chat")
    assert page.is_visible("#view-chat #thread") and page.is_visible("#wsbar")
    page.click("#tab-workshops")
    page.click("[data-testid=workshop-voice]")          # clicking it again must not restart it
    assert "Readers of cosy fantasy" in page.inner_text("#view-workshops #thread")
    page.wait_for_selector("text=Done in")              # the answer has finished
    page.click("text=End workshop")
    page.wait_for_selector("#wsintro", state="visible")
    assert not page.is_visible("#wsfile")


def test_make_a_post_from_a_chat_answer(page, fake_ollama, approved_images, workspace):
    import json
    import re

    def reply(body):
        if body["messages"][0]["content"].startswith("You choose images"):
            first = re.search(r"id (\d+):", body["messages"][-1]["content"]).group(1)
            return [json.dumps({"images": [{"id": int(first), "why": "best match"}]})]
        return ["Fake answer."]
    fake_ollama.reply = reply
    page.click("#tab-chat")
    page.fill("#cmsg", "Write an Instagram caption about Mira and her lantern")
    page.click("#cinput >> text=Send")
    page.wait_for_selector(".bubble.assistant >> text=Fake answer.", timeout=10000)
    page.click("text=Make this a post")
    page.wait_for_selector("#postpanel.open")
    assert page.is_checked("#pp-plats input[value=Instagram]")                       # the platform named in the request
    assert page.input_value("#pp-caps textarea[data-p=Instagram]") == "Fake answer."  # the answer was the caption
    page.check("#pp-plats input[value=TikTok]")
    page.click("text=Write empty captions for ticked platforms")
    page.wait_for_function("document.querySelector('#pp-caps textarea[data-p=TikTok]').value === 'Fake answer.'", timeout=10000)
    page.click("text=Suggest one image")
    page.wait_for_selector("#pp-chosen .ppimg >> text=best match", timeout=10000)
    page.click("#postpanel >> text=Save post")
    page.wait_for_selector("#pp-status >> text=Saved to Output/Posts/", timeout=10000)
    saved = list((workspace / "Output" / "Posts").glob("*/post.md"))
    text = saved[0].read_text(encoding="utf-8")
    assert "## Instagram caption" in text and "## TikTok caption" in text and "image: Media/" in text


def test_design_the_post_picture(page, fake_ollama, composer_library, workspace, monkeypatch):
    import json
    import re

    def reply(body):
        if body["messages"][0]["content"].startswith("You design the picture"):
            ids = re.findall(r"id (\d+): Mira/mira-cutout", body["messages"][-1]["content"])
            return [json.dumps({"layout": "new-chapter", "images": {"character": int(ids[0])},
                                "text": {"number": "7", "title": "Out now"}, "why": "a chapter post"})]
        return ["Fake answer."]
    fake_ollama.reply = reply
    page.click("#tab-chat")
    page.fill("#cmsg", "Chapter 7 of The Lantern Road is out")
    page.click("#cinput >> text=Send")
    page.wait_for_selector(".bubble.assistant >> text=Fake answer.", timeout=10000)
    page.click("text=Make this a post")
    page.click("[data-testid=design-picture]")
    page.wait_for_selector("#designer.open")
    page.wait_for_selector("#dz-status >> text=a chapter post", timeout=15000)
    page.wait_for_function("document.getElementById('dz-img').src.startsWith('data:image/jpeg')", timeout=10000)
    assert page.input_value("#dz-layout") == "new-chapter"
    # pick the number layer from the list, change its words, then undo
    page.click("#dz-layers .dzl >> text=Number")
    page.fill("#dz-props textarea", "8")
    page.wait_for_selector("#dz-layers .dzl >> text=8")
    page.click("#dz-top >> text=Undo")
    page.wait_for_selector("#dz-layers .dzl >> text=7")
    # drag the selected layer on the picture
    box = page.locator("#dz-boxes .dzb.sel").bounding_box()
    page.mouse.move(box["x"] + 20, box["y"] + 20)
    page.mouse.down()
    page.mouse.move(box["x"] + 60, box["y"] + 50, steps=4)
    page.mouse.up()
    moved = page.locator("#dz-boxes .dzb.sel").bounding_box()
    assert abs(moved["x"] - box["x"] - 40) < 3
    page.click("#dz-s916")
    page.wait_for_function("document.getElementById('dz-stage').clientHeight > document.getElementById('dz-stage').clientWidth * 1.6")
    page.click("[data-testid=designer-save]")
    page.wait_for_selector("#dz-status >> text=It is now this post's picture", timeout=15000)
    # video effects: a second effect (not the same as the first) in your own colour
    page.select_option("#dz-vpart2", "embers")                           # same as Effect 1: refused
    page.wait_for_selector("text=Pick a different one")
    assert page.input_value("#dz-vpart2") == "none"
    page.select_option("#dz-vpart2", "mist")
    page.fill("#dz-vcol2", "#336699")
    page.dispatch_event("#dz-vcol2", "change")
    assert page.is_checked("#dz-vown2")
    assert page.evaluate("D.motion.particles2") == "mist" and page.evaluate("D.motion.colour2") == "#336699"
    page.check("#dz-vred")
    page.check("#dz-vheart")
    assert page.evaluate("[D.motion.heartbeat, D.motion.red_glow]") == [True, True]
    page.click("#dz-top >> text=Undo")                                   # undo puts the controls back too
    assert not page.is_checked("#dz-vheart") and page.is_checked("#dz-vred")
    # text effects are set on each text box (tall size)
    page.click("#dz-layers .dzl >> text=7")
    page.select_option("[data-testid=dz-text-in]", "burn")
    page.select_option("[data-testid=dz-text-fx]", "drip")
    assert page.evaluate("[D.sizes['9:16'].layers[dzSel].text_in, D.sizes['9:16'].layers[dzSel].text_fx]") == ["burn", "drip"]
    page.click("#dz-s45")
    page.click("#dz-layers .dzl >> text=7")
    page.wait_for_selector("#dz-props >> text=switch to the tall size")
    page.click("#dz-s916")
    # pictures can take a shape and a frame line
    page.click("#dz-layers .dzl >> text=Character")
    page.select_option("[data-testid=dz-shape]", "circle")
    page.check("#dz-props >> text=Frame line")
    assert page.evaluate("[D.sizes['9:16'].layers[dzSel].shape, D.sizes['9:16'].layers[dzSel].frame_width]") == ["circle", 3]
    page.select_option("[data-testid=dz-shape]", "torn")
    assert page.evaluate("D.sizes['9:16'].layers[dzSel].shape") == "torn"
    # ornaments can change to another icon
    page.evaluate("D.sizes['9:16'].layers.push({type: 'shape', shape: 'stars', label: 'Stars', x: 100, y: 100, w: 300,"
                  " h: 60, color: '#C9B48A'}); dzSelect(D.sizes['9:16'].layers.length - 1)")
    page.select_option("[data-testid=dz-ornament]", "crown")
    assert page.evaluate("dzLayer().shape") == "crown"
    # moving tall video (small and fast for the test)
    import shutil
    import animate
    if shutil.which("ffmpeg"):
        monkeypatch.setattr(animate, "FPS", 4)
        monkeypatch.setattr(animate, "LOOP_SECONDS", 2)
        page.select_option("#dz-vlen", "15")
        page.click("[data-testid=make-video]")
        page.wait_for_selector("#dz-vstatus >> text=Saved to Output/Videos/", timeout=60000)
        assert len(list((workspace / "Output" / "Videos").glob("*/video-9x16.mp4"))) == 1
    page.click("#dz-top >> text=Close")
    page.wait_for_selector("#pp-chosen >> text=post-4x5.png")
    assert len(list((workspace / "Output" / "Composed").glob("*/post-9x16.png"))) == 1



def test_brand_look_workshop_shows_colour_swatches(page, fake_ollama):
    look = ("# Brand look\n\n## Colours\n| Hex | Looks like |\n|---|---|\n| #1B2A4A | midnight blue |\n"
            "| #C9A227 | old gold |\n\n## Fonts\n| Font | Use | Where |\n|---|---|---|\n| Lora | quote | download |\n")
    fake_ollama.reply = lambda body: [look if body["messages"][0]["content"].startswith("You turn an interview")
                                      else "Fake answer."]
    page.click("#tab-workshops")
    page.click("[data-testid=workshop-look]")
    page.wait_for_selector("#wsname >> text=Brand look workshop")
    page.fill("#cmsg", "Moody and calm")
    page.click("#cinput >> text=Send")
    page.wait_for_selector(".bubble.assistant >> text=Fake answer.", timeout=10000)
    page.click("text=Write it up as a draft")
    page.wait_for_selector("text=Saved as a draft: Branding/Colours/colours.md and Branding/Fonts/fonts.md",
                           timeout=10000)
    page.wait_for_selector("#wsfile [data-testid=swatches] .sw", timeout=10000)   # the panel shows the colours
    page.click("text=End workshop")
    page.click("#tab-drafts")
    page.wait_for_selector(".draft [data-testid=swatches]")
    assert page.locator(".draft [data-testid=swatches] .sw").count() == 2


def test_layouts_tab_previews_favourites_and_use(page, composer_library):
    page.click("#tab-layouts")
    page.wait_for_selector("[data-testid=lg-card]")
    assert page.locator("[data-testid=lg-card]").count() == 10
    page.wait_for_function("document.querySelector('#lg-grid img').src.startsWith('data:image/jpeg')", timeout=20000)
    page.click("[data-testid=lg-card][data-id=giveaway] [data-testid=lg-star]")
    page.wait_for_selector("[data-testid=lg-note] >> text=1 favourite")
    page.click("#lg-groups >> text=Favourites")
    page.wait_for_function("document.querySelectorAll('[data-testid=lg-card]').length === 1")
    page.click("[data-testid=lg-size-916]")
    page.wait_for_selector("#lg-grid img.tall")
    page.click("[data-testid=lg-card][data-id=giveaway] [data-testid=lg-use]")
    page.wait_for_selector("#designer.open")
    page.wait_for_function("document.getElementById('dz-layout').value === 'giveaway'", timeout=10000)
    page.wait_for_function("document.getElementById('dz-img').src.startsWith('data:image/jpeg')", timeout=10000)


def test_designer_from_the_menu_without_a_post(page, composer_library, workspace):
    page.click("[data-testid=open-designer]")
    page.wait_for_selector("#designer.open")
    page.wait_for_selector("#dz-title >> text=Designer")
    page.wait_for_function("document.getElementById('dz-img').src.startsWith('data:image/jpeg')", timeout=10000)
    assert not page.is_visible("#dz-aibtn")                     # no post idea for the AI here
    page.select_option("#dz-layout", "character-duo")
    page.wait_for_function("document.getElementById('dz-layout').value === 'character-duo'")
    page.fill("[data-testid=dz-name]", "Menu test")
    page.click("[data-testid=designer-save]")
    page.wait_for_selector("#dz-status >> text=Saved to", timeout=15000)
    saved = list((workspace / "Output" / "Composed").glob("* Menu test"))
    assert len(saved) == 1 and (saved[0] / "post-4x5.png").is_file() and (saved[0] / "post-9x16.png").is_file()
    page.click("#dz-top >> text=Close")
    # a post opened afterwards gets the normal post designer back
    page.click("#tab-chat")
    page.fill("#cmsg", "Chapter 7 is out")
    page.click("#cinput >> text=Send")
    page.wait_for_selector(".bubble.assistant >> text=Fake answer.", timeout=10000)
    page.click("text=Make this a post")
    page.click("[data-testid=design-picture]")
    page.wait_for_selector("#designer.open")
    page.wait_for_selector("#dz-title >> text=Post picture")
    assert page.is_visible("#dz-aibtn") and not page.is_visible("[data-testid=dz-name]")
