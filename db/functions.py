from sqlite3 import connect
from datetime import datetime, timedelta
import threading
import queue
import time

# Connection pool for better concurrency handling - OPTIMIZED for 3M concurrent
_connection_pool = queue.Queue(maxsize=50)  # Increased pool size
_pool_lock = threading.Lock()
_db_lock = threading.RLock()  # Reentrant lock for nested operations

PRICING_LEGACY_CUTOFF = '2026-06-13 00:00:00'

def get_db_connection():
    """Get a database connection from the pool or create a new one with retry logic"""
    max_retries = 5
    retry_delay = 0.01  # Start with 10ms
    
    for attempt in range(max_retries):
        try:
            # Try to get from pool first
            conn = _connection_pool.get_nowait()
            # Test if connection is still valid
            conn.execute("SELECT 1")
            return conn
        except queue.Empty:
            # Create new connection if pool is empty
            try:
                return connect_to_db()
            except Exception as e:
                if attempt < max_retries - 1:
                    time.sleep(retry_delay)
                    retry_delay *= 2  # Exponential backoff
                else:
                    raise
        except Exception as e:
            # Connection invalid, try again
            if attempt < max_retries - 1:
                time.sleep(retry_delay)
                retry_delay *= 2
            else:
                return connect_to_db()
    
    return connect_to_db()

def return_db_connection(conn):
    """Return a database connection to the pool"""
    try:
        if conn and not _connection_pool.full():
            # Rollback any uncommitted transactions
            try:
                conn.rollback()
            except:
                pass
            _connection_pool.put_nowait(conn)
        else:
            try:
                conn.close()
            except:
                pass
    except Exception:
        try:
            conn.close()
        except:
            pass

def connect_to_db():
    """Create optimized database connection for high concurrency"""
    conn = connect("db/database.db", timeout=120.0, check_same_thread=False)  # 120s timeout, disable thread check
    
    # CRITICAL: WAL mode MUST be set first
    conn.execute("PRAGMA journal_mode=WAL")
    
    # Optimize for concurrent access
    conn.execute("PRAGMA synchronous=NORMAL")  # Balance safety and speed
    conn.execute("PRAGMA cache_size=-64000")  # 64MB cache (negative = KB)
    conn.execute("PRAGMA temp_store=MEMORY")  # Memory for temp operations
    conn.execute("PRAGMA busy_timeout=120000")  # 120 second busy timeout
    conn.execute("PRAGMA wal_autocheckpoint=1000")  # Checkpoint every 1000 pages
    conn.execute("PRAGMA page_size=4096")  # Optimal page size
    conn.execute("PRAGMA mmap_size=268435456")  # 256MB memory-mapped I/O
    
    # Disable lock escalation for better concurrency
    conn.isolation_level = None  # Autocommit mode for better concurrency
    
    return conn

