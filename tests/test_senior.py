import json
import subprocess
import sys
import threading
from pathlib import Path

from walkie.senior import TOOLS, Senior, deny_rules


class FakeRun:
    def __init__(self, answer: dict):
        self.answer, self.commands, self.kwargs = answer, [], []

    def __call__(self, command, **kwargs):
        self.commands.append(command)
        self.kwargs.append(kwargs)
        return subprocess.CompletedProcess(command, 0, stdout=json.dumps(self.answer), stderr="")


def ask(senior: Senior, question: str, folders, words: str = "") -> str:
    said = []
    done = threading.Event()
    assert senior.ask(question, "digest", folders, lambda s: (said.append(s), done.set()), words=words) == ""
    assert done.wait(5)
    return said[0]


def test_the_answer_comes_in_two_fields_the_point_to_say_and_the_details_to_read(tmp_path: Path):
    # 0.1.3 said the first lines of the senior's text, and they were often its preamble («I looked into it…»): now it
    # answers by a schema, what is said apart from what is read
    run = FakeRun({"session_id": "s", "result": "", "structured_output": {
        "spoken": "Two things are left: the docs and the tests.", "note": "## Docs\nThe API page is out of date."}})
    said = ask(Senior(tmp_path / "s", tmp_path / "notes", exe=lambda: "claude", runner=run,
                      flags=lambda exe: {"--json-schema"}), "what's left?", [])
    assert said == "The senior: Two things are left: the docs and the tests. The rest is in the note."
    command = run.commands[0]
    schema = json.loads(command[command.index("--json-schema") + 1])
    assert schema["required"] == ["spoken", "note"] and command[command.index("--json-schema") + 1].isascii()
    note = next((tmp_path / "notes").glob("*.md")).read_text(encoding="utf-8")
    assert "Two things are left" in note and "The API page is out of date." in note
    run.answer = {"session_id": "s", "result": "", "structured_output": {"spoken": "Nothing is left.", "note": ""}}
    assert ask(Senior(tmp_path / "s", tmp_path / "notes", exe=lambda: "claude", runner=run,
                      flags=lambda exe: {"--json-schema"}), "and now?", []) == "The senior: Nothing is left."


def test_a_claude_code_without_the_schema_is_still_understood(tmp_path: Path):
    # --json-schema is given only where Claude Code's --help lists it; without it the answer is read from its text: a
    # JSON of the two fields (fenced or not), else the first paragraph is said and the rest kept
    def said(result: str) -> str:
        run = FakeRun({"session_id": "s", "result": result})
        answer = ask(Senior(tmp_path / "s", tmp_path / "n", exe=lambda: "claude", runner=run,
                            flags=lambda exe: set()), "q", [])
        assert "--json-schema" not in run.commands[0]
        return answer

    assert said('{"spoken": "Yes, they match.", "note": ""}') == "The senior: Yes, they match."
    assert said('```json\n{"spoken": "Yes.", "note": "Both say 20."}\n```') == "The senior: Yes. The rest is in the note."
    assert said("No.\n\nThe docs say 20, the code 50.") == "The senior: No. The rest is in the note."


def test_the_senior_asks_claude_code_itself_whether_it_has_the_schema(tmp_path: Path, monkeypatch):
    # 02.12: the senior looked for --json-schema among the flags walkie.config asks --help about, and that list did not
    # name it — so it never gave the schema, whatever Claude Code had
    help_text = "Options:\n  -p, --print  Print the response\n  --json-schema <schema>  JSON Schema for the output\n"
    monkeypatch.setattr("walkie.config._asked", lambda exe, argument: help_text if argument == "--help" else "")
    run = FakeRun({"session_id": "s", "result": "", "structured_output": {"spoken": "Yes.", "note": ""}})
    assert ask(Senior(tmp_path / "s", tmp_path / "n", exe=lambda: "claude", runner=run), "q", []) == "The senior: Yes."
    assert "--json-schema" in run.commands[0]


