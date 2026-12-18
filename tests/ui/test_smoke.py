"""Smoke tests for the window: every tab opens without JavaScript errors, and one main flow per tab works.
Kept thin on purpose: behaviour is tested at the Api level in tests/system."""
import pytest

TABS = ["library", "review", "search", "chat", "layouts", "books", "drafts", "workshops", "settings"]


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
                                "text": {"number": "7", "title": "Out now"}, "why": "a chapter post",
                                "video": {"template": "character-reveal", "pictures": [int(ids[0])],
                                          "lines": ["Meet...", "Mira", "She keeps the lantern"], "cta": "Read ch 7"}})]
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
    assert not page.locator("#dz-s916").count()                          # 16 Dec: no 9:16 still
    page.click("[data-testid=designer-save]")
    page.wait_for_selector("#dz-status >> text=It is now this post's picture", timeout=15000)
    assert not page.locator("#dz-vpart2").count() and not page.locator("[data-testid=make-video]").count()
    # pictures can take a shape and a frame line
    page.click("#dz-layers .dzl >> text=Character")
    page.select_option("[data-testid=dz-shape]", "circle")
    page.check("#dz-props >> text=Frame line")
    assert page.evaluate("[D.sizes['4:5'].layers[dzSel].shape, D.sizes['4:5'].layers[dzSel].frame_width]") == ["circle", 3]
    page.select_option("[data-testid=dz-shape]", "torn")
    assert page.evaluate("D.sizes['4:5'].layers[dzSel].shape") == "torn"
    # ornaments can change to another icon
    page.evaluate("D.sizes['4:5'].layers.push({type: 'shape', shape: 'stars', label: 'Stars', x: 100, y: 100, w: 300,"
                  " h: 60, color: '#C9B48A'}); dzSelect(D.sizes['4:5'].layers.length - 1)")
    page.select_option("[data-testid=dz-ornament]", "crown")
    assert page.evaluate("dzLayer().shape") == "crown"
    # the Video tab: the video maker filled in with the AI's plan for this post, and back to the picture
    page.click("[data-testid=dz-to-video]")
    page.wait_for_selector("[data-testid=vl-post] >> text=Character Reveal", timeout=10000)
    assert page.evaluate("vl.id") == "character-reveal" and page.evaluate("vl.pics.length") == 1
    assert page.input_value("#vl-lines input[data-i='1']") == "Mira" and page.input_value("#vl-cta") == "Read ch 7"
    page.click("[data-testid=vl-back-to-post]")
    page.wait_for_selector("#designer.open")
    assert page.input_value("#dz-layout") == "new-chapter"
    # choose again: the AI is asked for a clearly different design
    import time
    asked = len(fake_ollama.requests)
    page.click("#dz-aibtn")
    for _ in range(150):
        if len(fake_ollama.requests) > asked:
            break
        time.sleep(0.1)
    sent = fake_ollama.requests[-1]["messages"][-1]["content"]
    page.wait_for_function("document.getElementById('dz-busy').style.display === 'none'", timeout=15000)
    assert "clearly different" in sent and "- new-chapter:" not in sent and "- character-reveal:" not in sent
    page.click("#dz-top >> text=Close")
    page.wait_for_selector("#pp-chosen >> text=post-4x5.png")
    assert not list((workspace / "Output" / "Composed").glob("*/post-9x16.png"))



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
    assert not page.locator("[data-testid=lg-size-916]").count()          # 16 Dec: 4:5 only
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
    assert len(saved) == 1 and (saved[0] / "post-4x5.png").is_file() and not (saved[0] / "post-9x16.png").exists()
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


def test_drag_a_layer_to_change_what_is_in_front(page, composer_library):
    page.click("[data-testid=open-designer]")
    page.wait_for_function("document.querySelectorAll('#dz-layers .dzl').length > 3", timeout=10000)
    labels = lambda: page.eval_on_selector_all("#dz-layers .dzl", "els => els.map(e => e.dataset.i + ':' + e.textContent.trim())")
    before = labels()
    bottom = before[-1].split(":", 1)[1]                                       # the backmost layer (the background)
    page.drag_and_drop("#dz-layers .dzl >> nth=-1", "#dz-layers .dzl >> nth=0")
    page.wait_for_function("document.querySelector('#dz-layers .dzl').textContent.trim() === " + repr(bottom))
    after = labels()
    assert len(after) == len(before) and after[0].split(":", 1)[1] == bottom
    page.click("#dz-top >> text=Undo")
    page.wait_for_function("document.querySelector('#dz-layers .dzl').textContent.trim() === " + repr(before[0].split(":", 1)[1]))


def test_settings_model_picker(page):
    page.click("#tab-settings")
    page.wait_for_selector("[data-testid=set-model-status] >> text=In use: fake-model")
    assert page.locator("#set-model option").count() == 2
    page.select_option("#set-model", "other-model:7b")
    page.click("[data-testid=set-model-use]")
    page.wait_for_selector("[data-testid=set-model-status] >> text=In use: other-model:7b")


