from fastapi import FastAPI, HTTPException, Query
from typing import Optional
import sqlite3

from database import get_connection, init_db, ensure_default_thresholds
from models import (
    RoomCreate,
    DeviceCreate,
    DeviceUpdate,
    ThresholdCreate,
    ThresholdUpdate,
    AlertClear,
    UserRegister,
    UserLogin,
)
from auth import register_user, login_user
import simulator

app = FastAPI(title="IoT Air Quality API")


@app.on_event("startup")
def startup():
    init_db()
    simulator.start()


# ---------------------------------------------------------------------------
# Auth
# ---------------------------------------------------------------------------

@app.post("/auth/register", status_code=201)
def api_register(body: UserRegister):
    try:
        user = register_user(body.username, body.password)
        return user
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e))


@app.post("/auth/login")
def api_login(body: UserLogin):
    try:
        user = login_user(body.username, body.password)
        return user
    except ValueError as e:
        raise HTTPException(status_code=401, detail=str(e))


# ---------------------------------------------------------------------------
# Rooms
# ---------------------------------------------------------------------------

@app.get("/rooms")
def get_rooms():
    conn = get_connection()
    try:
        rows = conn.execute("SELECT * FROM rooms").fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


@app.post("/rooms", status_code=201)
def create_room(body: RoomCreate):
    conn = get_connection()
    try:
        cur = conn.execute(
            "INSERT INTO rooms (room_name) VALUES (?)", (body.room_name,)
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM rooms WHERE room_id = ?", (cur.lastrowid,)
        ).fetchone()
        ensure_default_thresholds(conn)
        return dict(row)
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Devices
# ---------------------------------------------------------------------------

@app.get("/devices")
def get_devices():
    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT d.device_id, d.device_name, d.room_id, r.room_name
            FROM devices d
            JOIN rooms r ON d.room_id = r.room_id
            ORDER BY d.device_id
            """
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


@app.post("/devices", status_code=201)
def create_device(body: DeviceCreate):
    conn = get_connection()
    try:
        _require_room(conn, body.room_id)
        cur = conn.execute(
            "INSERT INTO devices (device_name, room_id) VALUES (?, ?)",
            (body.device_name, body.room_id),
        )
        conn.commit()
        return _fetch_device(conn, cur.lastrowid)
    finally:
        conn.close()


@app.put("/devices/{device_id}")
def update_device(device_id: int, body: DeviceUpdate):
    conn = get_connection()
    try:
        _require_device(conn, device_id)
        _require_room(conn, body.room_id)
        conn.execute(
            "UPDATE devices SET device_name = ?, room_id = ? WHERE device_id = ?",
            (body.device_name, body.room_id, device_id),
        )
        conn.commit()
        return _fetch_device(conn, device_id)
    finally:
        conn.close()


@app.delete("/devices/{device_id}", status_code=204)
def delete_device(device_id: int):
    conn = get_connection()
    try:
        _require_device(conn, device_id)
        # Get the room_id before deleting the device
        device_row = conn.execute("SELECT room_id FROM devices WHERE device_id = ?", (device_id,)).fetchone()
        room_id = device_row["room_id"] if device_row else None

        # Delete dependent alerts and sensor readings to prevent foreign key errors
        conn.execute("DELETE FROM alerts WHERE device_id = ?", (device_id,))
        conn.execute("DELETE FROM sensor_readings WHERE device_id = ?", (device_id,))
        conn.execute("DELETE FROM devices WHERE device_id = ?", (device_id,))

        if room_id:
            # Check if any other devices remain in this room
            remaining = conn.execute("SELECT COUNT(*) FROM devices WHERE room_id = ?", (room_id,)).fetchone()[0]
            if remaining == 0:
                # No more devices in this room, automatically delete its thresholds and the room itself
                conn.execute("DELETE FROM thresholds WHERE room_id = ?", (room_id,))
                conn.execute("DELETE FROM rooms WHERE room_id = ?", (room_id,))

        conn.commit()
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Pollutants
# ---------------------------------------------------------------------------

@app.get("/pollutants")
def get_pollutants():
    conn = get_connection()
    try:
        rows = conn.execute("SELECT * FROM pollutants").fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Thresholds
# ---------------------------------------------------------------------------

@app.get("/thresholds")
def get_thresholds():
    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT t.threshold_id, t.room_id, r.room_name,
                   t.pollutant_id, p.name AS pollutant_name, p.unit,
                   t.min_value, t.max_value, t.alert_level
            FROM thresholds t
            JOIN rooms r      ON t.room_id      = r.room_id
            JOIN pollutants p ON t.pollutant_id = p.pollutant_id
            ORDER BY
                CASE r.room_name
                    WHEN 'Living Room' THEN 1
                    WHEN 'Office' THEN 2
                    WHEN 'Kitchen' THEN 3
                    WHEN 'Bedroom' THEN 4
                    ELSE 99
                END,
                r.room_name,
                p.name,
                CASE t.alert_level WHEN 'warning' THEN 1 ELSE 2 END
            """
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


