from datetime import datetime
from datetime import timedelta
from datetime import timezone



def claim(db, start,busy):
    now=datetime.now(timezone.utc)

    return db.meetings.find_one_and_update({"status": start},{"$set": {"status": busy, "locked": now}, "$inc": {"attempts": 1}})


def finish(db, id, busy,end):

    result=db.meetings.update_one({"_id": id, "status": busy},{"$set": {"status": end, "attempts": 0,"locked": None}})
    return result.modified_count==1



def fail(db, id, busy,start,error, final=False):
    meeting=db.meetings.find_one({"_id":id})
    
    change ={"status":start}

    if final or meeting["attempts"]>=3:
        change={"status": "failed", "step": start,"error": error}

    db.meetings.update_one({"_id":id, "status":busy}, {"$set":change})




def recover(db,busy,start,minutes=0):

    query={"status":busy}

    if minutes:
        late=datetime.now(timezone.utc)-timedelta(minutes=minutes)
        query["locked"]={"$lt":late}


    for meeting in db.meetings.find(query):
        
        change={"status":start}

        if meeting["attempts"]>=3:
            change={"status":"failed","step": start,"error":"crashed"}

        db.meetings.update_one({"_id": meeting["_id"]},{"$set":change})
