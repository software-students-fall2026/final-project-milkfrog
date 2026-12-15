from datetime import datetime, timezone
from hashlib import sha256
from zoneinfo import ZoneInfo

from bson import json_util
from flask import Blueprint, abort, current_app, redirect, render_template, request, url_for
from flask_login import current_user
from werkzeug.exceptions import MethodNotAllowed, NotFound

from db import change_meeting, data, meeting_by_id, meeting_edit, object_id
from meetings.routes import DELETE_STATES

bp = Blueprint("review", __name__, url_prefix="/meetings")
EDIT_STATES = {"naming", "ready", "posted"}
REPORT_STATES = {"ready", "posted"}
BUSY_STATES = {"uploaded", "transcribing", "transcribed", "summarizing", "approved", "posting"}
COLUMNS = ("did", "doing", "blockers")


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


def has_get_route(path):
    adapter = current_app.url_map.bind_to_environ(request.environ)
    try:
        adapter.match(path, method="GET")
    except (NotFound, MethodNotAllowed):
        return False
    return True


def report_version(section):
    return sha256(json_util.dumps(section, sort_keys=True).encode()).hexdigest()


def discord_preview(meeting, report, names):
    date = meeting["date"]
    if date.tzinfo is None:
        date = date.replace(tzinfo=timezone.utc)
    date = date.astimezone(ZoneInfo("America/New_York"))
    title = f"Standup Report - {date.day} {date:%B %Y}"
    attendees = meeting["attendees"]
    mentions = []
    display_mentions = []
    allowed_users = []
    for member_id in attendees:
        member = names.get(member_id)
        if member is None:
            continue
        if member.get("discord"):
            mentions.append(f'<@{member["discord"]}>')
            display_mentions.append("@" + member["name"])
            allowed_users.append(member["discord"])
        else:
            mentions.append(member["name"])
            display_mentions.append(member["name"])
    site = current_app.config["SITE"].rstrip("/")
    link = site + detail_url(meeting)
    limit = 1000 if len(attendees) < 6 else 5000 // len(attendees)
    cards = []
    for update in report["updates"]:
        lines = []
        for column in COLUMNS:
            lines.append(column)
            lines.extend("• " + item["text"] for item in update[column])
            if not update[column]:
                lines.append("• none")
        description = "\n".join(lines)
        if len(description) > limit:
            description = description[:max(0, limit - len(link) - 2)] + "\n" + link
        member = names.get(update["member"], {})
        cards.append({"title": member.get("name", "Unknown member"), "description": description})
    if cards:
        cards[0]["url"] = link
        if meeting.get("approver") in names:
            cards[-1]["footer"] = "Reviewed by " + names[meeting["approver"]]["name"]
    content = f"# {title}\n" + " ".join(mentions)
    text = [f"# {title}", " ".join(display_mentions)]
    for card in cards:
        text.extend(["", card["title"], card["description"]])
        if "footer" in card:
            text.append(card["footer"])
    return {
        "title": title, "mentions": " ".join(display_mentions), "cards": cards,
        "text": "\n".join(text), "content": content, "allowed_mentions": {"users": allowed_users},
    }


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
    report = db.reports.find_one({"meeting": meeting["_id"]}) if meeting["status"] in REPORT_STATES else None
    preview = discord_preview(meeting, report, names) if report else None
    return render_template(
        "review/detail.html", meeting=meeting, attendees=attendees, names=names,
        groups=groups.values(), samples=samples, report=report, preview=preview, columns=COLUMNS,
        report_version=report_version,
        busy=meeting["status"] in BUSY_STATES, editable=meeting["status"] in EDIT_STATES,
        playback=bool(meeting["audio"].get("play")) and has_get_route(f"/meetings/{meeting_id}/audio"),
        recording=has_get_route(f"/meetings/{meeting_id}/record"),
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


@bp.post("/<meeting_id>/report")
@meeting_edit
def report(meeting_id):
    meeting = meeting_by_id(meeting_id)
    require_state(meeting, REPORT_STATES)
    member_id = object_id(request.form.get("member", ""))
    key = {"meeting": meeting["_id"], "updates.member": member_id}
    reports = data().reports
    existing = reports.find_one(key)
    if existing is None or member_id not in meeting["attendees"]:
        abort(400, "Report section not found.")
    section = next(update for update in existing["updates"] if update["member"] == member_id)
    original_version = request.form.get("version")
    if original_version is not None and original_version != report_version(section):
        abort(400, "Report changed. Refresh the page.")
    replacement = {**section, "edited": True}
    for column in COLUMNS:
        items = []
        for index, item in enumerate(section[column]):
            field = f"{column}-{index}"
            if field not in request.form:
                abort(400, "Report changed. Refresh the page.")
            evidence = ",".join(str(n) for n in item["evidence"])
            if request.form.get(f"evidence-{field}", evidence) != evidence:
                abort(400, "Report changed. Refresh the page.")
            text = request.form[field].strip()
            if text and f"delete-{field}" not in request.form:
                items.append({"text": text, "evidence": item["evidence"]})
        new_text = request.form.get(f"new-{column}", "").strip()
        if new_text:
            items.append({"text": new_text, "evidence": []})
        replacement[column] = items
    save_meeting(meeting, {"status": meeting["status"]})
    section_key = {"meeting": meeting["_id"], "updates": {"$elemMatch": section}}
    result = reports.update_one(section_key, {"$set": {"updates.$": replacement}})
    if not result.matched_count:
        abort(400, "Report changed. Refresh the page.")
    if meeting["status"] == "posted" and not meeting.get("stale"):
        save_meeting(meeting, {"status": "approved"}, {"stale": False})
    return redirect(detail_url(meeting))


@bp.post("/<meeting_id>/approve")
@meeting_edit
def approve(meeting_id):
    meeting = meeting_by_id(meeting_id)
    require_state(meeting, REPORT_STATES)
    if meeting.get("stale"):
        abort(400, "Confirm speakers and regenerate the report first.")
    save_meeting(meeting, {
        "status": "approved", "approver": object_id(current_user.id),
    }, {"stale": False})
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
