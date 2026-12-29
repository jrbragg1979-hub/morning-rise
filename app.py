"""
Morning Rise — AI Morning Briefing Server

Serves today's personalized audio briefing as an MP3.
Designed to be called by an iOS Shortcut at alarm time.
"""

import os
import datetime
from pathlib import Path

from flask import Flask, send_file, jsonify, Response
from dotenv import load_dotenv
from apscheduler.schedulers.background import BackgroundScheduler

from localtime import local_now, local_today, local_tz_name

load_dotenv()

from briefing import create_todays_briefing, AUDIO_DIR

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "dev-secret")


def pre_generate_briefing():
    """Called by scheduler to generate audio before alarm time."""
    print(f"[{local_now()}] Pre-generating today's briefing...")
    try:
        create_todays_briefing()
        print("Briefing generated successfully.")
    except Exception as e:
        print(f"Error generating briefing: {e}")



def audio_failure(exc):
    """Return WHY, not a blank 500.

    This app fails quiet on purpose -- a missing weather section is better than
    a briefing that does not play. But quiet is the right answer for the
    LISTENER and the wrong one for whoever has to fix it: a bare 500 page says
    nothing, and the logs are behind a dashboard that is not always reachable.

    Deliberately narrow: the exception type and its message. TTSError messages
    name the provider and repeat the provider's own error text, which is what
    actually identifies the problem. No traceback, no environment.
    """
    print(f"[{local_now()}] AUDIO FAILED: {type(exc).__name__}: {exc}")
    return jsonify({
        "error": type(exc).__name__,
        "detail": str(exc)[:400],
        "provider": os.getenv("TTS_PROVIDER", "openai"),
        "hint": "run check_tts.py against the same environment",
    }), 503


@app.route("/")
def index():
    """Service status, and the two facts an operator actually needs.

    `generate_time` is here because it is set as a Railway variable, and until
    now the only way to confirm one took effect was to catch the line the
    scheduler prints at startup -- in a deploy log, which scrolls away. A
    mistyped variable name fails to a DEFAULT rather than to an error, which is
    the quietest kind of wrong there is; this makes it a curl instead of a hunt.

    `today_audio_ready` says whether the pre-generation has actually run. False
    well after generate_time means the phone's overnight download will have to
    wait on a live render instead of collecting a finished file. Nothing here
    is user data or a secret: a schedule and a boolean.
    """
    today_str = local_today().isoformat()
    return jsonify({
        "service": "Morning Rise",
        "status": "running",
        "generate_time": os.getenv("GENERATE_TIME", "02:00"),
        "timezone": local_tz_name(),
        "local_date": today_str,
        "today_audio_ready": (AUDIO_DIR / f"briefing_{today_str}.mp3").exists(),
        "endpoints": {
            "/today.mp3": "Today's morning briefing audio",
            "/today/text": "Today's briefing as text (for debugging)",
            "/today/duration": "Length of today's audio in seconds",
            "/generate": "Force regenerate today's briefing",
        }
    })


@app.route("/today.mp3")
def today_audio():
    """Serve today's briefing as MP3. Generate on-demand if not cached."""
    today_str = local_today().isoformat()
    audio_path = AUDIO_DIR / f"briefing_{today_str}.mp3"

    if not audio_path.exists():
        try:
            create_todays_briefing()
        except Exception as exc:
            return audio_failure(exc)

    if audio_path.exists():
        return send_file(
            audio_path,
            mimetype="audio/mpeg",
            as_attachment=False,
            download_name=f"morning-rise-{today_str}.mp3",
        )

    return Response("Briefing not available", status=503)


@app.route("/today/text")
def today_text():
    """Return today's briefing as text for debugging."""
    from briefing import compose_briefing
    text = compose_briefing()
    return Response(text, mimetype="text/plain")


@app.route("/today/duration")
def today_duration():
    """Return the duration of today's MP3 in seconds."""
    today_str = local_today().isoformat()
    audio_path = AUDIO_DIR / f"briefing_{today_str}.mp3"

    if not audio_path.exists():
        try:
            create_todays_briefing()
        except Exception as exc:
            return audio_failure(exc)

    if audio_path.exists():
        try:
            from mutagen.mp3 import MP3
            audio = MP3(str(audio_path))
            duration = round(audio.info.length)
            return jsonify({"duration_seconds": duration})
        except Exception:
            size = audio_path.stat().st_size
            estimated = round(size / 16000)
            return jsonify({"duration_seconds": estimated, "estimated": True})

    return jsonify({"duration_seconds": 60})


@app.route("/generate")
def force_generate():
    """Force regenerate today's briefing (deletes cached version)."""
    today_str = local_today().isoformat()
    audio_path = AUDIO_DIR / f"briefing_{today_str}.mp3"

    if audio_path.exists():
        audio_path.unlink()

    try:
        text, path = create_todays_briefing()
    except Exception as exc:
        return audio_failure(exc)

    return jsonify({
        "status": "generated",
        "text": text,
        "audio": str(path),
    })


def start_scheduler():
    """Pre-generate the briefing in the small hours, not just before the alarm.

    The iOS app downloads the audio in the background, and iOS performs a
    discretionary transfer when it feels like it -- preferring a device that is
    charging and on wifi. That is a phone on a nightstand at 3am. Generating at
    02:00 turns the window from minutes into hours, which is the whole lever we
    have over a mechanism we do not control.

    Safe to move only because nothing spoken depends on the moment of generation
    any more: weather.get_weather() reports today's high and low rather than the
    current temperature. The one thing that does go stale is the calendar -- an
    event added after 02:00 will not be in the briefing.

    ALARM_TIME used to be this value. It is no longer read.
    """
    try:
        generate_time = os.getenv("GENERATE_TIME", "02:00")
        hour, minute = map(int, generate_time.split(":"))
        scheduler = BackgroundScheduler(timezone=local_tz_name())
        scheduler.add_job(
            pre_generate_briefing,
            "cron",
            hour=hour,
            minute=minute,
            id="daily_briefing",
        )
        scheduler.start()
        print(f"Briefing pre-generation scheduled for {generate_time} {local_tz_name()}")
        if os.getenv("ALARM_TIME"):
            print("NOTE: ALARM_TIME is set but no longer used; GENERATE_TIME replaced it.")
    except Exception as e:
        print(f"Scheduler error: {e}")


start_scheduler()


if __name__ == "__main__":
    port = int(os.getenv("PORT", 3003))
    print(f"Morning Rise server starting on port {port}")
    app.run(host="0.0.0.0", port=port, debug=True)