def create_table(conn):
    # if database not created, create it
    if conn is None:
        conn = connect_to_db()
    # create table
    cursor = conn.cursor()
    cursor.execute("""
            CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT, 
            telegram_id INTEGER,
            order_id TEXT UNIQUE,
            selected_licenses INTEGER,
            amount INTEGER,
            order_status TEXT DEFAULT 'pending',
            payment_url TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            expires_at TIMESTAMP,
            cancelled_at TIMESTAMP NULL,
            payment_verified_at TIMESTAMP NULL,
            license_keys TEXT NULL,
            upi_id TEXT NULL,
            payment_message_id INTEGER NULL,
            existing_order_message_id INTEGER NULL
            )""")
    
    # Create indexes for better query performance
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_telegram_id ON orders(telegram_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_order_id ON orders(order_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_order_status ON orders(order_status)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_created_at ON orders(created_at)")
    
    # Add missing columns if they don't exist (for existing databases)
    try:
        cursor.execute("ALTER TABLE orders ADD COLUMN payment_message_id INTEGER NULL")
    except:
        pass  # Column already exists
    
    try:
        cursor.execute("ALTER TABLE orders ADD COLUMN existing_order_message_id INTEGER NULL")
    except:
        pass  # Column already exists
    
    try:
        cursor.execute("ALTER TABLE orders ADD COLUMN countdown_stopped INTEGER DEFAULT 0")
    except:
        pass  # Column already exists
    
    # Cashback tracking columns
    try:
        cursor.execute("ALTER TABLE orders ADD COLUMN cashback_points_redeemed INTEGER DEFAULT 0")
    except:
        pass  # Column already exists
    try:
        cursor.execute("ALTER TABLE orders ADD COLUMN cashback_discount_amount INTEGER DEFAULT 0")
    except:
        pass  # Column already exists
    try:
        cursor.execute("ALTER TABLE orders ADD COLUMN cashback_restored INTEGER DEFAULT 0")
    except:
        pass  # Column already exists
    
    # Create message queue table for bot-to-bot communication
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS message_to_sent_queue (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_id TEXT,
            telegram_user_id INTEGER,
            amount INTEGER,
            licenses_count INTEGER,
            license_keys TEXT,
            target_bot_username TEXT,
            message_text TEXT,
            status TEXT DEFAULT 'pending', -- pending, sent, failed
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            sent_at TIMESTAMP NULL,
            retry_count INTEGER DEFAULT 0,
            failed_reason TEXT NULL,
            last_retry_at TIMESTAMP NULL
        )""")
    
    # Create indexes for message queue
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_queue_status ON message_to_sent_queue(status)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_queue_created_at ON message_to_sent_queue(created_at)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_queue_order_id ON message_to_sent_queue(order_id)")

    # Daily pricing status returned by @LicenseProviderBot /isnew <user_id>
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS user_pricing_status (
            user_id INTEGER PRIMARY KEY,
            is_new INTEGER NOT NULL DEFAULT 0,
            price_per_key INTEGER NOT NULL DEFAULT 99,
            source_response TEXT,
            checked_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_user_pricing_checked_at ON user_pricing_status(checked_at)")

    # Queue used by the Telethon license handler to ask @LicenseProviderBot
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS isnew_check_queue (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            request_source TEXT DEFAULT 'scheduled',
            status TEXT DEFAULT 'pending',
            response_text TEXT NULL,
            error_text TEXT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            completed_at TIMESTAMP NULL,
            retry_count INTEGER DEFAULT 0
        )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_isnew_queue_status ON isnew_check_queue(status)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_isnew_queue_user ON isnew_check_queue(user_id)")
    try:
        cursor.execute("ALTER TABLE isnew_check_queue ADD COLUMN request_source TEXT DEFAULT 'scheduled'")
    except:
        pass

    # Every purchase verified on/after the cutoff gets a fresh /isnew check,
    # regardless of which payment-verification service updates the order.
    cursor.execute("""
        CREATE TRIGGER IF NOT EXISTS trg_queue_isnew_after_purchase
        AFTER UPDATE OF order_status, payment_verified_at ON orders
        WHEN (NEW.order_status IN ('completed', 'verified') OR NEW.payment_verified_at IS NOT NULL)
         AND datetime(COALESCE(NEW.payment_verified_at, NEW.created_at)) >= datetime('2026-06-13 00:00:00')
         AND NOT (OLD.order_status IN ('completed', 'verified') OR OLD.payment_verified_at IS NOT NULL)
        BEGIN
            INSERT INTO isnew_check_queue (user_id, request_source, status)
            SELECT NEW.telegram_id, 'purchase', 'pending'
            WHERE NEW.telegram_id IS NOT NULL
              AND NOT EXISTS (
                  SELECT 1 FROM isnew_check_queue
                  WHERE user_id = NEW.telegram_id
                    AND request_source = 'purchase'
                    AND status IN ('pending', 'processing')
              );
        END
    """)
    
    # Create cashback points table for user rewards
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS user_cashback_points (
            user_id INTEGER PRIMARY KEY,
            total_points INTEGER DEFAULT 0,
            lifetime_points INTEGER DEFAULT 0,
            redemptions_count INTEGER DEFAULT 0,
            last_award_time TIMESTAMP NULL,
            last_redemption_time TIMESTAMP NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )""")
    
    # Create index for faster lookups
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_user_points ON user_cashback_points(user_id)")

    # Add missing columns for points table (migrations-safe)
    try:
        cursor.execute("ALTER TABLE user_cashback_points ADD COLUMN ten_keys_bonus_awarded INTEGER DEFAULT 0")
    except:
        pass  # Column already exists
    
    # Create cashback history table for tracking
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS cashback_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            order_id TEXT,
            points_awarded INTEGER,
            action_type TEXT,
            description TEXT,
            timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )""")
    
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_cashback_user ON cashback_history(user_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_cashback_order ON cashback_history(order_id)")
    
    # Create system settings table for global configurations
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS system_settings (
            setting_key TEXT PRIMARY KEY,
            setting_value TEXT,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_by INTEGER
        )""")
    
    # Initialize cashback_enabled setting if not exists
    cursor.execute("""
        INSERT OR IGNORE INTO system_settings (setting_key, setting_value)
        VALUES ('cashback_enabled', 'true')
    """)

    # Initialize redemption threshold if not exists (default: 100)
    cursor.execute("""
        INSERT OR IGNORE INTO system_settings (setting_key, setting_value)
        VALUES ('cashback_redemption_threshold', '100')
    """)

    # Initialize selling control for new users (default: enabled)
    cursor.execute("""
        INSERT OR IGNORE INTO system_settings (setting_key, setting_value)
        VALUES ('selling_new_users_enabled', 'true')
    """)

    # Initialize attack lockdown mode (default: disabled)
    cursor.execute("""
        INSERT OR IGNORE INTO system_settings (setting_key, setting_value)
        VALUES ('attack_lockdown_mode', 'off')
    """)

    # Ensure users table exists and has marketing tracking column
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            username TEXT,
            first_name TEXT,
            last_name TEXT,
            first_seen TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            last_seen TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            is_active INTEGER DEFAULT 1
        )""")
    try:
        cursor.execute("ALTER TABLE users ADD COLUMN last_license_reminder_at TIMESTAMP NULL")
    except:
        # Column already exists or table created with this column
        pass

    # Initialize attack lockdown mode (default: disabled)
    cursor.execute("""
        INSERT OR IGNORE INTO system_settings (setting_key, setting_value)
        VALUES ('attack_lockdown_mode', 'off')
    """)

    # Create blocked users table for persistent spam blocks
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS blocked_users (
            user_id INTEGER PRIMARY KEY,
            reason TEXT,
            blocked_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            blocked_by INTEGER,
            auto_block INTEGER DEFAULT 1
        )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_blocked_users_user_id ON blocked_users(user_id)")
    
    conn.commit()   

def insert_order(conn, telegram_id, order_id, selected_licenses, amount, payment_url, upi_id=None):
    """
    Insert a new order into the database
    
    Args:
        conn: Database connection
        telegram_id: User's Telegram ID
        order_id: Unique order ID
        selected_licenses: Number of licenses selected
        amount: Payment amount
        payment_url: Payment URL
        upi_id: UPI ID if available
        
    Returns:
        bool: True if successful, False otherwise
    """
    max_retries = 3
    retry_count = 0
    
    while retry_count < max_retries:
        try:
            cursor = conn.cursor()
            
            # Set expiration time (5 minutes from now)
            expires_at = datetime.now() + timedelta(minutes=5)
            
            cursor.execute("""
                INSERT INTO orders (telegram_id, order_id, selected_licenses, amount, payment_url, upi_id, expires_at,
                                  auto_verify_attempts, needs_notification, auto_verified, auto_verify_failed)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (telegram_id, order_id, selected_licenses, amount, payment_url, upi_id, expires_at,
                  0, 1, 0, 0))  # Initialize auto-verification flags
            
            conn.commit()
            return True
            
        except Exception as e:
            retry_count += 1
            print(f"Error inserting order (attempt {retry_count}): {e}")
            
            if retry_count < max_retries:
                time.sleep(0.1 * retry_count)  # Exponential backoff
                continue
            else:
                return False

