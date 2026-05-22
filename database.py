import sqlite3
import bcrypt
from pathlib import Path

DB_PATH = Path(__file__).parent / "air_quality.db"


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, timeout=30.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    return conn


def create_tables(conn: sqlite3.Connection) -> None:
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS rooms (
            room_id   INTEGER PRIMARY KEY AUTOINCREMENT,
            room_name TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS pollutants (
            pollutant_id INTEGER PRIMARY KEY AUTOINCREMENT,
            name         TEXT NOT NULL,
            unit         TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS devices (
            device_id   INTEGER PRIMARY KEY AUTOINCREMENT,
            device_name TEXT NOT NULL,
            room_id     INTEGER NOT NULL,
            FOREIGN KEY (room_id) REFERENCES rooms(room_id)
        );

        CREATE TABLE IF NOT EXISTS thresholds (
            threshold_id INTEGER PRIMARY KEY AUTOINCREMENT,
            room_id      INTEGER NOT NULL,
            pollutant_id INTEGER NOT NULL,
            min_value    REAL NOT NULL,
            max_value    REAL NOT NULL,
            alert_level  TEXT NOT NULL CHECK(alert_level IN ('warning','danger')),
            UNIQUE(room_id, pollutant_id, alert_level),
            FOREIGN KEY (room_id)      REFERENCES rooms(room_id),
            FOREIGN KEY (pollutant_id) REFERENCES pollutants(pollutant_id)
        );

        CREATE TABLE IF NOT EXISTS sensor_readings (
            reading_id   INTEGER PRIMARY KEY AUTOINCREMENT,
            device_id    INTEGER NOT NULL,
            pollutant_id INTEGER NOT NULL,
            value        REAL NOT NULL,
            timestamp    DATETIME DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (device_id)    REFERENCES devices(device_id),
            FOREIGN KEY (pollutant_id) REFERENCES pollutants(pollutant_id)
        );

        CREATE TABLE IF NOT EXISTS alerts (
            alert_id     INTEGER PRIMARY KEY AUTOINCREMENT,
            device_id    INTEGER NOT NULL,
            pollutant_id INTEGER NOT NULL,
            value        REAL NOT NULL,
            alert_level  TEXT NOT NULL DEFAULT 'warning'
                         CHECK(alert_level IN ('warning','danger')),
            triggered_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            cleared_at   DATETIME DEFAULT NULL,
            cleared_by   TEXT DEFAULT NULL,
            FOREIGN KEY (device_id)    REFERENCES devices(device_id),
            FOREIGN KEY (pollutant_id) REFERENCES pollutants(pollutant_id)
        );

        CREATE TABLE IF NOT EXISTS users (
            user_id       INTEGER PRIMARY KEY AUTOINCREMENT,
            username      TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            role          TEXT NOT NULL DEFAULT 'resident'
                          CHECK(role IN ('admin','resident')),
            created_at    DATETIME DEFAULT CURRENT_TIMESTAMP
        );
    """)
    conn.commit()


def migrate_schema(conn: sqlite3.Connection) -> None:
    threshold_sql = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'thresholds'"
    ).fetchone()

    if threshold_sql and "UNIQUE(room_id, pollutant_id)" in threshold_sql[0]:
        conn.execute("PRAGMA foreign_keys = OFF")
        conn.executescript("""
            CREATE TABLE thresholds_new (
                threshold_id INTEGER PRIMARY KEY AUTOINCREMENT,
                room_id      INTEGER NOT NULL,
                pollutant_id INTEGER NOT NULL,
                min_value    REAL NOT NULL,
                max_value    REAL NOT NULL,
                alert_level  TEXT NOT NULL CHECK(alert_level IN ('warning','danger')),
                UNIQUE(room_id, pollutant_id, alert_level),
                FOREIGN KEY (room_id)      REFERENCES rooms(room_id),
                FOREIGN KEY (pollutant_id) REFERENCES pollutants(pollutant_id)
            );

            INSERT OR IGNORE INTO thresholds_new
                (threshold_id, room_id, pollutant_id, min_value, max_value, alert_level)
            SELECT threshold_id, room_id, pollutant_id, min_value, max_value, alert_level
            FROM thresholds;

            DROP TABLE thresholds;
            ALTER TABLE thresholds_new RENAME TO thresholds;
        """)
        conn.execute("PRAGMA foreign_keys = ON")

    alert_columns = {
        row["name"] for row in conn.execute("PRAGMA table_info(alerts)").fetchall()
    }
    if "alert_level" not in alert_columns:
        conn.execute(
            """
            ALTER TABLE alerts
            ADD COLUMN alert_level TEXT NOT NULL DEFAULT 'warning'
            CHECK(alert_level IN ('warning','danger'))
            """
        )

    conn.commit()


def ensure_rooms_and_devices(conn: sqlite3.Connection) -> None:
    expected = [
        ("Living Room", "Sensor-LivingRoom"),
        ("Kitchen",     "Sensor-Kitchen"),
        ("Bedroom",     "Sensor-Bedroom"),
        ("Office",      "Sensor-Office"),
    ]
    for room_name, device_name in expected:
        row = conn.execute(
            "SELECT room_id FROM rooms WHERE room_name = ?", (room_name,)
        ).fetchone()
        if row is None:
            cur = conn.execute("INSERT INTO rooms (room_name) VALUES (?)", (room_name,))
            room_id = cur.lastrowid
        else:
            room_id = row["room_id"]
        if conn.execute(
            "SELECT 1 FROM devices WHERE room_id = ?", (room_id,)
        ).fetchone() is None:
            conn.execute(
                "INSERT INTO devices (device_name, room_id) VALUES (?, ?)",
                (device_name, room_id),
            )
    conn.commit()


def ensure_default_thresholds(conn: sqlite3.Connection) -> None:
    excluded_room_names = ("tteset", "test2room")
    pollutants = {
        row["name"]: row["pollutant_id"]
        for row in conn.execute("SELECT pollutant_id, name FROM pollutants").fetchall()
    }
    room_ids = [
        row["room_id"]
        for row in conn.execute(
            """
            SELECT room_id
            FROM rooms
            WHERE lower(room_name) NOT IN (?, ?)
            ORDER BY room_id
            """,
            excluded_room_names,
        ).fetchall()
    ]

    if not room_ids or "PM2.5" not in pollutants or "CO2" not in pollutants:
        return

    threshold_rows = []
    for room_id in room_ids:
        threshold_rows.append((room_id, pollutants["PM2.5"], 0, 35, "warning"))
        threshold_rows.append((room_id, pollutants["PM2.5"], 0, 75, "danger"))
        threshold_rows.append((room_id, pollutants["CO2"], 0, 1000, "warning"))
        threshold_rows.append((room_id, pollutants["CO2"], 0, 2000, "danger"))

    conn.executemany(
        """
        INSERT OR IGNORE INTO thresholds
            (room_id, pollutant_id, min_value, max_value, alert_level)
        VALUES (?, ?, ?, ?, ?)
        """,
        threshold_rows,
    )

    # Fix stale/wrong threshold values that are below physically sensible minimums
    conn.execute(
        "UPDATE thresholds SET max_value = 1000 WHERE pollutant_id = ? AND alert_level = 'warning' AND max_value < 800",
        (pollutants["CO2"],),
    )
    conn.execute(
        "UPDATE thresholds SET max_value = 2000 WHERE pollutant_id = ? AND alert_level = 'danger' AND max_value < 1200",
        (pollutants["CO2"],),
    )
    conn.execute(
        "UPDATE thresholds SET max_value = 35 WHERE pollutant_id = ? AND alert_level = 'warning' AND max_value < 20",
        (pollutants["PM2.5"],),
    )
    conn.execute(
        "UPDATE thresholds SET max_value = 75 WHERE pollutant_id = ? AND alert_level = 'danger' AND max_value < 40",
        (pollutants["PM2.5"],),
    )

    for pollutant_name, default_danger in (("PM2.5", 75), ("CO2", 2000)):
        pollutant_id = pollutants[pollutant_name]
        conn.execute(
            """
            UPDATE thresholds
            SET max_value = ?
            WHERE pollutant_id = ?
              AND alert_level = 'danger'
              AND max_value <= COALESCE((
                  SELECT w.max_value
                  FROM thresholds w
                  WHERE w.room_id = thresholds.room_id
                    AND w.pollutant_id = thresholds.pollutant_id
                    AND w.alert_level = 'warning'
                  LIMIT 1
              ), max_value)
            """,
            (default_danger, pollutant_id),
        )

    conn.execute(
        """
        UPDATE alerts
        SET cleared_at = CURRENT_TIMESTAMP, cleared_by = 'system'
        WHERE cleared_at IS NULL
          AND NOT EXISTS (
              SELECT 1
              FROM thresholds t
              JOIN devices d ON d.room_id = t.room_id
              WHERE d.device_id = alerts.device_id
                AND t.pollutant_id = alerts.pollutant_id
                AND alerts.value > t.max_value
          )
        """
    )
    conn.execute(
        """
        UPDATE alerts
        SET alert_level = COALESCE((
            SELECT t.alert_level
            FROM thresholds t
            JOIN devices d ON d.room_id = t.room_id
            WHERE d.device_id = alerts.device_id
              AND t.pollutant_id = alerts.pollutant_id
              AND alerts.value > t.max_value
            ORDER BY t.max_value DESC
            LIMIT 1
        ), alert_level)
        WHERE cleared_at IS NULL
        """
    )
    conn.commit()


def seed_data(conn: sqlite3.Connection) -> None:
    # Only seed if tables are empty
    if conn.execute("SELECT COUNT(*) FROM rooms").fetchone()[0] > 0:
        return

    # Rooms
    conn.executemany(
        "INSERT INTO rooms (room_name) VALUES (?)",
        [("Living Room",), ("Kitchen",), ("Bedroom",), ("Office",)],
    )

    # Pollutants
    conn.executemany(
        "INSERT INTO pollutants (name, unit) VALUES (?, ?)",
        [("PM2.5", "µg/m³"), ("CO2", "ppm")],
    )

    # Devices (1 per room — room_ids 1-4, pollutant_ids 1-2 after insert above)
    conn.executemany(
        "INSERT INTO devices (device_name, room_id) VALUES (?, ?)",
        [
            ("Sensor-LivingRoom", 1),
            ("Sensor-Kitchen", 2),
            ("Sensor-Bedroom", 3),
            ("Sensor-Office", 4),
        ],
    )

    # Thresholds — each room × each pollutant (2 levels each)
    threshold_rows = []
    for room_id in range(1, 5):
        # PM2.5 (pollutant_id=1)
        threshold_rows.append((room_id, 1, 0, 35,   "warning"))
        threshold_rows.append((room_id, 1, 0, 75,   "danger"))
        # CO2 (pollutant_id=2)
        threshold_rows.append((room_id, 2, 0, 1000, "warning"))
        threshold_rows.append((room_id, 2, 0, 2000, "danger"))

    # thresholds has UNIQUE(room_id, pollutant_id) — insert OR IGNORE to avoid duplication
    conn.executemany(
        "INSERT OR IGNORE INTO thresholds (room_id, pollutant_id, min_value, max_value, alert_level) VALUES (?, ?, ?, ?, ?)",
        threshold_rows,
    )

    # Admin user
    password_hash = bcrypt.hashpw(b"admin123", bcrypt.gensalt()).decode()
    conn.execute(
        "INSERT OR IGNORE INTO users (username, password_hash, role) VALUES (?, ?, ?)",
        ("admin", password_hash, "admin"),
    )

    conn.commit()


def init_db() -> None:
    conn = get_connection()
    try:
        create_tables(conn)
        migrate_schema(conn)
        seed_data(conn)
        ensure_rooms_and_devices(conn)
        ensure_default_thresholds(conn)
    finally:
        conn.close()


if __name__ == "__main__":
    init_db()
    print("Database initialised successfully.")

    # Quick sanity check
    conn = get_connection()
    print(f"  Rooms:      {conn.execute('SELECT COUNT(*) FROM rooms').fetchone()[0]}")
    print(f"  Pollutants: {conn.execute('SELECT COUNT(*) FROM pollutants').fetchone()[0]}")
    print(f"  Devices:    {conn.execute('SELECT COUNT(*) FROM devices').fetchone()[0]}")
    print(f"  Thresholds: {conn.execute('SELECT COUNT(*) FROM thresholds').fetchone()[0]}")
    print(f"  Users:      {conn.execute('SELECT COUNT(*) FROM users').fetchone()[0]}")
    conn.close()
