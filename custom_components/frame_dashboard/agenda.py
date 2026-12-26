"""Resolve calendar components into dashboard content."""

from datetime import date, datetime, time, timedelta

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util


def event_datetime(value: str) -> datetime:
    """Convert a calendar date or datetime to local time."""
    if len(value) == 10:
        return datetime.combine(
            date.fromisoformat(value),
            time.min,
            tzinfo=dt_util.DEFAULT_TIME_ZONE,
        )

    parsed = dt_util.parse_datetime(value)

    if parsed is None:
        raise ValueError(f"Invalid calendar date: {value}")

    return dt_util.as_local(parsed)


async def async_resolve_agenda(
    hass: HomeAssistant,
    item: dict,
) -> dict:
    """Fetch calendar events and build a dashboard section."""
    calendars = item.get("calendars", [])

    if not isinstance(calendars, list) or not calendars:
        raise ValueError("Agenda requires a list of calendars")

    days = int(item.get("days", 1))
    offset = int(item.get("day_offset", 0))
    max_items = int(item.get("max_items", 5))

    if not 1 <= days <= 7:
        raise ValueError("Agenda days must be between 1 and 7")

    if not 0 <= offset <= 7:
        raise ValueError("Invalid agenda day offset")

    if not 1 <= max_items <= 30:
        raise ValueError("Invalid agenda item limit")

    now = dt_util.now()
    start = datetime.combine(
        now.date() + timedelta(days=offset),
        time.min,
        tzinfo=now.tzinfo,
    )
    end = datetime.combine(
        start.date() + timedelta(days=days),
        time.min,
        tzinfo=now.tzinfo,
    )

    response = await hass.services.async_call(
        "calendar",
        "get_events",
        {
            "entity_id": calendars,
            "start_date_time": start.isoformat(),
            "end_date_time": end.isoformat(),
        },
        blocking=True,
        return_response=True,
    )

    events = []
    seen = set()

    for calendar in calendars:
        for event in response.get(calendar, {}).get("events", []):
            summary = str(event.get("summary") or "").strip()

            if not summary:
                continue

            begins = event_datetime(event["start"])
            finishes = event_datetime(event["end"])
            all_day = len(event["start"]) == 10

            if begins >= end or finishes <= start:
                continue

            if item.get("hide_completed", True) and finishes <= now:
                continue

            key = (summary, begins, finishes, all_day)

            if key in seen:
                continue

            seen.add(key)
            events.append((begins, finishes, all_day, summary))

    events.sort(
        key=lambda event: (
            max(event[0].date(), start.date()),
            not event[2],
            event[0],
            event[3],
        )
    )

    children = []
    messages = item.get("messages", {})

    for begins, _finishes, all_day, summary in events[:max_items]:
        if summary in messages:
            children.append({
                "type": "icon_text",
                "icon": item.get("icon", "calendar_today"),
                "text": messages[summary],
            })
            continue

        if all_day:
            label = item.get("all_day_label", "All day")
        else:
            label = begins.strftime("%H:%M")

        if days > 1:
            label = f"{begins:%d/%m} · {label}"

        if all_day and days == 1 and "all_day_label" not in item:
            leading = {"type": "icon", "icon": "calendar_today"}
        else:
            leading = {"type": "text", "text": label}

        children.append({
            "type": "row",
            "weights": [25, 75],
            "items": [
                leading,
                {"type": "text", "text": summary},
            ],
        })

    remaining = len(events) - max_items

    if remaining > 0:
        children.append({
            "type": "text",
            "text": item.get(
                "more_label",
                "+{count} more events",
            ).format(count=remaining),
        })

    return {
        "type": "section",
        "title": item.get("title", "Calendar"),
        "items": children,
    }


async def async_resolve_agendas(
    hass: HomeAssistant,
    config: dict,
) -> dict:
    """Resolve all agenda components recursively."""

    async def resolve(items):
        result = []

        for item in items:
            if item.get("type") == "agenda":
                item = await async_resolve_agenda(hass, item)
            elif "items" in item:
                item = {
                    **item,
                    "items": await resolve(item["items"]),
                }

            result.append(item)

        return result

    return {
        **config,
        "items": await resolve(config.get("items", [])),
    }
