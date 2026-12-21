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
    tiktok = fake_ollama.requests[-1]["messages"][-1]["content"]
    assert "[Captions already written for this post]" in tiktok and "Instagram:\nFake answer." in tiktok   # told what not to repeat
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
    page.wait_for_selector("#vl-tl:not([hidden]) .tl-clip.words")                    # 19 Dec: the plan's words, in the editor
    assert page.evaluate("vl.tl.scenes.map(s => s.words || '')").count("Mira") == 1
    assert page.evaluate("vl.tl.scenes[vl.tl.scenes.length - 1].words") == "Read ch 7"   # the call to action, last
    assert page.locator("#vl-lines, #vl-cta").count() == 0
    page.click("[data-testid=vl-back-to-post]")
    page.wait_for_selector("#designer.open")
    assert page.input_value("#dz-layout") == "new-chapter"
    # choose again: the AI is asked for a clearly different design
    import time
    asked = len(fake_ollama.requests)
    page.click("#dz-aibtn")
    sent = ""                       # 19 Dec: wait for the design request itself; the post-kind request comes first
    for _ in range(150):
        sent = "\n".join(r["messages"][-1]["content"] for r in fake_ollama.requests[asked:])
        if "clearly different" in sent:
            break
        time.sleep(0.1)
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


def test_settings_online_ai_service(page, fake_ai):
    """21 Dec: choose ChatGPT, Claude or Gemini, paste its key, pick a model."""
    page.click("#tab-settings")
    page.wait_for_function("document.getElementById('set-ai-service').options.length === 4")
    assert page.input_value("[data-testid=set-ai-service]") == "ollama"
    assert page.locator("#set-ai-keyrow").is_hidden()
    assert "nothing leaves your computer" in page.inner_text("[data-testid=set-ai-service-note]")
    page.select_option("[data-testid=set-ai-service]", "anthropic")
    page.wait_for_selector("#set-ai-keyrow", state="visible")
    assert "charges for what you use" in page.inner_text("[data-testid=set-ai-service-note]")
    page.wait_for_function("document.getElementById('set-model-status').textContent.includes('No key for Claude')")
    page.fill("[data-testid=set-ai-key]", "sk-anthropic-secret-1234")
    page.click("[data-testid=set-ai-key-save]")
    page.wait_for_function("document.getElementById('set-model').options.length === 1")
    assert "ends in 1234" in page.get_attribute("[data-testid=set-ai-key]", "placeholder")
    assert page.input_value("[data-testid=set-ai-key]") == ""                     # the key isn't shown again
    page.click("[data-testid=set-model-use]")
    page.wait_for_function("document.getElementById('set-model-status').textContent === 'In use: claude-fake'")
    page.select_option("[data-testid=set-ai-service]", "ollama")                  # back to Local
    page.wait_for_function("document.getElementById('set-model').options.length === 2")
    assert page.locator("#set-ai-keyrow").is_hidden()
    assert not page.errors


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