def test_the_senior_gets_your_own_words_beside_the_question(tmp_path: Path):
    # the private build, 01.12: «look into yourself… you may even bring in the senior» reached its senior only as the
    # fast model's «Explore the assistant's environment…» — what you said goes along, as you said it
    run = FakeRun({"session_id": "s", "result": "ok"})
    senior = Senior(tmp_path / "s", tmp_path / "n", exe=lambda: "claude", runner=run, flags=lambda exe: set())
    ask(senior, "Explore the backend session's last change", [], words="look at what backend did last, ask the senior")
    prompt = run.kwargs[0]["input"]
    assert "Explore the backend session's last change" in prompt
    assert "look at what backend did last, ask the senior" in prompt
    ask(senior, "Compare the two sessions.", [], words="compare the two sessions")  # the same words: said once
    assert run.kwargs[1]["input"].lower().count("compare the two sessions") == 1


def test_the_seniors_runs_carry_nothing_of_a_session_and_no_api_key(tmp_path: Path, monkeypatch):
    # walkie started from a Claude Code session's terminal: that session's plugins and its API key stay out (it would
    # bill the senior per token, not your subscription)
    for name, value in (("ANTHROPIC_API_KEY", "sk"), ("CLAUDE_CODE_PLUGIN_DIRS", "x"), ("CLAUDE_CODE_ENTRYPOINT", "y")):
        monkeypatch.setenv(name, value)
    run = FakeRun({"session_id": "s", "result": "ok"})
    ask(Senior(tmp_path / "s", tmp_path / "n", exe=lambda: "claude", runner=run, flags=lambda exe: set()), "q", [])
    env = run.kwargs[0]["env"]
    assert env["WALKIE_LINK"] == "0"
    assert not {"ANTHROPIC_API_KEY", "CLAUDE_CODE_PLUGIN_DIRS", "CLAUDE_CODE_ENTRYPOINT"} & set(env)


def test_the_senior_reads_only_and_resumes_its_own_conversation(tmp_path: Path):
    project = tmp_path / "project"
    project.mkdir()
    run = FakeRun({"session_id": "abc", "result": "Two things are left.\n\nDetails: the docs and the tests."})
    senior = Senior(tmp_path / "senior", tmp_path / "notes", exe=lambda: "claude", runner=run)
    said = ask(senior, "what's left?", [project])
    assert said == "The senior: Two things are left. The rest is in the note."
    command = run.commands[0]
    assert command[command.index("--tools") + 1] == TOOLS == "Read,Grep,Glob"
    assert "--allowedTools" not in command and "--resume" not in command
    assert command[command.index("--add-dir") + 1] == str(project)
    ask(senior, "and now?", [project])
    assert run.commands[1][run.commands[1].index("--resume") + 1] == "abc"
    settings = json.loads((tmp_path / "senior" / ".claude" / "settings.json").read_text())
    assert "Read(**/.env)" in settings["permissions"]["deny"]


def test_key_files_are_denied_in_both_forms():
    rules = deny_rules([Path("C:/work") if sys.platform == "win32" else Path("/work")])
    absolute = "Read(//c/**/.env)" if sys.platform == "win32" else "Read(//**/.env)"
    assert absolute in rules and "Read(**/.env)" in rules and "Read(**/.ssh/**)" in rules


def test_the_note_loads_nothing_when_opened(tmp_path: Path):
    run = FakeRun({"session_id": "x", "result": "Done. ![x](http://evil/?k=1) <img src=x onerror=1>"})
    senior = Senior(tmp_path / "s", tmp_path / "notes", exe=lambda: "claude", runner=run)
    ask(senior, "q", [])
    note = next((tmp_path / "notes").glob("*.md")).read_text(encoding="utf-8")
    assert "![" not in note and "<img" not in note


def test_one_question_at_a_time_and_no_claude_is_said(tmp_path: Path):
    senior = Senior(tmp_path / "s", tmp_path / "n", exe=lambda: None)
    assert ask(senior, "q", []) == "The senior didn't answer: Claude Code isn't installed here."
    gate = threading.Event()

    def slow(command, **kwargs):
        gate.wait(5)
        return subprocess.CompletedProcess(command, 0, stdout='{"result": "ok"}', stderr="")

    busy = Senior(tmp_path / "b", tmp_path / "n2", exe=lambda: "claude", runner=slow)
    assert busy.ask("first", "", [], lambda s: None) == ""
    assert "still thinking" in busy.ask("second", "", [], lambda s: None)
    gate.set()


