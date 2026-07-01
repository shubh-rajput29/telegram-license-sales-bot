-- Schema-only export for local development. No production data is included.
-- Keep application tables first, then triggers and indexes so a fresh SQLite
-- database can be created with a single executescript() call.

PRAGMA foreign_keys = ON;

CREATE TABLE blocked_users (
    user_id INTEGER PRIMARY KEY,
    reason TEXT,
    blocked_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    blocked_by INTEGER,
    auto_block INTEGER DEFAULT 1
);

CREATE TABLE bot_message_cleanup (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id INTEGER NOT NULL,
    message_id INTEGER NOT NULL,
    message_type TEXT DEFAULT 'general',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    cleanup_after TIMESTAMP NOT NULL,
    is_deleted INTEGER DEFAULT 0,
    deletion_attempted_at TIMESTAMP NULL,
    deletion_error TEXT NULL
);

CREATE TABLE cashback_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER,
    order_id TEXT,
    points_awarded INTEGER,
    action_type TEXT,
    description TEXT,
    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE orders (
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
    existing_order_message_id INTEGER NULL,
    auto_verify_attempts INTEGER DEFAULT 0,
    last_auto_verify_attempt TEXT,
    auto_verified INTEGER DEFAULT 0,
    needs_notification INTEGER DEFAULT 0,
    auto_verify_failed INTEGER DEFAULT 0,
    auto_verify_failure_reason TEXT,
    notification_sent_at TEXT,
    countdown_stopped INTEGER DEFAULT 0,
    cashback_notification_sent INTEGER DEFAULT 0,
    cashback_points_redeemed INTEGER DEFAULT 0,
    cashback_discount_amount INTEGER DEFAULT 0,
    cashback_restored INTEGER DEFAULT 0
);

CREATE TABLE isnew_check_queue (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    status TEXT DEFAULT 'pending',
    response_text TEXT NULL,
    error_text TEXT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    completed_at TIMESTAMP NULL,
    retry_count INTEGER DEFAULT 0,
    request_source TEXT DEFAULT 'scheduled'
);

CREATE TABLE message_to_sent_queue (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id TEXT,
    telegram_user_id INTEGER,
    amount INTEGER,
    licenses_count INTEGER,
    license_keys TEXT,
    target_bot_username TEXT,
    message_text TEXT,
    status TEXT DEFAULT 'pending',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    sent_at TIMESTAMP NULL,
    retry_count INTEGER DEFAULT 0,
    failed_reason TEXT NULL,
    last_retry_at TIMESTAMP NULL
);

CREATE TABLE shared_files (
    file_id TEXT PRIMARY KEY,
    filename TEXT NOT NULL,
    file_path TEXT NOT NULL,
    size INTEGER NOT NULL,
    extension TEXT NOT NULL,
    uploaded_by INTEGER NOT NULL,
    uploaded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    description TEXT DEFAULT '',
    share_count INTEGER DEFAULT 0,
    last_shared TIMESTAMP NULL
);

CREATE TABLE system_settings (
    setting_key TEXT PRIMARY KEY,
    setting_value TEXT,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_by INTEGER
);

CREATE TABLE user_cashback_points (
    user_id INTEGER PRIMARY KEY,
    total_points INTEGER DEFAULT 0,
    lifetime_points INTEGER DEFAULT 0,
    redemptions_count INTEGER DEFAULT 0,
    last_award_time TIMESTAMP NULL,
    last_redemption_time TIMESTAMP NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    welcome_bonus_awarded INTEGER DEFAULT 0,
    ten_keys_bonus_awarded INTEGER DEFAULT 0
);

CREATE TABLE user_pricing_status (
    user_id INTEGER PRIMARY KEY,
    is_new INTEGER NOT NULL DEFAULT 0,
    price_per_key INTEGER NOT NULL DEFAULT 99,
    source_response TEXT,
    checked_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE users (
    user_id INTEGER PRIMARY KEY,
    username TEXT,
    first_name TEXT,
    last_name TEXT,
    first_seen TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    last_seen TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    is_active INTEGER DEFAULT 1,
    last_license_reminder_at TIMESTAMP NULL
);

CREATE TRIGGER trg_queue_isnew_after_purchase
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
END;

CREATE INDEX idx_blocked_users_user_id ON blocked_users(user_id);
CREATE INDEX idx_cashback_history_timestamp ON cashback_history(timestamp DESC);
CREATE INDEX idx_cashback_history_user_timestamp ON cashback_history(user_id, timestamp DESC);
CREATE INDEX idx_cashback_order ON cashback_history(order_id);
CREATE INDEX idx_cashback_user ON cashback_history(user_id);
CREATE INDEX idx_cleanup_chat_msg ON bot_message_cleanup(chat_id, message_id);
CREATE INDEX idx_cleanup_date ON bot_message_cleanup(created_at);
CREATE INDEX idx_cleanup_schedule ON bot_message_cleanup(cleanup_after, is_deleted);
CREATE INDEX idx_created_at ON orders(created_at);
CREATE INDEX idx_isnew_queue_status ON isnew_check_queue(status);
CREATE INDEX idx_isnew_queue_user ON isnew_check_queue(user_id);
CREATE INDEX idx_message_queue_status_created ON message_to_sent_queue(status, created_at);
CREATE INDEX idx_order_id ON orders(order_id);
CREATE INDEX idx_order_status ON orders(order_status);
CREATE INDEX idx_orders_created_at_status ON orders(created_at, order_status);
CREATE INDEX idx_orders_expires_at ON orders(expires_at);
CREATE INDEX idx_orders_telegram_id_status ON orders(telegram_id, order_status);
CREATE INDEX idx_queue_created_at ON message_to_sent_queue(created_at);
CREATE INDEX idx_queue_order_id ON message_to_sent_queue(order_id);
CREATE INDEX idx_queue_status ON message_to_sent_queue(status);
CREATE INDEX idx_shared_files_extension ON shared_files(extension);
CREATE INDEX idx_shared_files_filename ON shared_files(filename);
CREATE INDEX idx_shared_files_uploader ON shared_files(uploaded_by);
CREATE INDEX idx_telegram_id ON orders(telegram_id);
CREATE INDEX idx_user_points ON user_cashback_points(user_id);
CREATE INDEX idx_user_pricing_checked_at ON user_pricing_status(checked_at);
CREATE INDEX idx_users_username ON users(username);