def test_save_and_go_to_publish_then_buffer_drafts(page, fake_ollama, fake_buffer, approved_images, api, workspace):
    """18 Dec: publishing has its own page in the menu; the post draft only has Save and go to Publish."""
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
    assert page.locator("[data-testid=pp-pub]").count() == 0                          # no Publish in the draft
    page.check("#pp-plats input[value=YouTube]")
    page.click("text=Suggest one image")
    page.wait_for_selector("#pp-chosen .ppimg >> text=best match", timeout=10000)
    page.click("[data-testid=pp-to-publish]")
    page.wait_for_selector("#view-publish.active")
    page.wait_for_selector("[data-testid=pub-what-Instagram]")
    assert page.input_value("[data-testid=pub-what-Instagram]") == "pic"
    assert "Video (as a Reel): 2026-12-17 120000 Character Reveal" in page.inner_text("[data-testid=pub-what-Instagram]")
    assert page.locator("[data-pub]").count() == 1                                     # only Buffer platforms
    assert page.input_value("[data-testid=pub-cap-Instagram]") == "Fake answer."
    assert page.input_value("[data-testid=pub-when]") == "draft"                       # the safe choice first
    page.select_option("[data-testid=pub-when]", "now")
    page.click("[data-testid=pub-send]")
    page.wait_for_selector("[data-testid=pub-status] >> text=goes live straight away")
    assert fake_buffer.posts == []                                                     # asks before posting now
    page.select_option("[data-testid=pub-when]", "draft")
    page.fill("[data-testid=pub-cap-Instagram]", "Edited on the Publish page")
    page.click("[data-testid=pub-send]")
    page.wait_for_selector("[data-testid=pub-result-Instagram] >> text=Saved as a draft in Buffer", timeout=10000)
    assert fake_buffer.posts[0]["text"] == "Edited on the Publish page" and fake_buffer.posts[0]["saveToDraft"] is True
    page.wait_for_selector("[data-testid=pb-item] >> text=sent")
    assert len(api.posts_list()) == 1                                                  # saved once, then updated
    assert api.post_open(api.posts_list()[0]["path"])["captions"]["Instagram"] == "Edited on the Publish page"
    page.click("[data-testid=pub-check]")
    page.wait_for_selector("[data-testid=pub-result-Instagram] >> text=Posted", timeout=8000)


def test_publish_page_with_no_posts_and_no_key(page):
    page.click("#tab-publish")
    page.wait_for_selector("[data-testid=pb-list] >> text=No saved posts yet")
    assert "No Buffer key yet" in page.inner_text("[data-testid=pb-svc-note]")
    page.click("[data-testid=pb-svc-note] button")
    page.wait_for_selector("#view-settings.active")


def test_video_timeline_drag_the_cover_and_the_words(page, composer_library):
    """18 Dec: the cover scene couldn't be moved; words could only go top, middle or bottom."""
    page.evaluate("showTab('video')")
    page.wait_for_selector("#vl-cards .vl-card")
    page.select_option("#vl-cover", "Media/Book Covers/Lantern Road/lantern-road.png")
    first = page.get_attribute("#vl-cards .vl-card >> nth=0", "data-id")
    page.click("#vl-cards .vl-card >> nth=0")                                        # opens in the editor
    page.wait_for_function(f"vl.tl && vl.id === '{first}'")
    page.wait_for_selector("#vl-tl:not([hidden]) .tl-clip.pic")
    last = page.evaluate("vl.tl.scenes.length - 1")
    assert page.evaluate(f"vl.tl.scenes[{last}].pic") == "cover"
    page.click(f"#vl-tl .tl-clip.pic[data-i='{last}']")
    page.wait_for_function("vl.frame && vl.frame.cover === true")
    assert page.inner_text("#tl-pos label").startswith("Size")
    page.locator("[data-testid=tl-frame]").scroll_into_view_if_needed()
    box = page.locator("[data-testid=tl-frame]").bounding_box()
    cx, cy = box["x"] + box["width"] * 0.5, box["y"] + box["height"] * 0.3
    page.mouse.move(cx, cy)
    page.mouse.down()
    page.mouse.move(cx - 40, cy + 60, steps=5)
    page.mouse.up()
    pos = page.evaluate(f"vl.tl.scenes[{last}].pos")
    assert pos and pos[0] < 0.4 and pos[1] > 0.5                                    # the cover moved left and down
    page.fill("[data-testid=tl-words]", "Out now")
    page.dispatch_event("[data-testid=tl-words]", "change")
    page.wait_for_selector("[data-testid=tl-wordbox]:not([hidden])", timeout=8000)
    page.locator("[data-testid=tl-frame]").scroll_into_view_if_needed()
    box = page.locator("[data-testid=tl-frame]").bounding_box()
    wb = page.locator("[data-testid=tl-wordbox]").bounding_box()
    wx, wy = wb["x"] + wb["width"] / 2, wb["y"] + wb["height"] / 2
    page.mouse.move(wx, wy)
    page.mouse.down()
    page.mouse.move(wx, box["y"] + box["height"] * 0.9, steps=5)
    page.mouse.up()
    at = page.evaluate(f"vl.tl.scenes[{last}].at")
    assert isinstance(at, list) and at[1] > 0.8                                        # dragged near the bottom
    assert page.evaluate(f"vl.tl.scenes[{last}].pos") == pos                          # the cover stayed put
    assert page.input_value("#tl-props select[data-k=at]") == "custom"
    page.locator("[data-testid=tl-speed]").scroll_into_view_if_needed()                # 20 Dec: Word speed
    assert page.inner_text("[data-testid=tl-speed-v]") == "normal"
    page.eval_on_selector("[data-testid=tl-speed]", "e => { e.value = '1.5'; e.dispatchEvent(new Event('input'));"
                                                    " e.dispatchEvent(new Event('change')); }")
    assert page.evaluate(f"vl.tl.scenes[{last}].speed") == 1.5
    page.wait_for_function("document.querySelector('[data-testid=tl-speed-v]').textContent.startsWith('faster')")
    assert page.input_value("#tl-props select[data-k=look]") == "plain"              # 21 Dec: Word look
    page.select_option("#tl-props select[data-k=look]", "drip")
    assert page.evaluate(f"vl.tl.scenes[{last}].look") == "drip"
    assert "drip" not in page.eval_on_selector_all("#tl-props select[data-k=text] option", "o => o.map(x => x.value)")


