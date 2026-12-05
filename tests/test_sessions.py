import json
import os
import time
from pathlib import Path

import pytest

from walkie.sessions import ClaudeWatcher, CodexWatcher, Watchers

T0 = 1_800_000_000.0


def iso(ts: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(ts)) + ".000Z"


def write(path: Path, *lines: dict, mtime: float | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        for line in lines:
            f.write(json.dumps(line) + "\n")
    if mtime is not None:
        os.utime(path, (mtime, mtime))


def user(text: str, ts: float, **extra) -> dict:
    return {"type": "user", "timestamp": iso(ts), "cwd": "/work/app", "message": {"role": "user", "content": text},
            **extra}


def assistant(ts: float, text: str = "", tools: tuple[str, ...] = (), stop: str = "end_turn") -> dict:
    content = [{"type": "text", "text": text}] if text else []
    content += [{"type": "tool_use", "id": f"t{i}{ts}", "name": name, "input": {}} for i, name in enumerate(tools)]
    return {"type": "assistant", "timestamp": iso(ts), "message": {"content": content, "stop_reason": stop}}


def tool_result(tool_id: str, ts: float) -> dict:
    return {"type": "user", "timestamp": iso(ts), "cwd": "/work/app", "toolUseResult": {},
            "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": tool_id, "content": "ok"}]}}


def thinking(ts: float, stop: str = "end_turn") -> dict:
    return {"type": "assistant", "timestamp": iso(ts),
            "message": {"id": "m1", "content": [{"type": "thinking", "thinking": "", "signature": "s"}],
                        "stop_reason": stop}}


def test_an_answer_written_in_two_lines_is_heard_whole(tmp_path):
    # the video's run 3, 28.11: Claude Code writes a final answer's thinking and its words as two lines, both
    # «end_turn»; the first closed the turn, and «Should I push it?» in the second was never told
    transcript = tmp_path / "proj" / "docs.jsonl"
    write(transcript, user("document it, commit it, then ask me whether to push", T0), mtime=T0)
    watcher = ClaudeWatcher(tmp_path)
    watcher.poll(T0)
    write(transcript, thinking(T0 + 10), mtime=T0 + 10)
    sessions, events = watcher.poll(T0 + 10)
    assert sessions[0].state == "working" and events == []
    write(transcript, assistant(T0 + 10, "Committed.\n\n**Should I push it?** It would go to main on origin."),
          mtime=T0 + 10)
    sessions, events = watcher.poll(T0 + 11)
    assert sessions[0].state == "waiting" and [e.kind for e in events] == ["waiting"]


def test_a_turn_that_ends_without_words_ends_at_its_duration_line(tmp_path):
    transcript = tmp_path / "proj" / "infra.jsonl"
    write(transcript, user("bump the base image", T0), mtime=T0)
    watcher = ClaudeWatcher(tmp_path)
    watcher.poll(T0)
    write(transcript, thinking(T0 + 400), {"type": "system", "subtype": "turn_duration", "timestamp": iso(T0 + 400),
                                           "durationMs": 400_000}, mtime=T0 + 400)
    sessions, events = watcher.poll(T0 + 401)
    assert sessions[0].state == "idle" and [e.kind for e in events] == ["done"]


def test_a_call_waiting_for_your_permission_keeps_its_session_waiting_until_it_is_answered(tmp_path):
    # the video's run 2, 28.11: walkie said «web needs your permission», then eight minutes later «web is still
    # grinding» — the ask came through the plugin, and the transcript alone showed a turn under way
    transcript = tmp_path / "proj" / "web.jsonl"
    asks: dict = {}
    watcher = ClaudeWatcher(tmp_path, asks=lambda: asks)
    write(transcript, user("change the button, then run node --test", T0), mtime=T0)
    watcher.poll(T0)
    asks["web"] = {"action": "PowerShell node --test", "at": T0 + 2.5}  # the plugin's word, before the call's line
    session = watcher.poll(T0 + 3)[0][0]
    assert (session.state, session.asking) == ("waiting", "PowerShell node --test")
    write(transcript, assistant(T0 + 2, tools=("PowerShell",), stop="tool_use"), mtime=T0 + 3)
    session = watcher.poll(T0 + 480)[0][0]
    assert (session.state, session.asking, session.asking_since) == ("waiting", "PowerShell node --test", T0 + 2.5)
    write(transcript, tool_result(f"t0{T0 + 2}", T0 + 490), mtime=T0 + 490)  # answered: the command ran
    session = watcher.poll(T0 + 491)[0][0]
    assert (session.state, session.asking) == ("working", "")


