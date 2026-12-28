"""Speech synthesis, behind a seam.

The point of this module is that NOTHING above it names a provider. Morning Rise
is becoming an app with a dashboard, so the voice stops being a constant in a
function signature and becomes a value stored per user. Two things follow:

  1. The voice id that gets STORED must outlive the provider. If Barbara's row
     says "warm" and we move from OpenAI to Google next year, her setting still
     resolves. So the ids below are Morning Rise's own, and each provider maps
     them onto whatever it happens to call its voices. Never store a provider's
     id.

  2. Picking a provider is a config change, not a rewrite. `TTS_PROVIDER`.

Why this exists NOW: every OpenAI speech model shuts down 2027-01-06, including
tts-1-hd, which is what Barbara currently wakes up to. The endpoint itself is
not deprecated — every model that serves it is. OpenAI's migration guide points
at the Realtime API, which is a session API with no documented file-render mode,
drops the `nova` voice outright, and warns that "the generated speech may not
match your text word for word". A briefing reads out a temperature, a date and a
calendar; a model that paraphrases is the wrong tool, and it would fail quietly,
which is the one failure this project does not tolerate.
"""

from __future__ import annotations

import os
from dataclasses import dataclass


class TTSError(RuntimeError):
    """Raised when synthesis fails. Callers decide whether that is fatal."""


@dataclass(frozen=True)
class Voice:
    """One of Morning Rise's own voices.

    `id` is what gets stored and must never change. `provider_ids` maps it onto
    each provider's own name for roughly the same voice.
    """
    id: str
    name: str
    gender: str
    description: str
    provider_ids: dict


# Deliberately TWO, Apple-style, rather than a wall of them. Two voices can
# become recognisably the app's; forty are a decision the user has to make
# before they have any reason to care. Names are placeholders until Jordan
# picks them -- change `name`, never `id`.
VOICES = (
    Voice(
        id="warm",
        name="Warm",
        gender="female",
        description="Soft and unhurried. The current default; Barbara wakes to this.",
        provider_ids={"openai": "nova"},
    ),
    Voice(
        id="steady",
        name="Steady",
        gender="male",
        description="Even and plain-spoken.",
        provider_ids={"openai": "onyx"},
    ),
)

VOICES_BY_ID = {v.id: v for v in VOICES}

DEFAULT_VOICE = os.getenv("TTS_VOICE", "warm")
DEFAULT_SPEED = float(os.getenv("TTS_SPEED", "0.95"))  # a shade slow, for clarity
DEFAULT_FORMAT = os.getenv("TTS_FORMAT", "mp3")


def resolve_voice(voice_id=None):
    """Map a stored id onto a Voice, falling back rather than raising.

    A voice that no longer exists must not stop the alarm from having audio:
    waking up to the wrong voice beats waking up to silence.
    """
    wanted = voice_id or DEFAULT_VOICE
    voice = VOICES_BY_ID.get(wanted)
    if voice is None:
        voice = VOICES_BY_ID[VOICES[0].id]
        print(f"TTS: unknown voice {wanted!r}, falling back to {voice.id!r}")
    return voice


# --------------------------------------------------------------------------
# Providers
# --------------------------------------------------------------------------

class OpenAITTS:
    """The incumbent. Works today; every model it can use dies 2027-01-06.

    Kept as the reference implementation and as the thing to diff a replacement
    against, since this is the voice Barbara already knows.
    """

    name = "openai"
    # Named so a successor model can be tried without a code change, even though
    # the whole family is scheduled to go.
    model = os.getenv("OPENAI_TTS_MODEL", "tts-1-hd")

    def synthesize(self, text, voice, speed, fmt):
        from openai import OpenAI

        provider_voice = voice.provider_ids.get(self.name)
        if not provider_voice:
            raise TTSError(f"voice {voice.id!r} has no {self.name} mapping")

        try:
            response = OpenAI().audio.speech.create(
                model=self.model,
                voice=provider_voice,
                input=text,
                response_format=fmt,
                speed=speed,
            )
            return response.read()
        except Exception as exc:
            raise TTSError(f"{self.name} synthesis failed: {exc}") from exc


# Register a new provider here and set TTS_PROVIDER to its key. The contract is
# one method: synthesize(text, Voice, speed, fmt) -> bytes. Anything that needs
# more than that does not belong behind this seam.
PROVIDERS = {
    OpenAITTS.name: OpenAITTS,
}


def _provider():
    key = os.getenv("TTS_PROVIDER", "openai").strip().lower()
    cls = PROVIDERS.get(key)
    if cls is None:
        raise TTSError(
            f"TTS_PROVIDER={key!r} is not registered. Known: {sorted(PROVIDERS)}"
        )
    return cls()


# --------------------------------------------------------------------------
# Public surface
# --------------------------------------------------------------------------

def synthesize(text, voice_id=None, speed=None, fmt=None):
    """Render `text` to audio bytes. The only function callers should need.

    Returns bytes rather than writing a file, so the caller decides where audio
    lives -- a path on the server for the Shortcut, a response body for the app.
    """
    if not text or not text.strip():
        raise TTSError("nothing to say")

    voice = resolve_voice(voice_id)
    audio = _provider().synthesize(
        text=text,
        voice=voice,
        speed=DEFAULT_SPEED if speed is None else speed,
        fmt=fmt or DEFAULT_FORMAT,
    )
    if not audio:
        raise TTSError("provider returned no audio")
    return audio


def list_voices():
    """What the dashboard shows. Only voices the active provider can actually
    render, so the picker can never offer one that then fails."""
    key = os.getenv("TTS_PROVIDER", "openai").strip().lower()
    return [
        {
            "id": v.id,
            "name": v.name,
            "gender": v.gender,
            "description": v.description,
        }
        for v in VOICES
        if key in v.provider_ids
    ]
