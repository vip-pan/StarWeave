"""Run with uv run --locked pytest -q. Only a disposable loopback database is used."""
import os
import secrets
import subprocess
import sys
import time
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.types import Command

from flow import build_graph


def docker(*args):
    return subprocess.check_output(["docker", *args], text=True, timeout=120).strip()


@pytest.fixture(scope="module")
def database():
    password = secrets.token_hex(16)
    container = docker(
        "run", "--rm", "-d", "-p", "127.0.0.1::5432",
        "--tmpfs", "/var/lib/postgresql/data",
        "-e", f"POSTGRES_PASSWORD={password}", "postgres:16-alpine",
    )
    try:
        port = docker("port", container, "5432/tcp").split(":")[-1]
        dsn = f"postgresql://postgres:{password}@127.0.0.1:{port}/postgres"
        for attempt in range(60):
            try:
                conn = psycopg.connect(dsn, autocommit=True, connect_timeout=2)
                break
            except psycopg.OperationalError:
                if attempt == 59:
                    raise
                time.sleep(0.5)
        with conn:
            with PostgresSaver.from_conn_string(dsn) as saver:
                saver.setup()
            conn.execute("CREATE TABLE claims (operation text PRIMARY KEY)")
            # No uniqueness on the fake service. A duplicate call must be visible.
            conn.execute("CREATE TABLE fake_calls (operation text)")
            conn.execute("CREATE TABLE fake_receipts (operation text)")
            yield dsn, conn
    finally:
        docker("stop", "-t", "2", container)


def worker(dsn, key, action, fault):
    with psycopg.connect(dsn, autocommit=True) as db, PostgresSaver.from_conn_string(dsn) as saver:
        def submit(operation):
            db.execute("INSERT INTO fake_calls VALUES (%s)", (operation,))
            if fault != "unknown":
                db.execute("INSERT INTO fake_receipts VALUES (%s)", (operation,))
            if fault == "crash":
                os._exit(73)  # Child process dies before the graph can checkpoint.
            if fault in ("timeout", "unknown"):
                raise TimeoutError("simulated missing response")

        app = build_graph(db, saver, submit)
        config = {"configurable": {"thread_id": key}}
        payload = {
            "start": {"operation": key},
            "deny": Command(resume=False),
            "approve": Command(resume=True),
            "retry": None,
        }[action]
        try:
            result = app.invoke(payload, config, durability="sync")
        except TimeoutError as exc:
            if str(exc) != "simulated missing response":
                raise
            print("timeout")
            return
        print("waiting" if result.get("__interrupt__") else result["status"])


@pytest.mark.parametrize("action,fault,final,calls,receipts", [
    ("deny", "none", "denied", 0, 0),
    ("approve", "none", "confirmed", 1, 1),
    ("approve", "crash", "confirmed", 1, 1),
    ("approve", "timeout", "confirmed", 1, 1),
    ("approve", "unknown", "manual_review", 1, 0),
])
def test_recovery(database, action, fault, final, calls, receipts):
    dsn, db = database
    key = uuid4().hex

    def run(step):
        process = subprocess.run(
            [sys.executable, str(Path(__file__).resolve()), key, step, fault],
            env={**os.environ, "SPIKE_DB": dsn, "LANGSMITH_TRACING": "false",
                 "LANGCHAIN_TRACING_V2": "false"},
            capture_output=True, text=True, timeout=45,
        )
        if step == "approve" and fault == "crash":
            assert process.returncode == 73
            return "crashed"
        assert process.returncode == 0, process.stderr
        return process.stdout.strip()

    def counts():
        return db.execute(
            "SELECT (SELECT count(*) FROM fake_calls WHERE operation=%s),"
            "(SELECT count(*) FROM fake_receipts WHERE operation=%s)", (key, key)
        ).fetchone()

    assert run("start") == "waiting"
    assert counts() == (0, 0)
    status = run(action)
    if fault != "none":
        assert status == ("crashed" if fault == "crash" else "timeout")
        status = run("retry")
    assert status == final
    assert counts() == (calls, receipts)


if __name__ == "__main__":
    worker(os.environ["SPIKE_DB"], *sys.argv[1:])