def test_a_later_call_of_the_same_tool_is_not_the_one_that_asked(tmp_path):
    transcript = tmp_path / "proj" / "api.jsonl"
    write(transcript, user("run the tests", T0), assistant(T0 + 2, tools=("PowerShell",), stop="tool_use"),
          mtime=T0 + 2)
    asks = {"api": {"action": "PowerShell python -m unittest", "at": T0 + 2.5}}
    watcher = ClaudeWatcher(tmp_path, asks=lambda: asks)
    assert watcher.poll(T0 + 3)[0][0].state == "waiting"
    write(transcript, tool_result(f"t0{T0 + 2}", T0 + 30), assistant(T0 + 31, tools=("PowerShell",), stop="tool_use"),
          mtime=T0 + 31)
    session = watcher.poll(T0 + 32)[0][0]
    assert (session.state, session.asking) == ("working", "")


def test_a_question_in_its_dialog_is_not_a_permission(tmp_path):
    transcript = tmp_path / "proj" / "db.jsonl"
    write(transcript, user("pick a db", T0), assistant(T0 + 3, tools=("AskUserQuestion",), stop="tool_use"),
          mtime=T0 + 3)
    asks = {"db": {"action": "AskUserQuestion", "at": T0 + 3.5}}
    session = ClaudeWatcher(tmp_path, asks=lambda: asks).poll(T0 + 4)[0][0]
    assert (session.state, session.asking) == ("waiting", "")


def test_a_session_is_working_then_done_and_a_long_turn_is_announced(tmp_path):
    transcript = tmp_path / "proj" / "s1.jsonl"
    write(transcript, {"type": "ai-title", "aiTitle": "Fix the login bug"}, user("old task", T0 - 600),
          assistant(T0 - 590, "done before"), mtime=T0)
    watcher = ClaudeWatcher(tmp_path)
    sessions, events = watcher.poll(T0)
    assert [s.title for s in sessions] == ["Fix the login bug"]
    assert events == []  # the first look is silent

    write(transcript, user("make the tests pass", T0 + 10), assistant(T0 + 20, tools=("Bash",), stop="tool_use"),
          mtime=T0 + 20)
    sessions, events = watcher.poll(T0 + 21)
    assert sessions[0].state == "working" and sessions[0].steps == ["Bash"] and events == []

    write(transcript, assistant(T0 + 400, "All 42 tests pass."), mtime=T0 + 400)
    sessions, events = watcher.poll(T0 + 401)
    assert sessions[0].state == "idle"
    assert [(e.kind, round(e.worked_s)) for e in events] == [("done", 390)]
    assert sessions[0].last_text == "All 42 tests pass."


def test_a_question_at_the_end_of_an_answer_waits_for_you(tmp_path):
    transcript = tmp_path / "proj" / "s2.jsonl"
    write(transcript, user("deploy?", T0), mtime=T0)
    watcher = ClaudeWatcher(tmp_path)
    watcher.poll(T0)
    write(transcript, assistant(T0 + 5, "The build is green. Deploy to production?"), mtime=T0 + 5)
    sessions, events = watcher.poll(T0 + 6)
    assert sessions[0].state == "waiting"
    assert [e.kind for e in events] == ["waiting"]  # a short turn that asks is still worth saying


@pytest.mark.parametrize("text, waits", [
    ("**Do you want me to deploy?** I saw no deploy script, so if yes, tell me how and where to deploy.", True),
    ("Do you want me to push this to origin? main has no upstream, so I'd run git push -u origin main.", True),
    ("Which one do you want?\n\n- Postgres: what you run now\n- SQLite: no server to run", True),
    ("All 42 tests pass.", False),
    ("Why did it fail? The cache key ignored the locale.\n\nFixed in `cache.py`.", False),
    ("The docs are at https://example.com/api?page=2 now.", False),
    ("Renamed `is_ready?` to `ready`.", False),
])
def test_an_answer_waits_for_you_when_its_end_asks(tmp_path, text, waits):
    # the video's run 2, 28.11: «Do you want me to deploy? I saw no deploy script…» — a question with words after it
    # was not heard as one, and walkie said only «API finished pagination»
    transcript = tmp_path / "proj" / "s.jsonl"
    write(transcript, user("go", T0), assistant(T0 + 5, text), mtime=T0 + 5)
    assert (ClaudeWatcher(tmp_path).poll(T0 + 6)[0][0].state == "waiting") is waits


def test_ask_user_question_tool_waits_while_open(tmp_path):
    transcript = tmp_path / "proj" / "s3.jsonl"
    write(transcript, user("pick a db", T0), mtime=T0)
    watcher = ClaudeWatcher(tmp_path)
    watcher.poll(T0)
    write(transcript, assistant(T0 + 3, tools=("AskUserQuestion",), stop="tool_use"), mtime=T0 + 3)
    sessions, events = watcher.poll(T0 + 4)
    assert sessions[0].state == "waiting" and [e.kind for e in events] == ["waiting"]


