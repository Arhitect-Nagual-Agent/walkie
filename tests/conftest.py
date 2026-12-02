"""What every test leaves as it found it: walkie's logger. ``walkie run`` gives it handlers of its own — one writes to
the stderr pytest captured for that test — and a thread of a later test that logs would write into a closed stream."""
import logging

import pytest


@pytest.fixture(autouse=True)
def _walkies_logger_as_it_was():
    log = logging.getLogger("walkie")
    handlers, level = list(log.handlers), log.level
    yield
    for handler in [h for h in log.handlers if h not in handlers]:
        log.removeHandler(handler)
        handler.close()
    log.setLevel(level)
