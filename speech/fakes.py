import json

from pathlib import Path


def load(attendees):

    data=json.loads((Path(__file__).parent/"fake.json").read_text())

    for c in data["clusters"]:
        c["speaker"]=None

        if c["n"]<len(attendees):
            c["speaker"]=attendees[c["n"]]


    for s in data["sentences"]:
        s["speaker"]=data["clusters"][s["cluster"]]["speaker"]

    return data["clusters"],data["sentences"]
