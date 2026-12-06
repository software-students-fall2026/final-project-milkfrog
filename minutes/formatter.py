
from datetime import datetime, timezone
from zoneinfo import ZoneInfo






def get_id(value):
    """Convert MongoDB ObjectId or Extended JSON ID to string."""
    if isinstance(value, dict) and "$oid" in value:
        return value["$oid"]
    return str(value)





def get_date(value):
    """Convert a MongoDB date into New York local time."""
    if isinstance(value, dict) and "$date" in value:
        value = value["$date"]
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)

    return value.astimezone(ZoneInfo("America/New_York"))






def format_date(value):
    """Format meeting date using New York local time."""
    date = get_date(value)
    return f"{date.day} {date.strftime('%B %Y')}"





def format_section(name, items):
    """Format one report section."""
    lines = [name]

    if not items:
        lines.append("• none")
    else:
        for item in items:
            lines.append(f"• {item.get('text', '')}")

    return "\n".join(lines)








def format_embed(member, update, meeting_url, footer=None,
                 max_length=1000, include_url=False):
    """Create one Discord embed for a member."""

    description = "\n\n".join([
        format_section("did", update.get("did", [])),
        format_section("doing", update.get("doing", [])),
        format_section("blockers", update.get("blockers", []))
    ])

    if len(description) > max_length:
        link_line = f"\n\nReport: {meeting_url}"
        if len(link_line) >= max_length:
            description = link_line[-max_length:]
        else:
            description = (
                description[:max_length - len(link_line)].rstrip()
                + link_line
            )

    embed = {
        "title": member["name"],
        "description": description
    }

    if include_url:
        embed["url"] = meeting_url
    if footer:
        embed["footer"] = {"text": footer}
    return embed









def format_discord_message(meeting, members, report, site):
    """Format a complete Discord message."""

    meeting_id = get_id(meeting["_id"])
    meeting_url = f"{site.rstrip('/')}/meetings/{meeting_id}"
    date_text = format_date(meeting["date"])
    content = [f"# Standup Report - {date_text}"]
    member_map = {
        get_id(member["_id"]): member
        for member in members
    }

    attendees = meeting.get("attendees", [])
    updates = {
        get_id(update["member"]): update
        for update in report.get("updates", [])
    }

    attendee_members = []
    for attendee_id in attendees:
        member = member_map.get(get_id(attendee_id))
        if member is None:
            continue
        attendee_members.append(member)
        discord_id = member.get("discord")

        if discord_id and str(discord_id).isdigit():
            content.append(f"<@{discord_id}>")
        else:
            content.append(member["name"])

    if len(attendee_members) > 10:
        raise ValueError("Discord allows at most 10 embeds")

    embeds = []
    allowed_users = []
    max_length = 1000

    if len(attendee_members) > 5:
        max_length = min(1000, 5000 // len(attendee_members))

    approver_name = None
    approver_id = meeting.get("approver")

    if approver_id:
        approver = member_map.get(get_id(approver_id))
        if approver:
            approver_name = approver["name"].split()[0]

    for index, member in enumerate(attendee_members):
        member_id = get_id(member["_id"])
        update = updates.get(member_id, {
            "did": [],
            "doing": [],
            "blockers": []
        })

        footer = None
        if index == len(attendee_members) - 1 and approver_name:
            footer = f"Reviewed by {approver_name}"
        embed = format_embed(
            member,
            update,
            meeting_url,
            footer,
            max_length,
            include_url=(index == 0)
        )

        embeds.append(embed)
        discord_id = member.get("discord")

        if discord_id and str(discord_id).isdigit():
            allowed_users.append(str(discord_id))

    # Enforce Discord's 6000-character combined embed limit.
    total = sum(
        len(embed["title"])
        + len(embed["description"])
        + len(embed.get("footer", {}).get("text", ""))
        for embed in embeds
    )

    if total > 6000:
        raise ValueError("Discord embeds exceed 6000 characters")

    return {
        "content": "\n".join(content),
        "embeds": embeds,
        "allowed_mentions": {
            "parse": [],
            "users": allowed_users
        }
    }