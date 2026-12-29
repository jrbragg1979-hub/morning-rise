"""Composes the morning briefing script and renders it to audio.

Speech synthesis lives in tts.py, behind a provider seam -- nothing here names a
vendor. See that module for why."""

import os
import datetime
import threading
import uuid
from pathlib import Path

from quotes import get_daily_quote
from weather import get_weather, format_weather
from calendar_integration import get_todays_events, format_calendar
from localtime import local_now, local_today
from warriors import get_todays_game, format_game
from birthday import get_birthday, format_birthday
import tts


AUDIO_DIR = Path("audio")
AUDIO_DIR.mkdir(exist_ok=True)

# Only one render of a given day may be in flight at a time.
#
# Two callers reach generate_audio(): the 02:00 scheduler job, and /today.mp3
# when the file is not there yet. Both fire at 02:00 -- the iOS app asks for
# the briefing at the same hour the server makes it -- so they genuinely race.
# Unguarded, both pass the exists() check, both pay ElevenLabs for the same
# words, and both write the same .part path, where a truncating open() against
# a write already in progress can leave a hole in the middle of the file.
#
# gunicorn runs --workers 1 and APScheduler lives in that same process, so a
# threading.Lock covers every caller. If the worker count ever goes above 1
# this stops being sufficient and needs a file lock instead.
_render_lock = threading.Lock()


def compose_briefing(recipient_name=None):
    """Build the full spoken briefing text."""
    name = recipient_name or os.getenv("RECIPIENT_NAME", "there")
    now = local_now()
    day_of_week = now.strftime("%A")
    date_str = now.strftime("%B %-d")

    # Greeting
    hour = now.hour
    if hour < 12:
        time_of_day = "morning"
    elif hour < 17:
        time_of_day = "afternoon"
    else:
        time_of_day = "evening"

    greeting = f"Good {time_of_day}, {name}. It's {day_of_week}, {date_str}."

    # Birthday — sits with the greeting because that is where a wish belongs,
    # and says nothing on all the other days of the year.
    birthday_section = format_birthday(get_birthday(name))

    # Warriors game day
    game_section = format_game(get_todays_game())

    # Inspirational quote
    quote = get_daily_quote()
    quote_section = (
        f"Here's something to carry with you today. "
        f"{quote['text']} "
        f"That was {quote['source']}."
    )

    # Weather
    weather = get_weather()
    weather_section = format_weather(weather)

    # Calendar
    events = get_todays_events()
    calendar_section = format_calendar(events)

    # Closing
    closing = f"Have a wonderful {day_of_week}, {name}. You've got this."

    # Assemble — leading pause prevents iOS audio cutoff
    sections = ["...", greeting]
    if birthday_section:
        sections.append(birthday_section)
    if game_section:
        sections.append(game_section)
    sections.append(quote_section)
    if weather_section:
        sections.append(weather_section)
    sections.append(calendar_section)
    sections.append(closing)

    return "\n\n".join(sections)


def generate_audio(text, voice=None, fmt=None):
    """Render the briefing to a file and return its path.

    A thin caller over tts.synthesize(). `voice` is a Morning Rise voice id
    ("warm", "steady"), never a provider's own name -- see tts.VOICES.

    Default format stays mp3 because app.py serves /today.mp3 and Barbara's
    Shortcut fetches exactly that. The iOS app will ask for wav instead, which
    AlarmKit plays directly.
    """
    fmt = fmt or tts.DEFAULT_FORMAT
    today_str = local_today().isoformat()
    output_path = AUDIO_DIR / f"briefing_{today_str}.{fmt}"

    # Skip regeneration if today's audio already exists
    if output_path.exists():
        return output_path

    with _render_lock:
        # Re-check inside the lock: the caller we queued behind may have been
        # rendering this very file, in which case there is nothing left to do.
        if output_path.exists():
            return output_path

        audio = tts.synthesize(text, voice_id=voice, fmt=fmt)

        # Write via a temp file and rename. A half-written file still satisfies
        # exists() above, so a crash mid-write would otherwise serve a truncated
        # briefing every morning after, and never regenerate it.
        # The temp name carries a uuid so two writers can never share one, and
        # is built by hand rather than with with_suffix(): the filename already
        # contains dots (briefing_2026-12-28.mp3) and suffix juggling there is a
        # trap not worth stepping near.
        tmp_path = output_path.parent / f"{output_path.name}.{uuid.uuid4().hex}.part"
        try:
            tmp_path.write_bytes(audio)
            tmp_path.replace(output_path)
        except Exception:
            tmp_path.unlink(missing_ok=True)
            raise
    return output_path


def create_todays_briefing(recipient_name=None, voice=None):
    """Full pipeline: compose text -> generate audio -> return path."""
    text = compose_briefing(recipient_name)
    print(f"--- Briefing Script ---\n{text}\n---")
    audio_path = generate_audio(text, voice)
    print(f"Audio saved to: {audio_path}")
    return text, audio_path
