import json
from pathlib import Path

from PIL import Image

import composer
import db
import reels

LAYOUTS = Path(composer.__file__).parent / "layouts"


def test_videos_use_your_background_and_corners_when_you_have_them(tmp_path):
    config = {"workspace_dir": str(tmp_path)}
    assert reels.own_background(config, "x") == ""
    assert reels.frame_corners(config, (540, 960)) is None
    media = db.workspace_path(config) / "Media"
    for folder, name in (("Backgrounds", "Background 1.png"), ("Elements", "brocade corner Element.png")):
        (media / folder).mkdir(parents=True, exist_ok=True)
        Image.new("RGBA", (200, 100), (150, 20, 20, 255)).save(media / folder / name)
    assert reels.own_background(config, "x").endswith("Background 1.png")
    mask = reels.frame_corners(config, (540, 960))
    assert mask.size == (540, 960) and mask.getpixel((30, 30)) > 0 and mask.getpixel((270, 480)) == 0


def test_new_movements_and_scene_changes_render(tmp_path):
    size = (108, 192)
    back = Image.new("RGB", size, (40, 0, 6))
    art = tmp_path / "a.png"
    Image.new("RGBA", (300, 500), (150, 40, 40, 255)).save(art)
    pic = reels.Picture(str(art), "face", size, back)
    for move in reels.MOVES:
        assert pic.view(size, move, .5, 1.0).size == size, move
    old, new = Image.new("RGB", size, (200, 0, 0)), Image.new("RGB", size, (0, 0, 200))
    for kind in reels.CHANGES:
        for k in (0.0, .5, 1.0):
            assert reels.scene_change(kind, old, new, k, size, 1, 3).size == size, kind
    assert reels.scene_change("wipe_right", old, new, 1.0, size, 1, 0).getpixel((50, 100)) == (0, 0, 200)
    clean = reels.clean_scene({"move": "spiral", "enter": "tear"})
    assert clean["move"] == "spiral" and clean["enter"] == "tear"
