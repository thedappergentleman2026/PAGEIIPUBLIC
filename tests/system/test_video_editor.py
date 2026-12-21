"""19 Dec, the video editor like Canva or CapCut: the song's start and end, fades and volume; your sound effects on
the timeline; and the pieces the live preview plays in the window."""
import array
import subprocess
import time

import pytest

import animate
import db
import reels


def ffmpeg():
    try:
        return animate.ffmpeg_path()
    except Exception:
        pytest.skip("needs ffmpeg")


def sound(path, source, seconds):
    subprocess.run([ffmpeg(), "-y", "-v", "error", "-f", "lavfi", "-i", source, "-t", str(seconds), str(path)],
                   check=True)
    return path


# ---------- the sound, as ffmpeg is told ----------
def test_song_settings_are_kept_in_range():
    assert reels.clean_song(None) == {"volume": 1.0, "fade_in": 0.0, "fade_out": .4}   # as before
    assert reels.clean_song({"volume": 3, "fade_in": -1, "fade_out": "x"}) == {"volume": 1.5, "fade_in": 0.0,
                                                                                 "fade_out": .4}


def test_song_alone_fades_out_at_the_end_as_before():
    args = reels.audio_args("song.mp3", 2.0, 10.0)
    graph = args[args.index("-filter_complex") + 1]
    assert args[:4] == ["-ss", "2.000", "-i", "song.mp3"] and "[mix]" in args
    assert "afade=t=out:st=9.60:d=0.40" in graph and "afade=t=in" not in graph and "atrim" not in graph


def test_song_volume_fades_and_end():
    args = reels.audio_args("song.mp3", 0.0, 10.0, {"volume": .5, "fade_in": 2, "fade_out": 1}, song_len=6.0)
    graph = args[args.index("-filter_complex") + 1]
    assert "volume=0.500" in graph and "afade=t=in:st=0:d=2.00" in graph
    assert "atrim=0:6.000" in graph and "afade=t=out:st=5.00:d=1.00" in graph       # stops where you ended it


def test_sound_effects_go_in_at_their_moment(tmp_path):
    boom = sound(tmp_path / "boom.wav", "sine=frequency=80", .5)
    (tmp_path / "notes.txt").write_text("not a sound")
    sfx = reels.clean_sfx([{"path": str(boom), "at": 1.5, "volume": 2}, {"path": str(tmp_path / "gone.wav"), "at": 1},
                           {"path": str(tmp_path / "notes.txt"), "at": 1}, {"path": str(boom), "at": 9.99}])
    assert [x["at"] for x in sfx] == [1.5, 9.99] and sfx[0]["volume"] == 1.5
    args = reels.audio_args("song.mp3", 0.0, 10.0, None, sfx)
    graph = args[args.index("-filter_complex") + 1]
    assert "adelay=1500|1500" in graph and "amix=inputs=2" in graph and ",volume=2" in graph
    assert args.count("-i") == 2                                     # the one at the very end is left out
    only = reels.audio_args("", 0.0, 10.0, None, sfx[:1])
    assert only.count("-i") == 1 and "amix" not in only[only.index("-filter_complex") + 1]
    assert reels.audio_args("", 0.0, 10.0) == []


def _loudness(path, start, end):
    data = array.array("h", subprocess.run(
        [ffmpeg(), "-v", "error", "-ss", str(start), "-t", str(end - start), "-i", str(path), "-ac", "1", "-ar", "8000",
         "-f", "s16le", "-"], capture_output=True).stdout)
    return max((abs(v) for v in data), default=0)


def test_sound_effect_is_heard_in_the_made_video(api, composer_library, workspace):
    song = sound(workspace / "song.wav", "sine=frequency=440", 8)
    fx = workspace / "Media" / "Sound Effects"
    fx.mkdir(parents=True, exist_ok=True)
    sound(fx / "boom.wav", "sine=frequency=200", .3)
    api._video_files["audio"] = str(song)
    scenes = api.video_layout_get("horror-quote")["scenes"][:3]
    for s in scenes:
        s["seconds"] = 1.0
    spec = {"layout": "horror-quote", "pictures": [{"path": "Media/Characters/Mira/mira-cutout.png", "face": None}],
            "cover": "Media/Book Covers/Lantern Road/lantern-road.png", "backdrop": "", "lines": [], "cta": "",
            "start": 0, "song_seconds": 0, "beat": -1, "scenes": scenes,
            "song": {"volume": 0}, "sfx": [{"path": "Media/Sound Effects/boom.wav", "at": 1.5, "volume": 1}]}
    r = api.video_layout_start(spec, True)
    job = api._jobs[r["id"]]
    for _ in range(600):
        if job["done"]:
            break
        time.sleep(.1)
    assert job["done"] and not job["error"], job["error"]
    out = db.workspace_path(api._config) / job["path"]
    assert _loudness(out, .2, 1.3) < 300                             # the song is turned all the way down
    assert _loudness(out, 1.5, 1.75) > 1500                          # the boom, where you put it


