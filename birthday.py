"""Birthday wish for the morning briefing.

Off by default and silent every other day of the year. The date comes from the
BIRTHDAY environment variable as MM-DD (e.g. 12-25) rather than living in the
source, because this repository is public and a birth date is the listener's,
not the code's. Unset or unparseable means no line, never an error.
"""

import os

from localtime import local_now


def _parse_mmdd(raw):
    """Accept 12-25, 12/25, 12.25 and single-digit forms. None if unusable."""
    if not raw:
        return None

    cleaned = raw.strip().replace("/", "-").replace(".", "-")
    parts = [p for p in cleaned.split("-") if p]

    # Forgive a full date. Someone typing a birthday naturally writes the year,
    # and the cost of being strict is silence on the one morning it matters.
    if len(parts) == 3:
        if len(parts[0]) == 4:       # YYYY-MM-DD
            parts = parts[1:]
        elif len(parts[2]) == 4:     # MM-DD-YYYY
            parts = parts[:2]

    if len(parts) != 2:
        return None

    try:
        month, day = int(parts[0]), int(parts[1])
    except ValueError:
        return None

    if not (1 <= month <= 12 and 1 <= day <= 31):
        return None

    return month, day


def get_birthday(recipient_name=None, now=None):
    """Return the birthday dict if today is the day, otherwise None."""
    try:
        when = _parse_mmdd(os.getenv("BIRTHDAY"))
        if not when:
            return None

        now = now or local_now()
        if (now.month, now.day) != when:
            return None

        # Falls back the same way the greeting does, so the two always agree.
        name = recipient_name or os.getenv("RECIPIENT_NAME", "there")
        return {"name": name}

    except Exception as e:
        # A missed nicety is survivable; a raised exception is a missed alarm.
        print(f"Birthday lookup error: {e}")
        return None


def format_birthday(info):
    """Turn the birthday dict into a spoken sentence."""
    if not info:
        return ""

    name = info.get("name") or "there"

    # Warm, but not written in Jordan's voice — he sends his own message, and
    # the briefing should not sound like it is pretending to be him.
    return (
        f"And today is a special one. It's your birthday. "
        f"Happy birthday, {name}. I hope the day is every bit as good as you deserve."
    )