def get_user_pricing_status(conn, user_id):
    """Return saved daily pricing status for a user, or None."""
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT user_id, is_new, price_per_key, source_response, checked_at, updated_at
            FROM user_pricing_status
            WHERE user_id = ?
        """, (user_id,))
        row = cursor.fetchone()
        if not row:
            return None
        return {
            'user_id': row[0],
            'is_new': bool(row[1]),
            'price_per_key': int(row[2] or 99),
            'source_response': row[3],
            'checked_at': row[4],
            'updated_at': row[5],
        }
    except Exception as e:
        print(f"Error getting user pricing status: {e}")
        return None

def is_user_pricing_status_fresh(conn, user_id):
    """True when the user has any saved pricing status."""
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT 1
            FROM user_pricing_status
            WHERE user_id = ?
            LIMIT 1
        """, (user_id,))
        return cursor.fetchone() is not None
    except Exception as e:
        print(f"Error checking user pricing freshness: {e}")
        return False

def upsert_user_pricing_status(conn, user_id, is_new, source_response=None):
    """Save /isnew result and derived price: yes -> 120, no -> 99."""
    try:
        price_per_key = 120 if bool(is_new) else 99
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO user_pricing_status
                (user_id, is_new, price_per_key, source_response, checked_at, updated_at)
            VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
            ON CONFLICT(user_id) DO UPDATE SET
                is_new = excluded.is_new,
                price_per_key = excluded.price_per_key,
                source_response = excluded.source_response,
                checked_at = CURRENT_TIMESTAMP,
                updated_at = CURRENT_TIMESTAMP
        """, (user_id, 1 if is_new else 0, price_per_key, source_response))
        conn.commit()
        return True
    except Exception as e:
        print(f"Error saving user pricing status: {e}")
        return False

def add_isnew_check_request(conn, user_id, request_source='interactive'):
    """Create or reuse a pending /isnew check request for this user."""
    try:
        if request_source not in ('interactive', 'purchase', 'scheduled'):
            request_source = 'interactive'
        cursor = conn.cursor()
        cursor.execute("""
            SELECT id, COALESCE(request_source, 'scheduled') FROM isnew_check_queue
            WHERE user_id = ? AND status IN ('pending', 'processing')
              AND (? != 'interactive' OR COALESCE(request_source, 'scheduled') != 'purchase')
            ORDER BY created_at DESC
            LIMIT 1
        """, (user_id, request_source))
        row = cursor.fetchone()
        if row:
            request_id = int(row[0])
            existing_source = row[1]
            if request_source == 'interactive' and existing_source != 'interactive':
                cursor.execute("""
                    UPDATE isnew_check_queue
                    SET request_source = 'interactive',
                        error_text = NULL
                    WHERE id = ?
                """, (request_id,))
                conn.commit()
            return request_id

        cursor.execute("""
            INSERT INTO isnew_check_queue (user_id, request_source, status)
            VALUES (?, ?, 'pending')
        """, (user_id, request_source))
        conn.commit()
        return int(cursor.lastrowid)
    except Exception as e:
        print(f"Error adding /isnew check request: {e}")
        return None

def get_isnew_check_request(conn, request_id):
    """Return one tracked /isnew request so callers can await its exact result."""
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM isnew_check_queue WHERE id = ?", (request_id,))
        row = cursor.fetchone()
        if not row:
            return None
        columns = [description[0] for description in cursor.description]
        return dict(zip(columns, row))
    except Exception as e:
        print(f"Error getting /isnew request {request_id}: {e}")
        return None

def has_pending_interactive_isnew_checks(conn):
    """Report whether a /start pricing check is waiting or being processed."""
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT 1 FROM isnew_check_queue
            WHERE request_source = 'interactive'
              AND status IN ('pending', 'processing')
            LIMIT 1
        """)
        return cursor.fetchone() is not None
    except Exception as e:
        print(f"Error checking interactive /isnew queue: {e}")
        return True

def get_pending_isnew_check_requests(conn, limit=5, include_scheduled=True):
    """Fetch pending /isnew check requests."""
    try:
        cursor = conn.cursor()
        if include_scheduled:
            cursor.execute("""
                SELECT * FROM isnew_check_queue
                WHERE status = 'pending'
                ORDER BY
                    CASE COALESCE(request_source, 'scheduled')
                        WHEN 'interactive' THEN 0
                        WHEN 'purchase' THEN 1
                        ELSE 2
                    END,
                    created_at ASC
                LIMIT ?
            """, (limit,))
        else:
            cursor.execute("""
                SELECT * FROM isnew_check_queue
                WHERE status = 'pending'
                  AND COALESCE(request_source, 'scheduled') IN ('interactive', 'purchase')
                ORDER BY
                    CASE WHEN request_source = 'interactive' THEN 0 ELSE 1 END,
                    created_at ASC
                LIMIT ?
            """, (limit,))
        rows = cursor.fetchall()
        if rows:
            columns = [description[0] for description in cursor.description]
            return [dict(zip(columns, row)) for row in rows]
        return []
    except Exception as e:
        print(f"Error getting pending /isnew requests: {e}")
        return []

