"""Run from web-app/tests with the team's isolated MongoDB fixture, from PR02 on."""

from pathlib import Path
from runpy import run_path

import pytest
from bson import json_util
from gridfs import GridFSBucket


FIXTURES = Path(__file__).resolve().parents[2] / "fixtures"


@pytest.fixture(scope="module")
def load_fixture():
    return run_path(str(FIXTURES / "load.py"))["load_fixture"]


@pytest.fixture
def shared():
    return json_util.loads((FIXTURES / "meeting.json").read_text(encoding="utf-8"))


@pytest.fixture
def sample(tmp_path):
    path = tmp_path / "sample.m4a"
    path.write_bytes(b"synthetic storage test")
    return path


def test_ready_replay_replaces_both_streams_without_orphan_chunks(db, shared, sample, load_fixture):
    bucket = GridFSBucket(db, bucket_name="audio")
    meeting = shared["meetings"][0]
    key = {"meeting": meeting["_id"]}
    # Replace a multi-chunk file with a short file under the same name.
    for payload in (bytes(range(256)) * 1100, b"replacement"):
        sample.write_bytes(payload)
        assert load_fixture(db, shared, sample, "ready") == meeting["_id"]
        saved = db.meetings.find_one({"_id": meeting["_id"]})
        audio = saved["audio"]
        assert audio["seconds"] == meeting["audio"]["seconds"]
        assert audio["raw"] != audio["play"]
        current = {audio["raw"], audio["play"]}
        assert set(db["audio.files"].distinct("_id")) == current
        assert set(db["audio.chunks"].distinct("files_id")) == current
        for kind in ("raw", "play"):
            with bucket.open_download_stream(audio[kind]) as stream:
                assert stream.filename == sample.name
                assert stream.metadata == {"kind": kind, **key}
                assert stream.read() == payload
        assert list(db.sentences.find(key).sort("n")) == sorted(shared["sentences"], key=lambda s: s["n"])
        assert list(db.reports.find(key)) == shared["reports"]
        assert list(db.members.find().sort("_id")) == sorted(shared["members"], key=lambda m: m["_id"])


def test_rollback_cleans_only_the_loaded_meeting(db, meeting, shared, sample, load_fixture):
    # The team fixture is a different meeting with its own transcript and report.
    bucket = GridFSBucket(db, bucket_name="audio")
    other = {"meeting": meeting["_id"]}
    original = bucket.upload_from_stream(sample.name, b"other meeting", metadata={"kind": "raw", **other})
    db.meetings.update_one({"_id": meeting["_id"]}, {"$set": {"audio.raw": original}})

    def other_records():
        return (db.meetings.find_one({"_id": meeting["_id"]}),
                list(db.sentences.find(other).sort("n")), db.reports.find_one(other))

    before = other_records()
    target = load_fixture(db, shared, sample, "ready")
    assert target != meeting["_id"]
    load_fixture(db, shared, sample, "failed")
    failed = db.meetings.find_one({"_id": target})
    assert (failed["attempts"], failed["step"], failed["error"]) == (3, "uploaded", "stt failed")
    assert failed["audio"]["play"] is None and failed["audio"]["seconds"] is None
    assert failed["confirmed"] is None and not failed["clusters"]
    assert set(db["audio.files"].distinct("_id")) == {original, failed["audio"]["raw"]}
    assert not db.sentences.count_documents({"meeting": target})
    assert not db.reports.count_documents({"meeting": target})
    assert other_records() == before

    # A new meeting must be loadable without a sample file.
    load_fixture(db, shared, sample.with_name("not-supplied.m4a"), "new")
    new = db.meetings.find_one({"_id": target})
    assert new["audio"] == {"raw": None, "play": None, "seconds": None}
    assert (new["tracks"], new["attempts"], new["step"], new["error"]) == (None, 0, None, None)
    assert db["audio.files"].distinct("_id") == [original]
    assert db["audio.chunks"].distinct("files_id") == [original]
    with bucket.open_download_stream(original) as stream:
        assert stream.read() == b"other meeting"
    assert other_records() == before


def test_singular_fixture_applies_confirmation_and_approval_defaults(db, shared, sample, load_fixture):
    meeting = dict(shared["meetings"][0], confirmed=None, approver=None, tracks=None)
    fixture = {"meeting": meeting, "report": shared["reports"][0],
               "members": shared["members"], "sentences": shared["sentences"]}
    for status, confirmed, approver in (
        ("naming", None, None),
        ("transcribed", meeting["date"], None),
        ("approved", meeting["date"], meeting["owner"]),
    ):
        load_fixture(db, fixture, sample, status)
        saved = db.meetings.find_one({"_id": meeting["_id"]})
        assert (saved["confirmed"], saved["approver"]) == (confirmed, approver)
        assert saved["tracks"] == 1
        assert saved["clusters"] == meeting["clusters"]
    assert db.reports.find_one({"meeting": meeting["_id"]}) == fixture["report"]


def test_reopening_posted_meeting_removes_publication_state(db, shared, sample, load_fixture):
    meeting = shared["meetings"][0]
    reviewer = meeting["attendees"][1]
    meeting.update(approver=reviewer, discord="987654321", stale=True, locked=meeting["date"])
    key = {"_id": meeting["_id"]}
    load_fixture(db, shared, sample, "posted")
    posted = db.meetings.find_one(key)
    assert posted["confirmed"] == meeting["confirmed"]
    assert (posted["approver"], posted["discord"]) == (reviewer, "987654321")
    assert posted["locked"] is None and posted["stale"] is False
    load_fixture(db, shared, sample, "ready")
    reopened = db.meetings.find_one(key)
    assert reopened["confirmed"] == meeting["confirmed"]
    assert reopened["approver"] is None and reopened["discord"] is None
    assert db.reports.find_one({"meeting": meeting["_id"]}) == shared["reports"][0]
