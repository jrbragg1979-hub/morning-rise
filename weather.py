"""Weather integration using OpenWeatherMap free tier."""

import os
import datetime
import requests

from localtime import local_tz, local_today


def get_weather():
    """Fetch TODAY'S forecast -- the calendar day in local time, not a rolling window.

    The briefing is generated hours before it is heard, so nothing here may depend
    on the moment of the call. OpenWeatherMap returns 3-hour blocks starting from
    now; we keep only the ones that fall on today's local date and take the high,
    the low and any precipitation from those -- so a block belonging to tomorrow
    can never be spoken as "later today".

    This does not make the output identical at every generation hour, and should
    not: generating at 02:00 can SEE today's pre-dawn blocks, so it reports the
    real overnight low. Generating at 06:50 cannot, and quietly reported a low
    that was really a mid-morning temperature. Earlier is more correct here, not
    merely earlier.
    """
    api_key = os.getenv("WEATHER_API_KEY")
    lat = os.getenv("WEATHER_LAT", "32.7767")
    lon = os.getenv("WEATHER_LON", "-96.7970")

    if not api_key:
        return None

    try:
        url = "https://api.openweathermap.org/data/2.5/forecast"
        resp = requests.get(url, params={
            "lat": lat,
            "lon": lon,
            "appid": api_key,
            "units": "imperial",
            "cnt": 8,  # next 24 hours in 3-hour blocks
        }, timeout=10)
        resp.raise_for_status()
        data = resp.json()

        city = data.get("city", {}).get("name", "your area")
        forecasts = data.get("list", [])

        if not forecasts:
            return None

        tz = local_tz()
        today = local_today()
        todays = [
            f for f in forecasts
            if datetime.datetime.fromtimestamp(f["dt"], tz).date() == today
        ]
        # Generated so late in the day that no block falls on today's date (after
        # about 21:00 local). Drop the section rather than speak TOMORROW's high
        # as today's -- a silent fallback here produces a confident wrong number,
        # which is the one failure this briefing must never make.
        if not todays:
            print("Weather: no forecast blocks left on today's date; skipping section")
            return None

        current = forecasts[0]
        temp_now = round(current["main"]["temp"])
        desc_now = current["weather"][0]["description"]

        temps = [f["main"]["temp"] for f in todays]
        high = round(max(temps))
        low = round(min(temps))

        # Daytime description: the block nearest midday, so the summary describes
        # the day she is walking into rather than the dark hours before it.
        midday = min(
            todays,
            key=lambda f: abs(datetime.datetime.fromtimestamp(f["dt"], tz).hour - 13),
        )
        description = midday["weather"][0]["description"]

        # Check for rain/snow -- today only, so "later today" is true.
        precip = None
        for f in todays:
            for w in f.get("weather", []):
                if w["main"] in ("Rain", "Snow", "Thunderstorm"):
                    precip = w["description"]
                    break
            if precip:
                break

        return {
            "city": city,
            "temp_now": temp_now,
            "description": description,
            "description_at_generation": desc_now,
            "high": high,
            "low": low,
            "precipitation": precip,
        }
    except Exception as e:
        print(f"Weather fetch error: {e}")
        return None


def format_weather(weather):
    """Turn weather dict into a spoken sentence."""
    if not weather:
        return ""

    # No current conditions: the briefing is rendered hours before it is heard,
    # so "right now is 41 degrees" would be a confident lie by the time she wakes.
    text = (
        f"In {weather['city']} today, {weather['description']}, "
        f"with a high of {weather['high']} and a low of {weather['low']}."
    )

    if weather["precipitation"]:
        text += f" Heads up — {weather['precipitation']} is expected later today."

    return text