def reset_stale_isnew_processing(conn, older_than_minutes=10):
    """Return stale processing checks to pending so they can be retried."""
    try:
        cursor = conn.cursor()
        cursor.execute("""
            UPDATE isnew_check_queue
            SET status = 'pending',
                error_text = 'Reset stale processing request'
            WHERE status = 'processing'
              AND datetime(created_at) <= datetime('now', ?)
        """, (f'-{int(older_than_minutes)} minutes',))
        conn.commit()
        return cursor.rowcount
    except Exception as e:
        print(f"Error resetting stale /isnew requests: {e}")
        return 0

def queue_due_isnew_rechecks(conn, limit=500):
    """
    Queue database pricing maintenance:
    - users with no saved status are checked,
    - users still marked new are rechecked after 15 days,
    - users marked old are not rechecked.
    """
    try:
        mark_pre_cutoff_buyers_old(conn)
        cursor = conn.cursor()
        cursor.execute("""
            SELECT uid FROM (
                SELECT user_id AS uid FROM users WHERE user_id IS NOT NULL
                UNION
                SELECT telegram_id AS uid FROM orders WHERE telegram_id IS NOT NULL
            ) all_users
            LEFT JOIN user_pricing_status ups ON ups.user_id = all_users.uid
            WHERE ups.user_id IS NULL
               OR (
                    ups.is_new = 1
                    AND datetime(ups.checked_at) <= datetime('now', '-15 days')
               )
            ORDER BY uid
            LIMIT ?
        """, (limit,))
        queued = 0
        for (uid,) in cursor.fetchall() or []:
            try:
                if add_isnew_check_request(conn, int(uid), request_source='scheduled'):
                    queued += 1
            except Exception:
                continue
        return queued
    except Exception as e:
        print(f"Error queueing due /isnew rechecks: {e}")
        return 0

def has_pre_cutoff_purchase(conn, user_id):
    """Return True when the user bought a token before the pricing cutoff."""
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT 1
            FROM orders
            WHERE telegram_id = ?
              AND (order_status IN ('completed', 'verified') OR payment_verified_at IS NOT NULL)
              AND datetime(COALESCE(payment_verified_at, created_at)) < datetime(?)
            LIMIT 1
        """, (user_id, PRICING_LEGACY_CUTOFF))
        return cursor.fetchone() is not None
    except Exception as e:
        print(f"Error checking pre-cutoff purchase for {user_id}: {e}")
        return False

def mark_pre_cutoff_buyers_old(conn):
    """Persist all buyers before June 13, 2026 as old users at Rs.99/key."""
    try:
        source = 'Existing purchase before 2026-06-13; classified as old user'
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO user_pricing_status
                (user_id, is_new, price_per_key, source_response, checked_at, updated_at)
            SELECT DISTINCT telegram_id, 0, 99, ?, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP
            FROM orders
            WHERE telegram_id IS NOT NULL
              AND (order_status IN ('completed', 'verified') OR payment_verified_at IS NOT NULL)
              AND datetime(COALESCE(payment_verified_at, created_at)) < datetime(?)
            ON CONFLICT(user_id) DO UPDATE SET
                is_new = 0,
                price_per_key = 99,
                source_response = excluded.source_response,
                checked_at = CURRENT_TIMESTAMP,
                updated_at = CURRENT_TIMESTAMP
        """, (source, PRICING_LEGACY_CUTOFF))
        cursor.execute("""
            UPDATE isnew_check_queue
            SET status = 'completed',
                response_text = ?,
                error_text = NULL,
                completed_at = CURRENT_TIMESTAMP
            WHERE status IN ('pending', 'failed')
              AND COALESCE(request_source, 'scheduled') != 'purchase'
              AND user_id IN (
                  SELECT DISTINCT telegram_id
                  FROM orders
                  WHERE telegram_id IS NOT NULL
                    AND (order_status IN ('completed', 'verified') OR payment_verified_at IS NOT NULL)
                    AND datetime(COALESCE(payment_verified_at, created_at)) < datetime(?)
              )
        """, (source, PRICING_LEGACY_CUTOFF))
        cursor.execute("""
            SELECT COUNT(DISTINCT telegram_id)
            FROM orders
            WHERE telegram_id IS NOT NULL
              AND (order_status IN ('completed', 'verified') OR payment_verified_at IS NOT NULL)
              AND datetime(COALESCE(payment_verified_at, created_at)) < datetime(?)
        """, (PRICING_LEGACY_CUTOFF,))
        total = int((cursor.fetchone() or [0])[0] or 0)
        conn.commit()
        return total
    except Exception as e:
        print(f"Error marking pre-cutoff buyers old: {e}")
        return 0

def mark_isnew_check_processing(conn, request_id):
    try:
        cursor = conn.cursor()
        cursor.execute("""
            UPDATE isnew_check_queue
            SET status = 'processing'
            WHERE id = ? AND status = 'pending'
        """, (request_id,))
        conn.commit()
        return cursor.rowcount > 0
    except Exception as e:
        print(f"Error marking /isnew request processing: {e}")
        return False

def complete_isnew_check_request(conn, request_id, user_id, response_text, is_new):
    """Mark request complete and update user pricing status."""
    try:
        upsert_user_pricing_status(conn, user_id, is_new, response_text)
        cursor = conn.cursor()
        cursor.execute("""
            UPDATE isnew_check_queue
            SET status = 'completed',
                response_text = ?,
                completed_at = CURRENT_TIMESTAMP
            WHERE id = ?
        """, (response_text, request_id))
        conn.commit()
        return True
    except Exception as e:
        print(f"Error completing /isnew request: {e}")
        return False

def fail_isnew_check_request(conn, request_id, error_text):
    try:
        cursor = conn.cursor()
        cursor.execute("""
            UPDATE isnew_check_queue
            SET status = CASE WHEN retry_count >= 2 THEN 'failed' ELSE 'pending' END,
                error_text = ?,
                retry_count = retry_count + 1
            WHERE id = ?
        """, (error_text, request_id))
        conn.commit()
        return True
    except Exception as e:
        print(f"Error failing /isnew request: {e}")
        return False

