from datetime import datetime, timezone

from flask import Blueprint, abort, redirect, render_template, request, url_for
from flask_login import current_user

from db import data, files, object_id

bp = Blueprint("members", __name__)


@bp.route("/members", methods=["GET", "POST"])
def index():
    if request.method == "POST":
        github = request.form.get("github", "").strip()
        discord = request.form.get("discord", "").strip()
        if discord and (not discord.isascii() or not discord.isdecimal()):
            abort(400, "Discord ID must contain only digits.")
        data().members.update_one(
            {"_id": object_id(current_user.id)},
            {"$set": {"github": github or None, "discord": discord or None}},
        )
        return redirect(url_for("members.index"))
    members = list(data().members.find().sort("name"))
    return render_template("members/members.html", members=members)


def delete_voiceprints(member_id):
    db = data()
    records = list(db.voiceprints.find({"member": member_id}))
    db.voiceprints.delete_many({"member": member_id})
    bucket = files()
    audio_ids = {record["audio"] for record in records if record.get("audio")}
    audio_ids.update(file._id for file in bucket.find({
        "metadata.member": member_id, "metadata.kind": "enroll",
    }))
    for audio_id in audio_ids:
        bucket.delete(audio_id)


@bp.route("/consent", methods=["GET", "POST"])
def consent():
    member_id = object_id(current_user.id)
    members = data().members
    if request.method == "GET":
        return render_template("members/consent.html", member=members.find_one({"_id": member_id}))
    now = datetime.now(timezone.utc)
    recording_consent = now if "recording" in request.form else None
    voice_consent = now if "voice" in request.form else None
    values = {
        "recording": recording_consent,
        "voice": voice_consent,
    }
    members.update_one({"_id": member_id}, {"$set": values})
    if voice_consent is None:
        delete_voiceprints(member_id)
    return redirect(url_for("meetings.index"))
