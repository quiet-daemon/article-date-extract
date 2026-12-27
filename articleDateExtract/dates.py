"""Strict, multilingual date parsing.

Unlike fuzzy parsers, :func:`parse_date` never fills in missing parts from
today's date: text without a full year, month and day gives ``None``.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone, tzinfo

_MONTHS_BY_LANGUAGE = {
    "en": "jan january|feb february|mar march|apr april|may|jun june|jul july|aug august|"
    "sep sept september|oct october|nov november|dec december",
    "es": "ene enero|feb febrero|mar marzo|abr abril|may mayo|jun junio|jul julio|ago agosto|"
    "sep sept septiembre setiembre|oct octubre|nov noviembre|dic diciembre",
    "fr": "janv janvier|fév févr février fevrier|mars|avr avril|mai|juin|juil juillet|août aout|"
    "sept septembre|oct octobre|nov novembre|déc décembre decembre",
    "de": "jan januar jänner|feb februar|mär märz maerz|apr april|mai|jun juni|jul juli|"
    "aug august|sep sept september|okt oktober|nov november|dez dezember",
    "pt": "jan janeiro|fev fevereiro|mar março marco|abr abril|mai maio|jun junho|jul julho|"
    "ago agosto|set setembro|out outubro|nov novembro|dez dezembro",
    "it": "gen gennaio|feb febbraio|mar marzo|apr aprile|mag maggio|giu giugno|lug luglio|"
    "ago agosto|set settembre|ott ottobre|nov novembre|dic dicembre",
    "nl": "jan januari|feb februari|mrt maart|apr april|mei|jun juni|jul juli|aug augustus|"
    "sep september|okt oktober|nov november|dec december",
    "scandinavian": "januar januari|februar februari|marts mars|april|maj mai|juni|juli|"
    "august augusti|september|oktober|november|december desember",
    "pl": "sty stycznia styczeń|lut lutego luty|mar marca marzec|kwi kwietnia kwiecień|"
    "maj maja|cze czerwca czerwiec|lip lipca lipiec|sie sierpnia sierpień|"
    "wrz września wrzesień|paź października październik|lis listopada listopad|"
    "gru grudnia grudzień",
    "ru": "янв января январь|фев февр февраля февраль|мар марта март|апр апреля апрель|"
    "мая май|июн июня июнь|июл июля июль|авг августа август|сен сент сентября сентябрь|"
    "окт октября октябрь|ноя нояб ноября ноябрь|дек декабря декабрь",
    "uk": "січня січень|лютого лютий|березня березень|квітня квітень|травня травень|"
    "червня червень|липня липень|серпня серпень|вересня вересень|жовтня жовтень|"
    "листопада|грудня грудень",
    "tr": "oca ocak|şub şubat|mart|nis nisan|may mayıs|haz haziran|tem temmuz|ağu ağustos|"
    "eyl eylül|eki ekim|kas kasım|ara aralık",
    "id": "januari|februari|maret|april|mei|juni|juli|agu agustus|september|oktober|november|"
    "des desember",
}

MONTHS: dict[str, int] = {}
for _names in _MONTHS_BY_LANGUAGE.values():
    for _number, _group in enumerate(_names.split("|"), start=1):
        for _name in _group.split():
            MONTHS.setdefault(_name, _number)

_TZ_HOURS = {
    "z": 0, "utc": 0, "gmt": 0, "wet": 0, "bst": 1, "cet": 1, "west": 1, "cest": 2, "eet": 2,
    "eest": 3, "msk": 3, "ist": 5.5, "sgt": 8, "hkt": 8, "jst": 9, "kst": 9, "aest": 10,
    "aedt": 11, "est": -5, "edt": -4, "cst": -6, "cdt": -5, "mst": -7, "mdt": -6, "pst": -8,
    "pdt": -7,
}  # fmt: skip

_YEAR = r"(?P<y>(?:19|20)\d{2})"
_WORD = r"(?P<mon>[^\W\d_]{3,12})"
_DAY = r"(?P<d>\d{1,2})"
_DATE_PATTERNS = [
    # 2015-11-26, 2015/11/26
    re.compile(rf"(?<!\d){_YEAR}(?P<sep>[-/.])(?P<m>\d{{1,2}})(?P=sep){_DAY}(?!\d)"),
    # 2015年11月26日, 2015년 11월 26일
    re.compile(rf"(?<!\d){_YEAR}\s*[年년]\s*(?P<m>\d{{1,2}})\s*[月월]\s*{_DAY}\s*[日일]"),
    # 26 November 2015, 26th of November, 2015, 26 de noviembre de 2015, 26. November 2015
    re.compile(
        rf"(?<!\d){_DAY}(?:st|nd|rd|th|er|º|°)?[\s\-/.,]{{0,3}}(?:(?:of|de)\s+)?"
        rf"{_WORD}\.?[\s\-/.,]{{0,3}}(?:(?:de|del)\s+)?{_YEAR}(?!\d)",
        re.IGNORECASE,
    ),
    # November 26, 2015
    re.compile(
        rf"(?<![^\W\d_]){_WORD}\.?[\s\-]{{0,3}}{_DAY}(?:st|nd|rd|th)?[\s,\-/.]{{1,3}}{_YEAR}(?!\d)",
        re.IGNORECASE,
    ),
    # 2015-Nov-26, 2015 November 26
    re.compile(rf"(?<!\d){_YEAR}[\s\-/.,]{{1,3}}{_WORD}\.?[\s\-/.,]{{1,3}}{_DAY}(?!\d)"),
    # 26/11/2015, 11/26/2015, 26.11.2015
    re.compile(
        rf"(?<![\d/.\-])(?P<a>\d{{1,2}})(?P<sep>[-/.])(?P<b>\d{{1,2}})(?P=sep){_YEAR}(?!\d)"
    ),
    # 26/11/15
    re.compile(r"(?<![\d/])(?P<a>\d{1,2})/(?P<b>\d{1,2})/(?P<y2>\d{2})(?![\d/])"),
]
_COMPACT = re.compile(
    r"((?:19|20)\d{2})(\d{2})(\d{2})(?:[T ]?(\d{2})(\d{2})(\d{2})?)?\s*(Z|[+-]\d{2}:?\d{2})?"
)
_TIME = re.compile(
    r"(?<![\d:])(?P<h>[01]?\d|2[0-3])[:h](?P<mi>[0-5]\d)"
    r"(?::(?P<s>[0-5]\d)(?:[.,](?P<f>\d{1,9}))?)?(?![\d:])"
    r"(?:\s?(?P<ap>[ap])\.?m\b\.?)?"
    r"(?:\s?(?P<off>[+-]\d{2}(?::?(?:00|30|45))?(?![\d:]))|\s?\(?(?P<tz>[a-z]{1,4})\b)?",
    re.IGNORECASE,
)
_RELATIVE = re.compile(
    r"\b(\d{1,3}|an?|one)\s*(second|sec|minute|min|hour|hr|day|week)s?\s+ago\b", re.IGNORECASE
)
_RELATIVE_SECONDS = {
    "sec": 1, "second": 1, "min": 60, "minute": 60, "hr": 3600, "hour": 3600,
    "day": 86400, "week": 604800,
}  # fmt: skip
_MAX_TEXT = 400


def _offset(text: str | None) -> tzinfo | None:
    if not text:
        return None
    if text[0] in "+-":
        digits = text[1:].replace(":", "")
        delta = timedelta(hours=int(digits[:2]), minutes=int(digits[2:] or 0))
        if delta > timedelta(hours=14):
            return None
        return timezone(-delta if text[0] == "-" else delta) if delta else timezone.utc
    hours = _TZ_HOURS.get(text.lower())
    if hours is None:
        return None
    return timezone(timedelta(hours=hours)) if hours else timezone.utc


def _find_time(text: str, start: int, end: int) -> tuple[int, int, int, int, tzinfo | None]:
    """Find the time belonging to the date at ``text[start:end]``."""
    match = _TIME.search(text, end)
    if match is None or re.search(r"\d", text[end : match.start()]) or match.start() - end > 15:
        match = None
        for before in _TIME.finditer(text, 0, start):
            gap = text[before.end() : start]
            if len(gap) <= 25 and not re.search(r"\d", gap):
                match = before
    if match is None:
        return 0, 0, 0, 0, None
    hour = int(match["h"])
    if match["ap"] and 1 <= hour <= 12:
        hour = hour % 12 + (12 if match["ap"].lower() == "p" else 0)
    micro = int((match["f"] or "0")[:6].ljust(6, "0"))
    zone = _offset(match["off"] or match["tz"])
    return hour, int(match["mi"]), int(match["s"] or 0), micro, zone


def _ymd(match: re.Match[str], day_first: bool | None) -> tuple[int, int, int] | None:
    parts = match.groupdict()
    year = int(parts["y"]) if parts.get("y") else 2000 + int(parts["y2"])
    if parts.get("mon"):
        month = MONTHS.get(parts["mon"].lower())
        return (year, month, int(parts["d"])) if month else None
    if parts.get("m"):
        return year, int(parts["m"]), int(parts["d"])
    first, second = int(parts["a"]), int(parts["b"])
    if day_first is None:
        day_first = parts.get("sep") == "."
    if first > 12 or (day_first and second <= 12):
        return year, second, first
    return year, first, second


def _parse_digits(text: str) -> datetime | None:
    if re.fullmatch(r"\d{10}|\d{13}", text):
        seconds = int(text[:10])
        # Unix timestamps from 1990 on. Below that it is some other number.
        if seconds >= 631152000:
            return datetime.fromtimestamp(seconds, timezone.utc)
        return None
    match = _COMPACT.fullmatch(text)
    if match is None:
        return None
    try:
        numbers = [int(part or 0) for part in match.groups()[:6]]
        return datetime(*numbers, tzinfo=_offset(match[7]))  # type: ignore[arg-type,misc]
    except ValueError:
        return None


def _parse_relative(text: str, now: datetime) -> datetime | None:
    match = _RELATIVE.search(text)
    if match:
        amount = int(match[1]) if match[1].isdigit() else 1
        return now - timedelta(seconds=amount * _RELATIVE_SECONDS[match[2].lower()])
    if re.search(r"\byesterday\b", text, re.IGNORECASE):
        return (now - timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    if re.search(r"\bjust now\b", text, re.IGNORECASE):
        return now
    return None


def parse_date(
    text: object, *, day_first: bool | None = None, relative_to: datetime | None = None
) -> datetime | None:
    """Return the first complete date in ``text``, or ``None``.

    :param day_first: how to read ambiguous dates such as ``03/04/2021``. By
        default the month comes first, except with dots (``03.04.2021``).
    :param relative_to: also accept phrases like "3 hours ago", counted back
        from this moment.

    The result is timezone-aware only if the text names a timezone.
    """
    if isinstance(text, bool) or not isinstance(text, (str, int, float)):
        return None
    value = str(int(text)) if isinstance(text, float) and text == text // 1 else str(text)
    value = " ".join(value[:_MAX_TEXT].split())
    if not value:
        return None
    if value[0].isdigit():
        compact = _parse_digits(value)
        if compact:
            return compact

    best: tuple[int, int, datetime] | None = None
    for order, pattern in enumerate(_DATE_PATTERNS):
        for match in pattern.finditer(value):
            if best and match.start() >= best[0]:
                break
            ymd = _ymd(match, day_first)
            if ymd is None:
                continue
            hour, minute, second, micro, zone = _find_time(value, match.start(), match.end())
            try:
                found = datetime(*ymd, hour, minute, second, micro, zone)
            except ValueError:
                continue
            best = (match.start(), order, found)
            break
    if best:
        return best[2]
    return _parse_relative(value, relative_to) if relative_to else None


_URL_DATES = [
    re.compile(
        r"(?<!\d)((?:19|20)\d{2})(?P<sep>[/_.-])(\d{1,2}|[a-z]{3,9})(?P=sep)(\d{1,2})(?!\d)", re.I
    ),
    re.compile(r"(?<!\d)((?:19|20)\d{2})/?([01]\d)/?([0-3]\d)(?!\d)"),
]


def date_from_url(url: str) -> datetime | None:
    """Return the date embedded in a URL such as ``/2015/11/26/story``."""
    for pattern in _URL_DATES:
        for match in pattern.finditer(url):
            groups = [g for g in match.groups() if g not in tuple("/_.-")]
            month = int(groups[1]) if groups[1].isdigit() else MONTHS.get(groups[1].lower(), 0)
            try:
                return datetime(int(groups[0]), month, int(groups[2]))
            except ValueError:
                continue
    return None
