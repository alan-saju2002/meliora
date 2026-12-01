#!/usr/bin/env python3
"""
MELIORA – Master Account Command-Line Initialization Tool
Allows creating or updating the Master Administrator without public default credentials.
"""
import sys
import os
import argparse
import getpass
from pathlib import Path

# Add project root to sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent))

from backend.database import init_db, get_db_connection, log_audit
from backend.auth import hash_password

def setup_master(username: str, password: str, full_name: str) -> bool:
    """Creates or updates the master director account securely."""
    init_db()
    conn = get_db_connection()
    try:
        with conn:
            cursor = conn.cursor()
            pw_hash = hash_password(password)

            cursor.execute("SELECT id FROM master_users WHERE username = ?;", (username,))
            existing = cursor.fetchone()

            if existing:
                cursor.execute("""
                    UPDATE master_users 
                    SET password_hash = ?, full_name = ?, is_active = 1
                    WHERE id = ?;
                """, (pw_hash, full_name, existing["id"]))
                master_id = existing["id"]
                action = "MASTER_ACCOUNT_UPDATED"
                print(f"[OK] Master account '{username}' successfully updated.")
            else:
                cursor.execute("""
                    INSERT INTO master_users (username, password_hash, full_name, role, is_active)
                    VALUES (?, ?, ?, 'master', 1);
                """, (username, pw_hash, full_name))
                master_id = cursor.lastrowid
                action = "MASTER_ACCOUNT_INITIALIZED"
                print(f"[OK] Master account '{username}' successfully created.")

            log_audit(
                conn, user_type="system", user_id=str(master_id), user_name="CLI Init",
                action=action, target_entity="master_users", target_id=username,
                details=f"Master account set up via secure CLI for {full_name} ({username})."
            )
        return True
    except Exception as e:
        print(f"[ERROR] Failed to set up master account: {e}", file=sys.stderr)
        return False
    finally:
        conn.close()

def main():
    parser = argparse.ArgumentParser(description="Initialize MELIORA Master Administrator Account")
    parser.add_argument("--username", "-u", default=os.environ.get("MASTER_USER"), help="Master Login ID")
    parser.add_argument("--password", "-p", default=os.environ.get("MASTER_PASS"), help="Master Password")
    parser.add_argument("--fullname", "-n", default=os.environ.get("MASTER_NAME", "Rev. Dr. Festival Director"), help="Full Name")
    args = parser.parse_args()

    username = args.username
    password = args.password
    fullname = args.fullname

    if not username:
        if sys.stdin.isatty():
            username = input("Enter Master Username (Login ID): ").strip()
        else:
            username = "master"

    if not password:
        if sys.stdin.isatty():
            password = getpass.getpass("Enter Master Password: ")
            confirm = getpass.getpass("Confirm Master Password: ")
            if password != confirm:
                print("Error: Passwords do not match.", file=sys.stderr)
                sys.exit(1)
        else:
            print("Error: Master password is required via --password or MASTER_PASS environment variable.", file=sys.stderr)
            sys.exit(1)

    if not username or not password:
        print("Error: Both username and password are required.", file=sys.stderr)
        sys.exit(1)

    success = setup_master(username, password, fullname)
    sys.exit(0 if success else 1)

if __name__ == "__main__":
    main()

