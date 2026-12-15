"""Check transcript grouping, visibility and isolation across meetings."""

from bson import ObjectId


def meeting_html(client, key):
    response = client.get(f"/meetings/{key}")
    assert response.status_code == 200
    return response.get_data(as_text=True)


def test_unrelated_sentence_with_same_sequence_number_never_appears(client, db, meeting):
    scope = meeting["_id"]
    sentence = db.sentences.find_one({"meeting": scope, "n": 0})
    unrelated = {
        **sentence, "_id": ObjectId(), "meeting": ObjectId(), "text": "Separate team session",
    }
    db.sentences.insert_one(unrelated)
    html = meeting_html(client, scope)
    assert "Separate team session" not in html
    assert html.count('id="sentence-0"') == 1

    db.sentences.delete_many({"meeting": scope})
    empty = meeting_html(client, scope)
    assert "No transcript yet." in empty
    assert 'id="sentence-0"' not in empty
    assert db.sentences.find_one({"_id": unrelated["_id"]}) == unrelated


def test_sort_order_with_reversed_inserts_and_multiple_guest_clusters(client, db, meeting):
    scope = meeting["_id"]
    first = db.sentences.find_one({"meeting": scope, "n": 0})
    db.sentences.delete_many({"meeting": scope})
    # Insert in reverse order to distinguish sorting from insertion order.
    sequence = [(18, 1), (11, 6), (9, 1), (2, 1)]
    db.sentences.insert_many([
        {**first, "_id": ObjectId(), "speaker": None, "cluster": group, "n": n,
         "text": f"Utterance {n}", "start": n / 2, "end": n / 2 + 0.5}
        for n, group in sequence
    ])
    html = meeting_html(client, scope)
    guest_one = html.split("<h3>Guest 1</h3>", 1)[1].split("</section>", 1)[0]
    ids = [guest_one.index(f'id="sentence-{n}"') for n in (2, 9, 18)]
    assert ids == sorted(ids)
    assert 'id="sentence-11"' not in guest_one
    assert '<h3>Guest 6</h3>' in html
    assert 'id="sentence-11"' in html
    assert html.count("<h3>Guest 1</h3>") == 1


def test_transcript_disappears_when_regeneration_starts(client, db, meeting):
    scope = meeting["_id"]
    for status in ("naming", "ready", "posted"):
        db.meetings.update_one({"_id": scope}, {"$set": {"status": status}})
        page = meeting_html(client, scope)
        assert 'id="sentence-0"' in page
        assert 'http-equiv="refresh"' not in page
    for busy in ("transcribing", "summarizing", "posting"):
        db.meetings.update_one({"_id": scope}, {"$set": {"status": busy}})
        page = meeting_html(client, scope)
        assert 'id="sentence-0"' not in page
        assert "Sentence number 0" not in page
        assert 'http-equiv="refresh" content="5"' in page
