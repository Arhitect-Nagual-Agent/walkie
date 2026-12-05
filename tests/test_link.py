import http.client
import json
import secrets
import socket
import sys
import threading
import time

import pytest

from walkie.link import MAX_BODY, NO_ANSWER, OFF_BRIDGE, OFF_LINK, Link, sha, sign

TOKEN = "t" * 64


@pytest.fixture
def link():
    server = Link(0, TOKEN)
    server.start()
    yield server
    server.stop()


def signed(link: Link, method: str, path: str, body: dict | None, who: str, ident: str, token: str = TOKEN,
           nonce: str | None = None, ts: int | None = None, raw: bytes | None = None, timeout: float = 40):
    """A request signed the way the plugin and the bridge sign: (status, json, whether walkie's proof holds)."""
    raw = raw if raw is not None else (json.dumps(body).encode() if body is not None else b"")
    nonce = nonce or secrets.token_hex(16)
    ts = str(ts if ts is not None else int(time.time() * 1000))
    headers = {who: ident, "x-walkie-ts": ts, "x-walkie-nonce": nonce,
               "authorization": "Walkie " + sign(token, method, path, ident, ts, nonce, sha(raw)),
               "content-type": "application/json", "content-length": str(len(raw))}
    conn = http.client.HTTPConnection("127.0.0.1", link.port, timeout=timeout)
    conn.request(method, path, body=raw or None, headers=headers)
    reply = conn.getresponse()
    data = reply.read()
    conn.close()
    proven = reply.getheader("x-walkie-proof") == sign(TOKEN, "walkie", nonce, str(reply.status), sha(data))
    return reply.status, (json.loads(data) if data else None), proven, reply.getheader("x-walkie-again-ms")


def plugin(link, method, path, body=None, session="s1", **kw):
    status, answer, proven, again = signed(link, method, path, body, "x-walkie-session", session, **kw)
    return status, answer, proven, again


def bridge(link, method, path, body=None, window="w1", **kw):
    status, answer, proven, _ = signed(link, method, path, body, "x-walkie-window", window, **kw)
    return status, answer, proven


def test_the_plugin_signs_and_every_answer_is_proven(link):
    assert plugin(link, "GET", "/link/next")[:3] == (409, None, True)  # unknown: say hello first
    status, _, proven, _ = plugin(link, "POST", "/link/hello", {"cwd": "/work"})
    assert status == 200 and proven
    status, _, proven, again = plugin(link, "GET", "/link/next")
    assert status == 204 and proven and again == "1000"
    assert link.sessions() == {"s1": {"cwd": "/work"}}


def test_a_bearer_token_or_a_wrong_key_gets_nothing(link):
    conn = http.client.HTTPConnection("127.0.0.1", link.port, timeout=5)
    conn.request("GET", "/link/next", headers={"authorization": f"Bearer {TOKEN}", "x-claude-session": "s1"})
    assert conn.getresponse().status == 401
    assert plugin(link, "GET", "/link/next", token="u" * 64)[0] == 401


def test_a_time_that_is_no_number_is_refused_not_crashed_on(link):
    # «²» is a digit to str.isdigit() and no number to int(): the request died in a traceback, with no answer at all
    conn = http.client.HTTPConnection("127.0.0.1", link.port, timeout=5)
    conn.putrequest("GET", "/link/next")
    for name, value in (("x-walkie-session", "s1"), ("x-walkie-ts", "²"), ("x-walkie-nonce", "0" * 32),
                        ("authorization", "Walkie " + "0" * 64)):
        conn.putheader(name, value.encode("latin-1"))
    conn.endheaders()
    assert conn.getresponse().status == 401


def test_a_replayed_or_stale_plugin_request_is_refused(link):
    plugin(link, "POST", "/link/hello", {})
    nonce = secrets.token_hex(16)
    assert plugin(link, "GET", "/link/next", nonce=nonce)[0] == 204
    assert plugin(link, "GET", "/link/next", nonce=nonce)[0] == 401
    assert plugin(link, "GET", "/link/next", ts=int(time.time() * 1000) - 120_000)[0] == 401


def test_a_task_goes_to_exactly_its_session_and_its_result_comes_back(link):
    plugin(link, "POST", "/link/hello", {"cwd": "/a"}, session="s1")
    plugin(link, "POST", "/link/hello", {"cwd": "/b"}, session="s2")
    answer = {}
    sender = threading.Thread(target=lambda: answer.update(r=link.send("s1", "task", "run the tests")))
    sender.start()
    for _ in range(50):
        status, command, proven, _ = plugin(link, "GET", "/link/next", session="s1")
        if status == 200:
            break
        time.sleep(0.05)
    assert proven and command["kind"] == "task" and command["text"] == "run the tests"
    assert plugin(link, "GET", "/link/next", session="s2")[0] == 204
    plugin(link, "POST", "/link/result", {"id": command["id"], "ok": True, "detail": "started"}, session="s1")
    sender.join(5)
    assert answer["r"] == (True, "started")