def get_user_pending_order(conn, telegram_id):
    """
    Get user's pending order
    
    Args:
        conn: Database connection
        telegram_id: User's Telegram ID
        
    Returns:
        dict: Order data or None if not found
    """
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT * FROM orders 
            WHERE telegram_id = ? AND order_status = 'pending' AND cancelled_at IS NULL
            ORDER BY created_at DESC LIMIT 1
        """, (telegram_id,))
        
        row = cursor.fetchone()
        if row:
            columns = [description[0] for description in cursor.description]
            return dict(zip(columns, row))
        return None
    except Exception as e:
        print(f"Error getting user pending order: {e}")
        return None

def cancel_order(conn, order_id, telegram_id):
    """
    Cancel an order
    
    Args:
        conn: Database connection
        order_id: Order ID to cancel
        telegram_id: User's Telegram ID (for security)
        
    Returns:
        bool: True if successful, False otherwise
    """
    try:
        cursor = conn.cursor()
        # Fetch order first to check cashback details
        cursor.execute(
            "SELECT telegram_id, cashback_points_redeemed, cashback_restored, payment_verified_at FROM orders WHERE order_id = ? AND telegram_id = ? AND order_status = 'pending'",
            (order_id, telegram_id)
        )
        row = cursor.fetchone()
        if not row:
            return False
        user_id, points_redeemed, restored_flag, verified_at = row
        
        # Mark order as cancelled
        cursor.execute(
            """
            UPDATE orders 
            SET order_status = 'cancelled', cancelled_at = CURRENT_TIMESTAMP
            WHERE order_id = ? AND telegram_id = ? AND order_status = 'pending'
            """,
            (order_id, telegram_id)
        )
        
        if cursor.rowcount > 0:
            # Restore points if they were redeemed and payment not verified and not already restored
            if (points_redeemed or 0) > 0 and not verified_at and (restored_flag or 0) == 0:
                cursor.execute(
                    "UPDATE user_cashback_points SET total_points = total_points + ?, updated_at = CURRENT_TIMESTAMP WHERE user_id = ?",
                    (points_redeemed, user_id)
                )
                cursor.execute(
                    "INSERT INTO cashback_history (user_id, order_id, points_awarded, action_type, description) VALUES (?, ?, ?, 'restored', ?)",
                    (user_id, order_id, points_redeemed, 'Restored points from cancelled order')
                )
                cursor.execute("UPDATE orders SET cashback_restored = 1 WHERE order_id = ?", (order_id,))
            conn.commit()
            return True
        return False
    except Exception as e:
        print(f"Error cancelling order: {e}")
        return False

def verify_payment(conn, order_id, license_keys):
    """
    Mark order as paid and add license keys
    
    Args:
        conn: Database connection
        order_id: Order ID
        license_keys: Generated license keys (JSON string)
        
    Returns:
        bool: True if successful, False otherwise
    """
    try:
        cursor = conn.cursor()
        cursor.execute("""
            UPDATE orders 
            SET order_status = 'completed', payment_verified_at = CURRENT_TIMESTAMP, license_keys = ?
            WHERE order_id = ? AND order_status = 'pending'
        """, (license_keys, order_id))
        
        if cursor.rowcount > 0:
            conn.commit()
            return True
        return False
    except Exception as e:
        print(f"Error verifying payment: {e}")
        return False

def cleanup_expired_orders(conn):
    """
    Clean up expired orders by marking them as expired and restoring redeemed points if unpaid
    
    Args:
        conn: Database connection
        
    Returns:
        int: Number of orders cleaned up
    """
    try:
        cursor = conn.cursor()
        # Select orders that have expired
        cursor.execute(
            """
            SELECT order_id, telegram_id, cashback_points_redeemed, cashback_restored, payment_verified_at
            FROM orders
            WHERE order_status = 'pending' AND expires_at < CURRENT_TIMESTAMP
            """
        )
        rows = cursor.fetchall() or []
        order_ids = [r[0] for r in rows]
        # Restore points where needed
        for (oid, uid, points_redeemed, restored_flag, verified_at) in rows:
            if (points_redeemed or 0) > 0 and not verified_at and (restored_flag or 0) == 0:
                cursor.execute(
                    "UPDATE user_cashback_points SET total_points = total_points + ?, updated_at = CURRENT_TIMESTAMP WHERE user_id = ?",
                    (points_redeemed, uid)
                )
                cursor.execute(
                    "INSERT INTO cashback_history (user_id, order_id, points_awarded, action_type, description) VALUES (?, ?, ?, 'restored', ?)",
                    (uid, oid, points_redeemed, 'Restored points from expired order')
                )
                cursor.execute("UPDATE orders SET cashback_restored = 1 WHERE order_id = ?", (oid,))
        # Mark as expired
        if order_ids:
            placeholders = ','.join(['?'] * len(order_ids))
            cursor.execute(f"UPDATE orders SET order_status = 'expired' WHERE order_id IN ({placeholders})", order_ids)
            cleaned_count = cursor.rowcount
        else:
            cleaned_count = 0
        conn.commit()
        return cleaned_count
    except Exception as e:
        print(f"Error cleaning up expired orders: {e}")
        return 0


def has_any_pending_orders(conn) -> bool:
    """Return True if there is at least one pending (non-cancelled) order.

    Used by maintenance tasks to decide if it is safe to restart the bot.
    """
    try:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT COUNT(*) FROM orders
            WHERE order_status = 'pending' AND cancelled_at IS NULL
            """
        )
        count = cursor.fetchone()[0] or 0
        return count > 0
    except Exception as e:
        print(f"Error checking pending orders: {e}")
        return False


