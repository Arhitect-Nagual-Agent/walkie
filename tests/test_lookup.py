"""What walkie reads when you ask (0.3.0, the radio's): VS Code's Problems and git through the bridge, the senior's last
note — each as data for the brain — and a file of a session's project found by the name you said."""
import os
from pathlib import Path

from walkie.link import OFF_BRIDGE
from walkie.lookup import Lookup


class FakeLink:
    def __init__(self, answers=None, on=True):
        self.answers, self.on, self.asked = dict(answers or {}), on, []

    def bridge(self, kind, args=None, timeout=8.0):
        self.asked.append(kind)
        if not self.on:
            return False, OFF_BRIDGE, None
        return self.answers.get(kind, (True, "", None))


PROBLEMS = {"errors": 3, "warnings": 1, "files": [
    {"file": "/work/api/app.py", "errors": 2, "warnings": 0, "line": 12, "first": "name 'page' is not defined"},
    {"file": "/work/api/test_app.py", "errors": 1, "warnings": 1, "line": 3, "first": "unused import"}]}


def test_problems_are_told_the_worst_files_first(tmp_path):
    text = Lookup(FakeLink({"problems": (True, "", PROBLEMS)}), tmp_path, tmp_path).problems()
    assert text.splitlines()[0] == "VS Code's Problems: 3 errors, 1 warning."
    assert "- app.py (/work/api/app.py): 2 errors; line 12: name 'page' is not defined" in text
    assert "- test_app.py (/work/api/test_app.py): 1 error, 1 warning; line 3: unused import" in text
    clean = Lookup(FakeLink({"problems": (True, "", {"errors": 0, "warnings": 0, "files": []})}), tmp_path, tmp_path)
    assert clean.problems() == "VS Code's Problems: no errors, no warnings."


def test_git_is_told_for_each_repository_of_the_window(tmp_path):
    repos = [{"root": "/work/api", "branch": "main", "ahead": 2, "behind": 0, "changed": 3, "staged": 1,
              "untracked": 0, "merging": 0},
             {"root": "/work/docs", "branch": "", "ahead": 0, "behind": 1, "changed": 0, "staged": 0, "untracked": 0,
              "merging": 2}]
    text = Lookup(FakeLink({"git": (True, "", repos)}), tmp_path, tmp_path).git()
    assert "- api (/work/api): branch main; 3 changed, 1 staged, 0 untracked; 2 ahead, 0 behind" in text
    assert "- docs (/work/docs): no branch (a detached HEAD); 0 changed, 0 staged, 0 untracked; 0 ahead, 1 behind; " \
           "2 files in a merge" in text
    assert Lookup(FakeLink({"git": (True, "", [])}), tmp_path, tmp_path).git() == "git in VS Code: no repository in this window."


def test_without_the_bridge_it_says_so(tmp_path):
    lookup = Lookup(FakeLink(on=False), tmp_path, tmp_path)
    assert lookup.problems() == "VS Code's Problems could not be read: the VS Code bridge isn't connected."
    assert lookup.git() == "git in VS Code could not be read: the VS Code bridge isn't connected."
    refused = Lookup(FakeLink({"git": (False, "git is off in VS Code", None)}), tmp_path, tmp_path)
    assert refused.git() == "git in VS Code could not be read: git is off in VS Code."


def test_the_seniors_newest_note_is_read(tmp_path):
    (tmp_path / "2026-12-04 10-00-00.md").write_text("# old", encoding="utf-8")
    (tmp_path / "2026-12-05 01-00-00.md").write_text("# The senior\n\nThe docs match the API.", encoding="utf-8")
    (tmp_path / "notes.txt").write_text("not a note", encoding="utf-8")
    lookup = Lookup(FakeLink(), tmp_path, tmp_path)
    assert lookup.senior_note() == tmp_path / "2026-12-05 01-00-00.md"
    assert lookup.senior() == "The senior's last note (2026-12-05 01-00-00):\n# The senior\n\nThe docs match the API."
    assert Lookup(FakeLink(), tmp_path / "none", tmp_path).senior_note() is None
    assert Lookup(FakeLink(), tmp_path / "none", tmp_path).senior() == "The senior has written no note yet."


