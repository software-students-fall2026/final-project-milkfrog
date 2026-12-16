from reports import validate_update, preserve_edits




def test_validate_evidence():
    sentences = [
        {"n": 0, "text": "I finished the page."},
        {"n": 1, "text": "I am writing tests."},
    ]
    update = {
        "did": [
            {"text": "Finished the page", "evidence": [0]},
            {"text": "Unsupported claim", "evidence": [99]},
        ],
        "doing": [
            {"text": "Writing tests", "evidence": [1, 99]},
        ],
        "blockers": [],
    }
    result = validate_update(update, sentences)

    assert result["did"] == [
        {"text": "Finished the page", "evidence": [0]}
    ]
    assert result["doing"] == [
        {"text": "Writing tests", "evidence": [1]}
    ]
    assert result["blockers"] == []







def test_validate_limits_four_items():
    sentences = [{"n": n, "text": f"Sentence {n}"} for n in range(6)]
    update = {
        "did": [
            {"text": f"Item {n}", "evidence": [n]}
            for n in range(6)
        ],
        "doing": [],
        "blockers": [],
    }
    result = validate_update(update, sentences)

    assert len(result["did"]) == 4






def test_preserve_manual_edits():
    old_report = {
        "updates": [
            {
                "member": "ada",
                "edited": True,
                "did": [{"text": "Manually corrected", "evidence": [0]}],
                "doing": [],
                "blockers": [],
            }
        ]
    }
    new_updates = [
        {
            "member": "ada",
            "edited": False,
            "did": [{"text": "New AI result", "evidence": [0]}],
            "doing": [],
            "blockers": [],
        },
        {
            "member": "ben",
            "edited": False,
            "did": [{"text": "New work", "evidence": [1]}],
            "doing": [],
            "blockers": [],
        },
    ]
    result = preserve_edits(old_report, new_updates)
    assert result[0]["did"][0]["text"] == "Manually corrected"
    assert result[1]["did"][0]["text"] == "New work"