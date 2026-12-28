"""Single source of truth for "now".

The server does not necessarily run in the listener's timezone — Railway runs in
UTC — so every date and clock decision in the briefing goes through here.
Set LOCAL_TIMEZONE to an IANA name (e.g. America/Los_Angeles).
"""

import os
import datetime
from zoneinfo import ZoneInfo


DEFAULT_TIMEZONE = "America/Los_Angeles"


def local_tz_name():
    """Validated IANA timezone name — safe to hand to libraries that want a string."""
    name = os.getenv("LOCAL_TIMEZONE", DEFAULT_TIMEZONE)
    try:
        ZoneInfo(name)
        return name
    except Exception:
        print(f"Unknown LOCAL_TIMEZONE {name!r}; falling back to {DEFAULT_TIMEZONE}")
        return DEFAULT_TIMEZONE


def local_tz():
    """tzinfo for the listener's timezone."""
    try:
        return ZoneInfo(local_tz_name())
    except Exception:
        # No tz database available — use whatever the system is set to.
        return datetime.datetime.now().astimezone().tzinfo


def local_now():
    """Timezone-aware current time where the listener is."""
    return datetime.datetime.now(local_tz())


def local_today():
    """The listener's current calendar date."""
    return local_now().date()


def speakable_time(dt):
    """Format a time to be HEARD, not read.

    Everything in this app is spoken aloud, so "6:00 PM" is the wrong string:
    the engine has to decide what to do with a colon followed by two zeros, and
    what comes out is a muddled syllable between "six" and "PM" rather than
    silence. Barbara heard it as "six com PM".

    An exact hour has no minutes worth saying, so do not say them. This is a
    text problem, not a voice problem -- fixing it at the source means it stays
    fixed whichever provider renders the audio, which matters because that is
    about to change.

        6:00 PM  -> "6 PM"
        12:30 PM -> "12:30 PM"
        12:00 PM -> "noon"
        12:00 AM -> "midnight"
    """
    if dt.minute == 0:
        if dt.hour == 12:
            return "noon"
        if dt.hour == 0:
            return "midnight"
        return dt.strftime("%-I %p")
    return dt.strftime("%-I:%M %p")
