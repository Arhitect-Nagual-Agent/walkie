"""Typing into the window in front — the one thing no editor API can do: put text into Codex's chat box.

Claude Code takes your tasks through its plugin, and VS Code moves its tabs through the bridge, but Codex's chat
box is a webview that accepts no text from outside. So for Codex walkie types: the bridge opens Codex's side bar
(which gives its box the keyboard), and this module types the text and presses Enter.

Typing takes the keyboard, so it is guarded: it waits for your hands to leave the keyboard and mouse, it types only
while VS Code is the window in front, and it stops the moment that changes. Text goes in as Unicode characters, so
any language types right whatever the keyboard layout.

Windows only for now (user32 SendInput). macOS (``osascript``) and Linux (``xdotool``) are welcome as pull requests:
implement ``Keyboard`` and return it from ``make_keyboard``.
"""
from __future__ import annotations

import ctypes
import logging
import sys
import time
from typing import Protocol

log = logging.getLogger("walkie")

IDLE_S = 1.5  # your hands must have been off the keyboard and mouse this long…
WAIT_IDLE_S = 6.0  # …and walkie waits this long for that, then gives up
TYPE_CHUNK = 40
CHUNK_S = 0.02
SEND_PAUSE_S = 0.4  # an Enter right after typing can be lost by the chat box
WINDOW_TAIL = "Visual Studio Code"
BUSY = "you're typing — I didn't take the keyboard"
GONE = "VS Code left the front — I stopped"


class Keyboard(Protocol):
    def ready(self) -> str:
        """"" when typing may start (your hands are off, VS Code is in front), else why not."""

    def type_and_send(self, text: str, send: bool = True) -> str:
        """Types ``text`` into the focused box (line breaks as Shift+Enter) and presses Enter — not when ``send`` is
        False («type it in, I'll send it myself»): "" or why not."""


def make_keyboard() -> Keyboard | None:
    return WindowsKeyboard() if sys.platform == "win32" else None


class WindowsKeyboard:
    def __init__(self) -> None:
        from ctypes import wintypes

        self._w = wintypes
        self._user32 = ctypes.WinDLL("user32", use_last_error=True)
        self._kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self._user32.GetForegroundWindow.restype = wintypes.HWND
        self._user32.SetForegroundWindow.argtypes = [wintypes.HWND]
        self._user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
        self._user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        self._user32.IsWindowVisible.argtypes = [wintypes.HWND]
        self._own_tick: int | None = None

        class KEYBDINPUT(ctypes.Structure):
            _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                        ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]

        class MOUSEINPUT(ctypes.Structure):
            _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                        ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]

        class INPUTUNION(ctypes.Union):
            _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT)]

        class INPUT(ctypes.Structure):
            _fields_ = [("type", wintypes.DWORD), ("u", INPUTUNION)]

        class LASTINPUTINFO(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]

        self._KEYBDINPUT, self._INPUT, self._LASTINPUTINFO = KEYBDINPUT, INPUT, LASTINPUTINFO

    def ready(self) -> str:
        for _ in range(int(WAIT_IDLE_S / 0.25)):
            if self._idle_s() >= IDLE_S:
                break
            time.sleep(0.25)
        if self._idle_s() < IDLE_S:
            return BUSY
        window = self._vscode()
        if window is None:
            return "I don't see a VS Code window"
        if not self._raise(window):
            return "I couldn't bring VS Code to the front"
        return ""

    def type_and_send(self, text: str, send: bool = True) -> str:
        window = self._user32.GetForegroundWindow()
        if not self._title(window).endswith(WINDOW_TAIL):
            return GONE
        text = text.replace("\r", "").replace("\t", " ")  # a tab would move the focus out of the box
        for number, line in enumerate(text.split("\n")):
            if number:
                self._keys(0x10, 0x0D)  # Shift+Enter: a line break, not a send
            for at in range(0, len(line), TYPE_CHUNK):
                if self._user32.GetForegroundWindow() != window:
                    return GONE
                if self._idle_s() < IDLE_S / 3:  # your hands came back to the keyboard: stop at once
                    return "you started typing — I stopped"
                self._type(line[at:at + TYPE_CHUNK])
                time.sleep(CHUNK_S)
        if not send:  # typed, and left for you to send
            return ""
        time.sleep(SEND_PAUSE_S)
        if self._user32.GetForegroundWindow() != window:
            return "typed, but not sent: " + GONE
        self._keys(0x0D)
        return ""

    def _vscode(self):
        found = []

        @ctypes.WINFUNCTYPE(self._w.BOOL, self._w.HWND, self._w.LPARAM)
        def visit(hwnd, _):
            if self._user32.IsWindowVisible(hwnd) and self._title(hwnd).endswith(WINDOW_TAIL):
                found.append(hwnd)
            return True

        self._user32.EnumWindows(visit, 0)
        front = self._user32.GetForegroundWindow()
        return front if front in found else (found[0] if found else None)

    def _title(self, hwnd) -> str:
        length = self._user32.GetWindowTextLengthW(hwnd)
        buffer = ctypes.create_unicode_buffer(length + 1)
        self._user32.GetWindowTextW(hwnd, buffer, length + 1)
        return buffer.value

    def _raise(self, hwnd) -> bool:
        if self._user32.GetForegroundWindow() == hwnd:
            return True
        self._send([(0x12, 0, 0), (0x12, 0, 0x0002)])  # Alt: Windows lets the last input's owner raise a window
        self._user32.SetForegroundWindow(hwnd)
        for _ in range(20):
            if self._user32.GetForegroundWindow() == hwnd:
                return True
            time.sleep(0.05)
        return False

    def _idle_s(self) -> float:
        info = self._LASTINPUTINFO(ctypes.sizeof(self._LASTINPUTINFO), 0)
        self._user32.GetLastInputInfo(ctypes.byref(info))
        if self._own_tick is not None and abs((info.dwTime - self._own_tick) & 0xFFFFFFFF) < 50:
            return float("inf")  # the last input was walkie's own
        return ((self._kernel32.GetTickCount() - info.dwTime) & 0xFFFFFFFF) / 1000.0

    def _keys(self, *codes: int) -> None:
        self._send([(c, 0, 0) for c in codes] + [(c, 0, 0x0002) for c in reversed(codes)])

    def _type(self, text: str) -> None:
        raw = text.encode("utf-16-le")
        events = []
        for i in range(0, len(raw), 2):
            unit = int.from_bytes(raw[i:i + 2], "little")
            events += [(0, unit, 0x0004), (0, unit, 0x0004 | 0x0002)]  # KEYEVENTF_UNICODE, and its key-up
        self._send(events)

    def _send(self, events: list[tuple[int, int, int]]) -> None:
        inputs = (self._INPUT * len(events))()
        for slot, (vk, scan, flags) in zip(inputs, events, strict=False):
            if vk and not scan:  # a key without its scan code: chat boxes ignore such an Enter
                scan = self._user32.MapVirtualKeyW(vk, 0)
            slot.type = 1  # INPUT_KEYBOARD
            slot.u.ki = self._KEYBDINPUT(vk, scan, flags, 0, 0)
        self._user32.SendInput(len(events), inputs, ctypes.sizeof(self._INPUT))
        self._own_tick = self._kernel32.GetTickCount()