@app.post("/thresholds", status_code=201)
def create_threshold(body: ThresholdCreate):
    conn = get_connection()
    try:
        _require_room(conn, body.room_id)
        _require_pollutant(conn, body.pollutant_id)
        cur = conn.execute(
            """
            INSERT INTO thresholds (room_id, pollutant_id, min_value, max_value, alert_level)
            VALUES (?, ?, ?, ?, ?)
            """,
            (body.room_id, body.pollutant_id, body.min_value, body.max_value, body.alert_level),
        )
        conn.commit()
        return _fetch_threshold(conn, cur.lastrowid)
    except sqlite3.IntegrityError:
        raise HTTPException(
            status_code=409,
            detail="A threshold for this room, pollutant, and alert level already exists.",
        )
    finally:
        conn.close()


@app.put("/thresholds/{threshold_id}")
def update_threshold(threshold_id: int, body: ThresholdUpdate):
    conn = get_connection()
    try:
        _require_threshold(conn, threshold_id)
        try:
            conn.execute(
                """
                UPDATE thresholds
                SET min_value = ?, max_value = ?, alert_level = ?
                WHERE threshold_id = ?
                """,
                (body.min_value, body.max_value, body.alert_level, threshold_id),
            )
        except sqlite3.IntegrityError:
            raise HTTPException(
                status_code=409,
                detail="A threshold for this room, pollutant, and alert level already exists.",
            )
        conn.commit()
        return _fetch_threshold(conn, threshold_id)
    finally:
        conn.close()


@app.delete("/thresholds/{threshold_id}", status_code=204)
def delete_threshold(threshold_id: int):
    conn = get_connection()
    try:
        _require_threshold(conn, threshold_id)
        conn.execute("DELETE FROM thresholds WHERE threshold_id = ?", (threshold_id,))
        conn.commit()
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Sensor Readings
# ---------------------------------------------------------------------------

@app.get("/sensor_readings")
def get_sensor_readings(
    limit: int = Query(10, ge=1, le=200),
    offset: int = Query(0, ge=0),
    search: Optional[str] = None,
    sort_by: str = Query("timestamp", pattern="^(timestamp|value|device_name)$"),
    order: str = Query("desc", pattern="^(asc|desc)$"),
):
    conn = get_connection()
    try:
        base_query = """
            FROM sensor_readings sr
            JOIN devices d     ON sr.device_id    = d.device_id
            JOIN rooms r       ON d.room_id        = r.room_id
            JOIN pollutants p  ON sr.pollutant_id  = p.pollutant_id
        """
        params: list = []
        where = ""
        if search:
            where = "WHERE d.device_name LIKE ? OR p.name LIKE ?"
            params = [f"%{search}%", f"%{search}%"]

        count_row = conn.execute(
            f"SELECT COUNT(*) {base_query} {where}", params
        ).fetchone()
        total = count_row[0]

        sort_col = {
            "timestamp": "sr.timestamp",
            "value": "sr.value",
            "device_name": "d.device_name",
        }.get(sort_by, "sr.timestamp")

        rows = conn.execute(
            f"""
            SELECT sr.reading_id, sr.device_id, d.device_name,
                   r.room_name,
                   sr.pollutant_id, p.name AS pollutant_name, p.unit,
                   sr.value, sr.timestamp
            {base_query}
            {where}
            ORDER BY {sort_col} {order.upper()}
            LIMIT ? OFFSET ?
            """,
            params + [limit, offset],
        ).fetchall()

        return {
            "total": total,
            "limit": limit,
            "offset": offset,
            "items": [dict(r) for r in rows],
        }
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Alerts
# ---------------------------------------------------------------------------