def test_a_file_is_found_by_the_name_you_said_in_the_sessions_folders(tmp_path):
    api = tmp_path / "api"
    for folder in ("docs", "olddocs", ".git", "node_modules/x", "a/b/c/d/e"):
        (api / folder).mkdir(parents=True)
    for file in ("app.py", "README.md", "docs/README.md", "olddocs/README.md", ".git/app.py", "node_modules/x/app.py",
                 "a/b/c/d/e/deep.py"):
        (api / file).write_text("", encoding="utf-8")
    lookup = Lookup(FakeLink(), tmp_path / "notes", tmp_path)
    assert lookup.find("app.py", [api]) == [api / "app.py"]  # not the copies in .git or node_modules
    assert lookup.find("APP", [api, api]) == [api / "app.py"]  # without its extension, any case; a folder twice is one
    assert set(lookup.find("README.md", [api])) == {api / "README.md", api / "docs" / "README.md",
                                                  api / "olddocs" / "README.md"}
    # a part of its path tells them apart — whole folder names: «docs/» is not the end of «olddocs/»
    assert lookup.find("docs/README.md", [api]) == [api / "docs" / "README.md"]
    assert lookup.find("api/README.md", [api]) == [api / "README.md"]  # «the README of the API»: the project by name
    assert lookup.find("deep.py", [api]) == []  # deeper than walkie looks
    assert lookup.find("nothing.txt", [api]) == [] and lookup.find("", [api]) == []
    assert lookup.find("../api/app.py", [api / "docs"]) == []  # a name, never a way out of the folder


# --- 0.3.0, batch 4: «close file access» by voice; open only from the keyboard (the radio's files_off) ---

def test_file_access_is_closed_by_a_flag_and_then_no_file_is_looked_for(tmp_path):
    (tmp_path / "app.py").write_text("", encoding="utf-8")
    lookup = Lookup(FakeLink(), tmp_path / "notes", home=tmp_path)
    assert lookup.files_open() and lookup.find("app.py", [tmp_path]) == [tmp_path / "app.py"]
    lookup.close_files()
    assert not lookup.files_open() and (tmp_path / "files.off").is_file()
    assert lookup.find("app.py", [tmp_path]) == []  # closed: nothing is looked for, whatever asks


def test_walkie_files_on_and_off_from_the_keyboard(tmp_path, monkeypatch, capsys):
    from walkie.__main__ import main
    monkeypatch.setenv("WALKIE_HOME", str(tmp_path))
    assert main(["files", "off"]) == 0 and (tmp_path / "files.off").is_file()
    assert main(["files", "on"]) == 0 and not (tmp_path / "files.off").exists()
    assert capsys.readouterr().out.splitlines() == ["File access is off.", "File access is on."]


# --- 0.3.0, batch 4: «how much room is on my disks?» (the radio's disk_space) ---

def test_the_disks_free_space_is_told_disk_by_disk(tmp_path):
    from collections import namedtuple
    usage = namedtuple("usage", "total used free")
    sizes = {"C:\\": usage(476 * 2**30, 356 * 2**30, 120 * 2**30), "D:\\": usage(931 * 2**30, 31 * 2**30, 900 * 2**30)}

    def measured(root):
        if root not in sizes:
            raise OSError("the device is not ready")  # a card reader with no card: left out, never a wait
        return sizes[root]

    text = Lookup(FakeLink(), tmp_path, tmp_path).disks(roots=["C:\\", "E:\\", "D:\\"], usage=measured)
    assert text == r"Disks: C:\ — 120.0 GB free of 476.0 GB; D:\ — 900.0 GB free of 931.0 GB."
    assert Lookup(FakeLink(), tmp_path, tmp_path).disks(roots=[], usage=measured) == "No disk could be read."


