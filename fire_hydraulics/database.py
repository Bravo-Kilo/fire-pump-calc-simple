"""Local SQLite persistence for engines and saved calculations."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

DB_DIR = Path(__file__).resolve().parent.parent / "data"
DB_PATH = DB_DIR / "fire_hydraulics.db"


def _connect() -> sqlite3.Connection:
    DB_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    conn = _connect()
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS engines (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE
            );

            CREATE TABLE IF NOT EXISTS calculations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                engine_id INTEGER NOT NULL REFERENCES engines(id) ON DELETE CASCADE,
                created_at TEXT NOT NULL,
                label TEXT,
                hose_diameter_label TEXT,
                nozzle_label TEXT,
                coefficient REAL NOT NULL,
                hose_length_ft REAL NOT NULL,
                elevation_ft REAL NOT NULL,
                nozzle_pressure_psi REAL NOT NULL,
                flow_gpm REAL NOT NULL,
                friction_loss_psi REAL NOT NULL,
                elevation_pressure_psi REAL NOT NULL,
                pump_discharge_pressure_psi REAL NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_calculations_engine ON calculations(engine_id);

            CREATE TABLE IF NOT EXISTS user_line_presets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                category TEXT NOT NULL CHECK (category IN (
                    'diameter', 'nozzle', 'friction', 'length'
                )),
                label TEXT NOT NULL,
                num1 REAL NOT NULL,
                num2 REAL,
                created_at TEXT NOT NULL,
                UNIQUE (category, label)
            );

            CREATE INDEX IF NOT EXISTS idx_user_line_presets_cat
            ON user_line_presets(category);

            CREATE TABLE IF NOT EXISTS saved_line_setups (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                engine_id INTEGER NOT NULL REFERENCES engines(id) ON DELETE CASCADE,
                setup_name TEXT NOT NULL,
                hose_diameter_label TEXT,
                diameter_inches REAL,
                nozzle_label TEXT NOT NULL,
                nozzle_pressure_psi REAL NOT NULL,
                flow_gpm REAL NOT NULL,
                coefficient REAL NOT NULL,
                hose_length_ft REAL NOT NULL,
                elevation_ft REAL NOT NULL,
                updated_at TEXT NOT NULL,
                UNIQUE (engine_id, setup_name)
            );

            CREATE INDEX IF NOT EXISTS idx_saved_line_setups_engine
            ON saved_line_setups(engine_id);
            """
        )
        conn.commit()
    finally:
        conn.close()


@dataclass
class Engine:
    id: int
    name: str


def list_engines() -> list[Engine]:
    conn = _connect()
    try:
        rows = conn.execute(
            "SELECT id, name FROM engines ORDER BY name COLLATE NOCASE"
        ).fetchall()
        return [Engine(id=r["id"], name=r["name"]) for r in rows]
    finally:
        conn.close()


def add_engine(name: str) -> Engine:
    name = name.strip()
    if not name:
        raise ValueError("Engine name is required.")
    conn = _connect()
    try:
        cur = conn.execute("INSERT INTO engines (name) VALUES (?)", (name,))
        conn.commit()
        eid = int(cur.lastrowid)
        return Engine(id=eid, name=name)
    finally:
        conn.close()


