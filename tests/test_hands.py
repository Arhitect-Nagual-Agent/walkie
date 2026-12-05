from walkie.brain import Action
from walkie.hands import Hands, tab_for
from walkie.link import OFF_BRIDGE, OFF_LINK
from walkie.sessions import Session


class FakeLink:
    def __init__(self, tabs=(), linked=("s1",), bridge_ok=True, details=None, refusals=None):
        self._tabs, self.linked, self.bridge_ok = list(tabs), list(linked), bridge_ok
        self.details, self.refusals = dict(details or {}), dict(refusals or {})  # the bridge's words, by command
        self.sent, self.bridged = [], []

    def send(self, session, kind, text="", args="", timeout=8.0):
        self.sent.append((session, kind, text, args))
        return (True, "started") if session in self.linked else (False, OFF_LINK)

    def bridge(self, kind, args=None, timeout=8.0):
        self.bridged.append((kind, args or {}))
        if kind == "claude_new":
            self.linked.append("new-1")
        if not self.bridge_ok:
            return False, OFF_BRIDGE, None
        if kind in self.refusals:
            return False, self.refusals[kind], None
        return True, self.details.get(kind, ""), None

    def tabs(self):
        return self._tabs

    def sessions(self):
        return {s: {} for s in self.linked}


class FakeWatchers:
    def __init__(self):
        self.selected = []

    def select(self, thread):
        self.selected.append(thread)


class FakeKeyboard:
    def __init__(self, busy=""):
        self.busy, self.typed, self.unsent = busy, [], []

    def ready(self):
        return self.busy

    def type_and_send(self, text, send=True):
        (self.typed if send else self.unsent).append(text)
        return ""


CLAUDE = Session(id="s1", title="Fix the login bug in the auth service")
CODEX = Session(id="x1", kind="codex", title="Codex")


def hands(link=None, keyboard=None):
    return Hands(link or FakeLink(), FakeWatchers(), keyboard, sleep=lambda s: None)


def test_a_task_goes_through_the_plugin():
    link = FakeLink()
    said = hands(link).do(Action("send", "s1", "Login bug", "run the tests"), [CLAUDE])
    assert said == "Sent to Login bug." and link.sent == [("s1", "task", "run the tests", "")]


def test_a_long_name_is_said_as_a_name():
    # the video's VS Code run, 28.11: «Stopped Write the release notes for this week.» — a session named by its prompt
    said = hands().do(Action("stop", "s1", "Write the release notes for this week"), [CLAUDE])
    assert said == "Stopped “Write the release notes for this week”."


def test_a_session_without_the_plugin_is_explained():
    said = hands(FakeLink(linked=())).do(Action("send", "s1", "Login bug", "x"), [CLAUDE])
    assert "walkie-link plugin" in said


def test_a_cut_tab_label_is_found_and_shown():
    tabs = [{"label": "Fix the login bug in…", "kind": "claude"}, {"label": "README.md", "kind": "file"}]
    assert tab_for(CLAUDE.title, tabs) == "Fix the login bug in…"
    link = FakeLink(tabs=tabs)
    assert hands(link).do(Action("show", "s1", "Login bug", "claude"), [CLAUDE]) == ""
    assert link.bridged[0] == ("show", {"label": "Fix the login bug in…"})


def test_two_tabs_alike_are_not_guessed_and_the_session_is_opened_by_id():
    tabs = [{"label": "Fix the login bug in…", "kind": "claude"}, {"label": "Fix the login bug in…", "kind": "claude"}]
    assert tab_for(CLAUDE.title, tabs) is None
    link = FakeLink(tabs=tabs)
    hands(link).do(Action("show", "s1", "Login bug", "claude"), [CLAUDE])
    assert link.bridged == [("claude_open", {"session": "s1"})]


def test_codex_is_typed_into_through_its_side_bar():
    link, keyboard = FakeLink(), FakeKeyboard()
    said = hands(link, keyboard).do(Action("send", "x1", "Codex", "write the changelog"), [CODEX])
    assert said == "Sent to Codex." and keyboard.typed == ["write the changelog"]
    assert link.bridged == [("codex_sidebar", {})]


def test_codex_waits_for_your_hands_and_says_so():
    said = hands(FakeLink(), FakeKeyboard(busy="you're typing — I didn't take the keyboard")).do(
        Action("send", "x1", "Codex", "x"), [CODEX])
    assert said == "you're typing — I didn't take the keyboard"


def test_without_a_keyboard_codex_is_not_typed_into():
    assert "can't type into Codex" in hands(FakeLink()).do(Action("send", "x1", "Codex", "x"), [CODEX])


def test_a_codex_thread_opens_and_is_followed():
    link, watchers = FakeLink(), FakeWatchers()
    Hands(link, watchers).do(Action("show", "t9", "Codex: Price update", "codex-thread"), [])
    assert link.bridged == [("codex_open", {"thread": "t9"})] and watchers.selected == ["t9"]