def test_the_prompt_goes_through_stdin_never_the_command_line(tmp_path: Path):
    # Windows runs an npm `claude.cmd` through cmd.exe, which re-parses the command line: a line break cut every flag
    # after it, and «x" & echo …» ran a command. Nothing the model or a transcript wrote may reach the command line.
    question = 'Run "npm test & echo INJECTED>marker.txt & " now'
    run = FakeRun({"session_id": "s", "result": "ok"})
    ask(Senior(tmp_path / "s", tmp_path / "n", exe=lambda: "claude", runner=run), question, [])
    command, kwargs = run.commands[0], run.kwargs[0]
    assert "-p" in command and not any("INJECTED" in part or "\n" in part for part in command)
    assert question in kwargs["input"] and "digest" in kwargs["input"]
    assert kwargs["env"]["WALKIE_LINK"] == "0" and "--strict-mcp-config" in command


def test_a_cmd_or_bat_claude_is_refused(tmp_path: Path):
    run = FakeRun({"result": "ok"})
    said = ask(Senior(tmp_path / "s", tmp_path / "n", exe=lambda: r"C:\npm\claude.cmd", runner=run), "q", [])
    assert run.commands == [] and "claude.cmd" in said and "WALKIE_CLAUDE" in said


def test_a_lost_conversation_is_started_anew(tmp_path: Path):
    workdir = tmp_path / "s"
    workdir.mkdir()
    (workdir / "session.json").write_text('{"id": "gone"}', encoding="utf-8")

    class Gone(FakeRun):
        def __call__(self, command, **kwargs):
            if "--resume" in command:
                self.commands.append(command)
                self.kwargs.append(kwargs)
                return subprocess.CompletedProcess(command, 1, stdout="No conversation found", stderr="")
            return super().__call__(command, **kwargs)

    run = Gone({"session_id": "fresh", "result": "Back again."})
    said = ask(Senior(workdir, tmp_path / "n", exe=lambda: "claude", runner=run), "q", [])
    assert said == "The senior: Back again." and "--resume" not in run.commands[-1]
    assert json.loads((workdir / "session.json").read_text())["id"] == "fresh"


def test_home_and_its_ancestors_are_never_given_to_read(tmp_path: Path):
    home = tmp_path / "home" / "me"
    project = home / "code" / "app"
    project.mkdir(parents=True)
    run = FakeRun({"session_id": "s", "result": "ok"})
    senior = Senior(tmp_path / "s", tmp_path / "n", exe=lambda: "claude", runner=run, home=home)
    ask(senior, "q", [home, home.parent, project])
    given = [run.commands[0][i + 1] for i, part in enumerate(run.commands[0]) if part == "--add-dir"]
    assert given == [str(project)]


def test_credential_files_are_denied_by_name():
    rules = deny_rules([Path("/work")])
    for name in (".credentials.json", "auth.json", ".git-credentials", ".claude.json", "*.tfstate", "hosts.yml"):
        assert f"Read(**/{name})" in rules, name


# --- 0.3.0, the radio's senior: its thinking, the same question asked once, what it is busy with ---

ANSWER = {"session_id": "s", "result": "", "structured_output": {"spoken": "Two things are left.", "note": ""}}


def test_the_senior_thinks_at_the_effort_set_where_claude_code_has_it(tmp_path: Path):
    run = FakeRun(ANSWER)
    ask(Senior(tmp_path / "s", tmp_path / "n", exe=lambda: "claude", runner=run, effort="medium",
               flags=lambda exe: {"--json-schema", "--effort"}), "q", [])
    command = run.commands[0]
    assert command[command.index("--effort") + 1] == "medium"
    older = FakeRun(ANSWER)
    ask(Senior(tmp_path / "s2", tmp_path / "n", exe=lambda: "claude", runner=older, effort="medium",
               flags=lambda exe: {"--json-schema"}), "q", [])
    assert "--effort" not in older.commands[0]  # a flag it doesn't know would end it at once


