"""The input contract of ``TimeSeriesAnalyzer``, as its docstrings (``Raises:``, ``Returns:``) describe it."""

import pandas as pd
import pytest

from backend.data_analysis import TimeSeriesAnalyzer

EVENT_COLUMNS = ["event_type", "event_id", "computer_name"]
COMMIT_COLUMNS = ["repo_name", "author", "message", "is_wbso"]
SESSION_COLUMNS = ["session_start", "session_end", "duration_minutes", "computer_name"]
INDEX = pd.DatetimeIndex(["2025-01-15 08:00", "2025-01-15 09:00"])


def events(*event_types: str) -> pd.DataFrame:
    return pd.DataFrame({"event_type": list(event_types), "event_id": [1, 2], "computer_name": ["PC", "PC"]}, index=INDEX)


def commits() -> pd.DataFrame:
    return pd.DataFrame({"repo_name": ["r"] * 2, "author": ["a"] * 2, "message": ["m"] * 2, "is_wbso": [True] * 2}, index=INDEX)


@pytest.mark.parametrize(
    ("system_events", "commit_data", "message"),
    [
        (events("startup", "shutdown").reset_index(drop=True), pd.DataFrame(), "System events DataFrame must have datetime"),
        (pd.DataFrame(), commits().reset_index(drop=True), "Commits DataFrame must have datetime"),
    ],
    ids=["events", "commits"],
)
def test_index_that_is_not_datetime_is_rejected(system_events, commit_data, message):
    with pytest.raises(ValueError, match=message):
        TimeSeriesAnalyzer(system_events, commit_data)


@pytest.mark.parametrize("column", EVENT_COLUMNS)
def test_missing_system_event_column_is_named(column):
    with pytest.raises(ValueError, match=f"System events DataFrame missing columns: \\['{column}'\\]"):
        TimeSeriesAnalyzer(events("startup", "shutdown").drop(columns=column), pd.DataFrame())


@pytest.mark.parametrize("column", COMMIT_COLUMNS)
def test_missing_commit_column_is_named(column):
    with pytest.raises(ValueError, match=f"Commits DataFrame missing columns: \\['{column}'\\]"):
        TimeSeriesAnalyzer(pd.DataFrame(), commits().drop(columns=column))


@pytest.mark.parametrize(("start", "end"), [("not a time", "2025-01-15 09:00"), ("2025-01-15 08:00", "not a time")])
def test_unparseable_time_is_rejected(start, end):
    analyzer = TimeSeriesAnalyzer(events("startup", "shutdown"), commits())

    with pytest.raises(ValueError, match="Error filtering by time range"):
        analyzer.filter_by_time_range(start, end)


def test_events_without_a_session_start_give_an_empty_frame_with_the_session_columns():
    sessions = TimeSeriesAnalyzer(events("shutdown", "logoff"), pd.DataFrame()).detect_work_sessions()

    assert sessions.empty
    assert list(sessions.columns) == SESSION_COLUMNS
