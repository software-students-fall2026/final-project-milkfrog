from datetime import datetime
from datetime import timedelta
from datetime import timezone

import jobs


def add(db,status,attempts=0,locked=None):
    meeting={"status":status,"attempts":attempts,"locked":locked}
    return db.meetings.insert_one(meeting).inserted_id




def test_claim(db):

    key=add(db,"uploaded")

    meeting=jobs.claim(db,"uploaded","transcribing")

    assert meeting["_id"]==key

    meeting=db.meetings.find_one({"_id":key})


    assert meeting["status"]=="transcribing"
    assert meeting["attempts"]==1
    assert meeting["locked"] is not None





def test_finish(db):

    key=add(db,"transcribing",2,datetime.now(timezone.utc))

    done=jobs.finish(db,key, "transcribing","naming")

    assert done is True

    meeting =db.meetings.find_one({"_id":key})


    assert meeting["status"]=="naming"
    assert meeting["attempts"]==0
    assert meeting["locked"] is None


def test_fail(db):


    key=add(db,"transcribing",3)

    jobs.fail(db,key,"transcribing","uploaded","stt failed")

    meeting=db.meetings.find_one({"_id":key})


    assert meeting["status"]=="failed"
    assert meeting["step"]=="uploaded"
    assert meeting["error"]=="stt failed"


def test_recover(db):

    now=datetime.now(timezone.utc)



    old=add(db, "transcribing", 1,now-timedelta(minutes=50))
    new=add(db,"transcribing", 1,now-timedelta(minutes=5))

    jobs.recover(db,"transcribing","uploaded",45)

    assert db.meetings.find_one({"_id":old})["status"]=="uploaded"

    assert db.meetings.find_one({"_id":new})["status"] =="transcribing"