def test_a_command_nobody_takes_is_taken_back(link):
    plugin(link, "POST", "/link/hello", {}, session="s1")
    assert link.send("s1", "task", "x", timeout=0.3) == (False, NO_ANSWER)
    assert plugin(link, "GET", "/link/next", session="s1")[0] == 204


def test_a_session_off_the_link_is_said_so(link):
    assert link.send("nobody", "task", "x") == (False, OFF_LINK)


def test_events_and_turns_are_reported(link):
    plugin(link, "POST", "/link/hello", {}, session="s1")
    plugin(link, "POST", "/link/event", {"kind": "turn_start", "turnId": "t1"}, session="s1")
    assert link.sessions()["s1"]["running"] == "t1"
    plugin(link, "POST", "/link/event", {"kind": "waiting", "action": "Bash rm -rf build"}, session="s1")
    plugin(link, "POST", "/link/event", {"kind": "dropped", "id": "c1", "reason": "cancelled"}, session="s1")
    plugin(link, "POST", "/link/event", {"kind": "turn_complete", "turnId": "t1"}, session="s1")
    assert [e["kind"] for e in link.events()] == ["waiting", "dropped", "turn_complete"]
    assert link.sessions()["s1"]["running"] is None


def test_a_permission_asked_is_kept_until_its_turn_moves_on(link):
    plugin(link, "POST", "/link/hello", {}, session="s1")
    plugin(link, "POST", "/link/event", {"kind": "turn_start", "turnId": "t1"}, session="s1")
    assert link.asks() == {}
    before = time.time()
    plugin(link, "POST", "/link/event", {"kind": "waiting", "action": "PowerShell node --test"}, session="s1")
    ask = link.asks()["s1"]
    assert ask["action"] == "PowerShell node --test" and before <= ask["at"] <= time.time()
    plugin(link, "POST", "/link/event", {"kind": "turn_complete", "turnId": "t1"}, session="s1")
    assert link.asks() == {}
    plugin(link, "POST", "/link/event", {"kind": "waiting", "action": "Edit app.py"}, session="s1")
    plugin(link, "POST", "/link/event", {"kind": "turn_start", "turnId": "t2"}, session="s1")
    assert link.asks() == {}  # a new turn: what was asked before is not asked any more


def test_a_stop_ends_what_the_session_asked(link):
    # found by the video's VS Code run, 28.11: a session stopped while its permission dialog was open kept that ask —
    # its plugin never said the aborted turn ended
    plugin(link, "POST", "/link/hello", {}, session="s1")
    plugin(link, "POST", "/link/event", {"kind": "turn_start", "turnId": "t1"}, session="s1")
    plugin(link, "POST", "/link/event", {"kind": "waiting", "action": "Bash node --test"}, session="s1")
    answer = {}
    stopper = threading.Thread(target=lambda: answer.update(r=link.send("s1", "abort")))
    stopper.start()
    for _ in range(50):
        status, command, _, _ = plugin(link, "GET", "/link/next", session="s1")
        if status == 200:
            break
        time.sleep(0.05)
    assert command["kind"] == "abort"
    plugin(link, "POST", "/link/result", {"id": command["id"], "ok": True, "detail": ""}, session="s1")
    stopper.join(5)
    assert answer["r"] == (True, "")
    assert link.asks() == {} and link.sessions()["s1"]["running"] is None


def test_a_stop_that_failed_keeps_what_the_session_asked(link):
    plugin(link, "POST", "/link/hello", {}, session="s1")
    plugin(link, "POST", "/link/event", {"kind": "waiting", "action": "Bash node --test"}, session="s1")
    assert link.send("s1", "abort", timeout=0.3) == (False, NO_ANSWER)
    assert link.asks()["s1"]["action"] == "Bash node --test"


def test_the_bridge_is_signed_both_ways(link):
    status, _, proven = bridge(link, "POST", "/bridge/hello", {"folders": ["/work"], "focused": True})
    assert status == 200 and proven
    assert bridge(link, "POST", "/bridge/hello", {}, token="u" * 64)[0] == 401
    assert bridge(link, "POST", "/bridge/tabs", {"tabs": []}, ts=int(time.time() * 1000) - 120_000)[0] == 401
    nonce = secrets.token_hex(16)
    assert bridge(link, "POST", "/bridge/tabs", {"tabs": []}, nonce=nonce)[0] == 200
    assert bridge(link, "POST", "/bridge/tabs", {"tabs": []}, nonce=nonce)[0] == 401


