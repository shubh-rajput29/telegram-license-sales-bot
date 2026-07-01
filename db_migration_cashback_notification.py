#!/usr/bin/env python3
"""
Database Migration: Add cashback_notification_sent column to orders table
This prevents duplicate cashback notifications from being sent
"""

import sqlite3
import os

DB_PATH = "db/database.db"

def migrate():
    """Add cashback_notification_sent column to orders table"""
    try:
        # Check if database exists
        if not os.path.exists(DB_PATH):
            print(f"❌ Database not found at {DB_PATH}")
            return False
        
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        
        # Check if column already exists
        cursor.execute("PRAGMA table_info(orders)")
        columns = [col[1] for col in cursor.fetchall()]
        
        if 'cashback_notification_sent' in columns:
            print("✅ Column 'cashback_notification_sent' already exists in orders table")
            conn.close()
            return True
        
        # Add the column
        print("📝 Adding 'cashback_notification_sent' column to orders table...")
        cursor.execute("""
            ALTER TABLE orders 
            ADD COLUMN cashback_notification_sent INTEGER DEFAULT 0
        """)
        
        conn.commit()
        
        # Verify the column was added
        cursor.execute("PRAGMA table_info(orders)")
        columns = [col[1] for col in cursor.fetchall()]
        
        if 'cashback_notification_sent' in columns:
            print("✅ Successfully added 'cashback_notification_sent' column to orders table")
            print("📊 Setting existing verified orders to have cashback_notification_sent = 1...")
            
            # Mark existing verified orders as having cashback notification sent
            # to prevent sending duplicate notifications for old orders
            cursor.execute("""
                UPDATE orders 
                SET cashback_notification_sent = 1 
                WHERE order_status = 'verified' 
                AND auto_verified = 1
            """)
            
            updated_count = cursor.rowcount
            conn.commit()
            
            print(f"✅ Marked {updated_count} existing orders as having cashback notification sent")
            print("✅ Migration completed successfully!")
            conn.close()
            return True
        else:
            print("❌ Failed to add column")
            conn.close()
            return False
            
    except Exception as e:
        print(f"❌ Error during migration: {e}")
        return False

if __name__ == "__main__":
    print("🔄 Starting database migration for cashback notifications...")
    success = migrate()
    
    if success:
        print("\n✅ Migration completed successfully!")
        print("📌 The cashback system will now prevent duplicate notifications")
    else:
        print("\n❌ Migration failed!")
