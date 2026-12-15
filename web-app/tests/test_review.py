from bson import ObjectId


def test_speaker_confirmation(client, db, meeting):
    path = f"/meetings/{meeting['_id']}"
    members = meeting["attendees"]
    page = client.get(path)
    assert page.status_code == 200
    assert b"Sentence number 0" in page.data
    assert client.post(path + "/speakers", data={"speaker-0": str(ObjectId())}).status_code == 400
    assert client.post(path + "/speakers", data={"speaker-0": ""}).status_code == 302
    state = db.meetings.find_one({})
    assert state["status"] == "transcribed"
    assert not state["clusters"][0]["flag"]
    assert state["confirmed"]
    assert db.sentences.find_one({"n": 0})["speaker"] is None
    assert db.sentences.find_one({"n": 1})["speaker"] == members[1]


def test_sentence_edit(client, db, meeting):
    path = f"/meetings/{meeting['_id']}"
    url = path + "/sentences/0"
    form = {"text": "Corrected sentence", "speaker": str(meeting["attendees"][1])}
    assert client.post(url, data={"speaker": ""}).status_code == 400
    assert client.post(path + "/sentences/99", data=form).status_code == 404
    assert client.post(url, data=form).status_code == 302
    assert db.meetings.find_one({})["stale"]
    sentence = db.sentences.find_one({"n": 0})
    assert sentence["edited"] and not sentence["flag"]
    assert sentence["text"] == form["text"]
    assert client.post(path + "/speakers", data={"speaker-0": str(meeting["owner"])}).status_code == 302
    assert not db.meetings.find_one({})["stale"]
    assert db.sentences.find_one({"n": 0})["speaker"] == meeting["attendees"][1]


def test_retry(client, db, meeting):
    path = f"/meetings/{meeting['_id']}"
    db.meetings.update_one({}, {"$set": {
        "status": "failed", "error": "discord failed", "step": "approved", "attempts": 3,
    }})
    assert b"discord failed" in client.get(path).data
    assert client.post(path + "/retry").status_code == 302
    updated = db.meetings.find_one({})
    assert (updated["status"], updated["attempts"], updated["error"], updated["step"]) == ("approved", 0, None, None)
