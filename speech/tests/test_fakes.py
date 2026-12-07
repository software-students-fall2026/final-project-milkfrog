from pathlib import Path

from bson import json_util

import fakes

def test_load():

    path=Path(__file__).parents[2] / "fixtures"/"meeting.json"

    data=json_util.loads(path.read_text())

    meeting=data["meetings"][0]


    for s in data["sentences"]:
        del s["_id"]
        del s["meeting"]

    clusters,sentences=fakes.load(meeting["attendees"])

    assert clusters==meeting["clusters"]
    assert sentences==data["sentences"]
