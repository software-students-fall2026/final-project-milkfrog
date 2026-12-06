import os
from datetime import datetime, timezone
from uuid import uuid4

import pytest
from bson import ObjectId
from pymongo import MongoClient
from werkzeug.security import generate_password_hash

from app import create_app


@pytest.fixture
def db():
    uri = os.getenv("MONGO_URI", "mongodb://localhost:27017")
    with MongoClient(uri, serverSelectionTimeoutMS=2500) as client:
        client.admin.command("ping")
        name = "standup_test_" + uuid4().hex
        yield client[name]
        client.drop_database(name)


@pytest.fixture
def app(db):
    return create_app({
        "TESTING": True, "SECRET_KEY": "test-key", "INVITE": "test-invite",
        "MONGO_URI": os.getenv("MONGO_URI", "mongodb://localhost:27017"),
        "MONGO_DB": db.name, "WTF_CSRF_ENABLED": False,
    })


@pytest.fixture
def owner(db):
    member = {
        "_id": ObjectId(), "name": "Ada", "email": "ada@example.test",
        "password": generate_password_hash("test-password"), "github": None,
        "discord": None, "recording": datetime.now(timezone.utc), "voice": None,
    }
    db.members.insert_one(member)
    return member


@pytest.fixture
def anon(app):
    return app.test_client()


@pytest.fixture
def client(anon, owner):
    result = anon.post("/account/login", data={"email": owner["email"], "password": "test-password"})
    assert result.status_code == 302
    return anon


@pytest.fixture
def meeting(db, owner):
    guest_member = {
        "_id": ObjectId(), "name": "Ben", "email": "ben@example.test", "password": None,
        "github": None, "discord": "123456", "recording": owner["recording"], "voice": None,
    }
    db.members.insert_one(guest_member)
    record = {
        "_id": ObjectId(), "owner": owner["_id"], "attendees": [owner["_id"], guest_member["_id"]],
        "title": "Test standup", "date": datetime(2026, 12, 10, 1, tzinfo=timezone.utc),
        "status": "ready", "mode": "upload", "guests": 0, "language": "en", "consent": owner["recording"],
        "clusters": [{"n": 0, "speaker": owner["_id"], "score": .83, "second": .46, "flag": True, "seconds": 3.0}],
        "tracks": 1, "audio": {"raw": None, "play": None, "seconds": 3.0}, "attempts": 0,
        "step": None, "error": None, "locked": None, "stale": False, "confirmed": None,
        "approver": None, "discord": None,
    }
    db.meetings.insert_one(record)
    for n in range(2):
        db.sentences.insert_one({
            "meeting": record["_id"], "n": n, "start": n, "end": n + 1, "text": f"Sentence number {n}",
            "speaker": owner["_id"] if n == 0 else guest_member["_id"], "cluster": 0,
            "flag": True, "edited": n == 1, "track": "mix",
        })
    db.reports.insert_one({
        "meeting": record["_id"], "model": "fake",
        "updates": [{
            "member": owner["_id"], "note": None, "edited": False,
            "did": [{"text": "Initial draft", "evidence": [0]}], "doing": [], "blockers": [],
        }],
    })
    return record
