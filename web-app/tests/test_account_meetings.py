from io import BytesIO

import pytest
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


@pytest.fixture
def meeting_form():
    return {
        "title": "Weekly standup",
        "language": "en",
        "mode": "upload",
        "guests": "1",
        "consent": "on",
    }


def test_create_meeting_in_upload_mode(client, db, owner, meeting_form):
    assert client.get("/meetings").status_code == 200
    assert client.get("/meetings/new").status_code == 200
    response = client.post("/meetings/new", data=meeting_form)
    saved = db.meetings.find_one({"owner": owner["_id"]})
    assert saved["attendees"] == [owner["_id"]]
    assert saved["status"] == "new"
    assert response.location == f"/meetings/{saved['_id']}/upload"
    assert client.get(response.location).status_code == 200


def test_recording_notice_must_be_acknowledged(client, db, meeting_form):
    meeting_form.pop("consent")
    response = client.post("/meetings/new", data=meeting_form)
    assert response.status_code == 400
    assert db.meetings.count_documents({}) == 0


@pytest.mark.parametrize("field,value", [("guests", "none"), ("attendees", str(ObjectId()))])
def test_meeting_rejects_invalid_participants(client, db, meeting_form, field, value):
    meeting_form[field] = value
    response = client.post("/meetings/new", data=meeting_form)
    assert response.status_code == 400
    assert db.meetings.count_documents({}) == 0


@pytest.fixture
def upload_path(client, meeting_form):
    return client.post("/meetings/new", data=meeting_form).location


def test_invalid_upload_leaves_meeting_new(client, db, upload_path):
    response = client.post(upload_path, data={"tracks": "5"})
    assert response.status_code == 400
    response = client.post(upload_path, data={"audio": (BytesIO(), "empty.m4a")})
    assert response.status_code == 400
    assert db.meetings.find_one({})["status"] == "new"
    assert db["audio.files"].count_documents({}) == 0


def test_accept_audio_once(client, db, upload_path):
    detail_path = upload_path.removesuffix("/upload")
    assert client.get(detail_path).status_code == 200
    response = client.post(upload_path, data={"audio": (BytesIO(b"demo"), "demo.m4a")})
    assert response.location == detail_path
    saved = db.meetings.find_one({})
    assert saved["status"] == "uploaded"
    assert db["audio.files"].find_one({"_id": saved["audio"]["raw"]}) is not None
    assert client.post(upload_path).status_code == 400
    assert client.get(detail_path).status_code == 200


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