def test_a_new_codex_session_gets_its_task_typed_into_it():
    # 0.3.0, the radio's codex_new: Codex's own «new chat», then the task typed in as a message is
    link, keyboard = FakeLink(), FakeKeyboard()
    said = hands(link, keyboard).do(Action("codex_new", text="write the changelog"), [])
    assert said == "Started a new Codex session with that." and keyboard.typed == ["write the changelog"]
    assert link.bridged == [("codex_new", {}), ("codex_sidebar", {})]


def test_a_new_codex_session_without_a_keyboard_is_opened_and_says_the_task_was_not_typed():
    link = FakeLink()
    said = hands(link).do(Action("codex_new", text="write the changelog"), [])
    assert link.bridged == [("codex_new", {})] and "can't type" in said


def test_codex_commands_are_typed_into_its_chat_box():
    link, keyboard = FakeLink(), FakeKeyboard()
    h = hands(link, keyboard)
    assert h.do(Action("codex_command", "x1", "Codex", "compact"), [CODEX]) == "Typed /compact into Codex."
    assert h.do(Action("codex_command", "x1", "Codex", "goal", "ship the release"), [CODEX]) == "Typed /goal into Codex."
    assert keyboard.typed == ["/compact", "/goal ship the release"]


def test_a_new_session_gets_its_task_once_its_plugin_checks_in():
    link = FakeLink()
    said = hands(link).do(Action("new", text="scaffold the CLI"), [])
    assert said == "Started a new session with that." and link.sent == [("new-1", "task", "scaffold the CLI", "")]


def test_a_new_session_gets_the_model_and_the_thinking_first_then_its_task():
    # 0.3.0, the radio's way: /model and /effort in the new session first, then the task
    link = FakeLink()
    said = hands(link).do(Action("new", text="scaffold the CLI", model="sonnet", effort="high"), [])
    assert link.sent == [("new-1", "command", "model", "sonnet"), ("new-1", "command", "effort", "high"),
                         ("new-1", "task", "scaffold the CLI", "")]
    assert said == "Started a new session on Sonnet, high thinking, with that."


def test_a_session_that_merely_reconnects_is_not_taken_for_the_new_one():
    class Reconnecting(FakeLink):
        def bridge(self, kind, args=None, timeout=8.0):
            self.bridged.append((kind, args or {}))
            if kind == "claude_new":
                self.linked.append("old-1")  # an old tab back on the link — it has a transcript
            return True, "", None

    link = Reconnecting(linked=())
    clock = iter(range(0, 1000, 5))
    said = Hands(link, FakeWatchers(), clock=lambda: next(clock), sleep=lambda s: None).do(
        Action("new", text="scaffold the CLI"), [Session(id="old-1", title="Old")])
    assert link.sent == [] and "wasn't sent" in said


def test_no_bridge_is_explained():
    said = hands(FakeLink(bridge_ok=False)).do(Action("show", "s1", "Login bug", "claude"), [CLAUDE])
    assert "walkie-bridge extension" in said


class Busy(FakeLink):
    """A session in the middle of a turn: its plugin holds a task or a command until the turn is over."""

    def send(self, session, kind, text="", args="", timeout=8.0):
        self.sent.append((session, kind, text, args))
        return True, "queued"


def test_a_command_for_a_busy_session_is_said_to_wait_for_its_turn():
    # the radio walkie grew from, 30.11: «/effort max» for a thinking session was said done and changed nothing then
    said = hands(Busy()).do(Action("command", "s1", "Login bug", "effort", "max"), [CLAUDE])
    assert said == "Login bug is busy — /effort runs when its turn is over."


def test_what_was_just_sent_is_known_and_another_text_is_not_it():
    now = [100.0]
    h = Hands(FakeLink(), FakeWatchers(), clock=lambda: now[0], sleep=lambda s: None)
    h.do(Action("send", "s1", "Login bug", "run the tests"), [CLAUDE])
    assert h.sent_lately(Action("send", "s1", "Login bug", "Run the tests."))
    assert not h.sent_lately(Action("send", "s1", "Login bug", "run the linter"))
    now[0] += 121
    assert not h.sent_lately(Action("send", "s1", "Login bug", "run the tests"))


def test_a_stop_of_an_idle_session_is_said_plainly():
    class Idle(FakeLink):
        def send(self, session, kind, text="", args="", timeout=8.0):
            return False, "no turn is running"

    assert hands(Idle()).do(Action("stop", "s1", "Login bug"), [CLAUDE]) == "Login bug isn't running anything."


# --- 0.3.0, batch 2: the radio's tabs and editor, through the bridge ---