def test_quote_style_opens_the_timeline_from_your_lines(page, composer_library):
    """19 Dec: every style opens in the editor; quote and talking styles start with example scenes to type over."""
    page.evaluate("showTab('video')")
    page.wait_for_selector("#vl-cards .vl-card[data-id=talk-sad]")
    page.click("#vl-cards .vl-card[data-id=talk-sad]")
    page.wait_for_function("vl.tl && vl.tl.script && vl.tl.scenes.filter(s => s.say).length === 3")
    assert page.is_visible("[data-testid=vl-tl]") and page.locator("[data-testid=vl-script]").count() == 0
    assert page.locator("#vl-tl .tl-clip.words").count() == 3                       # one per example line
    assert page.is_visible("[data-testid=tl-look]") and page.locator("[data-testid=tl-save]").count() == 0
    page.click("#vl-tl .tl-clip.pic[data-i='1']")
    assert page.input_value("[data-testid=tl-who]") != ""                           # who says it
    assert page.locator("#tl-props select[data-k=at]").count() == 1 and page.locator("#tl-props select[data-k=line]").count() == 0
    page.fill("[data-testid=tl-words]", "We walk in it anyway.")
    page.fill("[data-testid=tl-who]", "Orrin")
    assert page.evaluate("[vl.tl.scenes[1].say, vl.tl.scenes[1].who]") == ["We walk in it anyway.", "Orrin"]
    page.click("#vl-tl button:has-text('Add scene after')")
    assert page.evaluate("[vl.tl.scenes[2].say, vl.tl.scenes[2].who]") == ["Your words", "Orrin"]   # another line
    page.click("[data-testid=vl-edit]")                                             # close and open: kept
    assert page.is_hidden("[data-testid=vl-tl]")
    page.click("[data-testid=vl-edit]")
    assert page.evaluate("vl.tl.scenes[1].say") == "We walk in it anyway."
    page.click("#vl-cards .vl-card[data-id=narrated]")                              # narrated: no speaker
    page.wait_for_function("vl.tl && vl.id === 'narrated' && vl.tl.scenes.some(s => s.say)")
    page.click("#vl-tl .tl-clip.pic[data-i='0']")
    assert page.locator("[data-testid=tl-who]").count() == 0


