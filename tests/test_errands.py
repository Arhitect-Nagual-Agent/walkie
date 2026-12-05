"""What you asked each session through walkie, kept two days (0.3.0, the radio's errands): the brain finds «the chat
where we picked a laptop» by it, whatever the tab is called now."""
from walkie.errands import Errands

T0 = 1_800_000_000.0


def test_each_sessions_errands_newest_first_three_at_most(tmp_path):
    now = [T0]
    errands = Errands(tmp_path / "errands.json", clock=lambda: now[0])
    for minute, text in enumerate(["pick a laptop under 1500", "compare two of them", "add the prices", "check stock"]):
        now[0] = T0 + minute * 60
        errands.add("s1", text)
    errands.add("s2", "run the tests")
    assert [text for _, text in errands.recent()["s1"]] == ["check stock", "add the prices", "compare two of them"]
    assert [text for _, text in errands.recent()["s2"]] == ["run the tests"]


def test_errands_live_two_days_and_outlive_walkie(tmp_path):
    now = [T0]
    Errands(tmp_path / "errands.json", clock=lambda: now[0]).add("s1", "pick a laptop")
    now[0] += 47 * 3600
    again = Errands(tmp_path / "errands.json", clock=lambda: now[0])  # walkie started anew
    assert [text for _, text in again.recent()["s1"]] == ["pick a laptop"]
    now[0] += 2 * 3600
    assert again.recent() == {}


def test_no_key_and_no_mail_address_is_kept_and_a_file_that_cannot_be_written_stops_nothing(tmp_path):
    errands = Errands(tmp_path / "errands.json")
    key = "sk-ant-api03-" + "x" * 90
    errands.add("s1", f"use the key {key} and mail someone@example.com")
    kept = (tmp_path / "errands.json").read_text(encoding="utf-8")
    assert key not in kept and "someone@example.com" not in kept
    taken = tmp_path / "taken"
    taken.mkdir()
    Errands(taken).add("s1", "anything")  # a folder where the file should be: nothing kept, nothing raised

