"""Load the shared, synthetic meeting into a local development database."""

import argparse
import os
from pathlib import Path

from bson import json_util
from dotenv import load_dotenv
from gridfs import GridFSBucket
from pymongo import MongoClient

HERE = Path(__file__).resolve().parent
STATUSES = ("new", "uploaded", "naming", "transcribed", "ready", "approved", "posted", "failed")


def fixture_documents(fixture):
    meeting = fixture.get("meeting") or fixture["meetings"][0]
    report = fixture.get("report")
    if report is None and fixture.get("reports"):
        report = fixture["reports"][0]
    return meeting, report


def load_fixture(db, fixture, sample, status):
    meeting, report = fixture_documents(fixture)
    meeting = dict(meeting)
    key = {"meeting": meeting["_id"]}
    has_audio = status != "new"
    has_transcript = status in {"naming", "transcribed", "ready", "approved", "posted"}
    has_report = status in {"ready", "approved", "posted"}
    if has_report and report is None:
        raise ValueError("The fixture needs a report for this status.")

    for member in fixture["members"]:
        db.members.replace_one({"_id": member["_id"]}, member, upsert=True)

    bucket = GridFSBucket(db, bucket_name="audio")
    for file in bucket.find({"metadata.meeting": meeting["_id"]}):
        bucket.delete(file._id)
    audio = {"raw": None, "play": None, "seconds": None}
    if has_audio:
        with sample.open("rb") as stream:
            audio["raw"] = bucket.upload_from_stream(
                sample.name, stream, metadata={"kind": "raw", **key},
            )
            if has_transcript:
                stream.seek(0)
                audio["play"] = bucket.upload_from_stream(
                    sample.name, stream, metadata={"kind": "play", **key},
                )
                audio["seconds"] = meeting.get("audio", {}).get("seconds")

    db.sentences.delete_many(key)
    db.reports.delete_many(key)
    if has_transcript and fixture["sentences"]:
        db.sentences.insert_many(fixture["sentences"])
    if has_report:
        db.reports.insert_one(report)

    confirmed = status in {"transcribed", "ready", "approved", "posted"}
    approved = status in {"approved", "posted"}
    meeting.update(
        status=status, audio=audio, tracks=(meeting.get("tracks") or 1) if has_audio else None,
        clusters=meeting.get("clusters", []) if has_transcript else [],
        attempts=3 if status == "failed" else 0, locked=None, stale=False,
        step="uploaded" if status == "failed" else None,
        error="stt failed" if status == "failed" else None,
        confirmed=(meeting.get("confirmed") or meeting["date"]) if confirmed else None,
        approver=(meeting.get("approver") or meeting["owner"]) if approved else None,
        discord=meeting.get("discord") if status == "posted" else None,
    )
    db.meetings.replace_one({"_id": meeting["_id"]}, meeting, upsert=True)
    return meeting["_id"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--status", choices=STATUSES, default="ready")
    args = parser.parse_args()
    load_dotenv(HERE.parent / ".env")
    fixture_path = HERE / "meeting.json"
    sample = HERE / "sample.m4a"
    if not fixture_path.is_file() or (args.status != "new" and not sample.is_file()):
        parser.error("fixtures/meeting.json and fixtures/sample.m4a are supplied by A1.")
    fixture = json_util.loads(fixture_path.read_text(encoding="utf-8"))
    mongo_uri = os.getenv("MONGO_URI", "mongodb://localhost:27017")
    with MongoClient(mongo_uri, serverSelectionTimeoutMS=5000) as client:
        db = client[os.getenv("MONGO_DB", "standup")]
        meeting_id = load_fixture(db, fixture, sample, args.status)
    site = os.getenv("SITE", "http://localhost:8000").rstrip("/")
    print(f"{site}/meetings/{meeting_id}")


if __name__ == "__main__":
    main()