def test_add_a_picture_from_all_my_media(page, composer_library):
    page.evaluate("showTab('video')")
    page.wait_for_selector("#vl-cards .vl-card")
    assert page.input_value("#vl-kind") == "all"
    page.wait_for_selector("[data-testid=vl-add] optgroup[label='Emblems']", state="attached")
    groups = page.eval_on_selector_all("[data-testid=vl-add] optgroup", "g => g.map(x => x.label)")
    assert {"Backgrounds", "Book Covers", "Characters", "Emblems", "Elements"} <= set(groups)
    page.select_option("[data-testid=vl-add]", "Media/Emblems/House Vale/vale-crest.png")
    assert page.evaluate("vl.pics.map(p => p.path)") == ["Media/Emblems/House Vale/vale-crest.png"]
    page.select_option("#vl-kind", "character")                                        # one folder still works
    page.wait_for_function("!document.querySelector('[data-testid=vl-add] optgroup')")


def _tone(path, seconds, freq=440):
    import subprocess
    import pytest
    import animate
    try:
        ff = animate.ffmpeg_path()
    except Exception:
        pytest.skip("needs ffmpeg")
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([ff, "-y", "-v", "error", "-f", "lavfi", "-i", f"sine=frequency={freq}", "-t", str(seconds), str(path)],
                   check=True)
    return path


def test_song_editor_start_end_fades_and_volume(page, api, workspace, monkeypatch):
    """19 Dec: drag the song's start and end on its whole waveform; fades and volume go with the video."""
    song = _tone(workspace / "song.wav", 20)

    def pick(kind):
        api._video_files[kind] = str(song)
        return {"name": "song.wav"}
    monkeypatch.setattr(api, "video_pick_file", pick)
    page.evaluate("showTab('video')")
    page.click("text=Choose music or sound")
    page.wait_for_selector("[data-testid=vl-song]:not([hidden])", timeout=10000)
    page.locator("[data-testid=vl-songwave]").scroll_into_view_if_needed()
    box = page.locator("[data-testid=vl-songwave]").bounding_box()
    y = box["y"] + box["height"] / 2
    page.mouse.move(box["x"] + 1, y)                                    # the start line, at 0 s
    page.mouse.down()
    page.mouse.move(box["x"] + box["width"] * .25, y, steps=5)
    page.mouse.up()
    page.mouse.move(box["x"] + box["width"] - 1, y)                     # the end line, at 20 s
    page.mouse.down()
    page.mouse.move(box["x"] + box["width"] * .75, y, steps=5)
    page.mouse.up()
    assert abs(float(page.input_value("#vl-start")) - 5) < .5 and abs(float(page.input_value("#vl-length")) - 10) < .5
    page.mouse.move(box["x"] + box["width"] * .5, y)                    # between them: both move
    page.mouse.down()
    page.mouse.move(box["x"] + box["width"] * .6, y, steps=5)
    page.mouse.up()
    assert abs(float(page.input_value("#vl-start")) - 7) < .5 and abs(float(page.input_value("#vl-length")) - 10) < .5
    page.fill("[data-testid=vl-fadein]", "1")
    page.fill("[data-testid=vl-fadeout]", "2")
    page.evaluate("document.querySelector('[data-testid=vl-songvol]').value = 50")
    assert page.evaluate("vlSongSettings()") == {"volume": .5, "fade_in": 1, "fade_out": 2}
    page.click("text=Clear")
    page.wait_for_selector("[data-testid=vl-song]", state="hidden", timeout=5000)   # after the app forgets the song