def test_only_your_words_open_a_turn_not_tool_results_or_hooks(tmp_path):
    transcript = tmp_path / "proj" / "s4.jsonl"
    human = {"kind": "human"}
    hook = {"kind": "hook"}
    write(transcript, user("real prompt", T0, origin=human), mtime=T0)
    watcher = ClaudeWatcher(tmp_path)
    watcher.poll(T0)
    write(transcript, assistant(T0 + 1, "ok"), user("hook says hi", T0 + 2, origin=hook),
          user("spoken task", T0 + 3, origin={"kind": "plugin", "name": "walkie-link", "asUser": True}),
          mtime=T0 + 3)
    sessions, _ = watcher.poll(T0 + 4)
    assert sessions[0].last_prompt == "spoken task" and sessions[0].state == "working"


def test_a_half_written_line_waits_for_the_next_look(tmp_path):
    transcript = tmp_path / "proj" / "s5.jsonl"
    write(transcript, user("go", T0), mtime=T0)
    watcher = ClaudeWatcher(tmp_path)
    watcher.poll(T0)
    line = json.dumps(assistant(T0 + 400, "Finished."))
    with transcript.open("a", encoding="utf-8") as f:
        f.write(line[:20])
    os.utime(transcript, (T0 + 400, T0 + 400))
    _, events = watcher.poll(T0 + 400)
    assert events == []
    with transcript.open("a", encoding="utf-8") as f:
        f.write(line[20:] + "\n")
    os.utime(transcript, (T0 + 401, T0 + 401))
    _, events = watcher.poll(T0 + 401)
    assert [e.kind for e in events] == ["done"]


def test_old_transcripts_are_not_live_unless_their_plugin_is_linked(tmp_path):
    old = tmp_path / "proj" / "old.jsonl"
    write(old, user("ancient", T0 - 10 * 3600), assistant(T0 - 10 * 3600 + 5, "ok"), mtime=T0 - 10 * 3600)
    assert ClaudeWatcher(tmp_path).poll(T0)[0] == []
    linked = ClaudeWatcher(tmp_path, linked=lambda: {"old"})
    assert [s.id for s in linked.poll(T0)[0]] == ["old"]


def test_the_seniors_own_folder_is_skipped(tmp_path):
    write(tmp_path / "C--Users-me--walkie-senior" / "x.jsonl", user("q", T0), mtime=T0)
    assert ClaudeWatcher(tmp_path, skip=("C--Users-me--walkie-senior",)).poll(T0)[0] == []


def test_a_name_from_a_prompt_keeps_no_sentence_end(tmp_path):
    # the video's VS Code run, 28.11: «Write the release notes for this week. needs your permission to run a command»
    write(tmp_path / "p" / "n.jsonl", user("Write the release notes for this week.", T0), mtime=T0)
    assert ClaudeWatcher(tmp_path).poll(T0)[0][0].title == "Write the release notes for this week"


def test_an_untitled_session_is_named_by_its_first_prompt(tmp_path):
    write(tmp_path / "proj" / "n.jsonl", user("Refactor the payment module please\nmore", T0), mtime=T0)
    sessions, _ = ClaudeWatcher(tmp_path).poll(T0)
    assert sessions[0].title == "Refactor the payment module please"


def test_the_name_you_gave_a_session_wins_over_claudes_own(tmp_path):
    # «/rename docs» writes a custom title; Claude Code keeps writing its own titles after it — yours is the name
    transcript = tmp_path / "proj" / "r.jsonl"
    write(transcript, user("Document the pagination params", T0 - 30), {"type": "ai-title", "aiTitle": "Pagination docs"},
          {"type": "custom-title", "customTitle": "docs"}, assistant(T0 - 20, "Done."), mtime=T0)
    watcher = ClaudeWatcher(tmp_path)
    assert [s.title for s in watcher.poll(T0)[0]] == ["docs"]
    write(transcript, {"type": "ai-title", "aiTitle": "Update API documentation"}, mtime=T0 + 5)
    assert [s.title for s in watcher.poll(T0 + 5)[0]] == ["docs"]


def test_a_custom_name_far_above_the_tail_is_found(tmp_path):
    transcript = tmp_path / "proj" / "big.jsonl"
    write(transcript, {"type": "custom-title", "customTitle": "api"}, {"type": "ai-title", "aiTitle": "Add pagination"},
          *[user(f"step {i} " + "x" * 200, T0 - 100 + i * 0.01) for i in range(40)], mtime=T0)
    sessions, _ = ClaudeWatcher(tmp_path, tail_bytes=2_000).poll(T0)
    assert sessions[0].title == "api"


