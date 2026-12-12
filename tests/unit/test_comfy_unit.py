"""comfy.py: finding the nodes in a workflow, preparing a copy, cleaning the model's prompt."""
import json
import pytest
import comfy
from helpers import ROOT_DIR

WF = json.loads((ROOT_DIR / "tests" / "fixtures" / "comfy_workflow.json").read_text(encoding="utf-8"))


def test_find_nodes():
    n = comfy.find_nodes(WF)
    assert n == {"sampler": "3", "seed_key": "seed", "positive": "6", "negative": "7", "save": "9"}


def test_prepare_changes_a_copy_only():
    before = json.dumps(WF, sort_keys=True)
    w, n = comfy.prepare(WF, "  red roses, black ribbon ", seed=42)
    assert json.dumps(WF, sort_keys=True) == before                      # your workflow is never changed
    assert w["6"]["inputs"]["text"] == "red roses, black ribbon"
    assert w["7"]["inputs"]["text"].startswith("ORIGINAL-NEGATIVE, blurry, ") and comfy.NEGATIVE_EXTRA in w["7"]["inputs"]["text"]
    assert w["3"]["inputs"]["seed"] == 42 and w["9"]["inputs"]["filename_prefix"] == "SocialApp"
    assert w["5"] == WF["5"]                                             # size untouched
    w2, _ = comfy.prepare(w, "x", seed=1)
    assert w2["7"]["inputs"]["text"].count(comfy.NEGATIVE_EXTRA) == 1    # not added twice


def test_text_encoder_device():
    wf = json.loads(json.dumps(WF))
    wf["10"] = {"inputs": {"clip_name": "made-up-te.safetensors", "type": "stable_diffusion", "device": "default"},
                "class_type": "CLIPLoader", "_meta": {"title": "Load CLIP"}}
    w, _ = comfy.prepare(wf, "x", seed=1, text_encoder_device="cpu")
    assert w["10"]["inputs"]["device"] == "cpu" and wf["10"]["inputs"]["device"] == "default"
    w, _ = comfy.prepare(wf, "x", seed=1)                              # not asked: left as it is
    assert w["10"]["inputs"]["device"] == "default"


def test_not_api_format_is_refused():
    with pytest.raises(ValueError, match="API format"):
        comfy.find_nodes({"nodes": [], "links": []})                     # the normal (non-API) save
    bad = json.loads(json.dumps(WF))
    del bad["9"]
    with pytest.raises(ValueError, match="Save Image"):
        comfy.find_nodes(bad)


def test_clean_prompt():
    assert comfy.clean_prompt('Prompt: "red roses,\n black ribbon"') == "red roses, black ribbon"
    assert comfy.clean_prompt("```\ncandles, gold filigree\n```") == "candles, gold filigree"
    assert comfy.clean_prompt("   ") == ""
