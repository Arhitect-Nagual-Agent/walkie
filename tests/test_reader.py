"""What is inside a file (0.3.0, the radio's read_file): read by a Claude Code of its own — Haiku, Read and Grep only,
the file's own folder and no other, nothing kept — never by the brain, which gets only its short answer."""
import json
import subprocess

from walkie.reader import ANSWER_CHARS, Reader


class Ran:
    def __init__(self, stdout="", error=None):
        self.stdout, self.error, self.command, self.kw = stdout, error, None, None

    def __call__(self, command, **kw):
        self.command, self.kw = command, kw
        if self.error:
            raise self.error
        return subprocess.CompletedProcess(command, 0, stdout=self.stdout, stderr="")


def answered(text, is_error=False):
    return json.dumps({"result": text, "is_error": is_error})


def test_the_file_is_read_by_haiku_with_read_and_grep_in_its_own_folder_only(tmp_path):
    file = tmp_path / "work" / "report.md"
    file.parent.mkdir()
    file.write_text("Total: $25,107", encoding="utf-8")
    ran = Ran(answered("The total is twenty-five thousand one hundred seven dollars."))
    said = Reader(tmp_path / "reader", exe=lambda: "claude", runner=ran).ask(file, "what is the total?")
    assert said == "The total is twenty-five thousand one hundred seven dollars."
    command = ran.command
    assert command[:2] == ["claude", "-p"] and str(file) in command[2] and "what is the total?" in command[2]
    assert command[command.index("--model") + 1] == "haiku" and command[command.index("--tools") + 1] == "Read,Grep"
    assert command[command.index("--add-dir") + 1] == str(file.parent) and command.count("--add-dir") == 1
    assert "--no-session-persistence" in command and "--strict-mcp-config" in command
    assert ran.kw["cwd"] == tmp_path / "reader" and "ANTHROPIC_API_KEY" not in ran.kw["env"]


def test_its_answer_is_short_and_says_no_key(tmp_path):
    key = "sk-ant-api03-" + "x" * 90
    ran = Ran(answered(f"The key is {key}. " + "More words. " * 200))
    said = Reader(tmp_path, exe=lambda: "claude", runner=ran).ask(tmp_path / "f.txt", "what's the key?")
    assert key not in said and len(said) <= ANSWER_CHARS


def test_no_answer_is_none(tmp_path):
    for ran in (Ran(answered("", is_error=True)), Ran(answered("Credit balance is too low", is_error=True)),
                Ran("not json"), Ran(error=subprocess.TimeoutExpired("claude", 60)),
                Ran(error=OSError("no such file"))):
        assert Reader(tmp_path, exe=lambda: "claude", runner=ran).ask(tmp_path / "f.txt", "?") is None
    assert Reader(tmp_path, exe=lambda: None, runner=Ran()).ask(tmp_path / "f.txt", "?") is None  # no Claude Code


# --- 0.3.0, batch 4: the web — a Claude Code of its own with WebSearch alone (the radio's web_search) ---

def test_the_web_is_searched_by_haiku_with_websearch_alone(tmp_path):
    from walkie.reader import WebSearch
    ran = Ran(answered("Rain in Da Nang today, 24 degrees.\n\nSources:\n- https://weather.example/dn"))
    said = WebSearch(tmp_path / "web", exe=lambda: "claude", runner=ran).ask("the weather in Da Nang")
    assert said == "Rain in Da Nang today, 24 degrees."  # its list of links is not said
    command = ran.command
    assert "the weather in Da Nang" in command[2] and command[command.index("--model") + 1] == "haiku"
    assert command[command.index("--tools") + 1] == "WebSearch" and command[command.index("--allowedTools") + 1] == "WebSearch"
    assert "--add-dir" not in command and "--no-session-persistence" in command  # no folder of yours, nothing kept
    assert WebSearch(tmp_path, exe=lambda: "claude", runner=Ran(answered("x", is_error=True))).ask("q") is None