def test_a_session_knows_its_transcript(tmp_path):
    transcript = tmp_path / "proj" / "p.jsonl"
    write(transcript, user("a", T0), mtime=T0)
    assert ClaudeWatcher(tmp_path).poll(T0)[0][0].path == str(transcript)


def test_codex_looks_only_at_recent_days_but_finds_any_thread_by_id(tmp_path):
    old = tmp_path / "sessions" / "2020" / "01" / "01" / f"rollout-2020-01-01T10-00-00-{THREAD}.jsonl"
    write(old, {"type": "session_meta", "payload": {"id": THREAD, "thread_source": "user"}},
          message("user", "old work", T0 - 10), mtime=T0 - 10)
    watcher = CodexWatcher(tmp_path, fresh_s=10**10)
    assert watcher.poll(T0)[0] == []  # not in the last days' folders: not looked at every second
    assert watcher.select(THREAD) and watcher.poll(T0)[0][0].id == THREAD


def codex_rollout(home: Path, thread: str, *lines: dict, source: str = "user", mtime: float = T0) -> Path:
    # in the folder of its day, as Codex keeps it — T0's, not a date of its own: the watcher looks at the days up to
    # the time it is asked at (the folder 2026/11/28 passed only while the wall clock was within a week of it)
    day = time.gmtime(T0)
    path = (home / "sessions" / time.strftime("%Y/%m/%d", day)
            / f"rollout-{time.strftime('%Y-%m-%dT%H-%M-%S', day)}-{thread}.jsonl")
    if not path.exists():
        write(path, {"type": "session_meta", "timestamp": iso(T0 - 100),
                     "payload": {"id": thread, "cwd": "/work/app", "thread_source": source}})
    write(path, *lines, mtime=mtime)
    return path


def event(kind: str, ts: float, **payload) -> dict:
    return {"type": "event_msg", "timestamp": iso(ts), "payload": {"type": kind, **payload}}


def message(role: str, text: str, ts: float) -> dict:
    kind = "input_text" if role == "user" else "output_text"
    return {"type": "response_item", "timestamp": iso(ts),
            "payload": {"type": "message", "role": role, "content": [{"type": kind, "text": text}]}}


THREAD = "019a1b2c-3d4e-5f60-7a8b-9c0d1e2f3a4b"


def test_codex_thread_is_followed_and_its_end_announced(tmp_path):
    codex_rollout(tmp_path, THREAD, event("task_started", T0), message("user", "write the docs", T0 + 1), mtime=T0 + 1)
    write(tmp_path / "session_index.jsonl", {"id": THREAD, "thread_name": "Docs pass", "updated_at": iso(T0)})
    watcher = CodexWatcher(tmp_path)
    sessions, events = watcher.poll(T0 + 2)
    assert sessions[0].kind == "codex" and sessions[0].title == "Codex" and sessions[0].topic == "Docs pass"
    assert sessions[0].state == "working" and events == []
    codex_rollout(tmp_path, THREAD, event("task_complete", T0 + 300, duration_ms=299_000,
                                          last_agent_message="Docs written. Commit them?"), mtime=T0 + 300)
    sessions, events = watcher.poll(T0 + 301)
    assert sessions[0].state == "waiting" and [e.kind for e in events] == ["waiting"]
    assert watcher.threads() == [(THREAD, "Docs pass")]


def test_codex_reviewer_threads_are_not_yours(tmp_path):
    codex_rollout(tmp_path, THREAD, message("user", "review", T0), source="subagent")
    assert CodexWatcher(tmp_path).poll(T0 + 1)[0] == []


def test_a_codex_thread_you_started_from_a_todo_is_yours(tmp_path):
    # the video's VS Code run, 28.11: «Implement with Codex» on a TODO starts a thread marked «implement_todo» — your
    # own, and walkie never followed it
    codex_rollout(tmp_path, THREAD, event("task_started", T0), message("user", "bump the base image", T0 + 1),
                  source="implement_todo", mtime=T0 + 1)
    sessions, _ = CodexWatcher(tmp_path).poll(T0 + 2)
    assert [(s.kind, s.state) for s in sessions] == [("codex", "working")]


def test_watchers_combine_and_survive_a_broken_one(tmp_path):
    write(tmp_path / "claude" / "p" / "a.jsonl", user("hi", T0), mtime=T0)

    class Broken:
        def poll(self, now):
            raise RuntimeError("boom")

    combined = Watchers(ClaudeWatcher(tmp_path / "claude"), Broken())
    sessions, _ = combined.poll(T0)
    assert [s.id for s in sessions] == ["a"]
    assert combined.threads() == []  # no watcher has it: nothing, no error
