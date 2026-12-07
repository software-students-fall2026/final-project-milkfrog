import os
import time
import traceback

from dotenv import load_dotenv

from pymongo import MongoClient

import fakes

import jobs




def write(db,meeting,clusters,sentences):

    for s in sentences:
        s["meeting"]=meeting["_id"]

    db.sentences.delete_many({"meeting":meeting["_id"]})

    db.sentences.insert_many(sentences)
    db.meetings.update_one({"_id": meeting["_id"]},{"$set":{"clusters":clusters}})




def work(db,meeting):

    clusters,sentences=fakes.load(meeting["attendees"])
    write(db,meeting,clusters,sentences)


def step(db):
    meeting=jobs.claim(db,"uploaded","transcribing")


    if meeting is None:
        return False
    
    try:
        work(db,meeting)
    except Exception:
        traceback.print_exc()
        jobs.fail(db, meeting["_id"],"transcribing","uploaded","crashed")
        return True


    
    jobs.finish(db,meeting["_id"],"transcribing","naming")

    return True




def main():

    load_dotenv()

    client=MongoClient(os.getenv("MONGO_URI","mongodb://localhost:27017"))

    db=client[os.getenv("MONGO_DB","standup")]

    jobs.recover(db, "transcribing","uploaded")

    last =time.time()



    while True:
        if time.time()-last>300:
            jobs.recover(db,"transcribing","uploaded",45)
            last=time.time()


        if not step(db):
            time.sleep(2)


if __name__ =="__main__":
    main()