def test_sound_effects_and_live_preview(page, api, composer_library, workspace, monkeypatch):
    """19 Dec: your sound effects on the timeline, and the timeline playing in the window."""
    _tone(workspace / "Media" / "Sound Effects" / "boom.wav", .4, 120)
    page.evaluate("showTab('video')")
    page.wait_for_selector("#vl-cards .vl-card")
    first = page.get_attribute("#vl-cards .vl-card >> nth=0", "data-id")
    page.click("#vl-cards .vl-card >> nth=0")
    page.wait_for_function(f"vl.tl && vl.id === '{first}'")
    page.select_option("[data-testid=vl-add]", "Media/Characters/Mira/mira-cutout.png")
    page.select_option("#vl-cover", "Media/Book Covers/Lantern Road/lantern-road.png")
    page.wait_for_selector("#vl-tl:not([hidden]) .tl-clip.pic")
    page.wait_for_selector("[data-testid=tl-sfxpick] >> option[value='Media/Sound Effects/boom.wav']", state="attached")
    page.wait_for_timeout(300)                                          # the editor settles (music, sounds)
    rb = page.evaluate("""(() => { const r = document.querySelector('#vl-tl .tl-row.ruler'); r.scrollIntoView({block: 'center'});
                          const b = r.getBoundingClientRect(); return {x: b.x, y: b.y}; })()""")
    pps = page.evaluate("vl.pps")
    page.mouse.click(rb["x"] + 70 + 2 * pps, rb["y"] + 8)              # the playhead to 2 s
    page.wait_for_function("Math.abs(vl.playT - 2) < .2")
    page.click("[data-testid=tl-sfxadd]")
    assert page.locator("[data-testid=tl-sfx]").count() == 1
    assert abs(page.evaluate("vl.sfx[0].at") - 2) < .2
    clip = page.locator("[data-testid=tl-sfx]")
    clip.scroll_into_view_if_needed()
    cb = clip.bounding_box()
    page.mouse.move(cb["x"] + 5, cb["y"] + 10)
    page.mouse.down()
    page.mouse.move(cb["x"] + 5 + pps, cb["y"] + 10, steps=5)          # one second later
    page.mouse.up()
    assert abs(page.evaluate("vl.sfx[0].at") - 3) < .25
    page.evaluate("vlSfxSet('volume', 50)")
    assert page.evaluate("vl.sfx[0].volume") == .5
    # the live preview
    page.evaluate("vlLiveSeek(0)")
    page.click("[data-testid=tl-play]")
    page.wait_for_function("vl.playT > .4", timeout=15000)
    assert page.inner_text("[data-testid=tl-play]") == "Pause"
    assert page.evaluate("live.parts.scenes.length === vl.tl.scenes.length")
    page.click("[data-testid=tl-play]")
    assert page.inner_text("[data-testid=tl-play]") == "Play"
    page.evaluate("""(async () => { const t = vlLiveTimes(), i = vl.tl.scenes.findIndex(s => s.pic !== 'black');
                                    await vlLiveSeek((t[i][0] + t[i][1]) / 2); })()""")     # a scene with a picture
    lit = page.evaluate("""(() => { const c = document.getElementById('tl-live'), d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data;
                           let n = 0; for (let i = 0; i < d.length; i += 4) n += d[i] + d[i + 1] + d[i + 2]; return n; })()""")
    assert lit > 0                                                       # the picture is drawn
    assert page.inner_text("[data-testid=tl-time]").endswith(" s")
    # the sound effect and song settings go with the made video
    seen = {}
    monkeypatch.setattr(api, "video_layout_start", lambda spec, preview=False: seen.update(spec) or {"id": "x"})
    monkeypatch.setattr(api, "chat_poll", lambda job: {"done": True, "error": "", "path": "", "seconds": 0})
    page.click("[data-testid=vl-make]")
    page.wait_for_function("!chatBusy")
    assert seen["sfx"] == [{"path": "Media/Sound Effects/boom.wav", "at": page.evaluate("vl.sfx[0].at"), "volume": .5}]
    assert seen["song"] == {"volume": 1, "fade_in": 0, "fade_out": .4}
    page.click("[data-testid=tl-sfx]")
    page.click("[data-testid=tl-sfxdrop]")
    assert page.locator("[data-testid=tl-sfx]").count() == 0
    assert not page.errors