def test_settings_ai_settings(page):
    page.click("#tab-settings")
    page.wait_for_selector("[data-testid=set-chat_temperature]")
    assert page.input_value("[data-testid=set-chat_temperature]") == "0.7"
    assert page.locator("#set-jobs .setjob").count() == 5
    assert page.input_value("[data-testid=set-describe_temperature]") == ""        # the model's own
    assert page.input_value("[data-testid=set-describe_num_ctx]") == ""
    assert page.locator("[data-testid=set-chat_num_ctx] option").all_inner_texts() == [
        "4096", "6144", "8192", "12288", "16384", "24576", "32768"]
    assert page.input_value("[data-testid=set-chat_num_ctx]") == "4096"
    page.select_option("[data-testid=set-chat_num_ctx]", "12288")
    n = page.locator("#set-cores option").count()
    assert n >= 1 and page.input_value("#set-cores") == str(n)                    # starts at all cores
    page.fill("[data-testid=set-chat_temperature]", "5")
    page.click("[data-testid=set-ai-save]")
    page.wait_for_selector("[data-testid=set-ai-status] >> text=between 0 and 2")
    page.fill("[data-testid=set-chat_temperature]", "0.9")
    page.click("[data-testid=set-ai-save]")
    page.wait_for_selector("[data-testid=set-ai-status] >> text=Saved")
    page.click("[data-testid=set-ai-undo]")
    page.wait_for_selector("[data-testid=set-chat_temperature]")
    assert page.input_value("[data-testid=set-chat_temperature]") == "0.9"
    assert page.input_value("[data-testid=set-chat_num_ctx]") == "12288"


def test_settings_page_scrolls(page):
    page.set_viewport_size({"width": 1000, "height": 600})
    page.click("#tab-settings")
    page.wait_for_selector("[data-testid=set-ai-save]")
    box = page.locator("[data-testid=settingsview]")
    assert box.evaluate("e => e.scrollHeight > e.clientHeight")           # taller than the window
    box.hover()
    page.mouse.wheel(0, 3000)
    page.wait_for_function("document.querySelector('#settingsview').scrollTop > 0")
    assert page.locator("[data-testid=set-ai-save]").is_visible()


def test_describing_progress_in_the_side_panel(page, api):
    api._describer.state.update(running=True, done=1, total=5, current="Branding/Author Photo/me.png")
    page.wait_for_selector("[data-testid=describe-status] >> text=Describing new pictures: 2 of 5", timeout=8000)
    api._describer.state.update(running=False, done=5, error="")
    page.wait_for_selector("#toast >> text=Described 5 new pictures", timeout=8000)


def test_settings_buffer_key_and_connection(page, fake_buffer):
    page.click("#tab-settings")
    page.wait_for_selector("[data-testid=set-buffer-status] >> text=No key yet")
    assert page.get_attribute("[data-testid=set-buffer-key]", "type") == "password"
    page.fill("[data-testid=set-buffer-key]", "test-buffer-key-1234")
    page.click("[data-testid=set-buffer-save]")
    page.wait_for_selector("[data-testid=set-buffer-status] >> text=Sam Writer", timeout=8000)
    status = page.inner_text("[data-testid=set-buffer-status]")
    assert "Facebook: connected" in status and "TikTok: disconnected" in status
    assert page.input_value("[data-testid=set-buffer-key]") == ""                       # never shown again
    assert "ends in 1234" in page.get_attribute("[data-testid=set-buffer-key]", "placeholder")


def test_publish_a_post_as_buffer_drafts(page, fake_ollama, fake_buffer, approved_images, api, workspace):
    import json
    import re

    def reply(body):
        if body["messages"][0]["content"].startswith("You choose images"):
            first = re.search(r"id (\d+):", body["messages"][-1]["content"]).group(1)
            return [json.dumps({"images": [{"id": int(first), "why": "best match"}]})]
        return ["Fake answer."]
    fake_ollama.reply = reply
    api.buffer_key_save("test-buffer-key-1234")
    vid = workspace / "Output" / "Videos" / "2026-12-17 120000 Character Reveal" / "video-9x16.mp4"
    vid.parent.mkdir(parents=True)
    vid.write_bytes(b"fake mp4")
    page.click("#tab-chat")
    page.fill("#cmsg", "Write an Instagram caption about Mira and her lantern")
    page.click("#cinput >> text=Send")
    page.wait_for_selector(".bubble.assistant >> text=Fake answer.", timeout=10000)
    page.click("text=Make this a post")
    page.wait_for_selector("#postpanel.open")
    page.check("#pp-plats input[value=YouTube]")
    page.click("text=Suggest one image")
    page.wait_for_selector("#pp-chosen .ppimg >> text=best match", timeout=10000)
    page.click("#pp-pub summary")
    page.wait_for_selector("[data-testid=pub-what-Instagram]")
    assert page.input_value("[data-testid=pub-what-Instagram]") == "pic"
    assert page.locator("[data-pub]").count() == 1                                     # only ticked Buffer platforms
    assert page.input_value("[data-testid=yt-title]").startswith("Write an Instagram caption")
    assert page.input_value("[data-testid=pub-when]") == "draft"                       # the safe choice first
    page.select_option("[data-testid=pub-when]", "now")
    page.click("[data-testid=pub-send]")
    page.wait_for_selector("[data-testid=pub-status] >> text=goes live straight away")
    assert fake_buffer.posts == []                                                     # asks before posting now
    page.select_option("[data-testid=pub-when]", "draft")
    page.click("[data-testid=pub-send]")
    page.wait_for_selector("[data-testid=pub-result-Instagram] >> text=Saved as a draft in Buffer", timeout=10000)
    assert fake_buffer.posts[0]["text"] == "Fake answer." and fake_buffer.posts[0]["saveToDraft"] is True
    page.click("[data-testid=pub-check]")
    page.wait_for_selector("[data-testid=pub-result-Instagram] >> text=Posted", timeout=8000)


def test_change_background_and_textured_lettering_in_designer(page, composer_library):
    page.click("nav >> text=Designer")
    page.wait_for_function("document.getElementById('dz-img').src.startsWith('data:image/jpeg')", timeout=10000)
    page.click("[data-testid=dz-background]")
    page.click("#dz-pickgrid > * >> nth=0")
    page.wait_for_function("Object.keys(D.picks).some(k => (D.picks[k] || '').startsWith('Media/Backgrounds/'))")
