"""Cross-meeting and per-sentence editing invariants."""

from bson import ObjectId
import pytest


def test_edit_does_not_touch_the_same_index_in_another_meeting(client, db, meeting):
    original = db.sentences.find_one({"meeting": meeting["_id"], "n": 0})
    other = {**original, "_id": ObjectId(), "meeting": ObjectId()}
    db.sentences.insert_one(other)
    db.meetings.update_one({"_id": meeting["_id"]}, {"$set": {"status": "posted"}})
    corrected = "原文 correction & follow-up"
    path = f"/meetings/{meeting['_id']}"
    result = client.post(path + "/sentences/0", data={"speaker": "", "text": corrected})
    assert result.location == path
    assert db.sentences.find_one({"_id": other["_id"]}) == other

    current = db.sentences.find_one({"_id": original["_id"]})
    expected = {**original, "speaker": None, "text": corrected, "flag": False, "edited": True}
    assert current == expected
    row = db.meetings.find_one({"_id": meeting["_id"]})
    assert row["status"] == "posted"
    assert row["stale"] is True
    html = client.get(path).get_data(as_text=True)
    assert "Guest 0" in html and "correction &amp; follow-up" in html
    assert "Confirm speakers to regenerate the report." in html


@pytest.mark.parametrize("invalid", [
    {"text": "No speaker provided"},
    {"text": "Wrong participant", "speaker": str(ObjectId())},
    {"text": " \n\t ", "speaker": ""},
])
def test_rejected_edit_does_not_change_the_sentence_or_report(client, db, meeting, invalid):
    key = {"meeting": meeting["_id"]}
    before = db.sentences.find_one({**key, "n": 0})
    report = db.reports.find_one(key)
    result = client.post(f"/meetings/{meeting['_id']}/sentences/0", data=invalid)
    assert result.status_code == 400
    assert db.sentences.find_one({"_id": before["_id"]}) == before
    assert db.reports.find_one(key) == report
    assert not db.meetings.find_one({"_id": meeting["_id"]})["stale"]