@app.get("/alerts")
def get_alerts():
    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT a.alert_id, a.device_id, d.device_name,
                   r.room_id, r.room_name,
                   a.pollutant_id, p.name AS pollutant_name,
                   a.value, a.alert_level, a.triggered_at, a.cleared_at, a.cleared_by
            FROM alerts a
            JOIN devices d     ON a.device_id    = d.device_id
            JOIN rooms r       ON d.room_id       = r.room_id
            JOIN pollutants p  ON a.pollutant_id  = p.pollutant_id
            WHERE a.cleared_at IS NULL
            ORDER BY a.triggered_at DESC
            """
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


@app.put("/alerts/{alert_id}")
def clear_alert(alert_id: int, body: AlertClear):
    conn = get_connection()
    try:
        alert = conn.execute(
            "SELECT * FROM alerts WHERE alert_id = ?", (alert_id,)
        ).fetchone()
        if alert is None:
            raise HTTPException(status_code=404, detail="Alert not found.")
        if alert["cleared_at"] is not None:
            raise HTTPException(status_code=409, detail="Alert is already cleared.")
        conn.execute(
            """
            UPDATE alerts
            SET cleared_at = CURRENT_TIMESTAMP, cleared_by = ?
            WHERE alert_id = ?
            """,
            (body.cleared_by, alert_id),
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM alerts WHERE alert_id = ?", (alert_id,)
        ).fetchone()
        return dict(row)
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Dashboard
# ---------------------------------------------------------------------------

@app.get("/dashboard")
def get_dashboard():
    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT r.room_name, d.device_name,
                   p.name AS pollutant_name, p.unit,
                   sr.value, sr.timestamp
            FROM sensor_readings sr
            JOIN devices d    ON sr.device_id    = d.device_id
            JOIN rooms r      ON d.room_id        = r.room_id
            JOIN pollutants p ON sr.pollutant_id  = p.pollutant_id
            WHERE sr.reading_id IN (
                SELECT MAX(reading_id)
                FROM sensor_readings
                GROUP BY device_id, pollutant_id
            )
            ORDER BY r.room_name, p.name
            """
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Simulator status (used by admin UI panel)
# ---------------------------------------------------------------------------

@app.get("/simulator/status")
def simulator_status():
    return {
        "running": simulator.state["running"],
        "total_readings": simulator.state["total_readings"],
        "last_reading_at": simulator.state["last_reading_at"],
    }


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _require_room(conn, room_id: int):
    if conn.execute("SELECT 1 FROM rooms WHERE room_id = ?", (room_id,)).fetchone() is None:
        raise HTTPException(status_code=404, detail=f"Room {room_id} not found.")


def _require_device(conn, device_id: int):
    if conn.execute("SELECT 1 FROM devices WHERE device_id = ?", (device_id,)).fetchone() is None:
        raise HTTPException(status_code=404, detail=f"Device {device_id} not found.")


def _require_pollutant(conn, pollutant_id: int):
    if conn.execute("SELECT 1 FROM pollutants WHERE pollutant_id = ?", (pollutant_id,)).fetchone() is None:
        raise HTTPException(status_code=404, detail=f"Pollutant {pollutant_id} not found.")


def _require_threshold(conn, threshold_id: int):
    if conn.execute("SELECT 1 FROM thresholds WHERE threshold_id = ?", (threshold_id,)).fetchone() is None:
        raise HTTPException(status_code=404, detail=f"Threshold {threshold_id} not found.")


def _fetch_device(conn, device_id: int) -> dict:
    row = conn.execute(
        """
        SELECT d.device_id, d.device_name, d.room_id, r.room_name
        FROM devices d JOIN rooms r ON d.room_id = r.room_id
        WHERE d.device_id = ?
        """,
        (device_id,),
    ).fetchone()
    return dict(row)


def _fetch_threshold(conn, threshold_id: int) -> dict:
    row = conn.execute(
        """
        SELECT t.threshold_id, t.room_id, r.room_name,
               t.pollutant_id, p.name AS pollutant_name,
               t.min_value, t.max_value, t.alert_level
        FROM thresholds t
        JOIN rooms r      ON t.room_id      = r.room_id
        JOIN pollutants p ON t.pollutant_id = p.pollutant_id
        WHERE t.threshold_id = ?
        """,
        (threshold_id,),
    ).fetchone()
    return dict(row)
