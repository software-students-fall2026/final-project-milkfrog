from datetime import datetime, timezone

from flask import Blueprint, abort, current_app, redirect, render_template, request, url_for
from flask_login import current_user

from db import data, meeting_by_id, object_id

bp = Blueprint("meetings", __name__, url_prefix="/meetings")
DELETE_STATES = set()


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