def save_calculation(
    *,
    engine_id: int,
    label: str | None,
    hose_diameter_label: str | None,
    nozzle_label: str | None,
    coefficient: float,
    hose_length_ft: float,
    elevation_ft: float,
    nozzle_pressure_psi: float,
    flow_gpm: float,
    friction_loss_psi: float,
    elevation_pressure_psi: float,
    pump_discharge_pressure_psi: float,
) -> int:
    created = datetime.now(timezone.utc).isoformat()
    conn = _connect()
    try:
        cur = conn.execute(
            """
            INSERT INTO calculations (
                engine_id, created_at, label,
                hose_diameter_label, nozzle_label,
                coefficient, hose_length_ft, elevation_ft,
                nozzle_pressure_psi, flow_gpm,
                friction_loss_psi, elevation_pressure_psi, pump_discharge_pressure_psi
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                engine_id,
                created,
                label,
                hose_diameter_label,
                nozzle_label,
                coefficient,
                hose_length_ft,
                elevation_ft,
                nozzle_pressure_psi,
                flow_gpm,
                friction_loss_psi,
                elevation_pressure_psi,
                pump_discharge_pressure_psi,
            ),
        )
        conn.commit()
        return int(cur.lastrowid)
    finally:
        conn.close()


def recent_calculations(limit: int = 20) -> list[sqlite3.Row]:
    conn = _connect()
    try:
        return conn.execute(
            """
            SELECT c.*, e.name AS engine_name
            FROM calculations c
            JOIN engines e ON e.id = c.engine_id
            ORDER BY c.id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    finally:
        conn.close()


# —— User-saved line presets (dropdown items) ——

CAT_DIAMETER = "diameter"
CAT_NOZZLE = "nozzle"
CAT_FRICTION = "friction"
CAT_LENGTH = "length"


@dataclass
class UserLinePreset:
    id: int
    category: str
    label: str
    num1: float
    num2: float | None


def list_user_line_presets(category: str) -> list[UserLinePreset]:
    conn = _connect()
    try:
        rows = conn.execute(
            """
            SELECT id, category, label, num1, num2
            FROM user_line_presets
            WHERE category = ?
            ORDER BY label COLLATE NOCASE
            """,
            (category,),
        ).fetchall()
        return [
            UserLinePreset(
                id=r["id"],
                category=r["category"],
                label=r["label"],
                num1=r["num1"],
                num2=r["num2"],
            )
            for r in rows
        ]
    finally:
        conn.close()


def get_user_line_preset(preset_id: int) -> UserLinePreset | None:
    conn = _connect()
    try:
        r = conn.execute(
            """
            SELECT id, category, label, num1, num2
            FROM user_line_presets WHERE id = ?
            """,
            (preset_id,),
        ).fetchone()
        if r is None:
            return None
        return UserLinePreset(
            id=r["id"],
            category=r["category"],
            label=r["label"],
            num1=r["num1"],
            num2=r["num2"],
        )
    finally:
        conn.close()


def add_user_line_preset(
    *,
    category: str,
    label: str,
    num1: float,
    num2: float | None = None,
) -> UserLinePreset:
    label = label.strip()
    if not label:
        raise ValueError("Preset name is required.")
    created = datetime.now(timezone.utc).isoformat()
    conn = _connect()
    try:
        cur = conn.execute(
            """
            INSERT INTO user_line_presets (category, label, num1, num2, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (category, label, num1, num2, created),
        )
        conn.commit()
        pid = int(cur.lastrowid)
        return UserLinePreset(
            id=pid, category=category, label=label, num1=num1, num2=num2
        )
    finally:
        conn.close()


def list_saved_line_setups() -> list[sqlite3.Row]:
    conn = _connect()
    try:
        return conn.execute(
            """
            SELECT s.*, e.name AS engine_name
            FROM saved_line_setups s
            JOIN engines e ON e.id = s.engine_id
            ORDER BY e.name COLLATE NOCASE, s.setup_name COLLATE NOCASE
            """
        ).fetchall()
    finally:
        conn.close()


def get_saved_line_setup(setup_id: int) -> sqlite3.Row | None:
    conn = _connect()
    try:
        return conn.execute(
            """
            SELECT s.*, e.name AS engine_name
            FROM saved_line_setups s
            JOIN engines e ON e.id = s.engine_id
            WHERE s.id = ?
            """,
            (setup_id,),
        ).fetchone()
    finally:
        conn.close()


def upsert_saved_line_setup(
    *,
    engine_id: int,
    setup_name: str,
    hose_diameter_label: str | None,
    diameter_inches: float | None,
    nozzle_label: str,
    nozzle_pressure_psi: float,
    flow_gpm: float,
    coefficient: float,
    hose_length_ft: float,
    elevation_ft: float,
) -> int:
    setup_name = setup_name.strip()
    if not setup_name:
        raise ValueError("Setup name is required.")
    updated = datetime.now(timezone.utc).isoformat()
    conn = _connect()
    try:
        conn.execute(
            """
            INSERT INTO saved_line_setups (
                engine_id, setup_name, hose_diameter_label, diameter_inches,
                nozzle_label, nozzle_pressure_psi, flow_gpm,
                coefficient, hose_length_ft, elevation_ft, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(engine_id, setup_name) DO UPDATE SET
                hose_diameter_label = excluded.hose_diameter_label,
                diameter_inches = excluded.diameter_inches,
                nozzle_label = excluded.nozzle_label,
                nozzle_pressure_psi = excluded.nozzle_pressure_psi,
                flow_gpm = excluded.flow_gpm,
                coefficient = excluded.coefficient,
                hose_length_ft = excluded.hose_length_ft,
                elevation_ft = excluded.elevation_ft,
                updated_at = excluded.updated_at
            """,
            (
                engine_id,
                setup_name,
                hose_diameter_label,
                diameter_inches,
                nozzle_label,
                nozzle_pressure_psi,
                flow_gpm,
                coefficient,
                hose_length_ft,
                elevation_ft,
                updated,
            ),
        )
        conn.commit()
        r = conn.execute(
            "SELECT id FROM saved_line_setups WHERE engine_id = ? AND setup_name = ?",
            (engine_id, setup_name),
        ).fetchone()
        if r is None:
            raise RuntimeError("Saved setup row not found after upsert.")
        return int(r["id"])
    finally:
        conn.close()
