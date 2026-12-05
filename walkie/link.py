"""The link: a small HTTP server on 127.0.0.1 that the hands inside your editor call into.

Two kinds of callers, both on this computer only:

* The Claude Code plugin (``plugin/walkie-link``) lives inside every Claude Code session. Nothing can reach into a
  session from outside, so the session asks «anything for me?» and is answered at once — nothing (204), or one
  command for exactly that session: a ``task`` (a prompt, put in as your own words), an ``abort`` (stop the running
  turn) or a ``command`` (a slash command). It reports what came of it, and tells when a turn starts and ends and when
  a tool waits for your permission. The question is never held open: a request in flight would hold Claude Code
  itself at the end of a turn. How soon to ask again, walkie says with each answer (``pace_s``): once a second while
  you talk, rarely otherwise — the questions cost every open session a little processor time.

* The VS Code bridge (``vscode/walkie-bridge``) sees and moves the editor's tabs. Its questions are held (a long
  poll — the extension host is not held by it).

Both sign every request with an HMAC-SHA256 under the token in ``~/.walkie/link.token`` — method, path, who they are
(the session or the window), milliseconds, a nonce, the sha256 of the body — and both take an answer only when it
carries walkie's own HMAC of it. The token never goes on the wire, a nonce is taken once, a clock more than SKEW_S off
is refused. The port is bound exclusively (on Windows a plain bind lets a second program sit on the same port): a
program that took the port while walkie was down learns nothing, and nobody can take it while walkie runs.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import re
import socket
import sys
import threading
import time
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

log = logging.getLogger("walkie")

ALIVE_S = 10.0  # a session whose plugin has not asked for this long (or two of its paces) is off the link
PACE_S = 1.0
MAX_BODY = 200_000
LINK_PATHS = ("/link/hello", "/link/result", "/link/event", "/link/bye")
BRIDGE_PATHS = ("/bridge/hello", "/bridge/tabs", "/bridge/result", "/bridge/bye")
SKEW_S = 30.0
NONCE_KEEP_S = 2 * SKEW_S + 10
BRIDGE_WAIT_MAX_S = 30.0
BRIDGE_ALIVE_S = 45.0
BRIDGE_TABS = 300
ACTION_CHARS = 200  # what a session asks permission for, as kept: the plugin sends a tool and its first 120 characters
NONCE = re.compile(r"[0-9a-f]{32}")
OFF_LINK = "the session is not on the link"
NO_ANSWER = "the session did not answer"
TAKEN = "the session took it and said nothing"
OFF_BRIDGE = "VS Code is not on the link"
BRIDGE_SILENT = "VS Code did not answer"
BRIDGE_TAKEN = "VS Code took it and said nothing"


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    block_on_close = False  # a caller's open connection must not hold walkie's stop
    # On Windows SO_REUSEADDR lets another program bind the very same port, so the port is taken exclusively there. On
    # Linux and macOS it only lets a restart get past connections still in TIME_WAIT — a second listener on the same
    # address is refused either way — so it stays on.
    allow_reuse_address = sys.platform != "win32"

    def server_bind(self) -> None:
        if sys.platform == "win32":
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    def handle_error(self, request, client_address) -> None:
        log.debug("link: a request from %s ended early", client_address, exc_info=True)


class Link:
    def __init__(self, port: int, token: str, clock: Callable[[], float] = time.monotonic,
                 alive_s: float = ALIVE_S) -> None:
        if len(token) < 32:
            raise ValueError("the link token must be at least 32 characters")
        self._token, self._clock, self._alive_s = token, clock, alive_s
        self._lock = threading.Condition()
        # the plugin's side
        self._seen: dict[str, float] = {}
        self._about: dict[str, dict] = {}
        self._queued: dict[str, list[dict]] = {}
        self._results: dict[str, tuple[bool, str]] = {}
        self._waited: dict[str, bool] = {}  # command id → its session has taken it
        self._paced: dict[str, float] = {}
        self._events: list[dict] = []
        self.pace_s = PACE_S
        # the bridge's side
        self._windows: dict[str, dict] = {}
        self._bridge_queued: dict[str, list[dict]] = {}
        self._bridge_results: dict[str, tuple[bool, str, object]] = {}
        self._bridge_waited: dict[str, bool] = {}
        self._nonces: dict[str, float] = {}
        self._fronts = 0
        self._next_id = 0
        self._stopped = False
        self._serving = False
        # walkie's own command line (0.3.0): `walkie status` asks how the walkie that runs is, `walkie stop` stops it
        self.on_state: Callable[[], dict] | None = None
        self.on_stop: Callable[[], None] | None = None
        self._server = _Server(("127.0.0.1", port), self._handler())
        self.port = self._server.server_address[1]

    def start(self) -> None:
        self._serving = True
        threading.Thread(target=self._server.serve_forever, name="link", daemon=True).start()

    def stop(self) -> None:
        with self._lock:
            self._stopped = True
            self._lock.notify_all()
        if self._serving:  # shutdown() waits forever for a serving loop that never ran
            self._server.shutdown()
        self._server.server_close()

    # --- what walkie asks: Claude Code sessions ---

    def sessions(self) -> dict[str, dict]:
        """The sessions on the link and what their plugin told of itself: ``cwd``, ``running`` (a turn's id)."""
        with self._lock:
            return {s: dict(self._about.get(s, {})) for s in self._seen if self._alive(s)}

    def send(self, session: str, kind: str, text: str = "", args: str = "", timeout: float = 8.0) -> tuple[bool, str]:
        """Hands a session's plugin a ``task``, an ``abort`` or a slash ``command`` and waits for what came of it:
        (done, detail). Done, the detail is «started», «queued» (behind the turn under way) or «starting». Not
        done, it says why: OFF_LINK or NO_ANSWER (nobody took it — it is taken back, so it cannot arrive later out of
        nowhere), TAKEN (taken without a word: done another way it could arrive twice), or the session's refusal."""
        with self._lock:
            if not self._alive(session):
                return False, OFF_LINK
            self._next_id += 1
            command = {"id": f"c{self._next_id}", "kind": kind, "text": text, "args": args}
            self._queued.setdefault(session, []).append(command)
            self._waited[command["id"]] = False
            end = time.monotonic() + timeout
            while command["id"] not in self._results and not self._stopped and session in self._about:
                left = end - time.monotonic()
                if left <= 0:
                    break
                self._lock.wait(left)
            taken = self._waited.pop(command["id"])
            if command in self._queued.get(session, []):
                self._queued[session].remove(command)
            outcome = self._results.pop(command["id"], (False, TAKEN if taken and kind != "abort" else NO_ANSWER))
            about = self._about.get(session)
            if kind == "abort" and outcome[0] and about is not None:
                # the turn is over, whether or not its plugin gets to say so (an aborted turn may not): nothing it
                # asked for is asked any more — the video's VS Code run, 28.11, was told of it 16 s after the stop
                about.pop("asking", None)
                about["running"] = None
            return outcome

    def events(self) -> list[dict]:
        """What the sessions reported since the last look: a turn ended, a tool waits for your permission, a queued
        task was dropped."""
        with self._lock:
            taken, self._events = self._events, []
            return taken

    def asks(self) -> dict[str, dict]:
        """What each session on the link waits for your permission for, as its plugin said:
        {session: {"action": «PowerShell node --test», "at": seconds since the epoch}}. Kept until its turn starts
        anew or ends; whether it was answered meanwhile, the session's transcript tells (sessions.py)."""
        with self._lock:
            return {s: dict(about["asking"]) for s, about in self._about.items() if "asking" in about and self._alive(s)}

    def _alive(self, session: str) -> bool:
        seen = self._seen.get(session)
        patience = max(self._alive_s, 2 * self._paced.get(session, 0.0) + 5.0)
        return session in self._about and seen is not None and self._clock() - seen <= patience

    # --- what walkie asks: VS Code ---

    def tabs(self) -> list[dict]:
        """The tabs of the VS Code window you work in, as its bridge last told them; [] with no bridge."""
        with self._lock:
            front = self._front()
            return [dict(tab) for tab in self._windows[front]["tabs"]] if front is not None else []

    def bridge(self, kind: str, args: dict | None = None, timeout: float = 8.0) -> tuple[bool, str, object]:
        """One command of the bridge's allowlist to the window you work in: (done, detail, data)."""
        with self._lock:
            window = self._front()
            if window is None:
                return False, OFF_BRIDGE, None
            self._next_id += 1
            command = {"id": f"b{self._next_id}", "kind": kind, "args": dict(args or {})}
            self._bridge_queued.setdefault(window, []).append(command)
            self._bridge_waited[command["id"]] = False
            self._lock.notify_all()
            end = time.monotonic() + timeout
            while command["id"] not in self._bridge_results and not self._stopped and window in self._windows:
                left = end - time.monotonic()
                if left <= 0:
                    break
                self._lock.wait(left)
            taken = self._bridge_waited.pop(command["id"])
            queued = self._bridge_queued.get(window, [])
            if command in queued:
                queued.remove(command)
            return self._bridge_results.pop(command["id"], (False, BRIDGE_TAKEN if taken else BRIDGE_SILENT, None))

    def _front(self) -> str | None:
        """The window on the link that came in front last (the lock is held)."""
        alive = [(about["front"], window) for window, about in self._windows.items()
                 if about["polling"] > 0 or self._clock() - about["seen"] <= BRIDGE_ALIVE_S]
        return max(alive)[1] if alive else None

    # --- the wire: who is asking ---

    def _signed(self, method: str, path: str, headers, raw: bytes, who: str) -> str | None:
        """Who a request comes from (the ``who`` header) — if it is signed under the token, fresh and new; else None."""
        ident, ts = headers.get(who) or "", headers.get("x-walkie-ts") or ""
        nonce, given = headers.get("x-walkie-nonce") or "", headers.get("authorization") or ""
        if not (0 < len(ident) <= 200 and ts.isascii() and ts.isdigit() and len(ts) <= 20 and NONCE.fullmatch(nonce)
                and given.startswith("Walkie ")):  # «²» is a digit to isdigit() and no number to int()
            return None
        if abs(time.time() * 1000 - int(ts)) > SKEW_S * 1000:
            return None
        expected = sign(self._token, method, path, ident, ts, nonce, sha(raw)).encode("ascii")
        if not hmac.compare_digest(expected, given[len("Walkie "):].strip().encode("utf-8", "replace")):
            return None
        with self._lock:
            moment = time.monotonic()
            self._nonces = {seen: at for seen, at in self._nonces.items() if moment - at <= NONCE_KEEP_S}
            if nonce in self._nonces:
                return None
            self._nonces[nonce] = moment
        return ident

    # --- the plugin's side of the wire ---

    def _knows(self, session: str) -> bool:
        with self._lock:
            return session in self._about

    def _next(self, session: str) -> dict | None:
        with self._lock:
            self._seen[session] = self._clock()
            self._paced[session] = self.pace_s
            queued = self._queued.get(session)
            if not queued:
                return None
            command = queued.pop(0)
            if command["id"] in self._waited:
                self._waited[command["id"]] = True
            return command

    def _told(self, session: str, path: str, body: dict) -> bool:
        """What a session's plugin told; False for a session that has not said hello."""
        with self._lock:
            if path == "/link/bye":
                for kept in (self._seen, self._about, self._queued, self._paced):
                    kept.pop(session, None)
                self._lock.notify_all()
                return True
            if path == "/link/hello":
                self._about[session] = {key: body[key] for key in ("cwd", "running") if key in body}
            about = self._about.get(session)
            if about is None:
                return False
            self._seen[session] = self._clock()
            if path == "/link/result":
                if str(body.get("id")) in self._waited:
                    self._results[str(body.get("id"))] = (bool(body.get("ok")), str(body.get("detail") or ""))
                    self._lock.notify_all()
            elif path == "/link/event":
                kind = body.get("kind")
                if kind in ("turn_start", "turn_complete"):
                    about.pop("asking", None)  # a turn that moved on waits for nothing it asked before
                if kind == "turn_start":
                    about["running"] = body.get("turnId")
                elif kind in ("turn_complete", "waiting", "dropped", "started"):
                    if kind == "turn_complete":
                        about["running"] = None
                    if kind == "waiting":  # the time as the transcripts write theirs: since the epoch
                        about["asking"] = {"action": str(body.get("action") or "")[:ACTION_CHARS], "at": time.time()}
                    self._events.append({**body, "session": session})
                del self._events[:-200]
            return True

    # --- the bridge's side of the wire ---

    def _bridge_knows(self, window: str) -> bool:
        with self._lock:
            return window in self._windows

    def _bridge_next(self, window: str, wait_s: float) -> dict | None:
        with self._lock:
            about = self._windows.get(window)
            if about is None:
                return None
            about["polling"] += 1
            try:
                end = time.monotonic() + wait_s
                while not self._stopped and window in self._windows:
                    queued = self._bridge_queued.get(window)
                    if queued:
                        command = queued.pop(0)
                        if command["id"] in self._bridge_waited:
                            self._bridge_waited[command["id"]] = True
                        return command
                    left = end - time.monotonic()
                    if left <= 0:
                        return None
                    self._lock.wait(left)
                return None
            finally:
                if window in self._windows:
                    self._windows[window]["polling"] -= 1
                    self._windows[window]["seen"] = self._clock()

    def _bridge_told(self, window: str, path: str, body: dict) -> bool:
        with self._lock:
            if path == "/bridge/bye":
                self._windows.pop(window, None)
                self._bridge_queued.pop(window, None)
                self._lock.notify_all()
                return True
            if path == "/bridge/hello":
                self._fronts += 1
                self._windows[window] = {"seen": self._clock(), "polling": 0, "tabs": [],
                                         "folders": [str(f) for f in body.get("folders") or [] if isinstance(f, str)],
                                         "front": self._fronts if body.get("focused") else 0}
                return True
            about = self._windows.get(window)
            if about is None:
                return False
            about["seen"] = self._clock()
            if path == "/bridge/tabs":
                tabs = body.get("tabs")
                about["tabs"] = [t for t in tabs if isinstance(t, dict)][:BRIDGE_TABS] if isinstance(tabs, list) else []
                if body.get("focused"):
                    self._fronts += 1
                    about["front"] = self._fronts
            elif path == "/bridge/result" and str(body.get("id")) in self._bridge_waited:
                self._bridge_results[str(body.get("id"))] = (bool(body.get("ok")), str(body.get("detail") or ""),
                                                             body.get("data"))
                self._lock.notify_all()
            return True

    def _handler(self):
        link = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"
            timeout = 60  # a connection that sends nothing does not hold a thread forever

            def log_message(self, *args) -> None:
                pass

            def _answer(self, status: int, body: dict | None = None, again_s: float | None = None) -> None:
                """Every answer carries walkie's proof: the callers take no other."""
                raw = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else b""
                nonce = self.headers.get("x-walkie-nonce") or ""
                self.send_response(status)
                if NONCE.fullmatch(nonce):
                    self.send_header("x-walkie-proof", sign(link._token, "walkie", nonce, str(status), sha(raw)))
                if again_s is not None:
                    self.send_header("x-walkie-again-ms", str(round(again_s * 1000)))
                if status >= 400:
                    self.close_connection = True
                    self.send_header("connection", "close")
                self.send_header("content-type", "application/json; charset=utf-8")
                self.send_header("content-length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def _serve(self, method: str) -> None:
                try:
                    length = int(self.headers.get("content-length") or 0)
                except ValueError:
                    return self._answer(400)
                if length > MAX_BODY:
                    return self._answer(413)
                raw = self.rfile.read(length) if length > 0 else b""
                url = urlparse(self.path)
                own, bridge = url.path.startswith("/walkie/"), url.path.startswith("/bridge/")
                ident = link._signed(method, self.path, self.headers, raw,
                                     "x-walkie-cli" if own else "x-walkie-window" if bridge else "x-walkie-session")
                if ident is None:
                    return self._answer(401)
                if own:
                    return self._own(method, url.path)
                if method == "GET":
                    return self._get(url, ident, bridge)
                try:
                    body = json.loads(raw or b"{}")
                except ValueError:
                    return self._answer(400)
                paths = BRIDGE_PATHS if bridge else LINK_PATHS
                if url.path not in paths or not isinstance(body, dict):
                    return self._answer(404)
                known = (link._bridge_told if bridge else link._told)(ident, url.path, body)
                return self._answer(200 if known else 409, {"ok": True} if known else None)

            def _get(self, url, ident: str, bridge: bool) -> None:
                if bridge:
                    if url.path != "/bridge/next":
                        return self._answer(404)
                    if not link._bridge_knows(ident):
                        return self._answer(409)
                    try:
                        wait = float((parse_qs(url.query).get("wait") or ["0"])[0])
                    except ValueError:
                        wait = 0.0
                    command = link._bridge_next(ident, min(BRIDGE_WAIT_MAX_S, max(0.0, wait)))
                    return self._answer(200 if command is not None else 204, command)
                if url.path != "/link/next":
                    return self._answer(404)
                if not link._knows(ident):
                    return self._answer(409)
                command = link._next(ident)
                return self._answer(200 if command is not None else 204, command, again_s=link.pace_s)

            def _own(self, method: str, path: str) -> None:
                """walkie's own command line, signed as «cli»: its state; a stop, done once the answer is out."""
                if method == "GET" and path == "/walkie/state":
                    try:
                        state = link.on_state() if link.on_state is not None else {}
                    except Exception:  # noqa: BLE001 - a status that fails is said as one
                        log.exception("walkie's state could not be told")
                        return self._answer(500)
                    return self._answer(200, state)
                if method == "POST" and path == "/walkie/stop":
                    self._answer(200, {"ok": True})
                    if link.on_stop is not None:
                        threading.Thread(target=link.on_stop, name="stop", daemon=True).start()
                    return None
                return self._answer(404)

            def do_GET(self) -> None:  # noqa: N802
                self._serve("GET")

            def do_POST(self) -> None:  # noqa: N802
                self._serve("POST")

        return Handler


def ask_walkie(port: int, token: str, method: str, path: str, body: dict | None = None,
               timeout: float = 3.0) -> tuple[int, dict | None] | None:
    """walkie's own command line asking the walkie that runs, signed as «cli»: (status, its answer); None when none
    answers with walkie's proof — nothing listens there, or someone else does."""
    import http.client
    import secrets

    raw = json.dumps(body).encode("utf-8") if body is not None else b""
    nonce, ts = secrets.token_hex(16), str(int(time.time() * 1000))
    headers = {"x-walkie-cli": "cli", "x-walkie-ts": ts, "x-walkie-nonce": nonce,
               "authorization": "Walkie " + sign(token, method, path, "cli", ts, nonce, sha(raw)),
               "content-type": "application/json", "content-length": str(len(raw))}
    try:
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
        try:
            connection.request(method, path, body=raw or None, headers=headers)
            reply = connection.getresponse()
            data = reply.read()
        finally:
            connection.close()
    except (OSError, http.client.HTTPException):
        return None
    if reply.getheader("x-walkie-proof") != sign(token, "walkie", nonce, str(reply.status), sha(data)):
        return None
    try:
        return reply.status, (json.loads(data) if data else None)
    except ValueError:
        return None


def sign(token: str, *parts: str) -> str:
    """HMAC-SHA256 under the token of the parts joined by line breaks — as the plugin and the bridge sign."""
    return hmac.new(token.encode("utf-8"), "\n".join(parts).encode("utf-8"), hashlib.sha256).hexdigest()


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()
