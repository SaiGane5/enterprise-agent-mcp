"""Materialise the committed JSON seed data into the SQLite databases the tools read."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from enterprise_agent.config import SEED_DIR


def _load(name: str, seed_dir: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = json.loads((seed_dir / name).read_text())
    return rows


def build_databases(data_dir: Path, seed_dir: Path = SEED_DIR) -> None:
    """(Re)create tickets.db, directory.db and status.db under ``data_dir``."""
    data_dir.mkdir(parents=True, exist_ok=True)
    for db in ("tickets.db", "directory.db", "status.db"):
        (data_dir / db).unlink(missing_ok=True)

    with sqlite3.connect(data_dir / "tickets.db") as con:
        con.execute(
            "CREATE TABLE tickets (ticket_id TEXT PRIMARY KEY, requester_id TEXT, subject TEXT,"
            " body TEXT, status TEXT, created_at TEXT, channel TEXT)"
        )
        con.execute(
            "CREATE TABLE escalations (escalation_id TEXT PRIMARY KEY, ticket_id TEXT UNIQUE,"
            " team TEXT, priority TEXT, reason TEXT)"
        )
        con.executemany(
            "INSERT INTO tickets VALUES (:ticket_id, :requester_id, :subject, :body, :status,"
            " :created_at, :channel)",
            _load("tickets.json", seed_dir),
        )

    with sqlite3.connect(data_dir / "directory.db") as con:
        con.execute(
            "CREATE TABLE employees (employee_id TEXT PRIMARY KEY, name TEXT, username TEXT,"
            " department TEXT, site TEXT, title TEXT, manager_id TEXT, vip INTEGER, status TEXT)"
        )
        con.execute(
            "CREATE TABLE assets (asset_tag TEXT PRIMARY KEY, type TEXT, model TEXT,"
            " assigned_to TEXT, purchase_date TEXT, warranty_end TEXT)"
        )
        con.executemany(
            "INSERT INTO employees VALUES (:employee_id, :name, :username, :department, :site,"
            " :title, :manager_id, :vip, :status)",
            _load("employees.json", seed_dir),
        )
        con.executemany(
            "INSERT INTO assets VALUES (:asset_tag, :type, :model, :assigned_to, :purchase_date,"
            " :warranty_end)",
            _load("assets.json", seed_dir),
        )

    with sqlite3.connect(data_dir / "status.db") as con:
        con.execute(
            "CREATE TABLE service_status (service TEXT, site TEXT, status TEXT, incident_id TEXT,"
            " summary TEXT, since TEXT)"
        )
        con.executemany(
            "INSERT INTO service_status VALUES (:service, :site, :status, :incident_id, :summary,"
            " :since)",
            _load("service_status.json", seed_dir),
        )


if __name__ == "__main__":
    from enterprise_agent.config import Settings

    s = Settings.from_env()
    build_databases(s.data_dir)
    print(f"built databases in {s.data_dir}")
