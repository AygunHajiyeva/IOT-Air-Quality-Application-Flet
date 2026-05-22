import bcrypt
import sqlite3
from database import get_connection


def hash_password(plain: str) -> str:
    return bcrypt.hashpw(plain.encode(), bcrypt.gensalt()).decode()


def verify_password(plain: str, hashed: str) -> bool:
    return bcrypt.checkpw(plain.encode(), hashed.encode())


def register_user(username: str, password: str) -> dict:
    """Create a new resident-role user. Raises ValueError on duplicate."""
    conn = get_connection()
    try:
        password_hash = hash_password(password)
        conn.execute(
            "INSERT INTO users (username, password_hash, role) VALUES (?, ?, 'resident')",
            (username, password_hash),
        )
        conn.commit()
        row = conn.execute(
            "SELECT user_id, username, role, created_at FROM users WHERE username = ?",
            (username,),
        ).fetchone()
        return dict(row)
    except sqlite3.IntegrityError:
        raise ValueError(f"Username '{username}' is already taken.")
    finally:
        conn.close()


def login_user(username: str, password: str) -> dict:
    """Verify credentials. Returns user info dict or raises ValueError."""
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT user_id, username, password_hash, role FROM users WHERE username = ?",
            (username,),
        ).fetchone()
        if row is None or not verify_password(password, row["password_hash"]):
            raise ValueError("Invalid username or password.")
        return {
            "user_id": row["user_id"],
            "username": row["username"],
            "role": row["role"],
        }
    finally:
        conn.close()