def test_a_bridge_command_is_long_polled_and_answered(link):
    assert link.bridge("show") == (False, OFF_BRIDGE, None)
    bridge(link, "POST", "/bridge/hello", {"focused": True})
    bridge(link, "POST", "/bridge/tabs", {"tabs": [{"label": "Fix bug", "kind": "claude"}], "focused": True})
    assert link.tabs() == [{"label": "Fix bug", "kind": "claude"}]
    answer = {}
    caller = threading.Thread(target=lambda: answer.update(r=link.bridge("show", {"label": "Fix bug"})))
    caller.start()
    status, command, proven = bridge(link, "GET", "/bridge/next?wait=5")
    assert status == 200 and proven and command["kind"] == "show" and command["args"] == {"label": "Fix bug"}
    bridge(link, "POST", "/bridge/result", {"id": command["id"], "ok": True, "detail": ""})
    caller.join(5)
    assert answer["r"] == (True, "", None)


def test_an_oversized_body_is_refused_before_it_is_read(link):
    conn = http.client.HTTPConnection("127.0.0.1", link.port, timeout=5)
    conn.putrequest("POST", "/link/event")
    conn.putheader("content-length", str(MAX_BODY + 1))
    conn.endheaders()  # the body is never sent: walkie must answer without waiting for it
    assert conn.getresponse().status == 413


def test_nobody_else_can_sit_on_the_port_while_walkie_runs(link):
    squatter = socket.socket()
    squatter.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    with pytest.raises(OSError):
        squatter.bind(("127.0.0.1", link.port))
    squatter.close()


def test_walkie_does_not_start_on_a_port_someone_holds():
    squatter = socket.socket()
    squatter.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    squatter.bind(("127.0.0.1", 0))
    squatter.listen()
    try:
        with pytest.raises(OSError):
            Link(squatter.getsockname()[1], TOKEN)
    finally:
        squatter.close()


@pytest.mark.skipif(sys.platform != "win32", reason="the exclusive bind is a Windows socket option")
def test_the_socket_is_exclusive_on_windows(link):
    assert link._server.socket.getsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE) == 1


def test_stopping_a_link_that_never_started_returns():
    stopped = threading.Event()
    idle = Link(0, TOKEN)
    threading.Thread(target=lambda: (idle.stop(), stopped.set()), daemon=True).start()
    assert stopped.wait(3)  # socketserver's shutdown() waits forever for a loop that never ran


def test_walkie_comes_back_on_its_port_right_after_a_stop():
    first = Link(0, TOKEN)
    first.start()
    port = first.port
    for _ in range(5):  # refused requests: walkie closes first, leaving TIME_WAIT on its own port
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        conn.request("GET", "/link/next")
        conn.getresponse().read()
        conn.close()
    first.stop()
    again = Link(port, TOKEN)  # a restart must not wait out TIME_WAIT
    again.stop()


def test_the_token_must_be_long_enough():
    with pytest.raises(ValueError):
        Link(0, "short")


# --- 0.3.0: walkie's own command line — `walkie status` and `walkie stop` reach the walkie that runs ---

def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def test_walkies_command_line_asks_its_state_and_stops_it(link):
    stopped = threading.Event()
    link.on_state = lambda: {"sessions": 2, "files": True}
    link.on_stop = stopped.set
    status, answer, proven, _ = signed(link, "GET", "/walkie/state", None, "x-walkie-cli", "cli")
    assert (status, answer, proven) == (200, {"sessions": 2, "files": True}, True)
    status, _, proven, _ = signed(link, "POST", "/walkie/stop", {}, "x-walkie-cli", "cli")
    assert (status, proven) == (200, True) and stopped.wait(2)


def test_only_walkies_own_command_line_reaches_it(link):
    link.on_stop = lambda: pytest.fail("stopped by someone else")
    assert plugin(link, "POST", "/walkie/stop", {})[0] == 401  # a session's plugin signs as a session
    assert signed(link, "POST", "/walkie/stop", {}, "x-walkie-cli", "cli", token="k" * 64)[0] == 401
    assert signed(link, "GET", "/walkie/nothing", None, "x-walkie-cli", "cli")[0] == 404
    assert signed(link, "GET", "/walkie/stop", None, "x-walkie-cli", "cli")[0] == 404  # a stop is a POST only


def test_the_command_line_finds_a_running_walkie_or_says_there_is_none(link):
    from walkie.link import ask_walkie

    link.on_state = lambda: {"sessions": 1}
    assert ask_walkie(link.port, TOKEN, "GET", "/walkie/state") == (200, {"sessions": 1})
    assert ask_walkie(free_port(), TOKEN, "GET", "/walkie/state") is None  # nothing listens
    assert ask_walkie(link.port, "k" * 64, "GET", "/walkie/state") is None  # no proof under its token: not walkie