def get_order_by_id(conn, order_id):
    """
    Get order by order ID
    
    Args:
        conn: Database connection
        order_id: Order ID
        
    Returns:
        dict: Order data or None if not found
    """
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM orders WHERE order_id = ?", (order_id,))
        
        row = cursor.fetchone()
        if row:
            columns = [description[0] for description in cursor.description]
            return dict(zip(columns, row))
        return None
    except Exception as e:
        print(f"Error getting order by ID: {e}")
        return None

def get_setting(conn, key: str, default: str | None = None) -> str | None:
    """Fetch a system setting value by key."""
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT setting_value FROM system_settings WHERE setting_key = ?", (key,))
        row = cursor.fetchone()
        if not row:
            return default
        return row[0]
    except Exception as e:
        print(f"Error getting setting {key}: {e}")
        return default


def set_setting(conn, key: str, value: str, updated_by: int | None = None) -> bool:
    """Upsert a system setting value."""
    try:
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO system_settings (setting_key, setting_value, updated_at, updated_by)
            VALUES (?, ?, CURRENT_TIMESTAMP, ?)
            ON CONFLICT(setting_key) DO UPDATE SET
                setting_value = excluded.setting_value,
                updated_at = excluded.updated_at,
                updated_by = excluded.updated_by
            """,
            (key, value, updated_by),
        )
        conn.commit()
        return True
    except Exception as e:
        print(f"Error setting {key}: {e}")
        return False


def get_setting(conn, key: str, default: str | None = None) -> str | None:
    """Fetch a system setting value by key."""
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT setting_value FROM system_settings WHERE setting_key = ?", (key,))
        row = cursor.fetchone()
        if not row:
            return default
        return row[0]
    except Exception as e:
        print(f"Error getting setting {key}: {e}")
        return default


def set_setting(conn, key: str, value: str, updated_by: int | None = None) -> bool:
    """Upsert a system setting value."""
    try:
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO system_settings (setting_key, setting_value, updated_at, updated_by)
            VALUES (?, ?, CURRENT_TIMESTAMP, ?)
            ON CONFLICT(setting_key) DO UPDATE SET
                setting_value = excluded.setting_value,
                updated_at = excluded.updated_at,
                updated_by = excluded.updated_by
            """,
            (key, value, updated_by),
        )
        conn.commit()
        return True
    except Exception as e:
        print(f"Error setting {key}: {e}")
        return False


def has_purchased_in_last_n_days(conn, telegram_id, days=999999999999):
    """Return True if user has at least one REAL purchase in the last N days.

    "Real purchase" here matches the rest of the codebase:
    - order_status IN ('completed', 'verified') OR payment_verified_at IS NOT NULL
    - Purchase time is COALESCE(payment_verified_at, created_at)

    This ensures very recent purchases (even a few seconds/minutes ago) are
    counted correctly, as soon as the order row is written and committed.
    """
    try:
        cursor = conn.cursor()

        # Let SQLite compare timestamps using its own datetime; this avoids
        # Python/SQLite timezone formatting issues and keeps the logic simple.
        # We use a rolling N‑day window based on the purchase time.
        cursor.execute(
            """
            SELECT COUNT(*)
              FROM orders
             WHERE telegram_id = ?
               AND (
                     order_status IN ('completed','verified')
                  OR payment_verified_at IS NOT NULL
               )
               AND datetime(COALESCE(payment_verified_at, created_at)) >= datetime('now', ?)
            """,
            (telegram_id, f'-{int(days)} days'),
        )

        row = cursor.fetchone()
        count = row[0] if row else 0
        return count > 0
    except Exception as e:
        print(f"Error checking purchase history: {e}")
        return False

def has_ever_purchased(conn, telegram_id):
    """
    Check if user has ever completed a purchase.

    Returns:
        bool: True if there is at least one completed/verified order.
    """
    try:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT COUNT(*) FROM orders 
            WHERE telegram_id = ? 
              AND (
                    order_status = 'completed' 
                 OR payment_verified_at IS NOT NULL
              )
            """
            ,
            (telegram_id,)
        )
        count = cursor.fetchone()[0] or 0
        return count > 0
    except Exception as e:
        print(f"Error checking has_ever_purchased: {e}")
        return False


# ==========================================
# BLOCKED USERS (ANTI-SPAM) HELPERS
# ==========================================


def add_blocked_user(conn, user_id: int, reason: str = None, blocked_by: int | None = None, auto_block: bool = True) -> bool:
    """Add or update a blocked user entry.

    Args:
        conn: Database connection.
        user_id: Telegram user ID to block.
        reason: Optional reason for the block.
        blocked_by: Admin ID who blocked the user (None or 0 for system).
        auto_block: True if this was created by automatic spam detection.
    """
    try:
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO blocked_users (user_id, reason, blocked_at, blocked_by, auto_block)
            VALUES (?, ?, CURRENT_TIMESTAMP, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                reason = COALESCE(excluded.reason, blocked_users.reason),
                blocked_at = CASE
                    WHEN excluded.auto_block = 1 THEN excluded.blocked_at
                    ELSE blocked_users.blocked_at
                END,
                blocked_by = COALESCE(excluded.blocked_by, blocked_users.blocked_by),
                auto_block = CASE
                    WHEN excluded.auto_block = 1 THEN 1
                    ELSE blocked_users.auto_block
                END
            """
            ,
            (user_id, reason, blocked_by, 1 if auto_block else 0),
        )
        conn.commit()
        return True
    except Exception as e:
        print(f"Error adding blocked user: {e}")
        return False


def remove_blocked_user(conn, user_id: int) -> bool:
    """Remove a user from the blocked list."""
    try:
        cursor = conn.cursor()
        cursor.execute("DELETE FROM blocked_users WHERE user_id = ?", (user_id,))
        conn.commit()
        return cursor.rowcount > 0
    except Exception as e:
        print(f"Error removing blocked user: {e}")
        return False


