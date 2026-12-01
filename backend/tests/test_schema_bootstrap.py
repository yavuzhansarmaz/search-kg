"""Schema bootstrap, driver-config, retry, and repository tests."""

import os
from types import SimpleNamespace

import pytest
from neo4j import GraphDatabase
from neo4j.exceptions import SessionExpired

from app.repositories import client_repo, document_repo
from app.repositories.driver import create_driver, execute
from app.repositories.schema import STATEMENTS, bootstrap_schema

EXPECTED_STATEMENTS = (
    "CREATE CONSTRAINT client_id_unique IF NOT EXISTS FOR (c:Client) REQUIRE c.id IS UNIQUE",
    "CREATE CONSTRAINT client_email_unique IF NOT EXISTS FOR (c:Client) REQUIRE c.email IS UNIQUE",
    "CREATE CONSTRAINT document_id_unique IF NOT EXISTS FOR (d:Document) REQUIRE d.id IS UNIQUE",
    "CREATE INDEX document_sha256_index IF NOT EXISTS FOR (d:Document) ON (d.sha256)",
)


class FakeRecord(dict):
    """Dict record with a Neo4j-like data method."""

    def data(self):
        """Return the record as a dict."""
        return dict(self)


class FakeSession:
    """Fake Neo4j session delegating to its driver handler."""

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
        """Record the call and delegate to the driver handler."""
        self.driver.calls.append((cypher, parameters))
        return self.driver.handler(cypher, parameters, len(self.driver.calls))


class FakeDriver:
    """Fake Neo4j driver with a configurable run handler."""

    def __init__(self, handler=None):
        """Store the handler and the recorded calls."""
        self.handler = handler or (lambda cypher, parameters, call_no: [])
        self.calls = []

    def session(self):
        """Return a fake session."""
        return FakeSession(self)


def test_bootstrap_issues_exact_statements() -> None:
    """Bootstrap issues exactly the four expected idempotent statements."""
    driver = FakeDriver()
    bootstrap_schema(driver)
    assert tuple(cypher for cypher, _ in driver.calls) == EXPECTED_STATEMENTS
    assert STATEMENTS == EXPECTED_STATEMENTS


def test_bootstrap_second_run_is_noop_and_never_unsafe() -> None:
    """A second bootstrap run repeats only IF NOT EXISTS statements without error."""
    driver = FakeDriver()
    bootstrap_schema(driver)
    bootstrap_schema(driver)
    assert len(driver.calls) == 8
    joined = " ".join(cypher for cypher, _ in driver.calls).upper()
    assert "VECTOR" not in joined
    assert all("IF NOT EXISTS" in cypher for cypher, _ in driver.calls)
    sha = [cypher for cypher, _ in driver.calls if "sha256" in cypher]
    assert sha and all(cypher.startswith("CREATE INDEX") and "UNIQUE" not in cypher.upper() for cypher in sha)


def test_driver_factory_receives_plan_connection_settings() -> None:
    """The factory receives max_connection_lifetime=3000 and liveness_check_timeout=300."""
    captured = {}

    def fake_factory(uri, auth=None, **config):
        """Capture factory arguments and return a sentinel."""
        captured.update({"uri": uri, "auth": auth, **config})
        return "driver"

    settings = SimpleNamespace(neo4j_uri="bolt://localhost:7687", neo4j_username="neo4j", neo4j_password="placeholder")
    assert create_driver(settings, driver_factory=fake_factory) == "driver"
    assert captured["max_connection_lifetime"] == 3000
    assert captured["liveness_check_timeout"] == 300
    assert captured["keep_alive"] is True
    assert captured["auth"] == ("neo4j", "placeholder")


def test_execute_retries_transient_session_expired_once() -> None:
    """One SessionExpired failure is retried and then succeeds."""
    def handler(cypher, parameters, call_no):
        """Fail transiently on the first call only."""
        if call_no == 1:
            raise SessionExpired("session expired")
        return [FakeRecord(value=1)]

    driver = FakeDriver(handler)
    assert execute(driver, "RETURN 1 AS value") == [{"value": 1}]
    assert len(driver.calls) == 2


def test_execute_gives_up_after_one_retry() -> None:
    """A second transient failure propagates after exactly two attempts."""
    def handler(cypher, parameters, call_no):
        """Always fail transiently."""
        raise SessionExpired("session expired")

    driver = FakeDriver(handler)
    with pytest.raises(SessionExpired):
        execute(driver, "RETURN 1 AS value")
    assert len(driver.calls) == 2


def test_execute_does_not_retry_non_transient_errors() -> None:
    """Non-transient failures are not retried."""
    def handler(cypher, parameters, call_no):
        """Always fail non-transiently."""
        raise RuntimeError("boom")

    driver = FakeDriver(handler)
    with pytest.raises(RuntimeError):
        execute(driver, "RETURN 1 AS value")
    assert len(driver.calls) == 1


def test_client_repo_uses_parameters_not_interpolation() -> None:
    """Client create passes fields as parameters and returns the node dict."""
    stored = {"id": "c1", "first_name": "John", "last_name": "Doe", "email": "john@example.com", "description": "", "social_links": [], "vector_status": "PENDING"}
    driver = FakeDriver(lambda cypher, parameters, call_no: [FakeRecord(c=stored)])
    result = client_repo.create_client(driver, client_id="c1", first_name="John", last_name="Doe", email="john@example.com")
    cypher, parameters = driver.calls[0]
    assert result == stored
    assert parameters["email"] == "john@example.com"
    assert "john@example.com" not in cypher
    assert "$email" in cypher


def test_document_repo_sha_lookup_is_per_client_and_parameterised() -> None:
    """Document SHA lookup filters by client_id and sha256 parameters."""
    stored = {"id": "d1", "client_id": "c1", "sha256": "abc"}
    driver = FakeDriver(lambda cypher, parameters, call_no: [FakeRecord(d=stored)])
    result = document_repo.get_document_by_sha256(driver, "c1", "abc")
    cypher, parameters = driver.calls[0]
    assert result == stored
    assert parameters == {"client_id": "c1", "sha256": "abc"}
    assert "abc" not in cypher


def test_integration_bootstrap_against_local_neo4j() -> None:
    """Bootstrap twice against a real local Neo4j when one is reachable."""
    uri = os.environ.get("NEO4J_URI", "bolt://localhost:7687")
    auth = (os.environ.get("NEO4J_USERNAME", "neo4j"), os.environ.get("NEO4J_PASSWORD", "password"))
    driver = GraphDatabase.driver(uri, auth=auth, connection_timeout=3)
    try:
        driver.verify_connectivity()
    except Exception as exc:
        driver.close()
        pytest.skip(f"local Neo4j unavailable: {exc}")
    try:
        bootstrap_schema(driver)
        bootstrap_schema(driver)
        with driver.session() as session:
            indexes = [record.data() for record in session.run("SHOW INDEXES")]
            constraints = [record.data() for record in session.run("SHOW CONSTRAINTS")]
        sha_indexes = [row for row in indexes if "sha256" in str(row.get("properties"))]
        assert sha_indexes and sha_indexes[0].get("type") != "VECTOR"
        assert not any(row.get("type") == "VECTOR" for row in indexes)
        assert any("email" in str(row.get("properties")) for row in constraints)
    finally:
        driver.close()
