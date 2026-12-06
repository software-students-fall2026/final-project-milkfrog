
import json
from pathlib import Path

from minutes.formatter import (
    format_discord_message,
    format_date
)








ROOT = Path(__file__).resolve().parents[2]




def load_fixture():
    with open(ROOT / "fixtures" / "meeting.json") as f:
        return json.load(f)



def test_format_date():
    assert format_date("2026-12-10T00:00:00Z") == "9 December 2026"




def test_discord_message():
    data = load_fixture()

    meeting = data["meetings"][0]
    members = data["members"]
    report = data["reports"][0]

    # Ben is the approver.
    meeting["approver"] = members[1]["_id"]
    result = format_discord_message(
        meeting,
        members,
        report,
        "http://localhost:8000"
    )

    assert result["content"].startswith(
        "# Standup Report - 9 December 2026"
    )
    assert len(result["embeds"]) == 4
    assert result["embeds"][0]["title"] == "Ada Lin"
    assert result["embeds"][0]["description"].startswith("did")
    assert result["embeds"][-1]["footer"]["text"] == "Reviewed by Ben"
    assert result["allowed_mentions"]["users"] == [
        "100000000000000001",
        "100000000000000002",
        "100000000000000003",
        "100000000000000004"
    ]





def test_empty_report():
    data = load_fixture()
    meeting = data["meetings"][0]
    result = format_discord_message(
        meeting,
        data["members"],
        {"updates": []},
        "http://localhost:8000"
    )
    assert "• none" in result["embeds"][0]["description"]







def test_no_approver():
    data = load_fixture()
    meeting = data["meetings"][0]
    meeting["approver"] = None

    result = format_discord_message(
        meeting,
        data["members"],
        data["reports"][0],
        "http://localhost:8000"
    )
    assert "footer" not in result["embeds"][-1]






def test_member_without_discord_id():
    data = load_fixture()
    data["members"][0]["discord"] = None

    result = format_discord_message(
        data["meetings"][0],
        data["members"],
        data["reports"][0],
        "http://localhost:8000"
    )
    assert "Ada Lin" in result["content"]
    assert "100000000000000001" not in result["allowed_mentions"]["users"]






def test_empty_sections():
    data = load_fixture()
    report = {"updates": []}

    result = format_discord_message(
        data["meetings"][0],
        data["members"],
        report,
        "http://localhost:8000"
    )

    description = result["embeds"][0]["description"]
    assert "did\n• none" in description
    assert "doing\n• none" in description
    assert "blockers\n• none" in description








def test_only_first_embed_has_url():
    data = load_fixture()
    result = format_discord_message(
        data["meetings"][0],
        data["members"],
        data["reports"][0],
        "http://localhost:8000"
    )

    assert "url" in result["embeds"][0]
    for embed in result["embeds"][1:]:
        assert "url" not in embed







def test_embed_character_limit():
    data = load_fixture()
    result = format_discord_message(
        data["meetings"][0],
        data["members"],
        data["reports"][0],
        "http://localhost:8000"
    )
    total = sum(
        len(embed["title"])
        + len(embed["description"])
        + len(embed.get("footer", {}).get("text", ""))
        for embed in result["embeds"]
    )

    assert total <= 6000







def test_too_many_attendees():
    data = load_fixture()
    meeting = data["meetings"][0]
    meeting["attendees"] = [
        data["members"][0]["_id"]
    ] * 11
    try:
        format_discord_message(
            meeting,
            data["members"],
            data["reports"][0],
            "http://localhost:8000"
        )
        assert False, "Expected ValueError"
    except ValueError as error:
        assert "10 embeds" in str(error)





def test_long_description_is_truncated():
    from minutes.formatter import format_embed
    member = {"name": "Test Member"}
    update = {
        "did": [{"text": "A" * 2000}],
        "doing": [],
        "blockers": []
    }
    embed = format_embed(
        member,
        update,
        "http://localhost:8000/meetings/test"
    )

    assert len(embed["description"]) <= 1000
    assert "http://localhost:8000/meetings/test" in embed["description"]







def test_matches_discord_fixture():
    data = load_fixture()
    meeting = data["meetings"][0]
    meeting["approver"] = data["members"][1]["_id"]

    result = format_discord_message(
        meeting,
        data["members"],
        data["reports"][0],
        "http://localhost:8000"
    )
    expected_path = ROOT / "fixtures" / "discord.json"
    expected = json.loads(expected_path.read_text())

    assert result == expected