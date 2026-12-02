"""Heartbeat tests with a fake driver and an injectable fake clock."""

from datetime import datetime, timedelta, timezone

import pytest

from app.services.indexing_service import maybe_write_heartbeat, run_reconciliation_cycle

START = datetime(2024, 4, 1, 10, 0, tzinfo=timezone.utc)
MERGE_CYPHER = 'MERGE (h:SystemHeartbeat {id: "system"}) SET h.last_seen = datetime()'


class FakeRecord(dict):
    """Dict record with a Neo4j-like data method."""

    def data(self):
        """Return the record as a dict."""
        return dict(self)


class FakeSession:
    """Fake Neo4j session delegating to its driver."""

    def __init__(self, driver):
        """Store the owning fake driver."""
        self.driver = driver

    def __enter__(self):
        """Enter the fake session context."""
        return self

    def __exit__(self, *exc):
        """Exit the fake session context."""
        return False

    def run(self, cypher, **parameters):
        """Delegate to the fake driver handler."""
        return self.driver.handle(cypher, parameters)


class FakeClock:
    """Injectable clock whose current time tests advance explicitly."""

    def __init__(self, now):
        """Start the clock at the given time."""
        self.now = now

    def __call__(self):
        """Return the current fake time."""
        return self.now

    def advance(self, delta):
        """Move the clock forward by the given delta."""
        self.now += delta


class FakeDriver:
    """Fake Neo4j driver storing only the singleton heartbeat."""

    def __init__(self, clock):
        """Initialise heartbeat state tied to the fake server clock."""
        self.clock = clock
        self.calls = []
        self.last_seen = None
        self.fail_write = False
        self.write_attempts = 0

    def session(self):
        """Return a fake session."""
        return FakeSession(self)

    def close(self):
        """Close the fake driver."""

    def handle(self, cypher, parameters):
        """Answer heartbeat Cypher and return no PENDING records."""
        self.calls.append(cypher)
        if "MERGE (h:SystemHeartbeat" in cypher:
            self.write_attempts += 1
            if self.fail_write:
                raise RuntimeError("neo4j down")
            self.last_seen = self.clock()
            return []
        if "SystemHeartbeat" in cypher:
            return [FakeRecord(last_seen=self.last_seen)] if self.last_seen is not None else []
        return []


class FakeVectorStore:
    """Fake Pinecone store that only records calls."""

    available = True

    def __init__(self):
        """Initialise call records."""
        self.embed_calls = []
        self.upsert_calls = []

    def verify_index(self):
        """Report the fake index as available."""
        return True

    def embed(self, text, input_type="passage"):
        """Record the text and return a deterministic vector."""
        self.embed_calls.append(text)
        return [0.1] * 1024

    def upsert(self, vector_id, vector, metadata):
        """Record the upsert."""
        self.upsert_calls.append((vector_id, metadata))

    def query(self, vector, top_k, filter=None):
        """Return no matches."""
        return []


def cycle(driver, clock):
    """Run one reconciliation cycle at the clock's current time."""
    return run_reconciliation_cycle(driver, FakeVectorStore(), now_factory=clock)


def test_heartbeat_written_when_absent_and_uses_singleton_merge():
    """No stored heartbeat means the first cycle writes the singleton node."""
    clock = FakeClock(START)
    driver = FakeDriver(clock)
    assert cycle(driver, clock)["heartbeat_written"] is True
    assert driver.last_seen == START and driver.write_attempts == 1
    assert MERGE_CYPHER in driver.calls


def test_heartbeat_not_written_on_intervening_ten_minute_runs():
    """A fresh heartbeat suppresses writes on the following 10-minute runs."""
    clock = FakeClock(START)
    driver = FakeDriver(clock)
    driver.last_seen = START - timedelta(hours=1)
    for _ in range(3):
        assert cycle(driver, clock)["heartbeat_written"] is False
        clock.advance(timedelta(minutes=10))
    assert driver.write_attempts == 0


def test_heartbeat_written_when_older_than_24_hours():
    """A heartbeat older than 24 hours is rewritten on the next cycle."""
    clock = FakeClock(START)
    driver = FakeDriver(clock)
    driver.last_seen = START - timedelta(hours=24, seconds=1)
    assert cycle(driver, clock)["heartbeat_written"] is True
    assert driver.last_seen == START


def test_heartbeat_daily_cadence_after_write():
    """After a write, only the run past 24 hours writes again."""
    clock = FakeClock(START)
    driver = FakeDriver(clock)
    assert cycle(driver, clock)["heartbeat_written"] is True
    for _ in range(144):
        clock.advance(timedelta(minutes=10))
        assert cycle(driver, clock)["heartbeat_written"] is False
    clock.advance(timedelta(minutes=10))
    assert cycle(driver, clock)["heartbeat_written"] is True
    assert driver.write_attempts == 2


def test_failed_write_retried_ten_minutes_later_not_next_day():
    """A failed heartbeat write is retried on the next 10-minute cycle."""
    clock = FakeClock(START)
    driver = FakeDriver(clock)
    driver.last_seen = START - timedelta(hours=25)
    driver.fail_write = True
    assert cycle(driver, clock)["heartbeat_written"] is False
    assert driver.write_attempts == 1 and driver.last_seen == START - timedelta(hours=25)
    driver.fail_write = False
    clock.advance(timedelta(minutes=10))
    assert cycle(driver, clock)["heartbeat_written"] is True
    assert driver.write_attempts == 2 and driver.last_seen == clock()


def test_maybe_write_heartbeat_raises_on_failed_write():
    """The direct heartbeat check propagates a write failure to its caller."""
    clock = FakeClock(START)
    driver = FakeDriver(clock)
    driver.fail_write = True
    with pytest.raises(RuntimeError, match="neo4j down"):
        maybe_write_heartbeat(driver, now_factory=clock)
