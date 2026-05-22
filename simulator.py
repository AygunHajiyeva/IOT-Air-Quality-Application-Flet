import threading
import random
from datetime import datetime
from database import get_connection

state = {
    "running": False,
    "total_readings": 0,
    "last_reading_at": None,
}

_stop_event = threading.Event()
_thread: threading.Thread | None = None


_current_values: dict[tuple, float] = {}


_ROOM_PROFILES = {
    #  room_name      PM2.5 mean   CO2 mean
    "Kitchen":      {"PM2.5": 42.0, "CO2": 920.0},   # cooking → often above warning
    "Office":       {"PM2.5": 36.0, "CO2": 980.0},   # people → frequently above warning
    "Living Room":  {"PM2.5": 22.0, "CO2": 700.0},   # moderate
    "Bedroom":      {"PM2.5": 12.0, "CO2": 480.0},   # cleanest room
}

_POLLUTANT_CONFIG = {
    "PM2.5": {"min": 3.0,  "max": 180.0, "step": 4.0,  "revert": 0.10, "default_mean": 22.0},
    "CO2":   {"min": 350.0,"max": 2600.0,"step": 40.0, "revert": 0.08, "default_mean": 650.0},
}

# Cache: (device_id, pollutant_id) -> mean for that device
_device_means: dict[tuple, float] = {}


def _get_mean(device_id: int, pollutant_id: int, room_name: str, pollutant_name: str) -> float:
    key = (device_id, pollutant_id)
    if key not in _device_means:
        cfg = _POLLUTANT_CONFIG.get(pollutant_name, {})
        profile = _ROOM_PROFILES.get(room_name, {})
        _device_means[key] = profile.get(pollutant_name, cfg.get("default_mean", 50.0))
    return _device_means[key]


def _next_value(device_id: int, pollutant_id: int, room_name: str, pollutant_name: str) -> float:
    cfg = _POLLUTANT_CONFIG.get(pollutant_name)
    if cfg is None:
        return round(random.uniform(0, 100), 2)

    mean = _get_mean(device_id, pollutant_id, room_name, pollutant_name)
    key = (device_id, pollutant_id)

    if key not in _current_values:
        # Start near the room's mean with small variance
        _current_values[key] = mean + random.uniform(-cfg["step"] * 2, cfg["step"] * 2)

    prev = _current_values[key]

    # Mean-reverting random walk
    revert_pull = cfg["revert"] * (mean - prev)
    step = random.uniform(-cfg["step"], cfg["step"])

    # 15 % chance of a spike to make alerts fire visibly
    if random.random() < 0.15:
        step *= random.uniform(3.0, 6.0)

    new_val = max(cfg["min"], min(cfg["max"], prev + revert_pull + step))
    new_val = round(new_val, 2)
    _current_values[key] = new_val
    return new_val


def _run_loop() -> None:
    state["running"] = True
    while not _stop_event.is_set():
        conn = get_connection()
        try:
            devices = conn.execute(
                """
                SELECT d.device_id, d.room_id, r.room_name
                FROM devices d
                JOIN rooms r ON d.room_id = r.room_id
                """
            ).fetchall()
            pollutants = conn.execute("SELECT pollutant_id, name FROM pollutants").fetchall()

            for device in devices:
                device_id = device["device_id"]
                room_id   = device["room_id"]
                room_name = device["room_name"]

                for pollutant in pollutants:
                    pollutant_id   = pollutant["pollutant_id"]
                    pollutant_name = pollutant["name"]

                    value = _next_value(device_id, pollutant_id, room_name, pollutant_name)

                    local_ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    conn.execute(
                        "INSERT INTO sensor_readings (device_id, pollutant_id, value, timestamp) VALUES (?, ?, ?, ?)",
                        (device_id, pollutant_id, value, local_ts),
                    )
                    state["total_readings"] += 1
                    state["last_reading_at"] = local_ts

                    # Check all thresholds for this room+pollutant, pick highest breached
                    thresholds = conn.execute(
                        """
                        SELECT max_value, alert_level
                        FROM thresholds
                        WHERE room_id = ? AND pollutant_id = ?
                        ORDER BY max_value ASC
                        """,
                        (room_id, pollutant_id),
                    ).fetchall()

                    breached = None
                    for t in thresholds:
                        if value > t["max_value"]:
                            breached = t

                    open_alert = conn.execute(
                        """
                        SELECT alert_id FROM alerts
                        WHERE device_id = ? AND pollutant_id = ? AND cleared_at IS NULL
                        """,
                        (device_id, pollutant_id),
                    ).fetchone()

                    if breached is not None:
                        if open_alert is None:
                            conn.execute(
                                """
                                INSERT INTO alerts (device_id, pollutant_id, value, alert_level, triggered_at)
                                VALUES (?, ?, ?, ?, ?)
                                """,
                                (device_id, pollutant_id, value, breached["alert_level"], local_ts),
                            )
                        else:
                            conn.execute(
                                """
                                UPDATE alerts
                                SET value = ?, alert_level = ?
                                WHERE alert_id = ?
                                """,
                                (value, breached["alert_level"], open_alert["alert_id"]),
                            )
                    else:
                        if open_alert is not None:
                            conn.execute(
                                """
                                UPDATE alerts
                                SET cleared_at = CURRENT_TIMESTAMP, cleared_by = 'system'
                                WHERE alert_id = ?
                                """,
                                (open_alert["alert_id"],),
                            )

            conn.commit()
        except Exception as e:
            print(f"Simulator warning: database operation failed (could be concurrent deletion): {e}")
        finally:
            conn.close()

        interval = random.uniform(12, 20)
        _stop_event.wait(interval)

    state["running"] = False


def start() -> None:
    global _thread
    if _thread is not None and _thread.is_alive():
        return
    _stop_event.clear()
    _thread = threading.Thread(target=_run_loop, daemon=True, name="simulator")
    _thread.start()


def stop() -> None:
    _stop_event.set()
    if _thread is not None:
        _thread.join(timeout=10)
