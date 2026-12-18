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