# ---------- your sound effects and the song, for the window ----------
def test_sound_effects_folder_lists_your_sounds(api, workspace):
    assert api.video_sfx_list() == [] and (workspace / "Media" / "Sound Effects").is_dir()   # made for you
    fx = workspace / "Media" / "Sound Effects" / "Hits"
    fx.mkdir(parents=True)
    sound(fx / "hit.wav", "sine=frequency=300", .4)
    (fx / "readme.txt").write_text("x")
    rows = api.video_sfx_list()
    assert [r["name"] for r in rows] == ["Hits/hit.wav"] and rows[0]["path"] == "Media/Sound Effects/Hits/hit.wav"
    assert abs(rows[0]["seconds"] - .4) < .05
    assert api.video_sfx_data(rows[0]["path"]).startswith("data:audio/wav;base64,")
    with pytest.raises(ValueError):
        api.video_sfx_data("Media/Sound Effects/Hits/readme.txt")
    with pytest.raises(ValueError):
        api.video_sfx_data("../outside.wav")


def test_whole_song_waveform(api, workspace):
    assert api.video_song_wave() is None                             # no song chosen
    api._video_files["audio"] = str(sound(workspace / "song.wav", "sine=frequency=440", 12))
    w = api.video_song_wave()
    assert abs(w["seconds"] - 12) < .1 and 1000 < len(w["peaks"]) <= 1600


# ---------- the live preview's pieces ----------
def test_live_preview_pieces(api, composer_library):
    scenes = [{"pic": 0, "focus": "face", "move": "push", "seconds": 1.2, "words": "Out now", "at": "top", "text": "letters"},
              {"pic": 0, "focus": "face", "move": "pull", "seconds": 1.0},
              {"pic": "cover", "move": "still", "seconds": 2.0, "pos": [.4, .5], "zoom": .8}]
    spec = {"layout": "horror-quote", "scenes": scenes, "lines": [], "cta": "Read chapter 7",
            "pictures": [{"path": "Media/Characters/Mira/mira-cutout.png", "face": [.5, .2]}],
            "cover": "Media/Book Covers/Lantern Road/lantern-road.png", "backdrop": ""}
    d = api.video_live(spec)
    assert d["size"] == [360, 640] and len(d["images"]) == 2          # the same picture is sent once
    a, b, c = d["scenes"]
    assert a["img"] == b["img"] == 0 and c["img"] == 1 and c["cover"] is True
    assert all(x.startswith("data:image/jpeg") for x in d["images"])
    assert b["frames"] == []                                           # no words
    times = [f["t"] for f in a["frames"]]
    assert times == sorted(times) and len(times) > 4 and times[0] == 0   # letter by letter: many changes
    shown = [f for f in a["frames"] if f["src"]]
    assert shown and all(f["src"].startswith("data:image/png") and len(f["box"]) == 4 for f in shown)
    assert shown[-1]["box"][1] < 320                                   # at the top
    widths = [f["box"][2] - f["box"][0] for f in shown]
    assert widths[0] < widths[-1]                                      # the letters arrive one by one
    cta = [f for f in c["frames"] if f["src"]]
    assert cta and cta[-1]["box"][3] > 480                             # the call to action, at the bottom
    with pytest.raises(ValueError):
        api.video_live({**spec, "scenes": []})


def test_live_preview_shows_the_real_word_effect(api, composer_library):
    pics = [{"path": "Media/Characters/Mira/mira-cutout.png", "face": None}]
    def frames(how):
        sc = [{"pic": 0, "seconds": 2.0, "words": "Have you started reading?", "text": how}]
        return api.video_live({"layout": "horror-quote", "scenes": sc, "pictures": pics, "cover": "", "backdrop": ""})["scenes"][0]["frames"]
    fade, drip = frames("fade"), frames("drip")
    assert len(drip) > len(fade) and [f["src"] for f in drip] != [f["src"] for f in fade]


