from zlib import crc32

import pytest

from game_platform.resource_events import flush_limits
from game_platform.tests.helpers import Api


def pytest_addoption(parser):
    parser.addoption("--ci-shard", metavar="INDEX/TOTAL", help="Run one 1-based shard of the selected tests")


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(config, items):
    shard = config.getoption("--ci-shard")
    if shard is None:
        return
    try:
        index, total = map(int, shard.split("/"))
        if not 1 <= index <= total:
            raise ValueError
    except ValueError:
        raise pytest.UsageError("--ci-shard must be INDEX/TOTAL with 1 <= INDEX <= TOTAL") from None

    selected, deselected = [], []
    for item in items:
        if crc32(item.nodeid.encode()) % total == index - 1:
            selected.append(item)
        else:
            deselected.append(item)
    items[:] = selected
    config.hook.pytest_deselected(items=deselected)


@pytest.fixture(autouse=True)
def flush_test_resource_events():
    yield
    # A limit hit can schedule a delayed summary. Emit it during the originating
    # test's teardown so it cannot appear in a later test's captured logs.
    flush_limits()


@pytest.fixture
def api() -> Api:
    return Api()