def is_user_blocked_db(conn, user_id: int) -> bool:
    """Check if a user is blocked in the database."""
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT 1 FROM blocked_users WHERE user_id = ? LIMIT 1", (user_id,))
        return cursor.fetchone() is not None
    except Exception as e:
        print(f"Error checking blocked user: {e}")
        return False


def get_blocked_users_with_details(conn, limit: int = 100):
    """Return a list of blocked users joined with basic profile details."""
    try:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT 
                b.user_id,
                u.first_name,
                u.username,
                b.reason,
                b.blocked_at,
                b.blocked_by,
                b.auto_block
            FROM blocked_users b
            LEFT JOIN users u ON u.user_id = b.user_id
            ORDER BY b.blocked_at DESC
            LIMIT ?
            """
            ,
            (limit,),
        )
        rows = cursor.fetchall() or []
        return [
            {
                "user_id": r[0],
                "first_name": r[1],
                "username": r[2],
                "reason": r[3],
                "blocked_at": r[4],
                "blocked_by": r[5],
                "auto_block": r[6],
            }
            for r in rows
        ]
    except Exception as e:
        print(f"Error getting blocked users: {e}")
        return []


def check_user_can_order(conn, telegram_id):
    """
    Check if user can create a new order (no pending orders)
    
    Args:
        conn: Database connection
        telegram_id: User's Telegram ID
        
    Returns:
        bool: True if user can order, False if they have pending order
    """
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT COUNT(*) FROM orders 
            WHERE telegram_id = ? AND order_status = 'pending' AND cancelled_at IS NULL
        """, (telegram_id,))
        
        pending_count = cursor.fetchone()[0]
        return pending_count == 0
    except Exception as e:
        print(f"Error checking user can order: {e}")
        return False   

def update_payment_message_id(conn, order_id, message_id):
    """
    Update the payment message ID for an order
    
    Args:
        conn: Database connection
        order_id: Order ID
        message_id: Telegram message ID
        
    Returns:
        bool: True if successful, False otherwise
    """
    try:
        cursor = conn.cursor()
        cursor.execute("""
            UPDATE orders 
            SET payment_message_id = ?
            WHERE order_id = ?
        """, (message_id, order_id))
        
        if cursor.rowcount > 0:
            conn.commit()
            return True
        return False
    except Exception as e:
        print(f"Error updating payment message ID: {e}")
        return False

def update_existing_order_message_id(conn, order_id, message_id):
    """
    Update the existing order message ID for an order
    
    Args:
        conn: Database connection
        order_id: Order ID
        message_id: Telegram message ID
        
    Returns:
        bool: True if successful, False otherwise
    """
    try:
        cursor = conn.cursor()
        cursor.execute("""
            UPDATE orders 
            SET existing_order_message_id = ?
            WHERE order_id = ?
        """, (message_id, order_id))
        
        if cursor.rowcount > 0:
            conn.commit()
            return True
        return False
    except Exception as e:
        print(f"Error updating existing order message ID: {e}")
        return False

def get_order_message_ids(conn, order_id):
    """
    Get message IDs for an order
    
    Args:
        conn: Database connection
        order_id: Order ID
        
    Returns:
        dict: Dictionary with payment_message_id and existing_order_message_id
    """
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT payment_message_id, existing_order_message_id 
            FROM orders 
            WHERE order_id = ?
        """, (order_id,))
        
        row = cursor.fetchone()
        if row:
            return {
                'payment_message_id': row[0],
                'existing_order_message_id': row[1]
            }
        return None
    except Exception as e:
        print(f"Error getting order message IDs: {e}")
        return None   

def check_and_mark_expired_orders(conn):
    """
    Check for orders that have expired but still have 'pending' status
    and mark them as expired
    
    Args:
        conn: Database connection
        
    Returns:
        int: Number of orders marked as expired
    """
    try:
        cursor = conn.cursor()
        cursor.execute("""
            UPDATE orders 
            SET order_status = 'expired'
            WHERE order_status = 'pending' AND expires_at < CURRENT_TIMESTAMP
        """)
        
        expired_count = cursor.rowcount
        conn.commit()
        return expired_count
    except Exception as e:
        print(f"Error checking expired orders: {e}")
        return 0

# Message Queue Functions
def add_message_to_queue(conn, order_id, telegram_user_id, amount, licenses_count, license_keys, target_bot_username, message_text):
    """
    Add a message to the queue for bot-to-bot communication
    
    Args:
        conn: Database connection
        order_id: Order ID
        telegram_user_id: User's Telegram ID
        amount: Payment amount
        licenses_count: Number of licenses
        license_keys: Generated license keys (JSON string)
        target_bot_username: Target bot username
        message_text: Message to send
        
    Returns:
        bool: True if successful, False otherwise
    """
    try:
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO message_to_sent_queue 
            (order_id, telegram_user_id, amount, licenses_count, license_keys, target_bot_username, message_text)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (order_id, telegram_user_id, amount, licenses_count, license_keys, target_bot_username, message_text))
        
        conn.commit()
        return True
    except Exception as e:
        print(f"Error adding message to queue: {e}")
        return False

def get_pending_messages(conn, limit=10):
    """
    Get pending messages from the queue
    
    Args:
        conn: Database connection
        limit: Maximum number of messages to retrieve
        
    Returns:
        list: List of pending message dictionaries
    """
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT * FROM message_to_sent_queue 
            WHERE status = 'pending' 
            ORDER BY created_at ASC 
            LIMIT ?
        """, (limit,))
        
        rows = cursor.fetchall()
        if rows:
            columns = [description[0] for description in cursor.description]
            return [dict(zip(columns, row)) for row in rows]
        return []
    except Exception as e:
        print(f"Error getting pending messages: {e}")
        return []