def test_the_disks_of_this_system_are_found(tmp_path):
    from walkie.lookup import disk_roots
    assert disk_roots("win32", mask=0b10101) == ["A:\\", "C:\\", "E:\\"]  # GetLogicalDrives' bits, A first
    assert disk_roots("linux")[0] == "/"
    roots = disk_roots()
    assert roots and all(isinstance(r, str) for r in roots)  # this very system's


# --- 0.3.0, batch 4: «find the invoice files», «what's in Downloads?» — names, sizes, dates; never what is inside ---

def home_with_files(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path / "you"))
    downloads, api = tmp_path / "you" / "Downloads", tmp_path / "work" / "api"
    for folder in (downloads / "old", api / "node_modules" / "x", api / ".git"):
        folder.mkdir(parents=True)
    for file, size, at in (("Invoice March.pdf", 2_400_000, 1_700_000_000), ("invoice-april.pdf", 1_000, 1_800_000_000),
                           ("photo.jpg", 50_000, 1_750_000_000)):
        (downloads / file).write_bytes(b"0" * size)
        os.utime(downloads / file, (at, at))
    (api / "node_modules" / "x" / "invoice.js").write_text("", encoding="utf-8")
    (api / "invoice_model.py").write_text("", encoding="utf-8")
    os.utime(api / "invoice_model.py", (1_900_000_000, 1_900_000_000))  # the newest of them
    return downloads, api


def test_files_are_found_by_words_of_their_names_the_newest_first(tmp_path, monkeypatch):
    downloads, api = home_with_files(tmp_path, monkeypatch)
    text = Lookup(FakeLink(), tmp_path / "notes", tmp_path).find_files("invoice", [api])
    names = [line.split(" — ")[0] for line in text.splitlines()[1:]]
    assert names == ["- invoice_model.py", "- invoice-april.pdf", "- Invoice March.pdf"]  # not the one in node_modules
    assert "2.3 MB" in text and str(downloads) in text
    assert Lookup(FakeLink(), tmp_path / "notes", tmp_path).find_files("march invoice", [api]).count("\n- ") == 1


def test_a_folder_is_listed_by_its_name_and_only_where_walkie_may_look(tmp_path, monkeypatch):
    downloads, api = home_with_files(tmp_path, monkeypatch)
    lookup = Lookup(FakeLink(), tmp_path / "notes", tmp_path)
    for name in ("Downloads", "загрузки"):
        text = lookup.list_folder(name, [api])
        assert text.splitlines()[0] == f"In {downloads}: 1 folder, 3 files."
        assert "- old/" in text and "- Invoice March.pdf — 2.3 MB" in text
    assert lookup.list_folder("api", [api]).splitlines()[0] == f"In {api}: 1 folder, 1 file."  # hidden ones left out
    assert lookup.list_folder("Windows", [api]).startswith("I can look only in")
    assert lookup.list_folder("downloads/../..", [api]).startswith("I can look only in")  # never out of the places


def test_with_file_access_off_nothing_is_found_or_listed(tmp_path, monkeypatch):
    _, api = home_with_files(tmp_path, monkeypatch)
    lookup = Lookup(FakeLink(), tmp_path / "notes", tmp_path)
    lookup.close_files()
    assert lookup.find_files("invoice", [api]) == lookup.list_folder("Downloads", [api]) == \
        "File access is off — only the keyboard turns it on: walkie files on."


# --- 0.3.0, batch 4: «what's the total in report.md?» — read by a Claude Code of its own (walkie.reader) ---

class FakeReader:
    def __init__(self, answer="The total is 25,107 dollars."):
        self.answer, self.asked = answer, []

    def ask(self, path, question):
        self.asked.append((path, question))
        return self.answer


