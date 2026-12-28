"""Ask the active TTS provider what it will actually give us.

Run this instead of trusting documentation. Blog posts and third-party wrappers
disagree about ElevenLabs' default model, its voice ids and whether WAV output
is gated behind a plan; the account itself does not. This is the same move that
settled the OpenAI shutdown dates: ask the API, not the internet.

    python check_tts.py

Prints nothing secret. It reports whether a key is PRESENT and its length,
never its value.
"""

import os
import sys

# app.py loads this, but this script runs on its own, so it has to too --
# otherwise a key sitting in .env looks like a key that is not set.
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass


def _mask(name):
    v = os.getenv(name, "")
    return f"set, {len(v)} chars" if v else "NOT SET"


def check_openai():
    print(f"  OPENAI_API_KEY        {_mask('OPENAI_API_KEY')}")
    try:
        from openai import OpenAI
        models = OpenAI().models.list()
    except Exception as exc:
        print(f"  could not list models: {exc}")
        return

    print("\n  speech models on this account:")
    for m in sorted(models, key=lambda m: m.id):
        if "tts" in m.id or "audio" in m.id or "speech" in m.id:
            # The shutdown date is the only field that settles a deprecation.
            shutdown = getattr(m, "shutdown_date", None)
            print(f"     {m.id:34} shutdown={shutdown or 'none listed'}")


def check_elevenlabs():
    import requests

    key = os.getenv("ELEVENLABS_API_KEY", "").strip()
    print(f"  ELEVENLABS_API_KEY    {_mask('ELEVENLABS_API_KEY')}")
    if not key:
        print("\n  Set it in .env (never paste a key into a chat or a commit).")
        return

    h = {"xi-api-key": key}
    base = "https://api.elevenlabs.io/v1"

    try:
        sub = requests.get(f"{base}/user/subscription", headers=h, timeout=30).json()
        print(f"\n  plan: {sub.get('tier')}   "
              f"characters {sub.get('character_count')}/{sub.get('character_limit')}")
    except Exception as exc:
        print(f"  subscription lookup failed: {exc}")

    try:
        models = requests.get(f"{base}/models", headers=h, timeout=30).json()
        print("\n  models that can do text-to-speech:")
        for m in models:
            if m.get("can_do_text_to_speech"):
                print(f"     {m.get('model_id'):30} {m.get('name')}")
    except Exception as exc:
        print(f"  model lookup failed: {exc}")

    try:
        voices = requests.get(f"{base}/voices", headers=h, timeout=30).json()["voices"]
        print(f"\n  voices available ({len(voices)}):")
        for v in voices:
            labels = v.get("labels") or {}
            bits = " ".join(f"{k}={val}" for k, val in labels.items()
                            if k in ("gender", "age", "accent", "use_case"))
            print(f"     {v['voice_id']:24} {v['name']:18} {bits}")
    except Exception as exc:
        print(f"  voice lookup failed: {exc}")


def main():
    import tts

    active = os.getenv("TTS_PROVIDER", "openai").strip().lower()
    print(f"TTS_PROVIDER = {active}   (known: {sorted(tts.PROVIDERS)})")
    print(f"TTS_VOICE    = {tts.DEFAULT_VOICE}")
    print(f"TTS_FORMAT   = {tts.DEFAULT_FORMAT}\n")

    print("Morning Rise voices, and whether the active provider can render them:")
    for v in tts.VOICES:
        env_override = os.getenv(f"{active.upper()}_VOICE_{v.id.upper()}", "").strip()
        mapped = env_override or v.provider_ids.get(active, "")
        state = f"-> {mapped}" if mapped else "NO MAPPING YET"
        print(f"   {v.id:8} {v.gender:7} {state}")

    print()
    if active == "elevenlabs":
        check_elevenlabs()
    else:
        check_openai()


if __name__ == "__main__":
    sys.exit(main())