def get_failed_messages_for_retry(conn, limit=10):
    """
    Get failed messages that are ready for retry (after 1 minute)
    
    Args:
        conn: Database connection
        limit: Maximum number of messages to retrieve
        
    Returns:
        list: List of failed message dictionaries ready for retry
    """
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT * FROM message_to_sent_queue 
            WHERE status = 'failed' 
            AND retry_count < 3
            AND (last_retry_at IS NULL OR last_retry_at < datetime('now', '-1 minute'))
            ORDER BY created_at ASC 
            LIMIT ?
        """, (limit,))
        
        rows = cursor.fetchall()
        if rows:
            columns = [description[0] for description in cursor.description]
            return [dict(zip(columns, row)) for row in rows]
        return []
    except Exception as e:
        print(f"Error getting failed messages for retry: {e}")
        return []

def mark_message_sent(conn, message_id):
    """
    Mark a message as sent
    
    Args:
        conn: Database connection
        message_id: Message ID to mark as sent
        
    Returns:
        bool: True if successful, False otherwise
        
    Raises:
        Exception: Re-raises database errors for retry handling
    """
    try:
        cursor = conn.cursor()
        cursor.execute("""
            UPDATE message_to_sent_queue 
            SET status = 'sent', sent_at = CURRENT_TIMESTAMP
            WHERE id = ?
        """, (message_id,))
        
        if cursor.rowcount > 0:
            conn.commit()
            return True
        return False
    except Exception as e:
        print(f"Error marking message as sent: {e}")
        raise  # Re-raise for retry handling

def mark_message_failed(conn, message_id, failed_reason, increment_retry=True):
    """
    Mark a message as failed

    Args:
        conn: Database connection
        message_id: Message ID to mark as failed
        failed_reason: Reason for failure
        increment_retry: Whether to increment retry count

    Returns:
        bool: True if successful, False otherwise
        
    Raises:
        Exception: Re-raises database errors for retry handling
    """
    try:
        cursor = conn.cursor()
        if increment_retry:
            cursor.execute("""
                UPDATE message_to_sent_queue 
                SET status = 'failed', failed_reason = ?, retry_count = retry_count + 1, last_retry_at = CURRENT_TIMESTAMP
                WHERE id = ?
            """, (failed_reason, message_id))
        else:
            cursor.execute("""
                UPDATE message_to_sent_queue 
                SET status = 'failed', failed_reason = ?, last_retry_at = CURRENT_TIMESTAMP
                WHERE id = ?
            """, (failed_reason, message_id))

        if cursor.rowcount > 0:
            conn.commit()
            return True
        return False
    except Exception as e:
        print(f"Error marking message as failed: {e}")
        raise  # Re-raise for retry handling

def set_order_cashback_info(conn, order_id, discount_amount: int, points_redeemed: int) -> bool:
    """Set cashback info on an order (discount amount and points redeemed)"""
    try:
        cursor = conn.cursor()
        cursor.execute(
            """
            UPDATE orders
            SET cashback_discount_amount = ?, cashback_points_redeemed = ?
            WHERE order_id = ?
            """,
            (discount_amount, points_redeemed, order_id)
        )
        if cursor.rowcount > 0:
            conn.commit()
            return True
        return False
    except Exception as e:
        print(f"Error setting order cashback info: {e}")
        return False

def update_order_message_ids(conn, order_id, payment_message_id, existing_order_message_id):
    """
    Update both payment and existing order message IDs for an order
    
    Args:
        conn: Database connection
        order_id: Order ID
        payment_message_id: Payment message ID (can be None)
        existing_order_message_id: Existing order message ID (can be None)
        
    Returns:
        bool: True if successful, False otherwise
    """
    try:
        cursor = conn.cursor()
        
        # Build query dynamically based on which IDs are provided
        updates = []
        params = []
        
        if payment_message_id is not None:
            updates.append("payment_message_id = ?")
            params.append(payment_message_id)
            
        if existing_order_message_id is not None:
            updates.append("existing_order_message_id = ?")
            params.append(existing_order_message_id)
            
        if not updates:
            return True  # Nothing to update
            
        params.append(order_id)  # Add order_id for WHERE clause
        
        query = f"""
            UPDATE orders 
            SET {', '.join(updates)}
            WHERE order_id = ?
        """
        
        cursor.execute(query, params)
        
        if cursor.rowcount > 0:
            conn.commit()
            return True
        return False
    except Exception as e:
        print(f"Error updating order message IDs: {e}")
        return False


# ==========================================
# GIFT LICENSE FEATURE FUNCTIONS
# ==========================================

def track_user(conn, user_id, username=None, first_name=None, last_name=None):
    """
    Track or update user information in the users table
    
    Args:
        conn: Database connection
        user_id: User's Telegram ID
        username: User's Telegram username (optional)
        first_name: User's first name (optional)
        last_name: User's last name (optional)
        
    Returns:
        bool: True if successful, False otherwise
    """
    try:
        cursor = conn.cursor()
        
        # Check if user exists
        cursor.execute("SELECT user_id FROM users WHERE user_id = ?", (user_id,))
        exists = cursor.fetchone()
        
        if exists:
            # Update existing user
            cursor.execute("""
                UPDATE users 
                SET username = ?, 
                    first_name = ?, 
                    last_name = ?, 
                    last_seen = CURRENT_TIMESTAMP,
                    is_active = 1
                WHERE user_id = ?
            """, (username, first_name, last_name, user_id))
        else:
            # Insert new user
            cursor.execute("""
                INSERT INTO users (user_id, username, first_name, last_name)
                VALUES (?, ?, ?, ?)
            """, (user_id, username, first_name, last_name))
        
        conn.commit()
        return True
    except Exception as e:
        print(f"Error tracking user: {e}")
        return False
