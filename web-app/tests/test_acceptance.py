"""Supplementary acceptance checks for this stage of the local review."""

from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path
from runpy import run_path
from urllib.parse import urlsplit

import pytest
from bson import ObjectId


LOADER = Path(__file__).resolve().parents[2] / "fixtures" / "load.py"


def detail(meeting):
    return f"/meetings/{meeting['_id']}"


def page(client, meeting):
    response = client.get(detail(meeting))
    assert response.status_code == 200
    return response.get_data(as_text=True)


def test_anonymous_upload_is_redirected_before_any_write(anon, db, meeting):
    key = {"_id": meeting["_id"]}
    db.meetings.update_one(key, {"$set": {"status": "new"}})
    url = detail(meeting) + "/upload"
    for response in (anon.get(detail(meeting)), anon.post(url, data={
        "audio": (BytesIO(b"test bytes"), "sample.m4a"),
    })):
        assert response.status_code == 302
        assert urlsplit(response.location).path == "/account/login"
    assert db.meetings.find_one(key)["status"] == "new"
    assert db["audio.files"].count_documents({"metadata.meeting": meeting["_id"]}) == 0
    assert db.meeting_edits.find_one(key) is None


def test_upload_form_and_processing_state(client, db, meeting):
    key = {"_id": meeting["_id"]}
    db.meetings.update_one(key, {"$set": {"status": "new"}})
    url = detail(meeting) + "/upload"
    assert f'href="{url}"' in page(client, meeting)
    form = client.get(url).get_data(as_text=True)
    assert 'enctype="multipart/form-data"' in form and 'name="audio"' in form
    response = client.post(url, data={
        "tracks": "2", "audio": (BytesIO(b"test bytes"), "sample.m4a"),
    })
    assert response.location == detail(meeting)
    stored = db.meetings.find_one(key)
    assert (stored["status"], stored["tracks"]) == ("uploaded", 2)
    audio = db["audio.files"].find_one({"_id": stored["audio"]["raw"]})
    assert audio["metadata"] == {"kind": "raw", "meeting": meeting["_id"]}
    busy = page(client, meeting)
    assert 'http-equiv="refresh" content="5"' in busy
    assert f'href="{url}"' not in busy and "Delete meeting" not in busy


def test_missing_report_does_not_clear_existing_fixture(app, db, meeting, tmp_path):
    load_fixture = run_path(str(LOADER))["load_fixture"]
    key = {"meeting": meeting["_id"]}
    before = db.reports.find_one(key)
    sentences = list(db.sentences.find(key).sort("n"))
    fixture = {"meetings": [meeting], "members": [], "sentences": []}
    with pytest.raises(ValueError, match="report"):
        load_fixture(db, fixture, tmp_path / "missing.m4a", "ready")
    assert db.reports.find_one(key) == before
    assert list(db.sentences.find(key).sort("n")) == sentences


def test_failed_retry_releases_expired_lease_and_can_resume_transcription(app, client, db, meeting):
    key = {"_id": meeting["_id"]}
    db.meeting_edits.insert_one({
        **key, "token": ObjectId(), "expires": datetime.now(timezone.utc) - timedelta(minutes=1),
    })
    db.meetings.update_one(key, {"$set": {
        "status": "failed", "step": None, "error": "No resume point", "attempts": 3,
    }})
    url = detail(meeting) + "/retry"
    assert client.post(url).status_code == 400
    assert db.meeting_edits.find_one(key) is None
    assert db.meetings.find_one(key)["attempts"] == 3
    db.meetings.update_one(key, {"$set": {"step": "transcribed"}})
    assert client.post(url).location == detail(meeting)
    saved = db.meetings.find_one(key)
    assert (saved["status"], saved["attempts"], saved["step"], saved["error"]) == (
        "transcribed", 0, None, None,
    )
    assert db.meeting_edits.find_one(key) is None


def test_transcript_distinguishes_guests_and_unassigned_text(app, client, db, meeting):
    key = {"meeting": meeting["_id"]}
    db.sentences.update_one({**key, "n": 0}, {"$set": {
        "speaker": None, "cluster": 7, "text": "Design <draft> & review",
    }})
    db.sentences.update_one({**key, "n": 1}, {"$set": {"speaker": None, "cluster": None}})
    html = page(client, meeting)
    assert "Guest 7" in html and "Unassigned" in html
    assert "Design &lt;draft&gt; &amp; review" in html
    assert html.index('id="sentence-0"') < html.index('id="sentence-1"')
    if "review.sentence" not in app.view_functions:
        assert "/sentences/0" not in html


def test_incomplete_cluster_selection_cannot_partially_reassign_sentences(app, client, db, meeting):
    key = {"_id": meeting["_id"]}
    extra = {**meeting["clusters"][0], "n": 1}
    db.meetings.update_one(key, {"$push": {"clusters": extra}})
    before = db.meetings.find_one(key)["clusters"]
    response = client.post(detail(meeting) + "/speakers", data={"speaker-0": ""})
    assert response.status_code == 400
    assert db.meetings.find_one(key)["clusters"] == before
    first = db.sentences.find_one({"meeting": meeting["_id"], "n": 0})
    assert first["speaker"] == meeting["owner"]
    assert db.meeting_edits.find_one(key) is None


def test_text_only_edit_preserves_report_freshness_and_stops_when_busy(app, client, db, meeting):
    key = {"_id": meeting["_id"]}
    query = {"meeting": meeting["_id"], "n": 0}
    url = detail(meeting) + "/sentences/0"
    form = {"speaker": str(meeting["owner"]), "text": "   Spelling corrected.   "}
    assert client.post(url, data=form).location == detail(meeting)
    assert not db.meetings.find_one(key)["stale"]
    assert db.sentences.find_one(query)["text"] == "Spelling corrected."
    db.meetings.update_one(key, {"$set": {"status": "summarizing"}})
    assert client.post(url, data={**form, "text": "Busy edit"}).status_code == 400
    assert db.sentences.find_one(query)["text"] == "Spelling corrected."
