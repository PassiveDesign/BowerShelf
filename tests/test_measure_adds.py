"""Temporary (BS-9): where the time of a slow add goes. It asserts nothing about time."""

import os
import sqlite3
import time
from pathlib import Path
from statistics import median
from typing import Any
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from tests.conftest import Account, FakeClock
from tests.records import copy, record_body
from tests.test_speed import fill

ADDS = 200
COLUMNS = ("wall", "cpu", "commit", "close", "fsync")


def test_measure_adds(
    client: TestClient,
    app: FastAPI,
    account: Account,
    clock: FakeClock,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    fill(app, account, clock)
    spent = {"commit": 0.0, "close": 0.0}

    class Timed(sqlite3.Connection):
        def execute(self, sql: str, *args: Any) -> sqlite3.Cursor:
            started = time.perf_counter()
            try:
                return super().execute(sql, *args)
            finally:
                if sql == "COMMIT":
                    spent["commit"] += (time.perf_counter() - started) * 1000

        def close(self) -> None:
            started = time.perf_counter()
            super().close()
            spent["close"] += (time.perf_counter() - started) * 1000

    connect = sqlite3.connect

    def timed_connect(*args: Any, **kwargs: Any) -> Any:
        return connect(*args, factory=Timed, **kwargs)

    monkeypatch.setattr(sqlite3, "connect", timed_connect)
    taken: dict[str, list[float]] = {name: [] for name in COLUMNS}
    lines = []
    probe = os.open(tmp_path / "probe", os.O_WRONLY | os.O_CREAT | os.O_APPEND)
    try:
        for turn in range(ADDS):
            data = record_body(f"Added Later {turn}", copies=[copy(id=str(uuid4()))])
            entry = {"type": "title", "id": str(uuid4()), "data": data}
            body = {"user_id": account.user_id, "entries": [entry]}
            spent.update(commit=0.0, close=0.0)
            used = time.process_time()
            started = time.perf_counter()
            response = client.post("/api/v1/sync/additions", json=body)
            one = {"wall": (time.perf_counter() - started) * 1000}
            one["cpu"] = (time.process_time() - used) * 1000
            one.update(spent)
            assert response.json()["results"][0]["status"] == "added", response.text
            started = time.perf_counter()
            os.write(probe, bytes(4096))
            os.fsync(probe)
            one["fsync"] = (time.perf_counter() - started) * 1000
            for name in COLUMNS:
                taken[name].append(one[name])
            if one["wall"] >= 50:
                figures = " ".join(f"{name} {one[name]:.1f}" for name in COLUMNS)
                lines.append(f"MEASURE add {turn} {figures}")
    finally:
        os.close(probe)
    summary = [f"slow {sum(value >= 100 for value in taken['wall'])} of {ADDS}"]
    for name in COLUMNS:
        values = sorted(taken[name])
        summary.append(
            f"{name} median {median(values):.1f} p95 {values[int(ADDS * 0.95) - 1]:.1f}"
            f" max {values[-1]:.1f}"
        )
    with capsys.disabled():
        print()
        for line in lines:
            print(line)
        print("MEASURE summary " + "; ".join(summary))