def test_swap_to_a_picture_from_any_folder(page, composer_library):
    """19 Dec: Swap picture only listed the layer's own folder."""
    page.click("nav >> text=Designer")
    page.wait_for_function("document.getElementById('dz-img').src.startsWith('data:image/jpeg')", timeout=10000)
    i = page.evaluate("D.sizes[dzSz].layers.findIndex(l => l.type === 'image' && l.kind === 'character')")
    assert i >= 0
    page.evaluate(f"dzSelect({i})")
    page.click("#dz-props >> text=Swap picture")
    page.wait_for_selector("#dz-pick.open")
    assert page.get_attribute("[data-testid=dz-pickfolders] button[data-k=character]", "aria-pressed") == "true"
    page.click("[data-testid=dz-pickfolders] button[data-k=background]")             # another folder
    page.wait_for_selector("#dz-pickgrid[data-kind=background]")
    names = page.eval_on_selector_all("#dz-pickgrid .card > div", "d => d.map(x => x.textContent)")
    assert "river-night.png" in names
    page.click("[data-testid=dz-pickfolders] button[data-k=all]")                    # every folder
    page.wait_for_selector("#dz-pickgrid[data-kind=all]")
    names = page.eval_on_selector_all("#dz-pickgrid .card > div", "d => d.map(x => x.textContent)")
    assert "river-night.png" in names and "lantern-road.png" in names and "mira-cutout.png" in names
    page.click("#dz-pickgrid .card:has-text('river-night.png')")
    page.wait_for_selector("#dz-pick:not(.open)", state="attached")
    l = page.evaluate(f"D.sizes[dzSz].layers[{i}]")
    assert (l.get("src") or page.evaluate(f"D.picks[{l.get('slot')!r}]")) == "Media/Backgrounds/river-night.png"


def test_new_blank_layout_built_and_saved(page, composer_library, workspace):
    """20 Dec: start a layout from a plain black canvas, build it, save it as your own."""
    page.click("nav >> text=Designer")
    page.wait_for_function("document.getElementById('dz-img').src.startsWith('data:image/jpeg')", timeout=10000)
    page.click("[data-testid=dz-blank]")
    page.wait_for_function("D.layout === 'blank' && D.sizes['4:5'].layers.length === 0")
    assert page.input_value("#dz-layout") == "blank"
    page.click("[data-testid=dz-background]")                                       # adds a background
    page.wait_for_selector("#dz-pickgrid[data-kind=background]")
    page.click("#dz-pickgrid .card >> nth=0")
    page.wait_for_function("D.sizes['4:5'].layers.length === 1 && D.sizes['4:5'].layers[0].kind === 'background'")
    page.click("button[onclick='dzAddText()']")
    page.wait_for_function("D.sizes['4:5'].layers.some(l => l.type === 'text')")
    page.click("button[onclick='dzShowSaveLayout()']")
    page.fill("#dz-lname", "My blank start")
    page.fill("#dz-lwhen", "Any announcement")
    page.click("#dz-savelayout button.primary")
    page.wait_for_function("D.layout === 'own-my-blank-start'")
    page.wait_for_function("document.getElementById('dz-layout').value === 'own-my-blank-start'")   # set after the list reloads
    assert (workspace / "Branding" / "Layouts" / "My blank start.json").is_file()
    assert not page.errors


def test_change_background_and_textured_lettering_in_designer(page, composer_library):
    page.click("nav >> text=Designer")
    page.wait_for_function("document.getElementById('dz-img').src.startsWith('data:image/jpeg')", timeout=10000)
    page.click("[data-testid=dz-background]")
    page.click("#dz-pickgrid > * >> nth=0")
    page.wait_for_function("Object.keys(D.picks).some(k => (D.picks[k] || '').startsWith('Media/Backgrounds/'))")
