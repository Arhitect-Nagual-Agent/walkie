"""Your diary (0.3.0, the radio's): every exchange by day, in Markdown, on your disk — and «what did I say yesterday
about the API?» reads it back to the brain."""
import datetime as dt
import os

import pytest

from walkie.diary import Diary


def at(day: int, hour: int, minute: int = 0) -> float:
    return dt.datetime(2026, 12, day, hour, minute).timestamp()


def test_each_exchange_goes_into_its_days_file_under_its_conversations_time(tmp_path):
    diary = Diary(tmp_path, name="Jarvis")
    diary.add(at(5, 14, 2), "how's the backend?", "[deadpan] Still running the tests.")
    diary.add(at(5, 14, 3), "tell it to push", "", cut="")  # cut before a word of the answer
    diary.news(at(5, 14, 5), "Docs is waiting for you: push them to main?")
    diary.add(at(5, 16, 30), "thanks", "Over.")  # quiet for over ten minutes: a new conversation
    diary.add(at(5, 16, 31), "uh huh", "")  # not for walkie: nothing said back
    assert (tmp_path / "2026-12-05.md").read_text(encoding="utf-8") == (
        "# 05.12.2026, Saturday\n"
        "\n## 14:02\n\n"
        "- 14:02 **You:** how's the backend?\n"
        "- 14:02 **Jarvis:** Still running the tests.\n"
        "- 14:03 **You:** tell it to push\n"
        "    - _you cut in_\n"
        "- 14:05 **Jarvis, on its own:** Docs is waiting for you: push them to main?\n"
        "\n## 16:30\n\n"
        "- 16:30 **You:** thanks\n"
        "- 16:30 **Jarvis:** Over.\n")
    diary.add(at(6, 0, 5), "still up?", "I'm here.")  # past midnight: the next day's file
    assert (tmp_path / "2026-12-06.md").read_text(encoding="utf-8").startswith("# 06.12.2026, Sunday\n\n## 00:05\n")


def test_no_key_and_no_mail_address_goes_in(tmp_path):
    diary = Diary(tmp_path)
    key = "sk-ant-api03-" + "x" * 90
    diary.add(at(5, 9), f"my key is {key}, mail me at someone@example.com", "Okay.")
    text = (tmp_path / "2026-12-05.md").read_text(encoding="utf-8")
    assert key not in text and "someone@example.com" not in text and "**You:** my key is" in text


def test_a_diary_that_cannot_be_written_never_stops_walkie(tmp_path):
    taken = tmp_path / "diary"
    taken.write_text("a file where the folder should be", encoding="utf-8")
    Diary(taken).add(at(5, 9), "hello", "Yes?")
    Diary(taken).news(at(5, 9), "Backend is done.")  # no exception either


def test_recall_finds_what_you_said_on_a_day_and_about_a_subject(tmp_path):
    diary = Diary(tmp_path)
    diary.add(at(4, 10), "tell the API to add pagination", "Sent to API.")
    diary.add(at(4, 10, 2), "how's the docs session?", "Docs is idle.")  # the same conversation: an exchange apart
    diary.add(at(5, 9), "ask the API about rate limits", "Sent to API.")
    diary.add(at(5, 10), "скажи бэкенду прогнать тесты", "Sent to Backend.")
    diary.news(at(5, 10, 5), "Backend is done: all 42 tests pass.")  # walkie's own news: an exchange of its own
    now = at(5, 12)
    yesterday = diary.recall("what did I say yesterday about the API?", now)
    assert "04.12" in yesterday and "pagination" in yesterday and "rate limits" not in yesterday
    assert "docs" not in yesterday.lower()  # no word of yours in it
    week = diary.recall("what did I ask about the API", now)
    assert week.index("rate limits") < week.index("pagination") and "docs" not in week.lower()  # the newest first
    whole = diary.recall("what did I say yesterday?", now)  # no subject: all of that day
    assert "pagination" in whole and "docs session" in whole and "rate limits" not in whole
    tests = diary.recall("что я говорил сегодня про тесты", now)
    assert "прогнать тесты" in tests and "Backend is done" not in tests
    assert diary.recall("what did I say about kubernetes", now) == \
        "Nothing in the diary on «what did I say about kubernetes»."
    assert diary.recall("what did I say the day before yesterday?", now) == \
        "Nothing in the diary on «what did I say the day before yesterday?» for 03.12."


def test_recall_gives_the_best_match_first_and_no_more_than_its_share(tmp_path):
    diary = Diary(tmp_path)
    diary.add(at(5, 9), "the API tests are red", "Backend says two fail.")
    diary.add(at(5, 10), "API", "Which session?")
    found = diary.recall("what about the API tests", at(5, 12))
    assert found.index("tests are red") < found.index("**You:** API")  # two of your words before one, though older
    assert len(diary.recall("what about the API tests", at(5, 12), chars=60)) < 120


@pytest.mark.skipif(os.name != "posix", reason="on Windows your profile folder is yours alone")
def test_the_diary_folder_is_yours_alone(tmp_path):
    Diary(tmp_path / "diary").add(at(5, 9), "hello", "Yes?")
    assert (tmp_path / "diary").stat().st_mode & 0o777 == 0o700