def test_word_look_is_separate_from_how_words_appear(api, composer_library):
    """21 Dec: Word effect (how the words appear) and Word look (Dripping, Shiver, Glitch, Struck through) are two
    choices, so typed words can drip. Scenes saved with the old one menu look the same as before."""
    assert reels.clean_scene({"words": "x", "text": "type", "look": "drip"})[("text")] == "type"
    assert reels.clean_scene({"words": "x", "text": "type", "look": "drip"})["look"] == "drip"
    for old, new in {"drip": ("slam", "drip"), "shiver": ("fade", "shiver"), "glitch": ("fade", "glitch"),
                     "strike": ("fade", "strike")}.items():
        c = reels.clean_scene({"words": "x", "text": old})
        assert (c["text"], c["look"]) == new
    c = reels.clean_scene({"words": "x", "text": "nope", "look": "nope"})
    assert (c["text"], c["look"]) == ("fade", "plain")
    hq = [sc for sc in api.video_layout_get("horror-quote")["scenes"] if "text" in sc]
    assert hq and all(sc["text"] in reels.TEXTS and sc["look"] in reels.LOOKS for sc in hq)
    assert any(sc["look"] == "drip" and sc["text"] == "slam" for sc in hq)          # the style still drips
    pics = [{"path": "Media/Characters/Mira/mira-cutout.png", "face": None}]
    def frames(text, look):
        sc = [{"pic": 0, "seconds": 2.5, "words": "Have you started reading?", "text": text, "look": look}]
        return api.video_live({"layout": "horror-quote", "scenes": sc, "pictures": pics, "cover": "", "backdrop": ""})["scenes"][0]["frames"]
    typed, typed_drip = frames("type", "plain"), frames("type", "drip")
    assert [f["src"] for f in typed_drip] != [f["src"] for f in typed]             # the drips show
    low = lambda fr: max(f["box"][3] for f in fr if f.get("box"))                 # the lowest ink
    assert low(typed_drip) > low(typed)                                             # they run down below the words
    old = frames("drip", "plain")                                                   # saved before 21 Dec
    assert [f["src"] for f in old] == [f["src"] for f in frames("slam", "drip")]


def test_word_speed_slider_makes_words_come_in_slower_or_faster(api, composer_library):
    """20 Dec: each scene's Word speed (half to double) changes how fast its words come in, in the live preview and so
    in the made video, which draws them the same way."""
    pics = [{"path": "Media/Characters/Mira/mira-cutout.png", "face": None}]
    def last_word_in(speed):
        sc = [{"pic": 0, "seconds": 4.0, "words": "one two three four five", "text": "words", "speed": speed}]
        fr = api.video_live({"layout": "horror-quote", "scenes": sc, "pictures": pics, "cover": "", "backdrop": ""})
        return max(f["t"] for f in fr["scenes"][0]["frames"] if f["src"] and f["t"] < 3.5)
    assert last_word_in(.5) > last_word_in(1) + .5 > last_word_in(2) + .8
    assert reels.clean_scene({"words": "x", "speed": 9})["speed"] == 2.0          # kept between half and double
    assert reels.clean_scene({"words": "x", "speed": "fast"})["speed"] == 1.0
    assert "speed" not in reels.clean_scene({"pic": 0})                           # no words, no speed


def test_live_preview_quote_and_narrated_words(api, composer_library):
    pics = [{"path": "Media/Characters/Mira/mira-cutout.png", "face": None}]
    told = api.video_script_scenes("quote-sad", ["The rain never stops."])["scenes"]
    d = api.video_live({"layout": "quote-sad", "scenes": told, "pictures": pics, "cover": "", "backdrop": ""})
    panel = [f for f in d["scenes"][0]["frames"] if f["src"]]
    assert panel and panel[-1]["box"][1] > 320                         # the quote panel, low down
    told = api.video_script_scenes("narrated", ["Once upon a time"])["scenes"]
    d = api.video_live({"layout": "narrated", "scenes": told, "pictures": pics, "cover": "", "backdrop": ""})
    shown = [f for f in d["scenes"][0]["frames"] if f["src"]]
    assert len({f["src"] for f in shown}) >= 4                           # one word at a time


def test_cut_to_the_beat_uses_the_editors_scenes(api, composer_library, workspace):
    """19 Dec: with the Words section gone, every timing mode takes its words from the editor's scenes."""
    clicks = "aevalsrc='if(lt(mod(t,0.5),0.04),sin(2*PI*150*t),0)'"            # 120 beats a minute
    api._video_files["audio"] = str(sound(workspace / "song.wav", clicks, 8))
    told = api.video_script_scenes("quote-sad", ["The rain never stops.", "Then we walk in it."])["scenes"]
    spec = {"layout": "quote-sad", "pictures": [{"path": "Media/Characters/Mira/mira-cutout.png", "face": None}],
            "cover": "Media/Book Covers/Lantern Road/lantern-road.png", "backdrop": "", "lines": [], "cta": "",
            "start": 0, "song_seconds": 0, "beat": 2, "scenes": told}
    r = api.video_layout_start(spec, True)
    job = api._jobs[r["id"]]
    for _ in range(900):
        if job["done"]:
            break
        time.sleep(.1)
    assert job["done"] and not job["error"], job["error"]           # no lines needed: the scenes carry the words
