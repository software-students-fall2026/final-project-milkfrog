from pathlib import Path
from runpy import run_path

from bson import json_util


def test_fixture_loader_keeps_only_data_for_status(db, meeting, tmp_path):
    path = Path(__file__).resolve().parents[2] / "fixtures" / "load.py"
    load_fixture = run_path(str(path))["load_fixture"]
    data = {
        "members": list(db.members.find()), "meeting": meeting,
        "sentences": list(db.sentences.find()), "report": db.reports.find_one({}),
    }
    fixture = json_util.loads(json_util.dumps(data))
    sample = tmp_path / "sample.m4a"
    sample.write_bytes(b"synthetic audio placeholder for GridFS")
    for status in ("new", "uploaded", "naming", "transcribed", "ready", "approved", "posted", "failed"):
        meeting_id = load_fixture(db, fixture, sample, status)
        stored = db.meetings.find_one({"_id": meeting_id})
        assert stored["status"] == status
        assert db.meetings.count_documents({}) == 1
        assert (stored["audio"]["raw"] is None) == (status == "new")
        assert bool(db.reports.count_documents({})) == (status in {"ready", "approved", "posted"})
        if status in {"new", "uploaded", "failed"}:
            assert not db.sentences.count_documents({})
            assert not stored["clusters"]