def test_a_file_is_read_by_the_reader_and_only_its_answer_comes_back(tmp_path, monkeypatch):
    _, api = home_with_files(tmp_path, monkeypatch)
    (api / "report.md").write_text("Total: $25,107", encoding="utf-8")
    reader = FakeReader()
    lookup = Lookup(FakeLink(), tmp_path / "notes", tmp_path, reader=reader)
    assert lookup.read_file("report.md", "what is the total?", [api]) == "From report.md: The total is 25,107 dollars."
    assert reader.asked == [(api / "report.md", "what is the total?")]


def test_a_file_that_is_not_text_two_alike_none_or_access_off_is_not_read(tmp_path, monkeypatch):
    downloads, api = home_with_files(tmp_path, monkeypatch)
    (downloads / "data.bin").write_bytes(b"\x00\x01binary")
    (api / "notes.txt").write_text("a", encoding="utf-8")
    (downloads / "notes.txt").write_text("b", encoding="utf-8")
    reader = FakeReader()
    lookup = Lookup(FakeLink(), tmp_path / "notes", tmp_path, reader=reader)
    assert lookup.read_file("data.bin", "?", [api]) == "data.bin is not a text file: I read only text."
    assert lookup.read_file("notes.txt", "?", [api]).startswith("There are 2 files named notes.txt")
    assert lookup.read_file("nothing.md", "?", [api]).startswith("No file named nothing.md")
    lookup.close_files()
    assert lookup.read_file("report.md", "?", [api]) == "File access is off — only the keyboard turns it on: walkie files on."
    assert reader.asked == []  # nothing was read for any of them


def test_a_key_file_is_never_read(tmp_path, monkeypatch):
    _, api = home_with_files(tmp_path, monkeypatch)
    names = (".env", "id_rsa", "server.pem", "secrets.json", "Credentials.txt")
    for name in names:
        (api / name).write_text("TOKEN=abc", encoding="utf-8")
    aws = tmp_path / ".aws"  # a session started in a key folder
    aws.mkdir()
    (aws / "config").write_text("[default]", encoding="utf-8")
    reader = FakeReader()
    lookup = Lookup(FakeLink(), tmp_path / "notes", tmp_path, reader=reader)
    for name in names:
        assert lookup.read_file(name, "what's the key?", [api]) == f"{name} may hold keys: I never read such files."
    assert lookup.read_file("config", "?", [aws]) == "config may hold keys: I never read such files."
    assert reader.asked == []


def test_the_webs_answer_comes_back_as_data(tmp_path):
    class Searcher:
        def __init__(self, answer):
            self.answer, self.asked = answer, []

        def ask(self, query):
            self.asked.append(query)
            return self.answer

    searcher = Searcher("Rain, 24 degrees.")
    lookup = Lookup(FakeLink(), tmp_path, tmp_path, searcher=searcher)
    assert lookup.web("weather in Da Nang") == "From the web: Rain, 24 degrees." and searcher.asked == ["weather in Da Nang"]
    assert Lookup(FakeLink(), tmp_path, tmp_path, searcher=Searcher(None)).web("q") == "The web search gave no answer just now."
    assert Lookup(FakeLink(), tmp_path, tmp_path).web("q") == "The web can't be searched here."


def test_files_are_found_by_the_stem_of_a_word_and_by_how_a_russian_word_sounds(tmp_path, monkeypatch):
    downloads, api = home_with_files(tmp_path, monkeypatch)
    (api / "master-plan.md").write_text("", encoding="utf-8")
    lookup = Lookup(FakeLink(), tmp_path / "notes", tmp_path)
    assert "master-plan.md" in lookup.find_files("мастер", [api])  # a Russian word for a Latin name
    assert "Invoice March.pdf" in lookup.find_files("инвойс", [api])
    assert "invoice-april.pdf" in lookup.find_files("invoices", [api])  # «invoices» — the stem «invoi»
    assert lookup.find_files("мост", [api]).startswith("No file")  # a word no name sounds like

