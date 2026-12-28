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
        description="Knowledgable and professional, unhurried. ElevenLabs 'Matilda'.",
        provider_ids={"openai": "nova", "elevenlabs": "XrExE9yKIg1WjnnlVkGX"},
    ),
    Voice(
        id="steady",
        name="Steady",
        gender="male",
        description="Wise, mature and balanced. ElevenLabs 'Bill'.",
        provider_ids={"openai": "onyx", "elevenlabs": "pqHfZKP75CvOlQylNhV4"},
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



def _wrap_pcm_as_wav(pcm, sample_rate, channels=1, bits=16):
    """Put a RIFF header on raw PCM.

    ElevenLabs gates wav_* output formats behind a paid tier, but pcm_* is
    available more widely, and a WAV file is only raw PCM with 44 bytes in front
    of it. So we ask for PCM and build the header ourselves rather than letting
    a plan tier decide whether the iOS app can have audio it can play.

    Raw PCM saved with a .wav extension does NOT play -- that is the mistake
    this function exists to avoid.
    """
    import struct

    byte_rate = sample_rate * channels * bits // 8
    block_align = channels * bits // 8
    header = b"".join([
        b"RIFF", struct.pack("<I", 36 + len(pcm)), b"WAVE",
        b"fmt ", struct.pack("<IHHIIHH", 16, 1, channels,
                             sample_rate, byte_rate, block_align, bits),
        b"data", struct.pack("<I", len(pcm)),
    ])
    return header + pcm


class ElevenLabsTTS:
    """Chosen for voice quality: this is audio someone hears on waking, every
    day, and it is the closest thing the app has to a face. Also the only
    provider with a credible path to literal house voices later, via cloning.

    Deliberately plain `requests` rather than their SDK. The contract here is
    one POST; an SDK would be another dependency to track for no gain.
    """

    name = "elevenlabs"
    base = "https://api.elevenlabs.io/v1"

    # Secondary sources disagree on the current default (eleven_multilingual_v2
    # vs eleven_flash_v2_5 vs eleven_v3), so it is an env var and the account
    # gets probed rather than guessed. See check_tts.py.
    model = os.getenv("ELEVENLABS_MODEL", "eleven_multilingual_v2")

    # PCM rate used when we have to build the WAV header ourselves.
    pcm_rate = int(os.getenv("ELEVENLABS_PCM_RATE", "24000"))

    def _voice_id(self, voice):
        """Env wins over the registry, so the two house voices can be chosen
        without a code change once we have heard them."""
        env = os.getenv(f"ELEVENLABS_VOICE_{voice.id.upper()}", "").strip()
        return env or voice.provider_ids.get(self.name, "")

    def synthesize(self, text, voice, speed, fmt):
        import requests

        key = os.getenv("ELEVENLABS_API_KEY", "").strip()
        if not key:
            raise TTSError("ELEVENLABS_API_KEY is not set")

        voice_id = self._voice_id(voice)
        if not voice_id:
            raise TTSError(
                f"voice {voice.id!r} has no elevenlabs id. Set "
                f"ELEVENLABS_VOICE_{voice.id.upper()} or fill it in tts.VOICES."
            )

        # Ask for PCM when WAV is wanted, then add the header ourselves. Avoids
        # depending on a plan tier for the format the iOS alarm needs.
        wrap_pcm = fmt == "wav"
        output_format = f"pcm_{self.pcm_rate}" if wrap_pcm else "mp3_44100_128"

        try:
            r = requests.post(
                f"{self.base}/text-to-speech/{voice_id}",
                params={"output_format": output_format},
                headers={"xi-api-key": key, "Content-Type": "application/json"},
                json={
                    "text": text,
                    "model_id": self.model,
                    # ElevenLabs has no speed parameter on a par with OpenAI's;
                    # `speed` under voice_settings is the nearest equivalent.
                    "voice_settings": {"speed": speed},
                },
                timeout=120,
            )
        except Exception as exc:
            raise TTSError(f"{self.name} request failed: {exc}") from exc

        if r.status_code != 200:
            # Their errors are JSON and say WHY -- quota, bad voice, gated
            # format -- so surface the body rather than just the status.
            raise TTSError(
                f"{self.name} returned {r.status_code}: {r.text[:400]}"
            )

        audio = r.content
        return _wrap_pcm_as_wav(audio, self.pcm_rate) if wrap_pcm else audio


# Register a new provider here and set TTS_PROVIDER to its key. The contract is
# one method: synthesize(text, Voice, speed, fmt) -> bytes. Anything that needs
# more than that does not belong behind this seam.
PROVIDERS = {
    OpenAITTS.name: OpenAITTS,
    ElevenLabsTTS.name: ElevenLabsTTS,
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
