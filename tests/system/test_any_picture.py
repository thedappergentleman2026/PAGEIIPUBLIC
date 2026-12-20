"""19 Dec: swap to any picture: very large pictures get a smaller working copy (your original is never changed), in
the designer, its chooser and videos."""
from PIL import Image

import api as api_module
import composer
import db


def big(workspace, monkeypatch, rel="Media/Characters/Mira/huge-mira.png", alpha=True):
    """A picture that counts as very large: the limit is lowered for the test, so it needn't be 60 million pixels."""
    monkeypatch.setattr(composer, "HUGE_PIXELS", 10_000)
    monkeypatch.setattr(composer, "SMALL_SIDE", 60)
    p = workspace / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    im = Image.new("RGBA" if alpha else "RGB", (300, 200), (200, 30, 30, 0) if alpha else (200, 30, 30))
    if alpha:
        im.paste((200, 30, 30, 255), (100, 50, 200, 150))
    im.save(p)
    return p


def test_small_copy_of_a_very_large_picture(config, workspace, monkeypatch):
    p = big(workspace, monkeypatch)
    before = p.read_bytes()
    out = composer.small_copy(config, p)
    assert out != p and out.parent == db.app_data_path(config) / "smaller"
    with Image.open(out) as im:
        assert max(im.size) <= 60 and im.mode == "RGBA" and im.getpixel((0, 0))[3] == 0   # see-through kept
    assert p.read_bytes() == before                                    # your original is never changed
    assert composer.small_copy(config, p) == out                       # made once
    small = workspace / "Media" / "Elements" / "small.png"
    small.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (50, 50)).save(small)
    assert composer.small_copy(config, small) == small                 # an ordinary picture as it is


def test_designer_can_use_a_very_large_picture(api, config, conn, workspace, monkeypatch):
    p = big(workspace, monkeypatch)
    import workspace as ws_mod
    ws_mod.scan(conn, config)
    im = composer._source(config, "Media/Characters/Mira/huge-mira.png")
    assert max(im.size) <= 60                                          # no "too large" error
    row = next(r for r in api.design_assets("character") if r["filename"] == "huge-mira.png")
    assert row["big"] is True and row["too_big"] is False              # offered, not greyed out
    assert api.thumb("Media/Characters/Mira/huge-mira.png") == ""      # lists don't make copies
    assert api.thumb("Media/Characters/Mira/huge-mira.png", 160, True).startswith("data:image/jpeg")   # the chooser does


def test_videos_use_the_smaller_copy(api, composer_library, workspace, monkeypatch):
    big(workspace, monkeypatch, "Media/Backgrounds/huge-night.jpg", alpha=False)
    spec = {"layout": "horror-quote", "scenes": [{"pic": 0, "seconds": 1.0, "words": "Hi"}],
            "pictures": [{"path": "Media/Backgrounds/huge-night.jpg", "face": None}], "cover": "", "backdrop": "",
            "lines": [], "cta": ""}
    d = api.video_live(spec)
    assert d["scenes"][0]["img"] == 0                                  # drawn from the working copy
    assert api._picture("Media/Backgrounds/huge-night.jpg").endswith(".png")
    assert ".app_data" in api._picture("Media/Backgrounds/huge-night.jpg")
