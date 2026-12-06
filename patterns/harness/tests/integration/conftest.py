"""Wire the shared anti-false-green guard into the live PostgreSQL suite (NFR-2).

The hook implementations live in ``patterns_contracts.pytest_live_guard``;
re-exporting them here ensures ``EXPECT_LIVE_TESTS=7`` fails red if any live
PostgreSQL integration test is skipped or uncollected.
"""

from patterns_contracts.pytest_live_guard import (
    pytest_runtest_logreport as pytest_runtest_logreport,
)
from patterns_contracts.pytest_live_guard import (
    pytest_sessionfinish as pytest_sessionfinish,
)
