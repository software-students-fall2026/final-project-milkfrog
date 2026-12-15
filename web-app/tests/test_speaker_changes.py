"""Verify speaker assignment across multiple clusters and meeting boundaries."""

from bson import ObjectId


def test_distinct_clips_follow_their_own_cluster(client, db, meeting):
    key = meeting["_id"]
    ada, ben = meeting["attendees"]
    cluster = meeting["clusters"][0]
    clusters = [cluster, {**cluster, "n": 1, "speaker": None}]
    db.meetings.update_one(
        {"_id": key},
        {"$set": {"clusters": clusters, "status": "naming", "stale": True}},
    )
    sample = db.sentences.find_one({"meeting": key, "n": 0})
    guest = {**sample, "_id": ObjectId(), "n": 2, "cluster": 1, "speaker": None}
    other = {**sample, "_id": ObjectId(), "meeting": ObjectId()}
    db.sentences.insert_many([guest, other])
    result = client.post(f"/meetings/{key}/speakers", data={
        "speaker-0": str(ben), "speaker-1": str(ada),
    })
    assert result.status_code == 302
    stored = db.meetings.find_one({"_id": key})
    assert [c["speaker"] for c in stored["clusters"]] == [ben, ada]
    assert not any(c["flag"] for c in stored["clusters"])
    assert stored["status"] == "transcribed"
    assert stored["stale"] is False
    assert stored["confirmed"] is not None
    assert db.sentences.find_one({"_id": guest["_id"]})["speaker"] == ada
    assert db.sentences.find_one({"_id": other["_id"]}) == other
    assert db.sentences.find_one({"_id": sample["_id"]})["speaker"] == ben


def test_non_attendee_cannot_be_assigned_even_if_listed_as_member(client, db, meeting):
    guest = {"_id": ObjectId(), "name": "Outside participant"}
    db.members.insert_one(guest)
    key = {"_id": meeting["_id"]}
    before = db.meetings.find_one(key)
    path = f"/meetings/{meeting['_id']}/speakers"
    response = client.post(path, data={"speaker-0": str(guest["_id"])})
    assert response.status_code == 400
    assert db.meetings.find_one(key) == before
    assert not db.meeting_edits.find_one(key)
