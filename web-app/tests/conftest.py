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
