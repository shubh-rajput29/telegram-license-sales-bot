#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Database Migration for Auto-Verification Feature
=================================================
Adds columns to support auto-verification service:
- auto_verify_attempts: Number of auto-verify attempts
- last_auto_verify_attempt: Timestamp of last attempt
- auto_verified: Flag indicating if auto-verified (vs manual)
- needs_notification: Flag for bot to send notification
- auto_verify_failed: Flag if auto-verification failed
- auto_verify_failure_reason: Reason for failure
"""

import sqlite3
import sys

DB_PATH = "db/database.db"

def migrate_database():
    """Add auto-verification columns to orders table"""
    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        
        print("[*] Starting database migration for auto-verification...")
        
        # Check which columns already exist
        cursor.execute("PRAGMA table_info(orders)")
        existing_columns = {row[1] for row in cursor.fetchall()}
        
        columns_to_add = [
            ("auto_verify_attempts", "INTEGER DEFAULT 0"),
            ("last_auto_verify_attempt", "TEXT"),
            ("auto_verified", "INTEGER DEFAULT 0"),
            ("needs_notification", "INTEGER DEFAULT 0"),
            ("auto_verify_failed", "INTEGER DEFAULT 0"),
            ("auto_verify_failure_reason", "TEXT"),
            ("notification_sent_at", "TEXT")
        ]
        
        added_count = 0
        for column_name, column_type in columns_to_add:
            if column_name not in existing_columns:
                try:
                    cursor.execute(f"ALTER TABLE orders ADD COLUMN {column_name} {column_type}")
                    print(f"  [+] Added column: {column_name}")
                    added_count += 1
                except Exception as e:
                    print(f"  [!] Could not add {column_name}: {e}")
            else:
                print(f"  [i] Column already exists: {column_name}")
        
        conn.commit()
        conn.close()
        
        print(f"\n[+] Migration complete! Added {added_count} new column(s)")
        print("[*] Auto-verification is now ready to use")
        return True
        
    except Exception as e:
        print(f"\n[-] Migration failed: {e}")
        return False

if __name__ == "__main__":
    print("""
    ======================================================
      Database Migration - Auto-Verification Support
    ======================================================
    """)
    
    success = migrate_database()
    sys.exit(0 if success else 1)
