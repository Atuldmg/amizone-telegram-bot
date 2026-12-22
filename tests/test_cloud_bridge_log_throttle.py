"""Fake-data tests for cloud_bridge heartbeat log throttling."""

from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from cloud_bridge import HeartbeatLogState, format_heartbeat_log  # noqa: E402


def test_heartbeat_log_throttles_idle_and_logs_transitions():
    state = HeartbeatLogState()

    # Initial connection logs once
    assert format_heartbeat_log(state, connected=True, command="idle", now_ts=1000.0) == "Heartbeat connected (command: idle)"

    # Repeated 15s idle ticks stay silent for under an hour
    assert format_heartbeat_log(state, connected=True, command="idle", now_ts=1015.0) is None
    assert format_heartbeat_log(state, connected=True, command="idle", now_ts=4585.0) is None

    # After 3600s of continuous idle, emits a single hourly "still idle" line
    assert format_heartbeat_log(state, connected=True, command="idle", now_ts=4600.0) == "Heartbeat still idle"
    assert format_heartbeat_log(state, connected=True, command="idle", now_ts=4615.0) is None

    # Command change logs immediately
    assert format_heartbeat_log(state, connected=True, command="crawl_quick", now_ts=4630.0) == "Heartbeat OK (command: crawl_quick)"
    assert format_heartbeat_log(state, connected=True, command="crawl_quick", now_ts=4645.0) is None
    assert format_heartbeat_log(state, connected=True, command="idle", now_ts=4660.0) == "Heartbeat OK (command: idle)"

    # Connection drop and recovery logs reconnection once
    assert format_heartbeat_log(state, connected=False, command="idle", now_ts=4675.0) is None
    assert format_heartbeat_log(state, connected=True, command="idle", now_ts=4690.0) == "Heartbeat connected (command: idle)"
