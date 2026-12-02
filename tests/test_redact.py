"""What walkie says goes to ElevenLabs: a key or a mail address in a session's chat must never be said. Keys are found
by their value — a list of the files that hold keys is never whole."""
import pytest

from walkie.redact import HIDDEN, NO_MAIL, no_mail, redact

KEY = "sk-ant-api03-" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4"


@pytest.mark.parametrize("text", [
    f"the key is {KEY}",
    "export OPENAI_API_KEY=sk-proj-" + "Ab1" * 10,
    "token ghp_" + "a1B2" * 9,
    "AKIA" + "ABCDEFGHIJKLMNOP",
    "postgres://app:hunter2secret@db:5432/app",
    "Authorization: Bearer abcdefghijklmnop1234",
    "PASSWORD=correcthorsebattery",
    "пароль: котик2020",
    "a hex secret 0123456789abcdef0123456789abcdef",
    "-----BEGIN OPENSSH PRIVATE KEY-----\nb3BlbnNzaC1rZXktdjEAAAAA\n-----END OPENSSH PRIVATE KEY-----",
])
def test_a_key_is_hidden_by_its_value(text):
    hidden, count = redact(text)
    assert HIDDEN in hidden and count >= 1


@pytest.mark.parametrize("text", [
    "MAX_TOKENS = 4096, three sessions, commit a1b2c3d, the key is in the vault",
    # what sessions write every day, quoted in walkie's news: not a key
    "Backend is done: Auth: added the login. Next session: Docs. Token: refreshed.",
])
def test_plain_words_numbers_and_short_hashes_stay(text):
    assert redact(text) == (text, 0)


def test_a_mail_address_is_taken_out():
    # Claude Code puts the e-mail of the account into its own context: the brain knows it, the voice must not say it
    assert no_mail("Signed in as jane.doe@example.com today.") == f"Signed in as {NO_MAIL} today."
    assert no_mail("user@localhost and a lone @ stay") == "user@localhost and a lone @ stay"
