from datetime import datetime, timedelta, timezone
from functools import wraps

from bson import ObjectId
from flask import abort, current_app, g
from gridfs import GridFSBucket
from pymongo import MongoClient
from pymongo.errors import DuplicateKeyError


def data():
    if "mongo" not in g:
        g.mongo = MongoClient(current_app.config["MONGO_URI"])
    return g.mongo[current_app.config["MONGO_DB"]]


def files():
    return GridFSBucket(data(), bucket_name="audio")


def close_db(error=None):
    client = g.pop("mongo", None)
    if client is not None:
        client.close()


def object_id(value):
    if not ObjectId.is_valid(value):
        abort(400, "Invalid ID.")
    return ObjectId(value)


def meeting_by_id(value):
    meeting = data().meetings.find_one({"_id": object_id(value)})
    if meeting is None:
        abort(404, "Meeting not found.")
    return meeting


def change_meeting(meeting, values, extra=None):
    query = {"_id": meeting["_id"], "status": meeting["status"]}
    query.update(extra or {})
    result = data().meetings.update_one(query, {"$set": values})
    return bool(result.matched_count)


def meeting_edit(view):
    """Keep web edits to the same meeting from overlapping across requests."""
    @wraps(view)
    def edit(meeting_id, **values):
        locks = data().meeting_edits
        meeting_key = object_id(meeting_id)
        token = ObjectId()
        now = datetime.now(timezone.utc)
        try:
            locks.update_one(
                {"_id": meeting_key, "expires": {"$lte": now}},
                {"$set": {"token": token, "expires": now + timedelta(minutes=3)}},
                upsert=True,
            )
        except DuplicateKeyError:
            abort(400, "Someone is editing this meeting. Refresh the page.")
        try:
            return view(meeting_id, **values)
        finally:
            locks.delete_one({"_id": meeting_key, "token": token})
    return edit
