def validate_update(update, member_sentences):
    """Keep only summary items supported by this member's sentences."""

    valid_numbers = {
        sentence["n"]
        for sentence in member_sentences
    }
    result = {}



    for section in ("did", "doing", "blockers"):
        accepted = []

        for item in update.get(section, []):
            evidence = item.get("evidence", [])

            if not isinstance(evidence, list):
                continue

            valid_evidence = [
                number for number in evidence
                if isinstance(number, int)
                and not isinstance(number, bool)
                and number in valid_numbers
            ]

            if not valid_evidence:
                continue

            text = item.get("text", "").strip()
            if not text:
                continue

            accepted.append({
                "text": text,
                "evidence": valid_evidence,
            })

            if len(accepted) == 4:
                break

        result[section] = accepted

    return result









def preserve_edits(old_report, new_updates):
    """Preserve manually edited member reports during regeneration."""

    old_updates = {
        update["member"]: update
        for update in (old_report or {}).get("updates", [])
    }
    result = []

    for update in new_updates:
        old = old_updates.get(update["member"])

        if old and old.get("edited") is True:
            result.append(old)
        else:
            result.append(update)


    return result