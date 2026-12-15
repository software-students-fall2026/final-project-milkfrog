from datetime import datetime, timezone

from flask import Blueprint, abort, redirect, render_template, request, url_for

from db import change_meeting, data, meeting_by_id, meeting_edit, object_id
from meetings.routes import DELETE_STATES

bp = Blueprint("review", __name__, url_prefix="/meetings")
EDIT_STATES = {"naming", "ready", "posted"}
BUSY_STATES = {"uploaded", "transcribing", "transcribed", "summarizing", "approved", "posting"}


def require_state(meeting, states):
    if meeting["status"] not in states:
        abort(400, "This action is unavailable in the current meeting state.")


def save_meeting(meeting, values, extra=None):
    if not change_meeting(meeting, values, extra):
        abort(400, "Meeting changed. Refresh the page.")


def selected_speaker(meeting, value):
    if value is None:
        abort(400, "Choose a speaker or select Guest.")
    if value == "":
        return None
    member_id = object_id(value)
    if member_id not in meeting["attendees"]:
        abort(400, "Choose a meeting attendee.")
    return member_id


def detail_url(meeting):
    return url_for("review.detail", meeting_id=meeting["_id"])


@bp.get("/<meeting_id>")
def detail(meeting_id):
    meeting = meeting_by_id(meeting_id)
    db = data()
    names = {member["_id"]: member for member in db.members.find(
        {"_id": {"$in": meeting["attendees"]}},
        {"name": 1, "discord": 1},
    )}
    attendees = [names[member] for member in meeting["attendees"] if member in names]
    sentences = list(db.sentences.find({"meeting": meeting["_id"]}).sort("n"))
    groups = {}
    samples = {}
    for sentence in sentences:
        speaker = sentence.get("speaker")
        cluster = sentence.get("cluster")
        if speaker in names:
            title = names[speaker]["name"]
            key = (speaker, None)
        else:
            title = f"Guest {cluster}" if cluster is not None else "Unassigned"
            key = (None, cluster)
        groups.setdefault(key, {"title": title, "sentences": []})["sentences"].append(sentence)
        samples.setdefault(cluster, sentence)
    return render_template(
        "review/detail.html", meeting=meeting, attendees=attendees, names=names,
        groups=groups.values(), samples=samples,
        busy=meeting["status"] in BUSY_STATES, editable=meeting["status"] in EDIT_STATES,
        can_delete=meeting["status"] in DELETE_STATES,
    )


@bp.post("/<meeting_id>/speakers")
@meeting_edit
def speakers(meeting_id):
    meeting = meeting_by_id(meeting_id)
    require_state(meeting, EDIT_STATES)
    original = meeting["clusters"]
    updated = []
    for cluster in original:
        speaker = selected_speaker(meeting, request.form.get(f"speaker-{cluster['n']}"))
        updated_cluster = cluster.copy()
        updated_cluster["speaker"] = speaker
        updated_cluster["flag"] = False
        updated.append(updated_cluster)
    for old, new in zip(original, updated):
        data().sentences.update_many(
            {"meeting": meeting["_id"], "cluster": old["n"], "speaker": old.get("speaker")},
            {"$set": {"speaker": new["speaker"]}},
        )
    save_meeting(meeting, {
        "clusters": updated, "stale": False,
        "confirmed": datetime.now(timezone.utc), "status": "transcribed",
    }, {"clusters": original})
    return redirect(detail_url(meeting))


@bp.post("/<meeting_id>/sentences/<int:n>")
@meeting_edit
def sentence(meeting_id, n):
    meeting = meeting_by_id(meeting_id)
    require_state(meeting, EDIT_STATES)
    text = request.form.get("text", "").strip()
    if not text:
        abort(400, "Sentence text is required.")
    speaker = selected_speaker(meeting, request.form.get("speaker"))
    query = {"meeting": meeting["_id"], "n": n}
    collection = data().sentences
    old = collection.find_one(query)
    if old is None:
        abort(404, "Sentence not found.")
    if old.get("speaker") != speaker:
        save_meeting(meeting, {"stale": True})
    else:
        save_meeting(meeting, {"status": meeting["status"]})
    collection.update_one(query, {"$set": {
        "text": text, "speaker": speaker, "edited": True, "flag": False,
    }})
    return redirect(detail_url(meeting))


@bp.post("/<meeting_id>/retry")
@meeting_edit
def retry(meeting_id):
    meeting = meeting_by_id(meeting_id)
    require_state(meeting, {"failed"})
    if meeting["step"] not in {"uploaded", "transcribed", "approved"}:
        abort(400, "This meeting has no retry step.")
    save_meeting(meeting, {
        "status": meeting["step"], "attempts": 0, "error": None, "step": None,
    })
    return redirect(detail_url(meeting))