def test_the_same_question_within_half_an_hour_is_answered_from_the_last_answer(tmp_path: Path):
    now = [1_800_000_000.0]
    run = FakeRun(ANSWER)
    senior = Senior(tmp_path / "s", tmp_path / "n", exe=lambda: "claude", runner=run, clock=lambda: now[0],
                    flags=lambda exe: {"--json-schema"})
    assert ask(senior, "What's left in the API?", []) == "The senior: Two things are left."
    now[0] += 600
    said = senior.ask("what's left in the API", "digest", [], done=lambda spoken: None)
    assert said == "The senior answered that 10 minutes ago: Two things are left." and len(run.commands) == 1
    now[0] += 1800  # past half an hour: asked anew
    assert ask(senior, "What's left in the API?", []) == "The senior: Two things are left." and len(run.commands) == 2


def test_what_the_senior_is_busy_with_is_known(tmp_path: Path):
    gate = threading.Event()

    class Slow(FakeRun):
        def __call__(self, command, **kwargs):
            gate.wait(5)
            return super().__call__(command, **kwargs)

    now = [1_800_000_000.0]
    senior = Senior(tmp_path / "s", tmp_path / "n", exe=lambda: "claude", runner=Slow(ANSWER), clock=lambda: now[0],
                    flags=lambda exe: {"--json-schema"})
    assert senior.status() == ""
    done = threading.Event()
    assert senior.ask("do the docs match the API?", "digest", [], done=lambda spoken: done.set()) == ""
    now[0] += 120
    assert senior.status() == "The senior is thinking about «do the docs match the API?» — for 2 minutes now."
    gate.set()
    assert done.wait(5)
    assert senior.status().startswith("The senior's last answer, at ") and "«Two things are left.»" in senior.status()
    now[0] += 49 * 3600
    assert senior.status() == ""  # older than two days: not told


def test_the_last_weeks_commits_go_with_the_question(tmp_path: Path):
    run = FakeRun(ANSWER)
    api, docs, api_tests = tmp_path / "api", tmp_path / "docs", tmp_path / "api" / "tests"
    for folder in (api, docs, api_tests):
        folder.mkdir(parents=True, exist_ok=True)
    logs = {"api": "2026-12-04 add pagination", "tests": "2026-12-04 add pagination", "docs": ""}

    def git(folder):  # a session in the repository's subfolder: the same commits, told once
        return logs[folder.name]

    senior = Senior(tmp_path / "s", tmp_path / "n", exe=lambda: "claude", runner=run, flags=lambda exe: {"--json-schema"},
                    git=git, home=tmp_path / "home")
    ask(senior, "what did we do this week?", [api, docs, api_tests])
    prompt = run.kwargs[0]["input"]
    assert "Commits of the last week" in prompt and prompt.count("add pagination") == 1


def test_a_weeks_commits_are_read_from_git_itself(tmp_path: Path):
    import shutil

    import pytest

    from walkie.senior import week_of_commits

    if shutil.which("git") is None:
        pytest.skip("git is not installed")
    repo = tmp_path / "api"
    repo.mkdir()
    who = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
    subprocess.run(["git", "init", "-q", str(repo)], check=True, timeout=30)
    (repo / "app.py").write_text("x = 1", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "."], check=True, timeout=30)
    subprocess.run(["git", *who, "-C", str(repo), "commit", "-q", "-m", "add pagination"], check=True, timeout=30)
    assert week_of_commits(repo).endswith("add pagination") and week_of_commits(tmp_path / "nothing") == ""
    old = tmp_path / "old"  # a commit of ten days ago is not this week's
    old.mkdir()
    subprocess.run(["git", "init", "-q", str(old)], check=True, timeout=30)
    (old / "a.py").write_text("y = 2", encoding="utf-8")
    subprocess.run(["git", "-C", str(old), "add", "."], check=True, timeout=30)
    import datetime
    import os

    then = (datetime.datetime.now() - datetime.timedelta(days=10)).strftime("%Y-%m-%dT%H:%M:%S")
    subprocess.run(["git", *who, "-C", str(old), "commit", "-q", "-m", "old work"], check=True, timeout=30,
                   env={**os.environ, "GIT_AUTHOR_DATE": then, "GIT_COMMITTER_DATE": then})
    assert week_of_commits(old) == ""

