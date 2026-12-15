from datetime import datetime, timedelta, timezone

from bson import ObjectId


def test_speaker_confirmation(client, db, meeting):
    path = f"/meetings/{meeting['_id']}"
    members = meeting["attendees"]
    page = client.get(path)
    assert page.status_code == 200
    assert b"Sentence number 0" in page.data
    assert b"9 December 2026" in page.data
    assert b"@Ben" in page.data
    assert b'name="evidence-did-0" value="0"' in page.data
    assert client.post(path + "/speakers", data={"speaker-0": str(ObjectId())}).status_code == 400
    assert client.post(path + "/speakers", data={"speaker-0": ""}).status_code == 302
    state = db.meetings.find_one({})
    assert state["status"] == "transcribed"
    assert not state["clusters"][0]["flag"]
    assert state["confirmed"]
    assert db.sentences.find_one({"n": 0})["speaker"] is None
    assert db.sentences.find_one({"n": 1})["speaker"] == members[1]
    assert client.post(path + "/approve").status_code == 400


def test_sentence_edit_and_approval(client, db, meeting):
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
    assert client.post(path + "/approve").status_code == 400
    assert client.post(path + "/speakers", data={"speaker-0": str(meeting["owner"])}).status_code == 302
    assert not db.meetings.find_one({})["stale"]
    assert db.sentences.find_one({"n": 0})["speaker"] == meeting["attendees"][1]
    db.meetings.update_one({}, {"$set": {"status": "ready"}})
    assert client.post(path + "/approve").status_code == 302
    assert db.meetings.find_one({})["approver"] == meeting["owner"]
    assert db.meetings.find_one({})["status"] == "approved"


def test_report_edit_and_retry(client, db, meeting):
    path = f"/meetings/{meeting['_id']}"
    form = {"member": str(meeting["owner"]), "did-0": "An edited item", "new-doing": "New item"}
    assert client.post(path + "/report", data={"member": form["member"]}).status_code == 400
    assert client.post(path + "/report", data={**form, "evidence-did-0": "9"}).status_code == 400
    assert client.post(path + "/report", data={**form, "evidence-did-0": "0"}).status_code == 302
    update = db.reports.find_one({})["updates"][0]
    assert update["did"][0]["evidence"] == [0]
    assert update["doing"][0]["evidence"] == []
    assert update["edited"]
    db.meetings.update_one({}, {"$set": {"status": "posted", "stale": True}})
    form.update({"doing-0": "New item", "delete-did-0": "on", "new-doing": ""})
    assert client.post(path + "/report", data=form).status_code == 302
    assert db.meetings.find_one({})["status"] == "posted"
    assert not db.reports.find_one({})["updates"][0]["did"]
    db.meetings.update_one({}, {"$set": {"stale": False}})
    del form["did-0"]
    assert client.post(path + "/report", data=form).status_code == 302
    assert db.meetings.find_one({})["status"] == "approved"
    db.meetings.update_one({}, {"$set": {
        "status": "failed", "error": "discord failed", "step": "approved", "attempts": 3,
    }})
    assert b"discord failed" in client.get(path).data
    assert client.post(path + "/retry").status_code == 302
    updated = db.meetings.find_one({})
    assert (updated["status"], updated["attempts"], updated["error"], updated["step"]) == ("approved", 0, None, None)


def test_concurrent_review_action(client, db, meeting):
    path = f"/meetings/{meeting['_id']}/approve"
    db.meeting_edits.insert_one({
        "_id": meeting["_id"], "expires": datetime.now(timezone.utc) + timedelta(minutes=1),
        "token": ObjectId(),
    })
    assert client.post(path).status_code == 400
    assert db.meetings.find_one({})["status"] == "ready"


def test_playback_controls_when_audio_route_is_available(app, anon, db, meeting, owner):
    @app.get("/meetings/<meeting_id>/audio")
    def test_audio(meeting_id):
        return "", 200

    db.meetings.update_one({}, {"$set": {"audio.play": ObjectId()}})
    anon.post("/account/login", data={"email": owner["email"], "password": "test-password"})
    response = anon.get(f"/meetings/{meeting['_id']}")
    assert b"#t=0,1" in response.data
    assert b'data-start="0" data-end="1"' in response.data


def test_discord_preview_strings_and_limits(app, db, meeting):
    from review.routes import discord_preview

    report = db.reports.find_one()
    report["updates"][0]["did"][0]["text"] = "x" * 1100
    names = {member["_id"]: member for member in db.members.find()}
    meeting["approver"] = meeting["attendees"][1]
    with app.test_request_context():
        preview = discord_preview(meeting, report, names)
    assert preview["content"] == "# Standup Report - 9 December 2026\nAda <@123456>"
    assert preview["allowed_mentions"] == {"users": ["123456"]}
    assert preview["cards"][0]["footer"] == "Reviewed by Ben"
    assert len(preview["cards"][0]["description"]) <= 1000
    assert preview["cards"][0]["description"].endswith(preview["cards"][0]["url"])