def test_a_tab_is_closed_pinned_and_unpinned_through_the_bridge():
    link = FakeLink()
    h = hands(link)
    assert [h.do(Action(kind, name="app.py"), []) for kind in ("close", "pin", "unpin")] == [
        "Closed app.py.", "Pinned app.py.", "Unpinned app.py."]
    assert link.bridged == [("close", {"label": "app.py"}), ("pin", {"label": "app.py"}), ("unpin", {"label": "app.py"})]


def test_a_tab_already_as_asked_is_said_so():
    link = FakeLink(details={"pin": "already pinned", "unpin": "not pinned"})
    assert hands(link).do(Action("pin", name="app.py"), []) == "app.py is already pinned."
    assert hands(link).do(Action("unpin", name="app.py"), []) == "app.py isn't pinned."


def test_files_are_saved_and_opened_through_the_bridge():
    link = FakeLink()
    assert hands(link).do(Action("save"), []) == "Saved all files."
    assert hands(link).do(Action("open", name="app.py", text="/work/api/app.py"), []) == "Opened app.py."
    assert link.bridged == [("save_all", {}), ("open_file", {"path": "/work/api/app.py"})]


def test_the_editor_without_the_bridge_or_refused_by_vscode_says_so():
    for action in (Action("close", name="app.py"), Action("save"), Action("open", name="app.py", text="/w/app.py")):
        assert hands(FakeLink(bridge_ok=False)).do(action, []) == (
            "The VS Code bridge isn't connected — is the walkie-bridge extension installed?")
    refused = FakeLink(refusals={"close": "two tabs are named «app.py» — I can't tell them apart"})
    assert hands(refused).do(Action("close", name="app.py"), []) == (
        "VS Code: two tabs are named «app.py» — I can't tell them apart.")


# --- 0.3.0: «type it into the backend, I'll send it myself» — into the prompt box, never sent (the radio's type) ---

def test_a_text_is_typed_into_a_sessions_prompt_box_not_sent():
    link = FakeLink()
    said = hands(link).do(Action("type", "s1", "Login bug", "run the tests again"), [CLAUDE])
    assert said == "Typed into Login bug — send it when you're ready."
    assert link.sent == [("s1", "fill", "run the tests again", "")]  # the plugin fills its box; nothing is submitted
    assert "walkie-link plugin" in hands(FakeLink(linked=())).do(Action("type", "s1", "Login bug", "x"), [CLAUDE])


def test_codex_gets_a_typed_text_without_the_enter():
    keyboard = FakeKeyboard()
    said = hands(FakeLink(), keyboard).do(Action("type", "x1", "Codex", "bump the base image"), [CODEX])
    assert said == "Typed into Codex — send it when you're ready."
    assert keyboard.unsent == ["bump the base image"] and keyboard.typed == []
    assert hands().do(Action("type", "x1", "Codex", "x"), [CODEX]) == "I can't type into Codex on this system yet."


def test_the_keyboard_types_without_the_enter_when_told(monkeypatch):
    import types

    from walkie import keyboard as kb

    board = object.__new__(kb.WindowsKeyboard)  # its keys and window, not Windows' own: this runs everywhere
    board._user32 = types.SimpleNamespace(GetForegroundWindow=lambda: 7)
    typed, pressed = [], []
    board._title = lambda window: "app.py - walkie - Visual Studio Code"
    board._idle_s = lambda: 60.0
    board._type = typed.append
    board._keys = lambda *codes: pressed.append(codes)
    monkeypatch.setattr(kb.time, "sleep", lambda s: None)
    assert board.type_and_send("bump" + chr(10) + "the image", send=False) == ""
    assert typed == ["bump", "the image"] and pressed == [(0x10, 0x0D)]  # a line break only: no Enter
    assert board.type_and_send("go") == "" and pressed[-1] == (0x0D,)


# --- 0.3.0: what went into a session is kept as its errand (walkie.errands) ---

def test_what_went_into_a_session_is_kept_as_its_errand():
    class Kept:
        def __init__(self):
            self.added = []

        def add(self, session, text):
            self.added.append((session, text))

    errands = Kept()
    hands_ = Hands(FakeLink(), FakeWatchers(), None, sleep=lambda s: None, errands=errands)
    hands_.do(Action("send", "s1", "Login bug", "run the tests"), [CLAUDE])
    hands_.do(Action("type", "s1", "Login bug", "only typed"), [CLAUDE])  # not sent: no errand
    Hands(FakeLink(linked=()), FakeWatchers(), None, errands=errands).do(Action("send", "s1", "x", "not sent"), [CLAUDE])
    Hands(FakeLink(), FakeWatchers(), FakeKeyboard(), sleep=lambda s: None, errands=errands).do(
        Action("send", "x1", "Codex", "bump the base image"), [CODEX])  # typed into Codex and sent: its errand too
    assert errands.added == [("s1", "run the tests"), ("x1", "bump the base image")]

