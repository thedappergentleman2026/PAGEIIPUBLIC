"""Reading the model's image choice (posts.parse_picks)."""
import posts

C = [{"id": 1, "rel_path": "Media/a.png", "filename": "a.png", "category": "X", "description": ""},
     {"id": 2, "rel_path": "Media/b.png", "filename": "b.png", "category": "X", "description": ""},
     {"id": 3, "rel_path": "Media/c.png", "filename": "c.png", "category": "X", "description": ""}]


def ids(picks):
    return [p["id"] for p in picks]


def test_plain_json_keeps_order_and_reason():
    picks = posts.parse_picks('{"images": [{"id": 2, "why": "mood"}, {"id": 1, "why": "face"}]}', C, 3)
    assert ids(picks) == [2, 1] and picks[0]["why"] == "mood"


def test_json_inside_chatter_and_fences():
    assert ids(posts.parse_picks('Sure!\n```json\n{"images": [{"id": "3"}]}\n```', C, 3)) == [3]


def test_only_offered_images_no_duplicates_and_max():
    assert ids(posts.parse_picks('{"images": [{"id": 99}, {"id": 1}, {"id": 1}, {"id": 2}, {"id": 3}]}', C, 2)) == [1, 2]


def test_file_name_instead_of_id():
    assert ids(posts.parse_picks('{"images": [{"id": "b.png"}]}', C, 3)) == [2]


def test_unreadable_answer_gives_nothing():
    assert posts.parse_picks("I like the second one", C, 3) == []
    assert posts.parse_picks('{"images": "b.png"}', C, 3) == []
    assert posts.parse_picks("", C, 3) == []
