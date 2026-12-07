import worker


def test_step(db):
    meeting={"status":"uploaded", "attempts":0,"locked":None}
    meeting["attendees"]=["ada","ben"]
    meeting["clusters"]=[]


    key=db.meetings.insert_one(meeting).inserted_id

    assert worker.step(db) is True

    meeting=db.meetings.find_one({"_id":key})


    assert meeting["status"]=="naming"

    assert len(meeting["clusters"])==4
    assert db.sentences.count_documents({"meeting": key})==12
