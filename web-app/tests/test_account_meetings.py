from io import BytesIO

from bson import ObjectId

from app import create_app


def test_health_and_login_required():
    client = create_app({"TESTING": True, "SECRET_KEY": "unit-test"}).test_client()
    assert client.get("/health").json == {"ok": True}
    assert client.get("/meetings").location.startswith("/account/login")
    assert client.get("/account/login").status_code == 200
    assert client.post("/account/register").status_code == 400


def test_registration(anon, db):
    assert anon.get("/account/register").status_code == 200
    form = {"name": "Cai", "email": "CAI@example.test", "password": "test-password"}
    assert anon.post("/account/register", data=form).status_code == 400
    form["invite"] = "test-invite"
    assert anon.post("/account/register", data=form).location == "/consent"
    assert anon.post("/account/register", data=form).status_code == 400
    member = db.members.find_one({"email": "cai@example.test"})
    assert member["password"] != form["password"]
    assert anon.get("/consent").status_code == 200
    assert anon.post("/account/logout").location == "/account/login"
    assert anon.post("/account/login", data={"email": form["email"], "password": "wrong"}).status_code == 400


def test_members_and_voice(client, db, owner):
    assert client.get("/members").status_code == 200
    assert client.post("/members", data={"discord": "name#1"}).status_code == 400
    assert client.post("/members", data={"discord": "1234", "github": "ada"}).status_code == 302
    assert client.get("/voice").status_code == 200
    assert client.post("/voice").status_code == 403
    assert client.post("/consent", data={"recording": "on", "voice": "on"}).status_code == 302
    assert client.post("/voice").status_code == 400
    response = client.post("/voice", data={"audio": (BytesIO(b"demo"), "voice.m4a")})
    assert response.location == "/voice"
    voiceprint = db.voiceprints.find_one({"member": owner["_id"]})
    assert voiceprint["status"] == "pending"
    assert db["audio.files"].find_one({"_id": voiceprint["audio"]})["metadata"]["kind"] == "enroll"
    assert client.get("/voice").status_code == 200
    assert client.post("/voice/delete").status_code == 302
    assert not db.voiceprints.count_documents({})
    assert not db["audio.files"].count_documents({})
    assert db.members.find_one({"_id": owner["_id"]})["voice"] is None


def test_meeting_lifecycle(client, db, owner):
    assert client.get("/meetings").status_code == 200
    assert client.get("/meetings/new").status_code == 200
    form = {"title": "Weekly standup", "language": "en", "mode": "upload", "guests": "1"}
    assert client.post("/meetings/new", data=form).status_code == 400
    form["consent"] = "on"
    assert client.post("/meetings/new", data={**form, "guests": "none"}).status_code == 400
    assert client.post("/meetings/new", data={**form, "attendees": str(ObjectId())}).status_code == 400
    response = client.post("/meetings/new", data=form)
    meeting = db.meetings.find_one({})
    detail = f"/meetings/{meeting['_id']}"
    assert meeting["attendees"] == [owner["_id"]]
    assert response.location == detail + "/upload"
    assert client.get(detail).status_code == 200
    assert client.get(response.location).status_code == 200
    assert client.post(response.location, data={"tracks": "5"}).status_code == 400
    assert client.post(response.location, data={"audio": (BytesIO(), "empty.m4a")}).status_code == 400
    assert client.post(response.location, data={"audio": (BytesIO(b"demo"), "demo.m4a")}).location == detail
    assert db.meetings.find_one({})["status"] == "uploaded"
    assert client.post(response.location).status_code == 400
    assert client.get(detail).status_code == 200
    assert client.post(detail + "/delete").status_code == 400
    db.meetings.update_one({}, {"$set": {"status": "failed", "discord": "12345"}})
    db.reports.insert_one({"meeting": meeting["_id"]})
    db.sentences.insert_one({"meeting": meeting["_id"]})
    assert client.post(detail + "/delete").status_code == 302
    assert not any(db[name].count_documents({}) for name in ("meetings", "reports", "sentences", "audio.files", "audio.chunks"))
    assert client.get(detail).status_code == 404
    assert client.get("/meetings/not-an-id").status_code == 400
    db.members.update_one({"_id": owner["_id"]}, {"$set": {"recording": None}})
    assert client.get("/meetings/new").location == "/consent"


def test_csrf_token_is_required():
    client = create_app({"TESTING": True, "SECRET_KEY": "unit-test"}).test_client()
    response = client.post("/account/register", data={"name": "Missing token"})
    assert response.status_code == 400
    assert b"CSRF token is missing" in response.data


def test_audio_size_limit(client, db, meeting, monkeypatch):
    monkeypatch.setattr("meetings.routes.MAX_AUDIO", 4)
    db.meetings.update_one({}, {"$set": {"status": "new"}})
    response = client.post(
        f"/meetings/{meeting['_id']}/upload",
        data={"audio": (BytesIO(b"too big"), "demo.m4a")},
    )
    assert response.status_code == 413
    assert db.meetings.find_one({})["status"] == "new"
    assert db["audio.files"].count_documents({}) == 0
