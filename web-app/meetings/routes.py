from datetime import datetime, timezone
from io import SEEK_END

from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user

from db import change_meeting, data, files, meeting_by_id, meeting_edit, object_id

bp = Blueprint("meetings", __name__, url_prefix="/meetings")
DELETE_STATES = {"new", "naming", "ready", "posted", "failed"}
MAX_AUDIO = 200 * 1024 * 1024


def uploaded_audio():
    audio = request.files.get("audio")
    if audio is None or not audio.filename:
        abort(400, "Choose an audio file.")
    length = audio.stream.seek(0, SEEK_END)
    audio.stream.seek(0)
    if not length:
        abort(400, "Audio file is empty.")
    if length > MAX_AUDIO:
        abort(413, "Audio file exceeds 200 MB.")
    return audio


@bp.get("")
def index():
    entries = data().meetings.find().sort("date", -1)
    return render_template("meetings/meetings.html", meetings=entries)


@bp.route("/new", methods=["GET", "POST"])
def new():
    db = data()
    owner = object_id(current_user.id)
    if db.members.find_one({"_id": owner, "recording": {"$ne": None}}) is None:
        return redirect(url_for("members.consent"))
    members = list(db.members.find({"recording": {"$ne": None}}).sort("name"))
    modes = current_app.config["RECORDING_MODES"]
    if request.method == "GET":
        return render_template("meetings/new.html", members=members, modes=modes)
    title = request.form.get("title", "").strip()
    language = request.form.get("language")
    mode = request.form.get("mode")
    try:
        guests = int(request.form.get("guests", ""))
    except ValueError:
        abort(400, "Enter a non-negative guest count.")
    if guests < 0 or not title or language not in ("en", "zh", "auto") or mode not in modes:
        abort(400, "Check the title, language, recording method and guest count.")
    if "consent" not in request.form:
        abort(400, "Confirm everyone consents to the recording.")
    eligible_members = {member["_id"] for member in members}
    attendees = [owner]
    for value in request.form.getlist("attendees"):
        attendee = object_id(value)
        if attendee not in attendees:
            attendees.append(attendee)
    for attendee in attendees:
        if attendee not in eligible_members:
            abort(400, "Attendees must consent to recording.")
    now = datetime.now(timezone.utc)
    meeting_id = db.meetings.insert_one({
        "title": title, "date": now, "owner": owner, "attendees": attendees,
        "guests": guests, "language": language, "mode": mode, "consent": now,
        "tracks": None, "audio": {"raw": None, "play": None, "seconds": None},
        "clusters": [], "status": "new", "attempts": 0, "locked": None,
        "step": None, "error": None, "confirmed": None, "stale": False,
        "approver": None, "discord": None,
    }).inserted_id
    if mode == "upload":
        return redirect(url_for("meetings.upload", meeting_id=meeting_id))
    return redirect(f"/meetings/{meeting_id}/record")


@bp.get("/<meeting_id>/upload")
def upload(meeting_id):
    meeting = meeting_by_id(meeting_id)
    return render_template("meetings/upload.html", meeting=meeting)


@bp.post("/<meeting_id>/upload")
@meeting_edit
def save_upload(meeting_id):
    meeting = meeting_by_id(meeting_id)
    if meeting["status"] != "new":
        abort(400, "Only a new meeting can accept audio.")
    tracks = request.form.get("tracks", "1")
    if tracks not in ("1", "2"):
        abort(400, "Tracks must be 1 or 2.")
    audio = uploaded_audio()
    bucket = files()
    audio_id = bucket.upload_from_stream(audio.filename, audio.stream, metadata={
        "kind": "raw", "meeting": meeting["_id"],
    })
    if not change_meeting(meeting, {"audio.raw": audio_id, "tracks": int(tracks), "status": "uploaded"}):
        bucket.delete(audio_id)
        abort(400, "Meeting changed. Refresh the page.")
    return redirect(url_for("review.detail", meeting_id=meeting_id))


@bp.post("/<meeting_id>/delete")
@meeting_edit
def delete(meeting_id):
    meeting = meeting_by_id(meeting_id)
    if meeting["status"] not in DELETE_STATES:
        abort(400, "Wait for meeting processing to finish before deleting.")
    db = data()
    key = {"meeting": meeting["_id"]}
    db.sentences.delete_many(key)
    db.reports.delete_many(key)
    voiceprints = list(db.voiceprints.find(key))
    bucket = files()
    audio_ids = {file._id for file in bucket.find({"metadata.meeting": meeting["_id"]})}
    audio_ids.update(record["audio"] for record in voiceprints if record.get("audio"))
    audio_ids.update(meeting["audio"][kind] for kind in ("raw", "play") if meeting["audio"].get(kind))
    for audio_id in audio_ids:
        bucket.delete(audio_id)
    db.voiceprints.delete_many(key)
    result = db.meetings.delete_one({"_id": meeting["_id"], "status": meeting["status"]})
    if not result.deleted_count:
        abort(400, "Meeting changed. Refresh the page.")
    if meeting.get("discord"):
        flash("Delete the published Discord message manually.")
    return redirect(url_for("meetings.index"))
