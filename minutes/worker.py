import os
import time
import traceback
from dotenv import load_dotenv
from pymongo import MongoClient
import fakes
import jobs
import llm







def summarize_members(meeting, members, sentences):
    updates = []
    for member in members:
        member_id = member["_id"]
        member_sentences = [
            sentence for sentence in sentences
            if sentence.get("speaker") == member_id
        ]
        if not member_sentences:
            result = {
                "did": [],
                "doing": [],
                "blockers": [],
            }
            note = None
        else:
            try:
                result = llm.summarize(member, member_sentences)
                note = None
            except llm.LLMError as error:
                print(f"Summary failed for {member.get('name')}: {error}")
                result = {
                    "did": [],
                    "doing": [],
                    "blockers": [],
                }
                note = str(error)

        updates.append({
            "member": member_id,
            "note": note,
            "edited": False,
            "did": result.get("did", []),
            "doing": result.get("doing", []),
            "blockers": result.get("blockers", []),
        })

    return updates








def work(db, meeting):
    members = list(db.members.find({
        "_id": {"$in": meeting.get("attendees", [])}
    }))
    sentences = list(
        db.sentences.find({"meeting": meeting["_id"]}).sort("n", 1)
    )
    if os.getenv("MINUTES_MODE", "fake") == "fake":
        report = fakes.build(meeting, members, sentences)
    else:
        report = {
            "model": os.getenv("LLM_MODEL", llm.DEFAULT_MODEL),
            "updates": summarize_members(meeting, members, sentences),
        }
    report["meeting"] = meeting["_id"]
    db.reports.update_one(
        {"meeting": meeting["_id"]},
        {"$set": report},
        upsert=True,
    )







def step(db):
    meeting = jobs.claim(db, "transcribed", "summarizing")
    if meeting is None:
        return False
    try:
        work(db, meeting)
    except Exception as error:
        traceback.print_exc()
        jobs.fail(
            db,
            meeting["_id"],
            "summarizing",
            "transcribed",
            str(error),
        )
        return True

    jobs.finish(
        db,
        meeting["_id"],
        "summarizing",
        "ready",
    )
    return True








def main():
    load_dotenv()
    client = MongoClient(
        os.getenv("MONGO_URI", "mongodb://localhost:27017")
    )
    db = client[os.getenv("MONGO_DB", "standup")]
    jobs.recover(db, "summarizing", "transcribed")
    while True:
        if not step(db):
            time.sleep(2)


if __name__ == "__main__":
    main()