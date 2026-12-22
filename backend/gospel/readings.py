"""Fetches the Catholic gospel of the day and turns it into draft messages."""

import html
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date, timedelta

import requests
from django.conf import settings

from .models import Message

# Blanks the user fills in. A message that still has one can't be approved.
QUESTION_BLANK = "[Write one reflection question about the gospel]"
REFLECTION_BLANK = "[Write a reflection of about 100 words]"


class ReadingError(Exception):
    """The gospel for a day could not be fetched."""


@dataclass
class Reading:
    date: date
    day_name: str
    title: str
    reference: str
    text: str
    copyright: str


def to_text(markup):
    markup = re.sub(r"\s*\n\s*", " ", markup)
    markup = re.sub(r"<br\s*/?>", "\n", markup)
    text = html.unescape(re.sub(r"<[^>]+>", "", markup))
    return "\n".join(line.strip() for line in text.split("\n")).strip()


def format_reference(raw):
    """Turns the feed's "1,39-45.56" into the usual "1:39-45, 56"."""
    chapter, comma, verses = raw.strip().rstrip(".").partition(",")
    return f"{chapter}:{verses.replace('.', ', ')}" if comma else chapter


def _get(day, kind):
    params = {
        "date": day.strftime("%Y%m%d"),
        "type": kind,
        "lang": settings.GOSPEL_LANGUAGE,
        "content": "GSP",
    }
    try:
        response = requests.get(settings.GOSPEL_API_URL, params=params, timeout=15)
        response.raise_for_status()
    except requests.RequestException as exc:
        raise ReadingError("The gospel service could not be reached. Try again shortly.") from exc
    response.encoding = "utf-8"
    # The feed reports problems as an HTML page with status 200.
    if "<html" in response.text.lower():
        if "30 days" in response.text:
            raise ReadingError("The gospel service only covers 30 days either side of today.")
        raise ReadingError("The gospel service returned an error for this day.")
    return to_text(response.text)


def fetch_reading(day):
    title = _get(day, "reading_lt")
    body = _get(day, "reading")
    day_name = _get(day, "liturgic_t")

    text, _, notice = body.partition("Copyright")
    text = text.strip()
    if not title or not text:
        raise ReadingError("The gospel service has no reading for this day.")
    if day_name.lower().startswith("readings for"):
        day_name = ""  # placeholder the feed uses on ordinary weekdays

    reference = ""
    match = re.match(r"(.*\bSaint (\w+)) (\d.*)$", title)
    if match:
        numbers = format_reference(match[3])
        title, reference = f"{match[1]} {numbers}", f"{match[2]} {numbers}"
    copyright_line = f"Copyright {notice.strip().splitlines()[0]}" if notice.strip() else ""
    return Reading(day, day_name, title, reference, text, copyright_line)


def compose_body(reading):
    footer = [line for line in (reading.copyright, "Source: dailygospel.org") if line]
    return "\n\n".join(
        [
            QUESTION_BLANK,
            "This is our reflection for today",
            reading.title,
            reading.text,
            REFLECTION_BLANK,
            "\n".join(footer),
        ]
    )


def week_dates(day):
    """Monday to Sunday of the week containing `day`."""
    monday = day - timedelta(days=day.weekday())
    return [monday + timedelta(days=n) for n in range(7)]


def prepare_week(day):
    """Drafts every missing day of the week. Existing messages are never touched.

    Returns {date: error} for the days that could not be fetched.
    """
    dates = week_dates(day)
    existing = set(Message.objects.filter(date__in=dates).values_list("date", flat=True))
    missing = [d for d in dates if d not in existing]

    def attempt(d):
        try:
            return fetch_reading(d)
        except ReadingError as exc:
            return exc

    errors = {}
    with ThreadPoolExecutor(max_workers=4) as pool:
        for d, result in zip(missing, pool.map(attempt, missing)):
            if isinstance(result, ReadingError):
                errors[d] = str(result)
                continue
            Message.objects.get_or_create(
                date=d,
                defaults={
                    "kind": Message.Kind.GOSPEL,
                    "title": result.title[:200],
                    "reference": result.reference[:100],
                    "body": compose_body(result),
                },
            )
    return errors
