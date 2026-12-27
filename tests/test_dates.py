from datetime import datetime, timedelta, timezone

import pytest

from articleDateExtract import date_from_url, parse_date

UTC = timezone.utc


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("2015-11-26", datetime(2015, 11, 26)),
        ("2015-11-26T07:11:02Z", datetime(2015, 11, 26, 7, 11, 2, tzinfo=UTC)),
        ("2015-11-26T11:53:00.250Z", datetime(2015, 11, 26, 11, 53, 0, 250000, UTC)),
        (
            "2015-11-25T19:56:04+0530",
            datetime(2015, 11, 25, 19, 56, 4, tzinfo=timezone(timedelta(hours=5, minutes=30))),
        ),
        (
            "2015-11-25 19:56 -05:00",
            datetime(2015, 11, 25, 19, 56, tzinfo=timezone(timedelta(hours=-5))),
        ),
        ("201511261006", datetime(2015, 11, 26, 10, 6)),
        ("20151126T071102Z", datetime(2015, 11, 26, 7, 11, 2, tzinfo=UTC)),
        ("20151126", datetime(2015, 11, 26)),
        ("1448521862", datetime(2015, 11, 26, 7, 11, 2, tzinfo=UTC)),
        (1448521862000, datetime(2015, 11, 26, 7, 11, 2, tzinfo=UTC)),
        ("Thu, 26 Nov 2015 06:42:00 GMT", datetime(2015, 11, 26, 6, 42, tzinfo=UTC)),
        ("Thursday, November 26, 2015,  6:42 AM", datetime(2015, 11, 26, 6, 42)),
        ("10:27:15 AM Thursday, November 26, 2015", datetime(2015, 11, 26, 10, 27, 15)),
        ("11/24/2015 01:05PM", datetime(2015, 11, 24, 13, 5)),
        ("12:05 a.m. on 26 Nov 2015", datetime(2015, 11, 26, 0, 5)),
        ("26th of November, 2015", datetime(2015, 11, 26)),
        ("26-Nov-2015", datetime(2015, 11, 26)),
        ("By Ann Lee | Published Nov. 26, 2015 | 12 comments", datetime(2015, 11, 26)),
        ("26 de noviembre de 2015", datetime(2015, 11, 26)),
        ("1er août 2015 à 10h30", datetime(2015, 8, 1, 10, 30)),
        ("26. März 2015", datetime(2015, 3, 26)),
        ("26 листопада 2015", datetime(2015, 11, 26)),
        ("26 ноября 2015 г.", datetime(2015, 11, 26)),
        ("26 Kasım 2015", datetime(2015, 11, 26)),
        ("2015年11月26日", datetime(2015, 11, 26)),
        ("2015년 11월 26일", datetime(2015, 11, 26)),
    ],
)
def test_parse(text, expected):
    result = parse_date(text)
    assert result == expected
    assert result.utcoffset() == expected.utcoffset()


@pytest.mark.parametrize(
    "text",
    [
        "", "   ", None, True, [], "12", "Thursday", "November 2015", "10:30", "2015",
        "2015-13-45", "31 February 2015", "26 Foo 2015", "call 555 2015 now", "1234567890123456",
        "999999999", "3 hours ago",
    ],
)  # fmt: skip
def test_incomplete_text_is_not_completed_from_today(text):
    assert parse_date(text) is None


def test_day_first():
    assert parse_date("03/04/2021") == datetime(2021, 3, 4)
    assert parse_date("03/04/2021", day_first=True) == datetime(2021, 4, 3)
    assert parse_date("03.04.2021") == datetime(2021, 4, 3)
    assert parse_date("25/04/2021", day_first=False) == datetime(2021, 4, 25)
    assert parse_date("04/25/2021", day_first=True) == datetime(2021, 4, 25)


def test_first_date_wins_with_its_own_time():
    text = "Published 26 Nov 2015 07:00, updated 2015-11-28 09:30"
    assert parse_date(text) == datetime(2015, 11, 26, 7)
    assert parse_date("Published 26 Nov 2015. Updated 28 Nov 2015 09:30") == datetime(2015, 11, 26)


def test_relative():
    now = datetime(2020, 5, 10, 12, 0, tzinfo=UTC)
    assert parse_date("3 hours ago", relative_to=now) == now - timedelta(hours=3)
    assert parse_date("an hour ago", relative_to=now) == now - timedelta(hours=1)
    assert parse_date("Yesterday", relative_to=now) == datetime(2020, 5, 9, tzinfo=UTC)


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("http://x.com/2015/11/29/tyro-payments/", datetime(2015, 11, 29)),
        ("http://x.com/world/2015/nov/29/story", datetime(2015, 11, 29)),
        ("http://x.com/story-2015-11-29.html", datetime(2015, 11, 29)),
        ("http://x.com/story_20151129.html", datetime(2015, 11, 29)),
        ("http://x.com/article/idUSL1N0W729420150305", None),
        ("http://x.com/2015/11/story", None),
        ("http://x.com/2015/99/99/story", None),
        ("http://x.com/article.302762", None),
    ],
)
def test_url(url, expected):
    assert date_from_url(url) == expected
