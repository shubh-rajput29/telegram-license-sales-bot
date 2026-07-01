#!/usr/bin/env python

# pylint: disable=unused-argument

# This program is dedicated to the public domain under the CC0 license.
"""
License System Telegram Bot.
"""
import asyncio
import base64
import copy
import json
import logging
import os
import random
import sys
import re
import string
import time
import urllib3
import html
from datetime import datetime, timedelta, timezone
from io import BytesIO
from concurrent.futures import ThreadPoolExecutor
import functools
from typing import Optional, Dict, Any, List, Tuple
import pytz
import threading
import sqlite3
from collections import defaultdict, deque
import hashlib
from dataclasses import dataclass
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update, ReplyKeyboardMarkup, KeyboardButton
from logging.handlers import RotatingFileHandler

# Create persistent HTTP session with connection pooling for faster requests
http_session = requests.Session()
retries = Retry(total=3, backoff_factor=0.1, status_forcelist=[500, 502, 503, 504])
adapter = HTTPAdapter(pool_connections=10, pool_maxsize=20, max_retries=retries)
http_session.mount('http://', adapter)
http_session.mount('https://', adapter)
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, ContextTypes, MessageHandler, filters
from telegram.constants import ParseMode
import qrcode
from bs4 import BeautifulSoup
from db.functions import *
from db.functions import has_any_pending_orders, has_ever_purchased, get_setting, set_setting

# Import cashback system functions
from db.cashback_functions import (
    get_user_points, award_cashback_points, check_and_apply_discount,
    redeem_points_for_discount, get_user_cashback_stats
)

# Import advanced caching system
from advanced_cache import bot_cache, cache_result
from revenue_protection import revenue_protector
from cashback_commands import (
    points_command, rewards_history_command, admin_cashback_stats_command,
    admin_reset_user_points_command, admin_toggle_cashback_command,
    admin_cashback_leaderboard_command, admin_cashback_users_command,
    admin_add_cashback_command
)
from auto_verify_bot_integration import (
    check_and_notify_auto_verified_orders,
    admin_auto_verify_status_command
)
from admin_revenue_command import revenue_status_command
from cashback_callbacks import cashback_toggle_callback_handler
from cashback_admin_commands import notify_admin_discount_applied
from pricing_keyboard import create_pricing_inline_keyboard
from gologin_commands import (
    gologin_start, gologin_token_input, gologin_count_input,
    cancel_gologin, GOLOGIN_TOKEN_INPUT, GOLOGIN_COUNT_INPUT
)

# Load environment variables
from dotenv import load_dotenv
# Ensure .env values override any pre-set environment variables (e.g., stale BOT_TOKEN)
load_dotenv(override=True)

# Disable SSL warnings
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# Setup PID directory for process management
pid_directory = "pids"
os.makedirs(pid_directory, exist_ok=True)
PID_FILE = os.path.join(pid_directory, "shubh.pid")

# Configure logging with rotation to prevent unbounded log growth
log_directory = "logs"
os.makedirs(log_directory, exist_ok=True)
log_file_path = os.path.join(log_directory, "shubh.log")

# Use a rotating file handler: ~50MB per file, keep 5 backups (~250MB total)
file_handler = RotatingFileHandler(
    log_file_path,
    maxBytes=50 * 1024 * 1024,
    backupCount=5,
    encoding="utf-8",
)
file_handler.setLevel(logging.INFO)
file_handler.setFormatter(logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s'))

console_handler = logging.StreamHandler()
console_handler.setLevel(logging.INFO)
console_handler.setFormatter(logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s'))

# Configure root logger
logging.basicConfig(
    level=logging.INFO,
    handlers=[file_handler, console_handler]
)
logger = logging.getLogger(__name__)

# Emoji normalization for logs
import unicodedata
EMOJI_MAP = {
    "🚨": "🚨",
    "🔒": "🔒",
    "📁": "📁",
    "📤": "📤",
    "🗑️": "🗑️",
    "🗑️": "🗑️",
    "🧹": "🧹",
    "🧹": "🧹",
    "🧹": "🧹",
    "🔍": "🔍",
    "🚀": "🚀",
    "🧰": "🧰",
    "📝": "📝"
}

def normalize_emojis(text: str) -> str:
    if not isinstance(text, str):
        return text
    # Replace known mappings
    for bad, good in EMOJI_MAP.items():
        if bad in text:
            text = text.replace(bad, good)
    return text

class EmojiLoggerAdapter(logging.LoggerAdapter):
    def process(self, msg, kwargs):
        try:
            msg = normalize_emojis(msg)
        except Exception:
            pass
        return msg, kwargs
logger = EmojiLoggerAdapter(logger, {})

# ==========================================
# OPTIONAL FEATURE IMPORTS
# ==========================================

# Import ultra-fast command optimizations (optional - for high-load scenarios)
try:
    from ultra_fast_commands import UltraFastAnnouncer
    from ultra_fast_responses import ultra_fast_order_response
    ULTRA_FAST_AVAILABLE = True
    logger.info("⚡ Ultra-fast command optimizations loaded")
except ImportError as e:
    ULTRA_FAST_AVAILABLE = False
    logger.debug(f"Ultra-fast optimizations not loaded: {e}")

# Import user chamber system (optional - for 10k+ concurrent users)
try:
    from user_chamber_system import UserChamberManager
    from chamber_integration import initialize_chamber_system, chamber_status_command
    CHAMBER_SYSTEM_AVAILABLE = True
    logger.info("🏛️ User chamber system loaded")
except ImportError as e:
    CHAMBER_SYSTEM_AVAILABLE = False
    logger.debug(f"Chamber system not loaded: {e}")

# Admin helper


def is_admin(user_id: int) -> bool:
    try:
        return int(user_id) in ADMIN_IDS
    except Exception:
        return False



# Bot configuration
BOT_TOKEN = os.getenv("BOT_TOKEN", "")

# SECURITY: ADMIN_IDS must come from .env. Do not add personal IDs here.
ADMIN_IDS_STR = os.getenv("ADMIN_IDS", "")
ADMIN_IDS = [int(x.strip()) for x in ADMIN_IDS_STR.split(",") if x.strip()]

BRAND_NAME = os.getenv("BRAND_NAME", "LicenseHub").strip() or "LicenseHub"
SUPPORT_USERNAME = os.getenv("SUPPORT_USERNAME", "").strip().lstrip("@")
SUPPORT_CONTACT = f"@{SUPPORT_USERNAME}" if SUPPORT_USERNAME else "support"

# Configurable pricing system
PRICE_CONFIG = {
    'per_key_price': 99,  # Default price per license key
'custom_packages': {
        # NOTE: Minimum visible package is 5 tokens; smaller packages are disabled
        5: {'price': 495, 'display_name': '5 TOKEN'},
        10: {'price': 990, 'display_name': '10+2 TOKEN'},
        15: {'price': 1485, 'display_name': '15+3 TOKEN'},
        25: {'price': 2475, 'display_name': '25+5 TOKEN'},
        40: {'price': 3960, 'display_name': '40+8 TOKEN'},
        60: {'price': 5940, 'display_name': '60+12 TOKEN'},
        80: {'price': 7920, 'display_name': '80+16 TOKEN'},
    },
    'show_per_key_price': True,  # Whether to show "Price per key" message
    'currency_symbol': '₹',  # Currency symbol
    'last_updated': None,  # Timestamp of last price update
    'updated_by': None  # Admin who last updated prices
}


DEFAULT_PRICE_CONFIG = {
    'per_key_price': 99,
    'custom_packages': {
        5: {'price': 495, 'display_name': '5 TOKEN'},
        10: {'price': 990, 'display_name': '10+2 TOKEN'},
        15: {'price': 1485, 'display_name': '15+3 TOKEN'},
        25: {'price': 2475, 'display_name': '25+5 TOKEN'},
        40: {'price': 3960, 'display_name': '40+8 TOKEN'},
        60: {'price': 5940, 'display_name': '60+12 TOKEN'},
        80: {'price': 7920, 'display_name': '80+16 TOKEN'},
    },
    'show_per_key_price': True,
    'currency_symbol': '₹',
    'last_updated': None,
    'updated_by': None,
}


def _normalize_price_config(config: dict | None) -> dict:
    """Return a complete PRICE_CONFIG with integer package keys."""
    normalized = copy.deepcopy(DEFAULT_PRICE_CONFIG)
    if isinstance(config, dict):
        normalized.update({k: v for k, v in config.items() if k != 'custom_packages'})
        custom_packages = config.get('custom_packages')
        if isinstance(custom_packages, dict):
            normalized['custom_packages'] = {}
            for count, pkg in custom_packages.items():
                try:
                    count_int = int(count)
                    price = int(pkg.get('price', count_int * int(normalized.get('per_key_price', 99))))
                    display_name = str(pkg.get('display_name') or f"{count_int} TOKEN")
                    normalized['custom_packages'][count_int] = {
                        'price': price,
                        'display_name': display_name,
                    }
                except Exception:
                    continue
    normalized['per_key_price'] = int(float(normalized.get('per_key_price') or 99))
    normalized['show_per_key_price'] = bool(normalized.get('show_per_key_price', True))
    normalized['currency_symbol'] = str(normalized.get('currency_symbol') or '₹')
    return normalized


def load_price_config_from_db() -> None:
    """Load saved price config from system_settings when available."""
    global PRICE_CONFIG
    conn = None
    try:
        conn = get_db_connection()
        saved = get_setting(conn, 'price_config_json', None)
        if saved:
            PRICE_CONFIG = _normalize_price_config(json.loads(saved))
        else:
            PRICE_CONFIG = _normalize_price_config(PRICE_CONFIG)
    except Exception as e:
        logger.warning(f"Could not load saved price config: {e}")
        PRICE_CONFIG = _normalize_price_config(PRICE_CONFIG)
    finally:
        if conn is not None:
            try:
                return_db_connection(conn)
            except Exception:
                pass


def save_price_config_to_db(updated_by: int | None = None) -> bool:
    """Persist current PRICE_CONFIG so pricing survives bot restarts."""
    conn = None
    try:
        conn = get_db_connection()
        payload = json.dumps(PRICE_CONFIG, ensure_ascii=False, sort_keys=True)
        ok = set_setting(conn, 'price_config_json', payload, updated_by)
        return bool(ok)
    except Exception as e:
        logger.error(f"Could not save price config: {e}")
        return False
    finally:
        if conn is not None:
            try:
                return_db_connection(conn)
            except Exception:
                pass


def rebuild_pricing_cache() -> None:
    try:
        ultra_cache._build_ultra_cache()
    except Exception as cache_err:
        logger.warning(f"Failed to rebuild ultra cache after config change: {cache_err}")

# Rate limiting for verify payment button
verify_button_cooldowns = {}  # Store user_id -> last_verify_time

# Track verify payment attempts per order
verify_attempts = {}  # order_id -> attempt_count

# Store pending admin approvals
pending_admin_approvals = {}  # order_id -> approval_data

# Track active orders with countdown timers and QR deletion
active_order_timers = {}  # order_id -> {'task': asyncio.Task, 'message_id': int, 'chat_id': int, 'start_time': datetime, 'payment_url': str}

# Track all messages related to orders for cleanup
order_related_messages = {}  # order_id -> {'suggestion_messages': [message_ids], 'other_messages': [message_ids]}

# Track admin-user conversations (supports multiple parallel chats per admin)
# Structure: admin_id -> {
#   'targets': set[int],               # all user_ids this admin is chatting with
#   'active': Optional[int],           # currently active user_id for outbound messages
#   'conversations': Dict[int, dict],  # per-user conversation metadata
#   'started_at': datetime             # first time admin entered chat mode
# }
active_admin_chats = {}

# Two-way support inbox mapping:
# When a user sends any free-text message, we forward it to admins and remember
# (admin_id, admin_message_id) -> user_id so that admins can simply "reply" to
# the forwarded message to answer the user.
# This enables direct 2-way communication without requiring /chat.
support_reply_map = {}  # (admin_id, message_id) -> user_id

# Track scheduled announcement jobs (in-memory). Note: jobs are not persisted across restarts.
scheduled_announce_jobs = {}  # job_name -> {'type': str, 'created_by': int, 'created_at': datetime}


def get_total_spent_for_user(user_id: int) -> int:
    """Return total real spend for a user in ₹ (completed / verified orders).

    A purchase is counted if:
    - order_status is 'completed' or 'verified', OR
    - payment_verified_at is not NULL.
    """
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT COALESCE(SUM(amount), 0)
            FROM orders
            WHERE telegram_id = ?
              AND (
                    order_status IN ('completed', 'verified')
                 OR payment_verified_at IS NOT NULL
              )
            """,
            (user_id,),
        )
        row = cursor.fetchone()
        return_db_connection(conn)
        return int(row[0] or 0) if row else 0
    except Exception as e:
        try:
            return_db_connection(conn)
        except Exception:
            pass
        logger.debug(f"get_total_spent_for_user failed for {user_id}: {e}")
        return 0

# User flood control for order creation - prevent multiple simultaneous orders
user_order_processing = {}  # user_id -> {'processing': bool, 'last_request': timestamp}

# Track all bot messages for automatic cleanup (in-memory for performance)
bot_message_tracker = {}  # chat_id -> [{'message_id': int, 'timestamp': datetime, 'type': str}]

# Track announcement progress for enhanced reporting
announcement_progress_tracker = {}  # announcement_id -> progress_data

class SecurityManager:
    """Comprehensive security manager to protect against various attacks"""

    def __init__(self):

        # Rate limiting trackers
        self.command_rate_limits = {}  # user_id -> {'command': {'count': int, 'window_start': float}}
        self.global_rate_limits = {}   # ip_address -> rate_data (if available)
        self.verification_attempts = {} # order_id -> {'attempts': int, 'last_attempt': float, 'blocked_until': float}
        # Attack detection
        self.suspicious_activity = {}  # user_id -> {'events': [], 'score': int, 'blocked_until': float}
        self.failed_operations = {}    # user_id -> {'fails': int, 'window_start': float}

        # Resource protection
        self.active_operations = {}    # user_id -> {'count': int, 'operations': set}
        self.blocked_users = set()     # Temporarily blocked user IDs

        # Security event tracking
        self.security_events = []      # List of security events (last 1000)
        self.max_events = 1000         # Keep only last 1000 events
        # Configuration
        self.config = {
'max_commands_per_minute': 5,        # Soft per-command limit (kept for compatibility)
            'max_verify_attempts_per_order': 10, # Verify attempts per order
            'max_concurrent_operations': 3,      # Max concurrent operations per user
            'suspicious_threshold': 50,          # Score threshold for suspicious activity
            'auto_block_duration': 300,          # Auto-block duration in seconds (5 min)
            'max_input_length': 1000,            # Max input string length
            'rate_limit_window': 60,             # Rate limit time window in seconds
            'max_db_queries_per_minute': 50,     # Database query limit per user
            'max_api_calls_per_minute': 30,      # External API call limit per user
            # Aggressive /start spam protection
            'start_spam_window': 3,              # Seconds window to consider /start spam
            'start_spam_threshold': 3,           # Number of /start commands allowed in window
            'start_spam_block_duration': 86400   # Block duration in seconds (1 day)
        }

        # STRICT per-user command limit (hard rule requested by owner):
        # - Max 5 commands in any 60 second window
        # - If exceeded, user is blocked for 20 minutes
        # - During this block, bot MUST stay completely silent for that user
        self.strict_rate_limits = {}  # user_id -> {'timestamps': deque, 'blocked_until': float}
        self.strict_limit_config = {
            'max_commands_per_minute': 5,
            'window_seconds': 60,
            'block_seconds': 20 * 60,  # 20 minutes strict block
        }

        # Hourly per-user response limit (hard cap on how many commands/callbacks
        # we will respond to in any rolling 60-minute window):
        # - Max 30 handled commands/callbacks per user per 60 minutes
        # - After the cap is reached, the bot stays silent for that user
        #   until older entries fall out of the 60-minute window.
        self.hourly_response_limits = {}  # user_id -> {'timestamps': deque, 'last_log': float}
        self.hourly_limit_config = {
            'max_responses_per_hour': 30,
            'window_seconds': 3600,
        }

        # Track short-burst /start usage per user for spam protection
        self.start_spam_tracker = {}  # user_id -> {'count': int, 'first_time': float}

    def log_security_event(self, event_type: str, user_id: int, details: str, severity: str = "INFO"):
        """Log security events with rotation"""
        event = {
            'timestamp': datetime.now(),
            'type': event_type,
            'user_id': user_id,
            'details': details,
            'severity': severity
        }
        self.security_events.append(event)

        # Rotate events to prevent memory issues
        if len(self.security_events) > self.max_events:
            self.security_events = self.security_events[-self.max_events//2:]  # Keep last half

        # Log based on severity
        if severity == "CRITICAL":
            logger.critical(f"🚨 SECURITY ALERT: {event_type} - User {user_id}: {details}")
        elif severity == "WARNING":
            logger.warning(f"⚠️ SECURITY: {event_type} - User {user_id}: {details}")
        else:
            logger.info(f"🔒 SECURITY: {event_type} - User {user_id}: {details}")

    def is_user_blocked(self, user_id: int) -> bool:
        """Check if user is blocked (temporary or permanent).

        Permanent blocks are stored in the database (blocked_users table).
        Temporary blocks are stored in memory via suspicious_activity.
        """
        # First check in-memory permanent/temporary set
        if user_id in self.blocked_users:
            return True

        # Check persistent DB-block list
        try:
            conn = get_db_connection()
            if is_user_blocked_db(conn, user_id):
                # Cache in memory for faster subsequent checks
                self.blocked_users.add(user_id)
                return_db_connection(conn)
                return True
            return_db_connection(conn)
        except Exception as e:
            logger.error(f"Error checking blocked user in DB: {e}")

        # Check suspicious activity auto-block (time-limited)
        if user_id in self.suspicious_activity:
            blocked_until = self.suspicious_activity[user_id].get('blocked_until', 0)
            if time.time() < blocked_until:
                return True
            else:
                # Unblock user - timeout expired
                self.suspicious_activity[user_id]['blocked_until'] = 0
        return False

    def check_strict_command_limit(self, user_id: int) -> bool:
        """Strict per-user command limit — PERMANENTLY DISABLED."""
        return True

    def check_hourly_response_limit(self, user_id: int) -> bool:
        """Hourly per-user response cap — PERMANENTLY DISABLED."""
        return True

    def check_rate_limit(self, user_id: int, command: str) -> bool:
        """Check if user exceeds *soft* per-command rate limits.

        NOTE: The hard per-user limits (5 commands/minute with 20-minute
        block, and 30 commands/callbacks per hour) are enforced by the
        higher-level wrappers (``secure_command`` / ``secure_callback``)
        via ``check_strict_command_limit`` and
        ``check_hourly_response_limit``. This function only maintains the
        legacy per-command counters and /start spam protection.
        """
        current_time = time.time()

        # Initialize user rate limit tracking (soft, per-command)
        if user_id not in self.command_rate_limits:
            self.command_rate_limits[user_id] = {}
        if command not in self.command_rate_limits[user_id]:
            self.command_rate_limits[user_id][command] = {'count': 0, 'window_start': current_time}
        rate_data = self.command_rate_limits[user_id][command]

        # Reset window if expired
        if current_time - rate_data['window_start'] > self.config['rate_limit_window']:
            rate_data['count'] = 0
            rate_data['window_start'] = current_time

        # Special aggressive protection for /start spam: if a single user sends
        # too many /start commands in a very short window, block them
        # completely for a full day.
        if command == "start":
            window = self.config.get('start_spam_window', 3)
            threshold = self.config.get('start_spam_threshold', 3)
            tracker = self.start_spam_tracker.get(user_id)

            # Start a new window if none exists or the old one expired
            if not tracker or (current_time - tracker['first_time']) > window:
                tracker = {'count': 0, 'first_time': current_time}

            tracker['count'] += 1
            self.start_spam_tracker[user_id] = tracker

            if tracker['count'] >= threshold:
                block_seconds = self.config.get('start_spam_block_duration', 1800)
                blocked_until = current_time + block_seconds

                # Ensure suspicious activity entry exists and set explicit block
                if user_id not in self.suspicious_activity:
                    self.suspicious_activity[user_id] = {
                        'events': [],
                        'score': 0,
                        'blocked_until': blocked_until,
                    }
                else:
                    self.suspicious_activity[user_id]['blocked_until'] = blocked_until

                # Log short-term block
                self.log_security_event(
                    "START_SPAM_BLOCK",
                    user_id,
                    f"Received {tracker['count']} /start commands in "
                    f"{current_time - tracker['first_time']:.2f}s - blocking for "
                    f"{int(block_seconds / 60)} minutes",
                    "CRITICAL",
                )

                # If this user has never purchased any key, also apply a permanent DB-level block
                try:
                    conn = get_db_connection()
                    if not has_ever_purchased(conn, user_id):
                        add_blocked_user(
                            conn,
                            user_id,
                            reason="Auto-blocked for /start spam without any purchase",
                            blocked_by=None,
                            auto_block=True,
                        )
                        # Cache in memory as permanently blocked
                        self.blocked_users.add(user_id)
                        self.log_security_event(
                            "PERMANENT_SPAM_BLOCK",
                            user_id,
                            "User auto-blocked permanently for /start spam with no purchase history",
                            "CRITICAL",
                        )
                    return_db_connection(conn)
                except Exception as e:
                    logger.error(f"Failed to apply permanent spam block for user {user_id}: {e}")

                return False

        # Check generic per-minute limit
        if rate_data['count'] >= self.config['max_commands_per_minute']:
            self.log_security_event(
                "RATE_LIMIT_EXCEEDED", user_id, 
                f"Command: {command}, Count: {rate_data['count']}", "WARNING"
            )
            self.add_suspicious_activity(user_id, "rate_limit_exceeded", 10)
            return False

        # Increment counter
        rate_data['count'] += 1
        return True

    def check_verification_attempts(self, order_id: str, user_id: int) -> bool:
        """Check verification attempt limits per order"""
        current_time = time.time()
        if order_id not in self.verification_attempts:
            self.verification_attempts[order_id] = {'attempts': 0, 'last_attempt': 0, 'blocked_until': 0}
        attempt_data = self.verification_attempts[order_id]
        # Check if blocked
        if current_time < attempt_data['blocked_until']:
            self.log_security_event(
                "VERIFICATION_BLOCKED", user_id, 
                f"Order {order_id} - Too many attempts, blocked until {datetime.fromtimestamp(attempt_data['blocked_until'])}", 
                "WARNING"
            )
            return False

        # Reset if window expired (1 hour)
        if current_time - attempt_data['last_attempt'] > 3600:
            attempt_data['attempts'] = 0
        # Check limit
        if attempt_data['attempts'] >= self.config['max_verify_attempts_per_order']:

            # Block for 30 minutes
            attempt_data['blocked_until'] = current_time + 1800
            self.log_security_event(
                "VERIFICATION_LIMIT_EXCEEDED", user_id, 
                f"Order {order_id} - {attempt_data['attempts']} attempts, blocking for 30 minutes", 
                "CRITICAL"
            )
            self.add_suspicious_activity(user_id, "verification_spam", 25)
            return False
        # Record attempt
        attempt_data['attempts'] += 1
        attempt_data['last_attempt'] = current_time
        return True

    def add_suspicious_activity(self, user_id: int, activity_type: str, score: int):
        """Add suspicious activity score"""
        if user_id not in self.suspicious_activity:
            self.suspicious_activity[user_id] = {'events': [], 'score': 0, 'blocked_until': 0}
        activity = self.suspicious_activity[user_id]
        activity['events'].append({'type': activity_type, 'timestamp': time.time(), 'score': score})
        activity['score'] += score

        # Clean old events (older than 1 hour)
        current_time = time.time()
        activity['events'] = [e for e in activity['events'] if current_time - e['timestamp'] < 3600]

        # Recalculate score from recent events
        activity['score'] = sum(e['score'] for e in activity['events'])

        # Auto-block if score too high
        if activity['score'] >= self.config['suspicious_threshold']:
            activity['blocked_until'] = current_time + self.config['auto_block_duration']
            self.log_security_event(
                "AUTO_BLOCKED", user_id, 
                f"Suspicious score: {activity['score']}, blocked for {self.config['auto_block_duration']} seconds", 
                "CRITICAL"
            )

    def validate_input(self, input_str: str, field_name: str = "input") -> bool:
        """Validate input strings for security"""
        if not isinstance(input_str, str):
            return False
        # Length check
        if len(input_str) > self.config['max_input_length']:
            return False

        # Basic SQL injection patterns
        dangerous_patterns = [
            r'[\'";].*(--)|(;)|(\|)|(\*)|(\%)',  # SQL injection
            r'<script[^>]*>.*?</script>',        # XSS
            r'javascript:',                      # XSS
            r'vbscript:',                        # XSS
            r'onload\s*=',                       # XSS
            r'onerror\s*=',                      # XSS
            r'\\\\|\\/'                       # Path traversal
        ]
        for pattern in dangerous_patterns:
            if re.search(pattern, input_str, re.IGNORECASE):
                return False
        return True

    def check_concurrent_operations(self, user_id: int, operation_type: str) -> bool:
        """Check concurrent operation limits"""
        if user_id not in self.active_operations:
            self.active_operations[user_id] = {'count': 0, 'operations': set()}
        ops = self.active_operations[user_id]
        if len(ops['operations']) >= self.config['max_concurrent_operations']:
            self.log_security_event(
                "CONCURRENT_LIMIT", user_id, 
                f"Operation: {operation_type}, Active: {len(ops['operations'])}", "WARNING"
            )
            self.add_suspicious_activity(user_id, "concurrent_abuse", 5)
            return False
        ops['operations'].add(operation_type)
        return True

    def release_operation(self, user_id: int, operation_type: str):
        """Release a concurrent operation"""
        if user_id in self.active_operations:
            self.active_operations[user_id]['operations'].discard(operation_type)

    def get_security_summary(self) -> Dict[str, Any]:
        """Get security summary for admin monitoring"""
        current_time = time.time()

        # Count recent events
        recent_events = [e for e in self.security_events if current_time - e['timestamp'].timestamp() < 3600]

        # Count blocked users
        blocked_count = len(self.blocked_users)
        auto_blocked = sum(1 for s in self.suspicious_activity.values() if s['blocked_until'] > current_time)

        # Count active rate limits
        active_limits = sum(1 for user_limits in self.command_rate_limits.values() 
                          for rate_data in user_limits.values() 
                          if current_time - rate_data['window_start'] < 60)
        return {
            'total_security_events': len(self.security_events),
            'recent_events_1h': len(recent_events),
            'blocked_users': blocked_count,
            'auto_blocked_users': auto_blocked,
            'active_rate_limits': active_limits,
            'verification_blocks': sum(1 for v in self.verification_attempts.values() if v['blocked_until'] > current_time),
            'suspicious_users': len([u for u, s in self.suspicious_activity.items() if s['score'] > 20])
        }

# Initialize security manager
security_manager = SecurityManager()

# ==========================================

# FILE MANAGEMENT UTILITIES

# Secure file handling for ZIP and PDF sharing

# ==========================================


# Initialize file manager
# Global /start attack monitor (lightweight, to protect peak hours)
START_ATTACK_MONITOR = {
    'timestamps': deque(maxlen=600),  # last ~600 /start calls
    'attack_active': False,
    'last_admin_notify': 0.0,
}

START_ATTACK_CONFIG = {
    'window_seconds': 60,     # look at last 60 seconds
    'threshold': 40,          # if >= 40 /start in window, treat as attack
    'notify_cooldown': 300,   # notify admins at most once every 5 minutes
}

# Security Decorators

def secure_command(command_name: str, admin_only: bool = False, require_concurrent_check: bool = True):
    """Security decorator for command handlers.

    Key rules:
    - Admins are NEVER silently rate-limited by the strict per-user limiter.
    - Admin-only permission check runs *before* strict/user-level checks so
      unauthorized users always get a clear error instead of silence.
    """

    def decorator(func):
        @functools.wraps(func)
        async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE, *args, **kwargs):
            user_id = update.effective_user.id if update.effective_user else 0
            is_admin_user = is_admin(user_id)
            try:
                # 0) Lightweight global /start flood detection & admin notification
                if command_name == "start" and not is_admin_user:
                    now = time.time()
                    mon = START_ATTACK_MONITOR
                    ts = mon['timestamps']
                    # Append and trim window
                    ts.append(now)
                    window = START_ATTACK_CONFIG['window_seconds']
                    while ts and now - ts[0] > window:
                        ts.popleft()
                    threshold = START_ATTACK_CONFIG['threshold']
                    if len(ts) >= threshold:
                        # Enter attack mode
                        if not mon['attack_active']:
                            mon['attack_active'] = True
                        # Notify admins if cooldown elapsed
                        if now - mon['last_admin_notify'] > START_ATTACK_CONFIG['notify_cooldown']:
                            mon['last_admin_notify'] = now
                            alert = (
                                "🚨 High /start traffic detected.\n"
                                f"Count in last {window}s: {len(ts)} (threshold: {threshold}).\n"
                                "Bot will apply stricter limits for non-admins during this period."
                            )
                            for admin_id in ADMIN_IDS:
                                try:
                                    await safe_send_message(context, chat_id=admin_id, text=alert)
                                except Exception as e_notify:
                                    logger.warning(f"Failed to send /start attack alert to admin {admin_id}: {e_notify}")
                        # During active attack: for very bursty users, silently drop extra /start
                        # Let existing per-user strict limiter handle most of the protection.
                    else:
                        # If below half threshold, consider attack over
                        if mon['attack_active'] and len(ts) < max(5, threshold // 2):
                            mon['attack_active'] = False

                # 1) Admin-only permission check first (no silent drop)
                if admin_only and not is_admin_user:
                    security_manager.log_security_event(
                        "UNAUTHORIZED_ADMIN_ATTEMPT", user_id, f"Attempted admin command: {command_name}", "WARNING"
                    )
                    security_manager.add_suspicious_activity(user_id, "admin_attempt", 15)
                    await update.message.reply_text("❌ You don't have permission to use this command.")
                    return

                # 2) Apply strict & normal rate limiting ONLY to non-admins
                if not is_admin_user:
                    # STRICT per-user command limit (non-admins only):
                    # - Max 5 commands per 60 seconds
                    # - If exceeded, block for 20 minutes with NO responses
                    if not security_manager.check_strict_command_limit(user_id):
                        # User is strictly rate-limited; stay completely silent
                        return

                    # HARD hourly cap: max 30 handled commands/callbacks per user
                    # in any rolling 60-minute window. Once reached, we stay
                    # silent for that user until the window naturally resets.
                    if not security_manager.check_hourly_response_limit(user_id):
                        return

                    # Check if user is blocked
                    if security_manager.is_user_blocked(user_id):
                        security_manager.log_security_event(
                            "BLOCKED_USER_ATTEMPT", user_id, f"Attempted to use {command_name}", "WARNING"
                        )
                        await update.message.reply_text(
                            "⚠️ You are temporarily blocked due to suspicious activity. Please try again later."
                        )
                        return

                    # Check rate limits (soft per-command limit)
                    if not security_manager.check_rate_limit(user_id, command_name):
                        await update.message.reply_text(
                            "⚠️ Too many requests. Please wait a moment before trying again."
                        )
                        return

                # 3) Concurrent operation check (still applies to everyone)
                if require_concurrent_check:
                    if not security_manager.check_concurrent_operations(user_id, command_name):
                        await update.message.reply_text(
                            "⚠️ You have too many active operations. Please wait for them to complete."
                        )
                        return

                # 4) Input validation for text commands
                if update.message and update.message.text:
                    if not security_manager.validate_input(update.message.text, "command_input"):
                        security_manager.log_security_event(
                            "MALICIOUS_INPUT", user_id, f"Invalid input in {command_name}: {update.message.text[:100]}", "CRITICAL"
                        )
                        security_manager.add_suspicious_activity(user_id, "malicious_input", 30)
                        await update.message.reply_text("❌ Invalid input detected.")
                        return

                # 5) Log successful command execution
                security_manager.log_security_event(
                    "COMMAND_EXECUTED", user_id, f"Successfully executed: {command_name}", "INFO"
                )

                # 6) Execute the original function
                try:
                    result = await func(update, context, *args, **kwargs)
                    return result
                finally:
                    # Release concurrent operation
                    if require_concurrent_check:
                        security_manager.release_operation(user_id, command_name)
            except Exception as e:
                # Log error without exposing details
                security_manager.log_security_event(
                    "COMMAND_ERROR", user_id, f"Error in {command_name}: {str(e)[:200]}", "WARNING"
                )
                logger.error(f"Security-wrapped command error in {command_name}: {e}")

                # Release operation on error
                if require_concurrent_check:
                    security_manager.release_operation(user_id, command_name)

                # Send generic error message
                try:
                    await update.message.reply_text(
                        "❌ An error occurred while processing your request. Please try again later."
                    )
                except Exception:
                    pass  # Ignore if we can't send error message
                return None
        return wrapper
    return decorator

def secure_callback(callback_name: str, require_verification_check: bool = True, admin_only: bool = False):
    """Security decorator for callback query handlers"""

    def decorator(func):
        @functools.wraps(func)
        async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE, *args, **kwargs):
            user_id = update.effective_user.id if update.effective_user else 0
            is_admin_user = is_admin(user_id)
            try:

                # When lockdown is ON, ignore inline keyboard callbacks from users
                # who have never purchased, same as /start lockdown behaviour.
                # Admins ALWAYS bypass lockdown.
                # Callbacks bypass lockdown only for users who spent ₹99 or bought at least one key.
                if not is_admin_user:
                    conn = None
                    try:
                        conn = get_db_connection()
                        lockdown_mode = get_setting(conn, 'attack_lockdown_mode', 'off') or 'off'
                        if lockdown_mode.lower() == 'on':
                            total_spent = get_total_spent_for_user(user_id)
                            has_basic_purchase = has_ever_purchased(conn, user_id) or (total_spent >= 99)
                            if not has_basic_purchase:
                                logger.info(f"LOCKDOWN: Ignoring callback from non-buyer user {user_id} ({callback_name})")
                                return
                    except Exception as e_l:
                        logger.error(f"Error checking lockdown mode for callback: {e_l}")
                    finally:
                        if conn is not None:
                            return_db_connection(conn)

                # Apply the same STRICT per-user limit to callback interactions.
                # If a user is over the limit or currently blocked, we stay
                # completely silent and do NOT even answer the callback.
                if not security_manager.check_strict_command_limit(user_id):
                    return

                # Also enforce the per-user hourly cap (30 commands/callbacks
                # per rolling 60-minute window). When the cap is reached we
                # stay silent for additional callbacks from that user.
                if not security_manager.check_hourly_response_limit(user_id):
                    return

                # Determine if this is an admin-only callback
                cb_data = (update.callback_query.data or "") if update.callback_query else ""
                admin_button = admin_only or callback_name.startswith("admin_") or cb_data.startswith("admin_") or cb_data.startswith("admin:") or ("admin" in cb_data and ":" in cb_data)

                # Admin gating: block non-admins from admin buttons
                if admin_button and not is_admin_user:
                    security_manager.log_security_event(
                        "UNAUTHORIZED_ADMIN_CALLBACK", user_id, f"Attempted admin callback: {callback_name} ({cb_data})", "WARNING"
                    )
                    await update.callback_query.answer("❌ Admins only.", show_alert=True)
                    return

                # Admins bypass blocks and rate limits for admin buttons
                if not (admin_button and is_admin_user):
                    # Check if user is blocked
                    if security_manager.is_user_blocked(user_id):
                        security_manager.log_security_event(
                            "BLOCKED_USER_CALLBACK", user_id, f"Attempted callback: {callback_name}", "WARNING"
                        )
                        await update.callback_query.answer("⚠️ You are temporarily blocked.", show_alert=True)
                        return
                    # Check rate limits
                    if not security_manager.check_rate_limit(user_id, f"callback_{callback_name}"):
                        await update.callback_query.answer("⚠️ Too many requests.", show_alert=True)
                        return

                # Verification-specific checks (skip for admin buttons used by admins)
                if require_verification_check and ("verify_" in callback_name or "verify_" in cb_data) and not (admin_button and is_admin_user):
                    if cb_data and "verify_" in cb_data:
                        order_id = cb_data.replace("verify_", "")
                        if not security_manager.check_verification_attempts(order_id, user_id):
                            await update.callback_query.answer(
                                "⚠️ Too many verification attempts for this order.", show_alert=True
                            )
                            return

                # Execute the original function
                result = await func(update, context, *args, **kwargs)
                return result
            except Exception as e:

                # Log error without exposing details
                security_manager.log_security_event(
                    "CALLBACK_ERROR", user_id, f"Error in {callback_name}: {str(e)[:200]}", "WARNING"
                )
                logger.error(f"Security-wrapped callback error in {callback_name}: {e}")

                # Send generic error message
                try:
                    await update.callback_query.answer("❌ An error occurred.", show_alert=True)
                except Exception:
                    pass
                return None
        return wrapper
    return decorator

class AutoCleanupManager:
    """Manages automatic chat cleanup after 2-3 days with maintenance-resistant database persistence"""

    def __init__(self, cleanup_days=1):
        self.cleanup_days = cleanup_days
        self.cleanup_task = None
        self.messages_cleaned_today = 0
        self.last_cleanup_date = datetime.now().date()
        self.is_running = False
        self.db_initialized = False

        # Initialize database storage for persistent tracking
        self._initialize_cleanup_database()

    def _initialize_cleanup_database(self):
        """Initialize database table for persistent message tracking"""
        try:
            conn = get_db_connection()
            cursor = conn.cursor()

            # Create table for persistent message tracking
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS bot_message_cleanup (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    chat_id INTEGER NOT NULL,
                    message_id INTEGER NOT NULL,
                    message_type TEXT DEFAULT 'general',
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    cleanup_after TIMESTAMP NOT NULL,
                    is_deleted INTEGER DEFAULT 0,
                    deletion_attempted_at TIMESTAMP NULL,
                    deletion_error TEXT NULL
                )
            """)

            # Create indexes for efficient queries
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_cleanup_chat_msg ON bot_message_cleanup(chat_id, message_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_cleanup_schedule ON bot_message_cleanup(cleanup_after, is_deleted)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_cleanup_date ON bot_message_cleanup(created_at)")
            conn.commit()
            return_db_connection(conn)
            self.db_initialized = True
            logger.info("🧹 Persistent message tracking database initialized")
        except Exception as e:
            logger.error(f"❌ Failed to initialize cleanup database: {e}")
            self.db_initialized = False

    @staticmethod
    def _is_permanent_delete_error(error: Exception) -> bool:
        """Return True for Telegram delete failures that will not succeed on retry."""
        error_text = str(error).lower()
        return any(
            signal in error_text
            for signal in (
                "message can't be deleted for everyone",
                "message to delete not found",
                "chat not found",
                "forbidden: user is deactivated",
                "bot was blocked by the user",
            )
        )

    def track_message(
        self,
        chat_id: int,
        message_id: int,
        message_type: str = "general",
        ttl_seconds: int | None = None,
    ):
        """Track a bot message for future cleanup with dual storage (memory + database).

        Args:
            chat_id: Telegram chat ID where the message was sent.
            message_id: Telegram message ID to be cleaned up later.
            message_type: Logical type label (e.g. "general", "announcement").
            ttl_seconds: Optional time-to-live override in seconds. If omitted,
                the manager's ``cleanup_days`` setting is used.
        """
        current_time = datetime.now()
        if ttl_seconds is not None and ttl_seconds > 0:
            cleanup_time = current_time + timedelta(seconds=ttl_seconds)
        else:
            cleanup_time = current_time + timedelta(days=self.cleanup_days)

        # Store in memory for performance (existing logic)
        if chat_id not in bot_message_tracker:
            bot_message_tracker[chat_id] = []
        bot_message_tracker[chat_id].append({
            'message_id': message_id,
            'timestamp': current_time,
            'type': message_type,
            'cleanup_time': cleanup_time,
        })

        # Keep only last 100 messages per chat in memory to prevent memory issues
        if len(bot_message_tracker[chat_id]) > 100:
            bot_message_tracker[chat_id] = bot_message_tracker[chat_id][-100:]

        # Store in database for persistence (maintenance-resistant)
        if self.db_initialized:
            try:
                conn = get_db_connection()
                cursor = conn.cursor()

                # Insert with cleanup schedule
                cursor.execute("""
                    INSERT INTO bot_message_cleanup 
                    (chat_id, message_id, message_type, created_at, cleanup_after)
                    VALUES (?, ?, ?, ?, ?)
                """, (chat_id, message_id, message_type, current_time.isoformat(), cleanup_time.isoformat()))
                conn.commit()
                return_db_connection(conn)
                logger.debug(f"🧹 Message {message_id} in chat {chat_id} scheduled for cleanup at {cleanup_time}")
            except Exception as e:
                logger.warning(f"⚠️ Failed to store message {message_id} in cleanup database: {e}")

    async def startup_catch_up_cleanup(self, context: ContextTypes.DEFAULT_TYPE):
        """Perform catch-up cleanup on startup to handle messages scheduled during downtime with batching and timeout protection"""
        if not self.db_initialized:
            logger.warning("⚠️ Cannot perform catch-up cleanup: database not initialized")
            return
        startup_start_time = time.time()
        max_startup_cleanup_time = 30  # Maximum 30 seconds for startup cleanup
        try:
            logger.info("🧹 Performing startup catch-up cleanup for messages scheduled during downtime...")
            conn = get_db_connection()
            cursor = conn.cursor()

            # Find overdue messages with LIMIT to prevent overwhelming startup
            current_time = datetime.now()
            cursor.execute("""
                SELECT COUNT(*) FROM bot_message_cleanup 
                WHERE cleanup_after <= ? AND is_deleted = 0
            """, (current_time.isoformat(),))
            total_overdue = cursor.fetchone()[0] or 0
            if total_overdue == 0:
                logger.info("✅ No overdue messages found - system was maintained properly")
                return_db_connection(conn)
                return

            # Process in smaller batches to prevent startup hanging
            batch_size = min(100, total_overdue)  # Max 100 messages per batch
            max_batches_at_startup = 5  # Maximum 5 batches (500 messages) at startup
            logger.info(f"🧹 Found {total_overdue} overdue messages - processing {min(batch_size * max_batches_at_startup, total_overdue)} at startup")
            cursor.execute("""
                SELECT chat_id, message_id, message_type, created_at, cleanup_after
                FROM bot_message_cleanup 
                WHERE cleanup_after <= ? AND is_deleted = 0
                ORDER BY cleanup_after ASC
                LIMIT ?
            """, (current_time.isoformat(), batch_size * max_batches_at_startup))
            overdue_messages = cursor.fetchall()
            return_db_connection(conn)

            # Process in batches with timeout protection
            cleaned_count = 0
            failed_count = 0
            batch_count = 0
            for i in range(0, len(overdue_messages), batch_size):
                # Check timeout
                elapsed_time = time.time() - startup_start_time
                if elapsed_time > max_startup_cleanup_time:
                    logger.warning(f"⏰ Startup cleanup timeout reached ({max_startup_cleanup_time}s) - stopping early")
                    remaining_messages = len(overdue_messages) - i
                    logger.info(f"📝 {remaining_messages} messages will be cleaned in next scheduled cleanup cycle")
                    break
                batch = overdue_messages[i:i + batch_size]
                batch_count += 1
                batch_cleaned = 0
                batch_failed = 0
                logger.info(f"🧹 Processing cleanup batch {batch_count}/{min(max_batches_at_startup, (len(overdue_messages) + batch_size - 1) // batch_size)} ({len(batch)} messages)")

                # Process batch with individual message timeout
                for chat_id, message_id, msg_type, created_at, cleanup_after in batch:
                    try:
                        # Quick timeout check for individual message
                        if time.time() - startup_start_time > max_startup_cleanup_time:
                            break

                        # Try to delete the message with timeout
                        delete_task = asyncio.create_task(
                            context.bot.delete_message(chat_id=chat_id, message_id=message_id)
                        )
                        try:
                            await asyncio.wait_for(delete_task, timeout=2.0)  # 2 second timeout per message
                        except asyncio.TimeoutError:
                            delete_task.cancel()
                            raise Exception("Message deletion timeout")

                        # Mark as deleted in database
                        conn = get_db_connection()
                        cursor = conn.cursor()
                        cursor.execute("""
                            UPDATE bot_message_cleanup 
                            SET is_deleted = 1, deletion_attempted_at = ?
                            WHERE chat_id = ? AND message_id = ?
                        """, (current_time.isoformat(), chat_id, message_id))
                        conn.commit()
                        return_db_connection(conn)
                        batch_cleaned += 1

                        # Small delay to prevent rate limiting
                        if batch_cleaned % 10 == 0:
                            await asyncio.sleep(0.1)
                    except Exception as e:
                        batch_failed += 1
                        is_permanent = self._is_permanent_delete_error(e)
                        # Mark deletion attempt with error (non-blocking)
                        try:
                            conn = get_db_connection()
                            cursor = conn.cursor()
                            if is_permanent:
                                cursor.execute("""
                                    UPDATE bot_message_cleanup 
                                    SET is_deleted = 1,
                                        deletion_attempted_at = ?,
                                        deletion_error = ?
                                    WHERE chat_id = ? AND message_id = ?
                                """, (current_time.isoformat(), str(e)[:255], chat_id, message_id))
                            else:
                                cursor.execute("""
                                    UPDATE bot_message_cleanup 
                                    SET deletion_attempted_at = ?, deletion_error = ?
                                    WHERE chat_id = ? AND message_id = ?
                                """, (current_time.isoformat(), str(e)[:255], chat_id, message_id))
                            conn.commit()
                            return_db_connection(conn)
                        except:
                            pass

                        # Only log non-routine errors
                        error_msg = str(e).lower()
                        if not is_permanent and "timeout" not in error_msg:
                            logger.debug(f"⚠️ Could not delete overdue message {message_id} from chat {chat_id}: {e}")
                cleaned_count += batch_cleaned
                failed_count += batch_failed
                # Progress update
                if batch_count % 2 == 0:  # Every 2 batches
                    logger.info(f"🧹 Batch {batch_count} completed: {batch_cleaned} cleaned, {batch_failed} failed (Total: {cleaned_count}/{len(overdue_messages)})")

                # Brief pause between batches
                if i + batch_size < len(overdue_messages):  # Not the last batch
                    await asyncio.sleep(0.2)
            self.messages_cleaned_today += cleaned_count
            total_time = time.time() - startup_start_time
            if total_overdue > len(overdue_messages):
                remaining = total_overdue - len(overdue_messages)
                logger.info(f"✅ Startup catch-up cleanup completed: {cleaned_count} cleaned, {failed_count} failed ({total_time:.1f}s)")
                logger.info(f"📝 {remaining} remaining messages will be cleaned in next scheduled cleanup cycle")
            else:
                logger.info(f"✅ Startup catch-up cleanup completed: {cleaned_count} cleaned, {failed_count} failed ({total_time:.1f}s)")
        except Exception as e:
            logger.error(f"❌ Error during startup catch-up cleanup: {e}")
            # Don't let startup cleanup errors prevent bot startup
            logger.info("🚀 Continuing with bot startup despite cleanup errors...")

    async def start_cleanup_scheduler(self, context: ContextTypes.DEFAULT_TYPE):
        """Start the automatic cleanup scheduler with startup catch-up"""
        if self.is_running:
            return

        # Perform startup catch-up cleanup first
        await self.startup_catch_up_cleanup(context)
        self.is_running = True
        self.cleanup_task = asyncio.create_task(self._cleanup_loop(context))
        logger.info(f"🧹 Auto-cleanup scheduler started (cleanup after {self.cleanup_days} days)")

    async def _cleanup_loop(self, context: ContextTypes.DEFAULT_TYPE):
        """Main cleanup loop - runs every ~10 seconds with database maintenance"""
        cleanup_cycles = 0
        while self.is_running:
            try:
                await self.perform_cleanup(context)
                cleanup_cycles += 1

                # Perform database maintenance roughly every 6 hours
                # (6h / 10s ≈ 2160 cycles)
                if cleanup_cycles % 2160 == 0:
                    await self.maintain_database()

                # Short interval so short-TTL messages (like announcements)
                # are deleted very close to their scheduled time.
                await asyncio.sleep(10)
            except asyncio.CancelledError:
                logger.info("🧹 Cleanup scheduler cancelled")
                break
            except Exception as e:
                logger.error(f"🧹 Cleanup scheduler error: {e}")
                await asyncio.sleep(30 * 60)  # Wait 30 minutes on error

    def _get_database_cleanup_stats(self):
        """Get statistics about tracked messages in the database."""
        stats = {
            'pending_cleanup': 0,
            'total_tracked': 0
        }
        if not self.db_initialized:
            return stats
        try:

            # Get count of all tracked messages
            conn = get_db_connection()
            cursor = conn.cursor()
            total_result = cursor.execute(
                "SELECT COUNT(*) FROM bot_message_cleanup WHERE is_deleted = 0"
            ).fetchone()
            stats['total_tracked'] = total_result[0] if total_result else 0

            # Get count of pending cleanup messages
            current_time = datetime.now()
            pending_result = cursor.execute(
                "SELECT COUNT(*) FROM bot_message_cleanup WHERE cleanup_after <= ? AND is_deleted = 0",
                (current_time.isoformat(),)
            ).fetchone()
            stats['pending_cleanup'] = pending_result[0] if pending_result else 0
            return_db_connection(conn)
        except Exception as e:
            logger.error(f"Error getting database cleanup stats: {e}")
        return stats

    async def maintain_database(self):
        """Perform database maintenance - remove old completed/failed cleanup records"""
        if not self.db_initialized:
            return
        try:
            conn = get_db_connection()
            cursor = conn.cursor()

            # Remove records older than 7 days (whether successful or failed)
            week_ago = datetime.now() - timedelta(days=7)

            # Count before cleanup
            cursor.execute("SELECT COUNT(*) FROM bot_message_cleanup WHERE created_at < ?", (week_ago,))
            old_count = cursor.fetchone()[0] or 0

            # Remove old records to prevent database bloat
            cursor.execute(
                "DELETE FROM bot_message_cleanup WHERE created_at < ? OR (is_deleted = 1 AND deletion_attempted_at < ?)",
                (week_ago, week_ago)
            )
            deleted_count = cursor.rowcount
            conn.commit()
            return_db_connection(conn)
            if deleted_count > 0:
                logger.info(f"🗑️ Database maintenance: Removed {deleted_count} old cleanup records")
        except Exception as e:
            logger.error(f"Error during database maintenance: {e}")

    async def perform_cleanup(self, context: ContextTypes.DEFAULT_TYPE):
        """Perform the actual message cleanup using database storage (maintenance-resistant)"""
        try:
            current_time = datetime.now()
            cleaned_count = 0
            failed_count = 0
            total_checked = 0

            # Reset daily counter if it's a new day
            if current_time.date() != self.last_cleanup_date:
                self.messages_cleaned_today = 0
                self.last_cleanup_date = current_time.date()
            logger.info(f"🧹 Starting scheduled cleanup at {current_time.strftime('%Y-%m-%d %H:%M:%S')}")

            # Use database for reliable cleanup (maintenance-resistant)
            if self.db_initialized:

                # Get messages due for cleanup from database
                conn = get_db_connection()
                cursor = conn.cursor()
                # Select all messages whose scheduled cleanup time has passed
                cursor.execute("""
                    SELECT chat_id, message_id, message_type, created_at, cleanup_after
                    FROM bot_message_cleanup 
                    WHERE cleanup_after <= ? AND is_deleted = 0
                    ORDER BY cleanup_after ASC
                    LIMIT 1000
                """, (current_time.isoformat(),))
                due_messages = cursor.fetchall()
                return_db_connection(conn)
                total_checked = len(due_messages)
                logger.info(f"🔍 Found {total_checked} messages due for cleanup")

                # Process messages due for cleanup
                for chat_id, message_id, msg_type, created_at, cleanup_after in due_messages:
                    try:

                        # Try to delete the message
                        await context.bot.delete_message(chat_id=chat_id, message_id=message_id)

                        # Mark as deleted in database
                        conn = get_db_connection()
                        cursor = conn.cursor()
                        cursor.execute("""
                            UPDATE bot_message_cleanup 
                            SET is_deleted = 1, deletion_attempted_at = ?
                            WHERE chat_id = ? AND message_id = ?
                        """, (current_time.isoformat(), chat_id, message_id))
                        conn.commit()
                        return_db_connection(conn)
                        cleaned_count += 1

                        # Also remove from in-memory tracker if present
                        if chat_id in bot_message_tracker:
                            bot_message_tracker[chat_id] = [
                                msg for msg in bot_message_tracker[chat_id] 
                                if msg.get('message_id') != message_id
                            ]
                            if not bot_message_tracker[chat_id]:
                                del bot_message_tracker[chat_id]
                        logger.debug(f"🧹 Deleted message {message_id} from chat {chat_id} (scheduled for {cleanup_after})")
                    except Exception as e:
                        failed_count += 1
                        is_permanent = self._is_permanent_delete_error(e)

                        # Mark deletion attempt with error
                        try:
                            conn = get_db_connection()
                            cursor = conn.cursor()
                            if is_permanent:
                                cursor.execute("""
                                    UPDATE bot_message_cleanup 
                                    SET is_deleted = 1,
                                        deletion_attempted_at = ?,
                                        deletion_error = ?
                                    WHERE chat_id = ? AND message_id = ?
                                """, (current_time.isoformat(), str(e)[:255], chat_id, message_id))
                            else:
                                cursor.execute("""
                                    UPDATE bot_message_cleanup 
                                    SET deletion_attempted_at = ?, deletion_error = ?
                                    WHERE chat_id = ? AND message_id = ?
                                """, (current_time.isoformat(), str(e)[:255], chat_id, message_id))
                            conn.commit()
                            return_db_connection(conn)
                        except:
                            pass
                        if not is_permanent:
                            logger.debug(f"⚠️ Could not delete message {message_id} in chat {chat_id}: {e}")
            else:

                # Fallback to memory-based cleanup (original logic - not maintenance-resistant)
                logger.warning("⚠️ Database not initialized, using memory-based cleanup (not maintenance-resistant)")
                cleanup_threshold = current_time - timedelta(days=self.cleanup_days)

                # Process each chat's messages from memory
                for chat_id, messages in list(bot_message_tracker.items()):
                    chat_cleaned = 0
                    remaining_messages = []
                    for msg_data in messages:
                        total_checked += 1

                        # Prefer per-message cleanup_time if present; otherwise fall back
                        # to a generic age-based threshold.
                        msg_cleanup_time = msg_data.get('cleanup_time')
                        should_delete = False
                        if msg_cleanup_time is not None:
                            try:
                                should_delete = msg_cleanup_time <= current_time
                            except Exception:
                                should_delete = False
                        if msg_cleanup_time is None and msg_data.get('timestamp'):
                            should_delete = msg_data['timestamp'] < cleanup_threshold

                        if should_delete:
                            # Message is old enough to be cleaned
                            try:
                                await context.bot.delete_message(
                                    chat_id=chat_id,
                                    message_id=msg_data['message_id']
                                )
                                cleaned_count += 1
                                chat_cleaned += 1
                            except Exception as e:
                                failed_count += 1
                                if "message to delete not found" not in str(e).lower():
                                    logger.debug(f"Could not delete message {msg_data['message_id']} in {chat_id}: {e}")
                        else:
                            # Message is still fresh, keep it
                            remaining_messages.append(msg_data)

                    # Update the tracker with remaining messages
                    if remaining_messages:
                        bot_message_tracker[chat_id] = remaining_messages
                    else:

                        # No messages left for this chat
                        del bot_message_tracker[chat_id]
                    if chat_cleaned > 0:
                        logger.debug(f"🧹 Memory cleanup: {chat_cleaned} messages from chat {chat_id}")
            self.messages_cleaned_today += cleaned_count

            # Log cleanup results
            if cleaned_count > 0 or failed_count > 0:
                logger.info(f"🧹 Cleanup completed: {cleaned_count} cleaned, {failed_count} failed, {total_checked} checked")
                logger.info(f"🧹 Total messages cleaned today: {self.messages_cleaned_today}")

            # Get current database stats for reporting
            db_stats = self._get_database_cleanup_stats()
            return {
                'cleaned': cleaned_count,
                'failed': failed_count,
                'total_checked': total_checked,
                'active_chats': len(bot_message_tracker),
                'daily_total': self.messages_cleaned_today,
                'database_pending': db_stats.get('pending_cleanup', 0),
                'database_total_tracked': db_stats.get('total_tracked', 0)
            }
        except Exception as e:
            logger.error(f"🧹 Error during cleanup: {e}")
            return {'error': str(e)}

    def stop_cleanup_scheduler(self):
        """Stop the cleanup scheduler"""
        self.is_running = False
        if self.cleanup_task and not self.cleanup_task.done():
            self.cleanup_task.cancel()
        logger.info("🧹 Auto-cleanup scheduler stopped")

    def get_cleanup_stats(self):
        """Get current cleanup statistics"""
        total_tracked = sum(len(messages) for messages in bot_message_tracker.values())
        return {
            'active_chats': len(bot_message_tracker),
            'total_tracked_messages': total_tracked,
            'messages_cleaned_today': self.messages_cleaned_today,
            'cleanup_threshold_days': self.cleanup_days,
            'is_running': self.is_running
        }

# Initialize auto-cleanup manager
auto_cleanup_manager = AutoCleanupManager(cleanup_days=1)  # default 24h cleanup for generic messages

# TTL (in seconds) for user-facing announcements sent via /announce
# Admin announcements should disappear after 30 minutes automatically.
ANNOUNCEMENT_TTL_SECONDS = 30 * 60  # 30 minutes


# Initialize high-performance database pool
@dataclass
class CacheEntry:
    """Cache entry with metadata"""
    value: Any
    created_at: float
    ttl: Optional[float] = None
    access_count: int = 0
    last_accessed: float = 0
    size_bytes: int = 0


# Initialize high-performance cache


# Initialize comprehensive data tracker

# Global state for scheduled maintenance restart
MAINTENANCE_RESTART_STATE = {
    # Last restart time in IST (datetime). Used to enforce 10-minute gap.
    'last_restart_at_ist': None
}

# Thread pool executor for non-blocking database operations
db_executor = ThreadPoolExecutor(max_workers=20, thread_name_prefix="db-")

# Optimized Flood control system for faster responses

class FloodController:

    def __init__(self):

        # Optimized rate limits for faster responses while staying within Telegram limits
        # Relaxed further to reduce perceived lag while keeping safety margins.
        self.global_limit = 60   # allow up to ~60 messages per 60s globally
        self.chat_limit = 0.2    # minimum 0.2s gap per chat (was 0.5s)
        self.group_limit = 20    # 20 messages per minute for groups

        # Tracking dictionaries
        self.global_messages = []  # List of timestamps
        self.chat_messages = {}    # chat_id -> list of timestamps
        self.last_message_time = {}  # chat_id -> last message timestamp

        # Lock for thread safety
        self._lock = asyncio.Lock()

    async def can_send_message(self, chat_id: int) -> bool:
        """Check if we can send a message to a specific chat"""
        async with self._lock:
            current_time = time.time()

            # Clean old entries (keep only last 60 seconds for global, 60 seconds for chat)
            self._clean_old_entries(current_time)

            # Check global rate limit (30 per second)
            if len(self.global_messages) >= self.global_limit:
                return False

            # Check per-chat rate limit (use configurable self.chat_limit)
            if chat_id in self.chat_messages:
                chat_msgs = self.chat_messages[chat_id]
                if len(chat_msgs) > 0 and (current_time - chat_msgs[-1]) < self.chat_limit:
                    return False

            # Check last message time for this chat (minimum 0.05 second gap for speed)
            if chat_id in self.last_message_time:
                if (current_time - self.last_message_time[chat_id]) < 0.05:
                    return False
            return True

    async def record_message(self, chat_id: int):
        """Record that a message was sent"""
        async with self._lock:
            current_time = time.time()

            # Record global message
            self.global_messages.append(current_time)

            # Record chat-specific message
            if chat_id not in self.chat_messages:
                self.chat_messages[chat_id] = []
            self.chat_messages[chat_id].append(current_time)

            # Record last message time
            self.last_message_time[chat_id] = current_time

    def _clean_old_entries(self, current_time: float):
        """Remove old entries to prevent memory buildup"""

        # Clean global messages (keep only last 60 seconds)
        self.global_messages = [t for t in self.global_messages if (current_time - t) <= 60]

        # Clean chat messages (keep only last 60 seconds)
        for chat_id in list(self.chat_messages.keys()):
            self.chat_messages[chat_id] = [
                t for t in self.chat_messages[chat_id] if (current_time - t) <= 60
            ]

            # Remove empty chat entries
            if not self.chat_messages[chat_id]:
                del self.chat_messages[chat_id]

    async def wait_if_needed(self, chat_id: int) -> float:
        """Wait if needed to respect rate limits. Returns wait time."""
        wait_time = 0.0
        while not await self.can_send_message(chat_id):
            await asyncio.sleep(0.05)  # Smaller sleep for faster response
            wait_time += 0.05

            # Prevent infinite waiting (cap total wait to 0.8 seconds)
            if wait_time >= 0.8:
                break
        return wait_time

# Initialize flood controller
flood_controller = FloodController()

# Enhanced message tracking wrapper - GUARANTEED cleanup after 1 days

def track_bot_message(message_obj, chat_id: int, message_type: str = "bot_response"):
    """Universal message tracker - ensures ALL bot messages are cleaned after 1 days"""
    if message_obj and hasattr(message_obj, 'message_id'):
        auto_cleanup_manager.track_message(chat_id, message_obj.message_id, message_type)
        logger.debug(f"📝 AUTO-TRACK: Message {message_obj.message_id} in chat {chat_id} scheduled for cleanup")
    return message_obj

# Auto-tracking reply wrapper - ensures ALL replies are tracked

async def auto_reply_text(update_or_query, text: str, **kwargs):
    """Auto-tracking wrapper for reply_text operations"""
    try:
        # Normalize emojis in outgoing text
        text = normalize_emojis(text)

        # Handle both Update and CallbackQuery objects
        if hasattr(update_or_query, 'message') and update_or_query.message:

            # It's an Update object
            result = await update_or_query.message.reply_text(text, **kwargs)
            chat_id = update_or_query.effective_chat.id
        elif hasattr(update_or_query, 'edit_message_text'):

            # It's a CallbackQuery object
            result = await update_or_query.message.reply_text(text, **kwargs)
            chat_id = update_or_query.message.chat_id
        else:

            # Direct message object
            result = await update_or_query.reply_text(text, **kwargs)
            chat_id = update_or_query.chat_id

        # GUARANTEED tracking for cleanup
        track_bot_message(result, chat_id, "bot_reply")
        return result
    except Exception as e:
        logger.error(f"Error in auto_reply_text: {e}")
        raise

# Enhanced message sending function with flood control

async def safe_send_message(context: ContextTypes.DEFAULT_TYPE, chat_id: int, text: str, **kwargs):
    """Send message with flood control and guaranteed cleanup tracking"""
    try:
        # Normalize emojis and fix literal "\\n" sequences so Telegram shows real line breaks
        if isinstance(text, str):
            text = normalize_emojis(text)
            # Convert any "\\n" that reached here literally into real newlines
            text = text.replace("\\n", "\n")

        # Wait if needed to respect rate limits
        wait_time = await flood_controller.wait_if_needed(chat_id)
        if wait_time > 0:
            logger.info(f"⏳ Waited {wait_time:.2f}s for flood control before sending to {chat_id}")
        # Send the message
        result = await context.bot.send_message(chat_id=chat_id, text=text, **kwargs)

        # GUARANTEED tracking for cleanup (works even after bot restart)
        track_bot_message(result, chat_id, "bot_response")
        # Record the message
        await flood_controller.record_message(chat_id)
        return result
    except Exception as e:
        if "flood control" in str(e).lower() or "too many requests" in str(e).lower():
            logger.warning(f"🚫 Flood control triggered for {chat_id}: {e}")

            # Faster retry with shorter wait time
            await asyncio.sleep(1.0)  # Reduced from 2.0 to 1.0
            try:
                result = await context.bot.send_message(chat_id=chat_id, text=text, **kwargs)
                await flood_controller.record_message(chat_id)
                return result
            except Exception as e2:
                logger.error(f"❌ Failed to send after flood control retry to {chat_id}: {e2}")
                raise e2
        else:
            raise e



# Enhanced photo sending function with flood control

async def safe_send_photo(context: ContextTypes.DEFAULT_TYPE, chat_id: int, photo, **kwargs):
    """Send photo with flood control"""
    try:

        # Sanitize caption if present: fix literal "\\n" so each field appears on its own line
        caption = kwargs.get("caption")
        if isinstance(caption, str):
            kwargs["caption"] = caption.replace("\\n", "\n")

        # Wait if needed to respect rate limits
        wait_time = await flood_controller.wait_if_needed(chat_id)
        if wait_time > 0:
            logger.info(f"⏳ Waited {wait_time:.2f}s for flood control before sending photo to {chat_id}")
        # Send the photo
        result = await context.bot.send_photo(chat_id=chat_id, photo=photo, **kwargs)

        # GUARANTEED tracking for cleanup (works even after bot restart)
        track_bot_message(result, chat_id, "bot_photo")
        # Record the message
        await flood_controller.record_message(chat_id)
        return result
    except Exception as e:
        if "flood control" in str(e).lower() or "too many requests" in str(e).lower():
            logger.warning(f"🚫 Flood control triggered for photo to {chat_id}: {e}")

            # Wait longer and retry once
            await asyncio.sleep(2.0)
            try:
                result = await context.bot.send_photo(chat_id=chat_id, photo=photo, **kwargs)
                await flood_controller.record_message(chat_id)
                return result
            except Exception as e2:
                logger.error(f"❌ Failed to send photo after flood control retry to {chat_id}: {e2}")
                raise e2
        else:
            raise e

# Enhanced document sending function with flood control



async def notify_admin_qr_generated(
    context: ContextTypes.DEFAULT_TYPE,
    user_id: int,
    order_id: str,
    amount: int,
    selected_licenses: int,
    payment_url: str,
    is_first_time_user: bool,
) -> None:
    """Notify all admins whenever a payment QR is generated.

    Clearly indicates whether the user is NEW or EXISTING, so admins can
    immediately see which payments are from first-time buyers.
    """
    try:
        # Short, professional admin notification with NEW/EXISTING flag
        user_label = "🆕 NEW" if is_first_time_user else "🔁 EXISTING"

        # Look up first/last name from users table (if available)
        full_name = None
        try:
            conn = get_db_connection()
            cursor = conn.cursor()
            cursor.execute(
                "SELECT first_name, last_name, username FROM users WHERE user_id = ?",
                (user_id,),
            )
            row = cursor.fetchone()
            return_db_connection(conn)
            if row:
                first_name, last_name, username = row
                parts = []
                if first_name:
                    parts.append(str(first_name))
                if last_name:
                    parts.append(str(last_name))
                full_name = " ".join(parts).strip() or None
        except Exception as name_err:
            # Don't break notification if name lookup fails
            logger.warning(f"QR admin notif: failed to load user name for {user_id}: {name_err}")

        if full_name:
            user_line = f"👤 <b>User:</b> {html.escape(full_name)} (<code>{user_id}</code>)"
        else:
            user_line = f"👤 <b>User ID:</b> <code>{user_id}</code>"

        # NOTE: Admin notification intentionally does NOT include the payment link.
        text = (
            f"{user_label} USER • QR CREATED\n"
            f"{user_line}\n"
            f"🧾 <b>Order:</b> <code>{order_id}</code> | 🪙 <b>TOKEN:</b> {selected_licenses} | 💵 <b>Amount:</b> ₹{amount}"
        )

        for admin_id in ADMIN_IDS:
            try:
                await safe_send_message(
                    context,
                    chat_id=admin_id,
                    text=text,
                    parse_mode=ParseMode.HTML,
                )
            except Exception as e:
                logger.warning(f"Failed to send QR notification to admin {admin_id}: {e}")
    except Exception as e:
        logger.error(f"Error in notify_admin_qr_generated: {e}")


async def notify_admin_user_started(
    context: ContextTypes.DEFAULT_TYPE,
    tg_user,
) -> None:
    """Notify all admins whenever a user starts the bot (/start).

    Includes:
    - Telegram user id
    - Username
    - Original first/last name from Telegram profile
    - Actual total spent (real purchases)
    - Latest purchase date and amount (if any real purchase exists)
    """
    try:
        if tg_user is None:
            return

        user_id = getattr(tg_user, "id", None)
        username = getattr(tg_user, "username", None)
        first_name = getattr(tg_user, "first_name", None)
        last_name = getattr(tg_user, "last_name", None)

        # Build display values safely
        username_part = f"@{username}" if username else "—"
        full_name = " ".join([p for p in [first_name, last_name] if p]).strip() or "—"

        total_spent = get_total_spent_for_user(user_id) if user_id is not None else 0

        # Look up latest real purchase (completed/verified or payment_verified_at not NULL)
        last_purchase_line = ""
        if user_id is not None:
            conn = None
            try:
                conn = get_db_connection()
                cursor = conn.cursor()
                cursor.execute(
                    """
                    SELECT amount, COALESCE(payment_verified_at, created_at) AS ts
                    FROM orders
                    WHERE telegram_id = ?
                      AND (
                            order_status IN ('completed','verified')
                         OR payment_verified_at IS NOT NULL
                      )
                    ORDER BY COALESCE(payment_verified_at, created_at) DESC
                    LIMIT 1
                    """,
                    (user_id,),
                )
                row = cursor.fetchone()
                if row:
                    amount, ts = row
                    # Format date/time safely
                    date_str = "N/A"
                    if ts:
                        ts_str = str(ts)
                        try:
                            # Handle ISO with optional Z
                            from_dt = datetime.fromisoformat(ts_str.replace('Z', '+00:00'))
                            date_str = from_dt.strftime('%Y-%m-%d %H:%M')
                        except Exception:
                            # Fallback to substring if format is unknown
                            date_str = ts_str[:16]
                    last_purchase_line = f"🕒 <b>Last purchase:</b> {date_str} | ₹{amount}\n"
            except Exception as e_lp:
                logger.warning(f"Failed to load last purchase info for {user_id}: {e_lp}")
            finally:
                if conn is not None:
                    try:
                        return_db_connection(conn)
                    except Exception:
                        pass

        text = (
            "▶️ BOT START\n"
            f"👤 <b>Name:</b> {html.escape(full_name)}\n"
            f"🆔 <b>User ID:</b> <code>{user_id}</code>\n"
            f"🔖 <b>Username:</b> {html.escape(username_part)}\n"
            f"💰 <b>Total spent:</b> ₹{total_spent}\n"
            f"{last_purchase_line}\n"
            "↩️ <i>Reply to this message to chat with the user.</i>"
        )

        for admin_id in ADMIN_IDS:
            try:
                sent_msg = await safe_send_message(
                    context,
                    chat_id=admin_id,
                    text=text,
                    parse_mode=ParseMode.HTML,
                )
                # Allow admin reply directly from the BOT START notification
                try:
                    support_reply_map[(admin_id, sent_msg.message_id)] = user_id
                    if len(support_reply_map) > 20000:
                        support_reply_map.clear()
                except Exception:
                    pass
            except Exception as e:
                logger.warning(f"Failed to send /start notification to admin {admin_id}: {e}")
    except Exception as e:
        logger.error(f"Error in notify_admin_user_started: {e}")


async def send_inactive_user_reminders(context: ContextTypes.DEFAULT_TYPE):
    """Send Hinglish reminder to users who haven't purchased in the last 4 days.

    Logic:
    - Consider all active users in the `users` table.
    - Find users whose last completed purchase is older than 4 days (or never purchased).
    - Ensure we don't spam: only send if `last_license_reminder_at` is NULL or >= 4 days ago.
    - Message format: "{first_name + last_name} Ji kya ji aap gussa h kya hmse licesne nii le rhe h".
    """
    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        # Select users who are active, have not purchased in last 4 days,
        # and haven't received this reminder in the last 4 days.
        cursor.execute(
            """
            SELECT 
                u.user_id,
                u.first_name,
                u.last_name
            FROM users u
            LEFT JOIN orders o
                ON o.telegram_id = u.user_id
               AND o.order_status = 'completed'
               AND o.payment_verified_at IS NOT NULL
            WHERE u.is_active = 1
              AND (
                    u.last_license_reminder_at IS NULL
                 OR u.last_license_reminder_at < datetime('now', '-4 days')
              )
            GROUP BY u.user_id
            HAVING COALESCE(MAX(o.payment_verified_at), '1970-01-01') < datetime('now', '-4 days')
            """
        )
        rows = cursor.fetchall() or []
        users_to_notify = [(row[0], row[1], row[2]) for row in rows]

        # Mark reminder time first so we don't double-send if something crashes midway
        if users_to_notify:
            user_ids = [user_id for user_id, _, _ in users_to_notify]
            placeholders = ",".join(["?"] * len(user_ids))
            try:
                cursor.execute(
                    f"UPDATE users SET last_license_reminder_at = CURRENT_TIMESTAMP WHERE user_id IN ({placeholders})",
                    user_ids,
                )
                conn.commit()
            except Exception as e:
                logger.error(f"Error updating last_license_reminder_at: {e}")
        return_db_connection(conn)
    except Exception as e:
        logger.error(f"Error selecting inactive users for reminder: {e}")
        return

    # Send message to each selected user using safe_send_message
    for user_id, first_name, last_name in users_to_notify:
        try:
            name_parts = []
            if first_name:
                name_parts.append(first_name)
            if last_name:
                name_parts.append(last_name)
            display_name = " ".join(name_parts) if name_parts else "User"

            # Escape for HTML and make name bold
            display_name_html = html.escape(display_name)

            # Simple Hinglish reminder message
            text = (
                f"<b>{display_name_html}</b> Ji\n\n"
                "Kya aap humse gussa ho gaye ho?\n"
                "Itne dino se license hi nahi le rahe ho."
            )

            await safe_send_message(
                context,
                chat_id=user_id,
                text=text,
                parse_mode=ParseMode.HTML,
            )
            logger.info(f"📨 Sent inactive-user reminder to {user_id}")
        except Exception as e:
            logger.warning(f"Failed to send inactive-user reminder to {user_id}: {e}")


async def hourly_revenue_summary_job(context: ContextTypes.DEFAULT_TYPE) -> None:
    """Send hourly summary of total spent (actual purchases) to all admins.

    Uses the same "real purchase" definition as /export and /topbuyers:
      order_status IN ('completed','verified') OR payment_verified_at IS NOT NULL.
    """
    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        # All-time real revenue and buyers
        cursor.execute(
            """
            SELECT
                COALESCE(SUM(amount), 0) AS total_revenue,
                COUNT(*) AS purchase_count,
                COUNT(DISTINCT telegram_id) AS unique_buyers
            FROM orders
            WHERE (order_status IN ('completed','verified') OR payment_verified_at IS NOT NULL)
            """
        )
        row_all = cursor.fetchone() or (0, 0, 0)
        total_revenue_all = int(row_all[0] or 0)
        purchase_count_all = int(row_all[1] or 0)
        unique_buyers_all = int(row_all[2] or 0)

        # Last 1 hour real revenue and buyers (based on purchase time)
        cursor.execute(
            """
            SELECT
                COALESCE(SUM(amount), 0) AS total_revenue,
                COUNT(*) AS purchase_count,
                COUNT(DISTINCT telegram_id) AS unique_buyers
            FROM orders
            WHERE (order_status IN ('completed','verified') OR payment_verified_at IS NOT NULL)
              AND datetime(COALESCE(payment_verified_at, created_at)) >= datetime('now', '-1 hour')
            """
        )
        row_hour = cursor.fetchone() or (0, 0, 0)
        total_revenue_hour = int(row_hour[0] or 0)
        purchase_count_hour = int(row_hour[1] or 0)
        unique_buyers_hour = int(row_hour[2] or 0)

        return_db_connection(conn)

        text = (
            "⏱️ <b>Hourly Revenue Check</b>\n\n"
            f"💰 <b>All-time Revenue:</b> ₹{total_revenue_all} (orders: {purchase_count_all}, buyers: {unique_buyers_all})\n"
            f"🕐 <b>Last 1 Hour:</b> ₹{total_revenue_hour} (orders: {purchase_count_hour}, buyers: {unique_buyers_hour})\n\n"
            "ℹ️ Based on completed/verified orders only (actual purchases)."
        )

        for admin_id in ADMIN_IDS:
            try:
                await safe_send_message(
                    context,
                    chat_id=admin_id,
                    text=text,
                    parse_mode=ParseMode.HTML,
                )
            except Exception as e_admin:
                logger.warning(f"Failed to send hourly revenue summary to admin {admin_id}: {e_admin}")
    except Exception as e:
        logger.error(f"Error in hourly_revenue_summary_job: {e}")


# Suppress SSL warnings for cleaner logs
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# ============================================================================
# UNIVERSAL RETRY MECHANISM FOR API CALLS
# ============================================================================

async def api_request_with_retry(
    url: str,
    method: str = "POST",
    data: dict = None,
    headers: dict = None,
    max_retries: int = 10,
    retry_interval: float = 2.0,
    timeout: int = None
):
    """
    Universal retry mechanism for habibienterprises API calls
    
    Args:
        url: API endpoint URL
        method: HTTP method (POST/GET)
        data: Request data
        headers: Request headers
        max_retries: Maximum number of retry attempts (default: 10)
        retry_interval: Seconds to wait between retries (default: 2.0)
        timeout: Request timeout in seconds (default: None - no timeout)
    
    Returns:
        requests.Response object on success
        None on failure after all retries
    """
    response = None
    last_response = None
    last_error = None
    
    for attempt in range(1, max_retries + 1):
        try:
            logger.info(f"🚀 API request attempt {attempt}/{max_retries} to {url}")
            
            if method.upper() == "POST":
                response = http_session.post(
                    url, 
                    data=data, 
                    headers=headers, 
                    verify=False, 
                    timeout=timeout
                )
            else:  # GET
                response = http_session.get(
                    url, 
                    params=data, 
                    headers=headers, 
                    verify=False, 
                    timeout=timeout
                )
            
            # Check if request was successful
            if response.status_code in [200, 201]:
                logger.info(f"✅ API request successful on attempt {attempt}")
                return response
            else:
                # keep last non-2xx response to return for better error handling upstream
                last_response = response
                try:
                    body_snippet = (response.text or "")[:200]
                except Exception:
                    body_snippet = ""
                logger.warning(
                    f"⚠️ API returned status {response.status_code} on attempt {attempt}/{max_retries}: {body_snippet}"
                )
                last_error = f"HTTP {response.status_code}"
                
        except requests.exceptions.Timeout:
            last_error = "Request timeout"
            logger.warning(
                f"⏰ Request timeout on attempt {attempt}/{max_retries} - retrying in {retry_interval}s"
            )
            
        except requests.exceptions.ConnectionError:
            last_error = "Connection error"
            logger.warning(
                f"🔌 Connection error on attempt {attempt}/{max_retries} - retrying in {retry_interval}s"
            )
            
        except Exception as e:
            last_error = str(e)
            logger.warning(
                f"❌ Request error on attempt {attempt}/{max_retries}: {e} - retrying in {retry_interval}s"
            )
        
        # Don't sleep after the last attempt
        if attempt < max_retries:
            logger.info(f"⏳ Waiting {retry_interval}s before retry...")
            await asyncio.sleep(retry_interval)
    
    # All retries failed
    if last_response is not None:
        logger.error(
            f"❌ All {max_retries} attempts failed for {url}. Last error: {last_error} (returning last response)"
        )
        return last_response
    logger.error(
        f"❌ All {max_retries} attempts failed for {url}. Last error: {last_error}"
    )
    return None

# ============================================================================

# Database imports
from db.functions import (
    connect_to_db, create_table, insert_order, get_user_pending_order,
    cancel_order, verify_payment, cleanup_expired_orders, 
    get_order_by_id, check_user_can_order, update_payment_message_id,
    update_existing_order_message_id, get_order_message_ids, check_and_mark_expired_orders,
    get_db_connection, return_db_connection, add_message_to_queue
)

# For creating custom payment images
try:
    from PIL import Image, ImageDraw, ImageFont
    PILLOW_AVAILABLE = True
except ImportError:
    PILLOW_AVAILABLE = False
    print("Pillow not installed. Install with: pip install Pillow")

# Template-based payment image generator
try:
    from template_payment_generator import TemplatePaymentGenerator
    TEMPLATE_GENERATOR_AVAILABLE = True

    # Initialize the template generator from external module
    template_generator = TemplatePaymentGenerator()
except ImportError:
    # Graceful built-in fallback so there is NO hard error and NO noisy print
    class BasicTemplatePaymentGenerator:
        """Built-in minimal payment template generator.

        This avoids import errors when the optional template_payment_generator
        module is not installed. For now it simply returns None so the
        existing fallback image logic is used.
        """

        def generate_from_payment_url(self, payment_url: str, amount: str, order_id: str, upi_id: str | None = None):
            try:
                logger.info(
                    "BasicTemplatePaymentGenerator active (external template module not installed); "
                    "using standard QR/payment image pipeline."
                )
            except Exception:
                # logger may not yet be fully configured at import time; in that case, just ignore
                pass
            return None

    TEMPLATE_GENERATOR_AVAILABLE = True
    template_generator = BasicTemplatePaymentGenerator()
# Enable logging
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO
)

# set higher logging level for httpx to avoid all GET and POST requests being logged
logging.getLogger("httpx").setLevel(logging.WARNING)
logger = logging.getLogger(__name__)
USER_TOKEN = os.getenv("USER_TOKEN", "").strip()  # Payment API token loaded from .env

# Target bot configuration for queue-based communication
# TARGET_BOT_USERNAME = "LicenseProviderBot"  # Target bot username for queue messages
TARGET_BOT_USERNAME = "LicenseProviderBot"  # Target bot username for queue messages

# Initialize database

def init_database():
    """Initialize database and create tables"""
    try:
        conn = connect_to_db()
        create_table(conn)
        conn.close()
        logger.info("Database initialized successfully")
    except Exception as e:
        logger.error(f"Database initialization failed: {e}")

# Initialize database on startup
init_database()









# ==========================================

# ULTRA-LIGHTNING START COMMAND CACHE SYSTEM

# Target: <20ms response time with same message order

# ==========================================

class UltraLightningStartCache:
    """Ultra-lightning caching system for instant /start responses - Target: <20ms"""

    def __init__(self):

        # Pre-computed string templates for instant access
        self.welcome_template = 'Welcome {} Ji'
        self.cached_keyboard = None
        self.cached_price_message = None
        self.cached_commands = None
        self.cached_fallback_keyboard = None
        self.cached_fallback_price = None

        # Performance optimizations
        self.last_cache_time = 0
        self.cache_duration = 600  # 10 minutes for more stability
        self.cache_hits = 0
        self.cache_misses = 0

        # Build all caches immediately
        self._build_ultra_cache()

    def _build_ultra_cache(self):
        """Pre-build ALL cached components for instant delivery - Zero computation delay"""
        build_start = time.perf_counter()  # Higher precision timing
        try:

            self.cached_keyboard = create_pricing_inline_keyboard(PRICE_CONFIG)

            # Pre-build price message with zero runtime computation
            base_message = 'How many tokens do you want?'
            if PRICE_CONFIG.get('show_per_key_price', False):
                self.cached_price_message = f"{base_message}\n💵 Price per token: {PRICE_CONFIG['currency_symbol']}{PRICE_CONFIG['per_key_price']}"
            else:
                self.cached_price_message = base_message

            # Pre-build commands object
            from telegram import BotCommand
            self.cached_commands = [BotCommand("start", "Start the bot to get tokens")]

            # Pre-build fallback components for error scenarios
            # Use 5 tokens as the minimum package (no hidden 1-token option)
            fallback_button = InlineKeyboardButton("5 TOKEN - ₹495", callback_data="5")
            self.cached_fallback_keyboard = InlineKeyboardMarkup([[fallback_button]])
            self.cached_fallback_price = 'How many tokens do you want?\n💵 Price per token: ₹99'

            # Update cache metadata
            self.last_cache_time = time.time()
            build_time = (time.perf_counter() - build_start) * 1000
            logger.info(f"⚡ Ultra-lightning cache built in {build_time:.3f}ms (Target: <5ms)")
        except Exception as e:
            logger.error(f"❌ Cache build failed: {e}")

            # Ensure we have basic fallbacks even if cache build fails
            self._build_emergency_fallbacks()

    def _build_emergency_fallbacks(self):
        """Build minimal emergency fallbacks"""
        try:
            # Use 5 tokens as the emergency fallback option (no 1-token package)
            fallback_button = InlineKeyboardButton("5 TOKEN - ₹495", callback_data="5")
            self.cached_fallback_keyboard = InlineKeyboardMarkup([[fallback_button]])
            self.cached_fallback_price = 'How many tokens do you want?\n💵 Price per token: ₹99'
            from telegram import BotCommand
            self.cached_commands = [BotCommand("start", "Start the bot to get license")]
            logger.warning("⚠️ Using emergency fallback cache")
        except Exception as e:
            logger.error(f"❌ Even emergency fallback failed: {e}")

    def is_cache_valid(self):
        """Ultra-fast cache validation - single comparison"""
        return (time.time() - self.last_cache_time) < self.cache_duration

    def get_lightning_data(self, user_first_name):
        """Get all cached data optimized for lightning speed"""

        # Increment cache hits for monitoring
        self.cache_hits += 1

        # Check cache validity with minimal overhead
        if not self.is_cache_valid():
            self.cache_misses += 1
            self._build_ultra_cache()

        # Pre-format welcome message with user name
        welcome_text = self.welcome_template.format(user_first_name or "User")
        return {
            'welcome_text': welcome_text,
            'keyboard': self.cached_keyboard,
            'price_message': self.cached_price_message,
            'commands': self.cached_commands,
            'fallback_keyboard': self.cached_fallback_keyboard,
            'fallback_price': self.cached_fallback_price
        }

    def get_cache_stats(self):
        """Get cache performance statistics"""
        total_requests = self.cache_hits + self.cache_misses
        hit_rate = (self.cache_hits / total_requests * 100) if total_requests > 0 else 0
        return {
            'hits': self.cache_hits,
            'misses': self.cache_misses,
            'hit_rate': f"{hit_rate:.1f}%",
            'last_rebuild': self.last_cache_time
        }

# Initialize ultra-lightning cache
ultra_cache = UltraLightningStartCache()

def resolve_effective_price_per_key(saved_price_per_key: int | None = None) -> int:
    """Return the price users should see after admin config and user pricing rules."""
    global_price = int(PRICE_CONFIG.get('per_key_price') or 99)
    # If admin changed global price away from the old default, that price wins for everyone.
    if global_price != 99:
        return global_price
    try:
        saved_price = int(saved_price_per_key or global_price)
    except Exception:
        saved_price = global_price
    return 120 if saved_price == 120 else global_price

def build_user_price_config(price_per_key: int) -> dict:
    """Build a per-user price config while preserving admin-configured packages."""
    effective_price = resolve_effective_price_per_key(price_per_key)
    user_config = copy.deepcopy(PRICE_CONFIG)
    user_config['per_key_price'] = effective_price
    user_config['custom_packages'] = {}
    for count, package_info in PRICE_CONFIG.get('custom_packages', {}).items():
        cloned_package = dict(package_info)
        if int(PRICE_CONFIG.get('per_key_price') or 99) == 99 and effective_price != 99:
            cloned_package['price'] = int(count) * effective_price
        else:
            cloned_package['price'] = int(package_info.get('price', int(count) * effective_price))
        user_config['custom_packages'][count] = cloned_package
    return user_config

def build_user_price_message(price_per_key: int) -> str:
    base_message = 'How many tokens do you want?'
    currency = PRICE_CONFIG.get('currency_symbol', '₹')
    effective_price = resolve_effective_price_per_key(price_per_key)
    if PRICE_CONFIG.get('show_per_key_price', False):
        return f"{base_message}\n💵 Price per token: {currency}{effective_price}"
    return base_message

def get_saved_user_price_per_key(user_id: int) -> int:
    conn = None
    try:
        conn = get_db_connection()
        status = get_user_pricing_status(conn, user_id)
        if status:
            return int(status.get('price_per_key') or 99)
    except Exception as e:
        logger.warning(f"Could not read saved pricing status for {user_id}: {e}")
    finally:
        if conn is not None:
            try:
                return_db_connection(conn)
            except Exception:
                pass
    return 99

async def ensure_user_pricing_status(
    user_id: int,
    wait_timeout: float = 28.0,
    force_check: bool = False
) -> dict | None:
    """Ensure a user has saved /isnew pricing status before prices are shown."""
    conn = None
    request_id = None
    try:
        conn = get_db_connection()
        if not force_check and is_user_pricing_status_fresh(conn, user_id):
            return get_user_pricing_status(conn, user_id)
        request_id = add_isnew_check_request(conn, user_id, request_source='interactive')
        if not request_id:
            return None
    except Exception as e:
        logger.error(f"Could not queue /isnew check for {user_id}: {e}")
        return None
    finally:
        if conn is not None:
            try:
                return_db_connection(conn)
            except Exception:
                pass

    deadline = time.time() + wait_timeout
    while time.time() < deadline:
        await asyncio.sleep(1)
        conn = None
        try:
            conn = get_db_connection()
            request = get_isnew_check_request(conn, request_id)
            if request and request.get('status') == 'completed':
                return get_user_pricing_status(conn, user_id)
            if request and request.get('status') == 'failed':
                return None
        except Exception as e:
            logger.warning(f"Error waiting for /isnew result for {user_id}: {e}")
        finally:
            if conn is not None:
                try:
                    return_db_connection(conn)
                except Exception:
                    pass
    return None


def create_license_selection_keyboard():
    """Create ReplyKeyboard with simple menu options (for customers)"""
    keyboard = []
    
    # Row 1: Main actions
    row1 = [
        KeyboardButton("🛒 Buy TOKEN")
    ]
    keyboard.append(row1)
    
    # Row 2: Utility options
    row2 = [
        KeyboardButton("💰 Check Points"),
        KeyboardButton("📊 My History")
    ]
    keyboard.append(row2)
    
    # Row 3: GoLogin Profile Creator
    row3 = [
        KeyboardButton("🌐 Create GoLogin Profile")
    ]
    keyboard.append(row3)
    
    # Row 4: Help
    row4 = [
        KeyboardButton("❓ Help")
    ]
    keyboard.append(row4)
    
    return ReplyKeyboardMarkup(
        keyboard, 
        resize_keyboard=True, 
        one_time_keyboard=False,
        input_field_placeholder="Select an option..."
    )

ADMIN_KEYBOARD_COMMANDS = {
    "today": "today",
    "pending": "pending",
    "orders": "orders",
    "user": "user",
    "order": "order",
    "sales": "sales",
    "export": "export",
    "top buyers": "topbuyers",
    "topbuyers": "topbuyers",
    "announce": "announce",
    "chat": "chat",
    "config": "config",
    "cashback": "cashback",
    "revenue": "revenuestatus",
    "revenuestatus": "revenuestatus",
    "auto verify": "autoverifystatus",
    "autoverifystatus": "autoverifystatus",
    "security": "security",
}

def create_admin_keyboard():
    """Create a clean ReplyKeyboard for daily admin operations."""
    keyboard = [
        [KeyboardButton("📈 Today"), KeyboardButton("⏳ Pending"), KeyboardButton("📋 Orders")],
        [KeyboardButton("👤 User"), KeyboardButton("📦 Order"), KeyboardButton("📊 Sales")],
        [KeyboardButton("📤 Export"), KeyboardButton("🏆 Top Buyers")],
        [KeyboardButton("📢 Announce"), KeyboardButton("💬 Chat"), KeyboardButton("🔧 Config")],
        [KeyboardButton("💰 Cashback"), KeyboardButton("💵 Revenue"), KeyboardButton("🤖 Auto Verify")],
        [KeyboardButton("🔒 Security")],
    ]

    return ReplyKeyboardMarkup(
        keyboard,
        resize_keyboard=True,
        one_time_keyboard=False,
        input_field_placeholder="Choose admin action"
    )

def build_admin_home_text(admin_name: str) -> str:
    safe_name = html.escape(admin_name or "Admin")
    return (
        f"🔧 <b>Admin Dashboard</b>\n"
        f"Welcome, <b>{safe_name}</b>\n\n"
        "📌 <b>Daily</b>\n"
        "• Today, Pending, Orders, Sales\n\n"
        "👥 <b>Support</b>\n"
        "• User lookup, Order lookup, Chat, Announce\n\n"
        "⚙️ <b>System</b>\n"
        "• Config, Cashback, Revenue, Auto Verify, Security\n\n"
        "Use the keyboard below or type a slash command directly."
    )

def create_role_based_keyboard(user_id):
    """Create appropriate keyboard based on user role (admin or customer)"""
    if user_id in ADMIN_IDS:
        return create_admin_keyboard()
    else:
        return create_license_selection_keyboard()

# ULTRA-LIGHTNING START COMMAND - Target: <20ms with exact same message order
@secure_command("start", admin_only=False, require_concurrent_check=True)
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Ultra-lightning /start command with personal purchase summary.

    Target: <20ms for main UI while fetching purchase data in the background.

    Order of messages:
    1. Welcome message
    2. Price message with keyboard
    3. Role-based main keyboard (customer/admin)
    4. (Background) Optional personal purchase summary based on actual DB data
    """

    # High-precision timing for performance monitoring
    start_time = time.perf_counter()
    try:
        user_id = update.effective_user.id
        try:
            conn_track = get_db_connection()
            try:
                track_user(
                    conn_track,
                    user_id,
                    update.effective_user.username,
                    update.effective_user.first_name,
                    update.effective_user.last_name,
                )
            finally:
                return_db_connection(conn_track)
        except Exception as track_err:
            logger.debug(f"Could not track /start user identity for {user_id}: {track_err}")

        # GLOBAL ATTACK LOCKDOWN: when enabled, ignore users who never purchased
        # Admins are ALWAYS allowed, even during lockdown.
        # New rule: a user bypasses lockdown if they have spent at least ₹99 / purchased at least 1 key.
        if user_id in ADMIN_IDS:
            pass
        else:
            conn = None
            try:
                conn = get_db_connection()
                lockdown_mode = get_setting(conn, 'attack_lockdown_mode', 'off') or 'off'
                if lockdown_mode.lower() == 'on':
                    total_spent = get_total_spent_for_user(user_id)
                    has_basic_purchase = has_ever_purchased(conn, user_id) or (total_spent >= 99)
                    if not has_basic_purchase:
                        # Silent drop for users who do not meet bypass criteria during lockdown.
                        logger.info(f"LOCKDOWN: Ignoring /start from non-buyer user {user_id}")
                        return
            except Exception as e_l:
                logger.error(f"Error checking lockdown mode for /start: {e_l}")
            finally:
                if conn is not None:
                    return_db_connection(conn)

        # Notify admins (non-blocking) that this user started the bot
        try:
            asyncio.create_task(notify_admin_user_started(context, update.effective_user))
        except Exception as e_notify:
            logger.debug(f"Start admin notify skipped: {e_notify}")

        # Read the new/old classification first. Known users receive pricing
        # immediately; only missing users wait while /isnew is performed.
        pricing_status = None
        conn = None
        try:
            conn = get_db_connection()
            pricing_status = get_user_pricing_status(conn, user_id)
        finally:
            if conn is not None:
                return_db_connection(conn)

        checking_msg = None
        if not pricing_status:
            checking_msg = await update.message.reply_text("⏳ Checking your token pricing...")
            pricing_status = await ensure_user_pricing_status(user_id)
        if not pricing_status:
            if checking_msg:
                await checking_msg.edit_text(
                    "❌ Could not confirm your pricing right now. Please try /start again in a few seconds."
                )
            return

        price_per_key = int(pricing_status.get('price_per_key') or 99)
        user_price_config = build_user_price_config(price_per_key)

        # Get cached non-price data, then build the user-specific pricing UI.
        name_parts = [
            (update.effective_user.first_name or '').strip(),
            (update.effective_user.last_name or '').strip(),
        ]
        user_full_name = ' '.join(part for part in name_parts if part) or 'User'
        lightning_data = ultra_cache.get_lightning_data(user_full_name)
        lightning_data['keyboard'] = create_pricing_inline_keyboard(user_price_config)
        lightning_data['price_message'] = build_user_price_message(price_per_key)

        # LIGHTNING EXECUTION PIPELINE - Same exact order as before

        # 1. Send welcome message IMMEDIATELY (pre-formatted)
        welcome_msg = update.message.reply_text(lightning_data['welcome_text'])

        # 2. Send price message with keyboard IMMEDIATELY after
        price_msg = update.message.reply_text(
            lightning_data['price_message'],
            reply_markup=lightning_data['keyboard']
        )
        
        # 3. Send role-based keyboard (admin commands for admins, products for customers)
        user_id = update.effective_user.id
        if user_id in ADMIN_IDS:
            keyboard_msg = update.message.reply_text(
                build_admin_home_text(update.effective_user.first_name),
                reply_markup=create_role_based_keyboard(user_id),
                parse_mode=ParseMode.HTML
            )
        else:
            keyboard_msg = update.message.reply_text(
                "🚀 **Quick Select** - Tap any option below for instant ordering:",
                reply_markup=create_role_based_keyboard(user_id),
                parse_mode=ParseMode.MARKDOWN
            )

        # Execute in EXACT SAME ORDER as before - just faster
        await welcome_msg
        await price_msg
        await keyboard_msg
        if checking_msg:
            try:
                await checking_msg.delete()
            except Exception:
                pass

        # Background tasks (absolutely non-blocking)
        asyncio.create_task(setup_bot_commands_background(
            context,
            update.effective_chat.id,
            lightning_data['commands']
        ))

        # Performance monitoring (reduced logging to keep peak hours fast)
        response_time = (time.perf_counter() - start_time) * 1000

        # Only log really slow /start calls at WARNING; keep OK ones silent to
        # reduce disk I/O when thousands of users hit /start.
        target_ms = 2000
        if response_time >= target_ms:
            logger.warning(
                f"⚡ Lightning /start: {response_time:.2f}ms (SLOW, target <{target_ms}ms)"
            )
    except Exception as e:

        # Emergency fallback with same message order (keep a single log line)
        response_time = (time.perf_counter() - start_time) * 1000
        logger.error(f"❌ Lightning /start error after {response_time:.2f}ms: {e}")
        try:

            # Get fallback data from cache
            name_parts = [
                (update.effective_user.first_name or '').strip(),
                (update.effective_user.last_name or '').strip(),
            ]
            user_full_name = ' '.join(part for part in name_parts if part) or 'User'
            fallback_data = ultra_cache.get_lightning_data(user_full_name)

            # Maintain EXACT SAME ORDER in fallback
            await update.message.reply_text(fallback_data['welcome_text'])
            await update.message.reply_text(
                fallback_data.get('fallback_price', 'How many tokens do you want?\n💵 Price per token: ₹99'),
                reply_markup=fallback_data.get('fallback_keyboard')
            )
        except Exception as critical_error:
            logger.error(f"❌ Even fallback failed: {critical_error}")

            # Last resort - absolute minimal fallback with same order
            try:
                await update.message.reply_text('😊 Welcome to TOKEN')
                # Use 5-token button here as well to stay consistent with visible pricing options
                simple_keyboard = InlineKeyboardMarkup([[InlineKeyboardButton("5 TOKEN - ₹495", callback_data="5")]])
                await update.message.reply_text(
                    'How many tokens do you want?\n💵 Price per token: ₹99',
                    reply_markup=simple_keyboard
                )
            except Exception:

                # If even this fails, just log it - user will see original error
                logger.critical("❌ All /start fallbacks failed")

# Global cooldown to avoid hitting Telegram flood control when setting commands/menu
COMMANDS_SETUP_LAST_TS = 0.0
COMMANDS_SETUP_COOLDOWN = 600.0  # seconds (10 minutes)


async def setup_bot_commands_background(context, chat_id, commands):
    """Setup bot commands in background - non-blocking, with cooldown to avoid flood control."""
    global COMMANDS_SETUP_LAST_TS

    now = time.time()
    elapsed = now - COMMANDS_SETUP_LAST_TS

    # Skip if we updated commands recently
    if elapsed < COMMANDS_SETUP_COOLDOWN:
        logger.debug(
            f"Skipping command setup; last run {elapsed:.1f}s ago (cooldown {COMMANDS_SETUP_COOLDOWN:.0f}s)"
        )
        return

    try:
        from telegram import BotCommandScopeDefault, MenuButtonCommands

        # Set commands and menu button in background
        await context.bot.set_my_commands(commands, scope=BotCommandScopeDefault())
        await context.bot.set_chat_menu_button(
            chat_id=chat_id,
            menu_button=MenuButtonCommands()
        )
        COMMANDS_SETUP_LAST_TS = now
        logger.debug(f"✅ Bot commands setup completed for chat {chat_id}")
    except Exception as e:
        logger.warning(f"Background command setup failed: {e}")

# Admin announcement scheduling helpers
async def _parse_simple_duration_to_seconds(raw: str) -> int:
    """Parse simple durations like '10m', '2h', '30s' to seconds."""
    raw = (raw or "").strip().lower()
    if not raw:
        raise ValueError("empty duration")
    mult = 1
    if raw.endswith('s'):
        mult = 1
        num = raw[:-1]
    elif raw.endswith('m'):
        mult = 60
        num = raw[:-1]
    elif raw.endswith('h'):
        mult = 3600
        num = raw[:-1]
    else:
        # default minutes if only number
        mult = 60
        num = raw
    return int(float(num) * mult)


def _parse_ist_datetime_from_parts(parts):
    """Parse IST datetime from tokens.

    Supported:
    - ['HH:MM'] -> next occurrence in IST
    - ['YYYY-MM-DD','HH:MM'] -> that date/time in IST
    """
    ist_tz = pytz.timezone("Asia/Kolkata")
    now_ist = datetime.now(ist_tz)

    if len(parts) == 1:
        t = parts[0].strip()
        hh, mm = t.split(":", 1)
        target = now_ist.replace(hour=int(hh), minute=int(mm), second=0, microsecond=0)
        if target <= now_ist:
            target = target + timedelta(days=1)
        return target

    if len(parts) >= 2:
        d = parts[0].strip()
        t = parts[1].strip()
        hh, mm = t.split(":", 1)
        y, mo, da = d.split("-", 2)
        target = ist_tz.localize(datetime(int(y), int(mo), int(da), int(hh), int(mm), 0))
        return target

    raise ValueError("invalid datetime parts")


async def _scheduled_announcement_job(context: ContextTypes.DEFAULT_TYPE) -> None:
    """JobQueue callback for scheduled announcements (repeating)."""
    try:
        job = context.job
        data = job.data or {}
        announcement = data.get('announcement') or ""
        admin_id = data.get('admin_id')
        end_ts = data.get('end_ts')

        # Stop after end
        if end_ts is not None:
            try:
                if time.time() >= float(end_ts):
                    job.schedule_removal()
                    return
            except Exception:
                pass

        if announcement.strip():
            await send_announcement_to_all_users(context, announcement, admin_id or 0)
    except Exception as e:
        logger.error(f"Scheduled announcement job failed: {e}")


async def _one_time_announcement_job(context: ContextTypes.DEFAULT_TYPE) -> None:
    """JobQueue callback for one-time announcements."""
    try:
        job = context.job
        data = job.data or {}
        announcement = data.get('announcement') or ""
        admin_id = data.get('admin_id')
        if announcement.strip():
            await send_announcement_to_all_users(context, announcement, admin_id or 0)
    except Exception as e:
        logger.error(f"One-time scheduled announcement failed: {e}")


async def send_price_announcement_to_all_users(
    context: ContextTypes.DEFAULT_TYPE,
    admin_id: int,
) -> None:
    """Broadcast each user's saved token price chart in the background."""
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT audience.user_id, ups.price_per_key
            FROM (
                SELECT user_id FROM users WHERE user_id IS NOT NULL
                UNION
                SELECT telegram_id AS user_id FROM orders WHERE telegram_id IS NOT NULL
            ) audience
            LEFT JOIN user_pricing_status ups ON ups.user_id = audience.user_id
            ORDER BY audience.user_id
        """)
        recipients = [(int(row[0]), row[1]) for row in cursor.fetchall()]
    except Exception as e:
        logger.error(f"Could not load price announcement audience: {e}")
        await context.bot.send_message(admin_id, "Could not load users for the price announcement.")
        return
    finally:
        if conn is not None:
            return_db_connection(conn)

    if not recipients:
        await context.bot.send_message(admin_id, "No users found for the price announcement.")
        return

    total = len(recipients)
    known_total = sum(1 for _, price in recipients if price in (99, 120))
    progress_msg = await context.bot.send_message(
        admin_id,
        f"Price announcement started.\nTotal users: {total}\n"
        f"Personalized charts: {known_total}\n"
        f"Awaiting /start verification: {total - known_total}",
    )

    async def send_to_user(user_id: int, saved_price) -> bool:
        try:
            if saved_price in (99, 120):
                price_per_key = int(saved_price)
                sent = await context.bot.send_message(
                    user_id,
                    build_user_price_message(price_per_key),
                    reply_markup=create_pricing_inline_keyboard(build_user_price_config(price_per_key)),
                )
            else:
                sent = await context.bot.send_message(
                    user_id,
                    "Send /start to verify your price and choose how many tokens you want.",
                )
            auto_cleanup_manager.track_message(
                user_id,
                sent.message_id,
                "announcement_price",
                ttl_seconds=ANNOUNCEMENT_TTL_SECONDS,
            )
            return True
        except Exception as e:
            logger.debug(f"Price announcement failed for {user_id}: {e}")
            return False

    semaphore = asyncio.Semaphore(4)

    async def rate_limited_send(user_id: int, saved_price) -> bool:
        async with semaphore:
            result = await send_to_user(user_id, saved_price)
            await asyncio.sleep(0.2)
            return result

    sent_count = 0
    failed_count = 0
    batch_size = 50
    for offset in range(0, total, batch_size):
        batch = recipients[offset:offset + batch_size]
        results = await asyncio.gather(
            *(rate_limited_send(user_id, price) for user_id, price in batch),
            return_exceptions=True,
        )
        for result in results:
            if result is True:
                sent_count += 1
            else:
                failed_count += 1
        try:
            await progress_msg.edit_text(
                f"Price announcement running.\nProcessed: {sent_count + failed_count}/{total}\n"
                f"Sent: {sent_count}\nFailed: {failed_count}"
            )
        except Exception:
            pass

    await progress_msg.edit_text(
        f"Price announcement complete.\nTotal: {total}\n"
        f"Sent: {sent_count}\nFailed: {failed_count}"
    )


@secure_command("announce_price", admin_only=True, require_concurrent_check=True)
async def announce_price(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Start a personalized token-price broadcast to every known user."""
    context.application.create_task(
        send_price_announcement_to_all_users(context, update.effective_user.id)
    )
    await update.message.reply_text("Starting the token price announcement in the background.")


@secure_command("announce", admin_only=True, require_concurrent_check=True)
async def announce(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """
    Admin command to send announcements to all users

    Usage:
    - /announce <message>                         → send to ALL users
    - /announce nonbuyers2d <message>            → send only to users who did NOT purchase in last 2 days

    Scheduling (IST):
    - /announce every <10m|1h> for <2h|30m> <message>
    - /announce between <HH:MM> <HH:MM> every <5m|10m> <message>
    - /announce at <HH:MM> <message>
    - /announce at <YYYY-MM-DD> <HH:MM> <message>

    Note: scheduled jobs are in-memory (lost on bot restart).
    """

    # Check if message is provided
    # Handle case where context.args might be None or empty
    if not context.args or len(context.args) == 0:
        await update.message.reply_text(
            "📢 <b>Announcement Command</b>\n\n"
            "<b>Usage:</b> <code>/announce &lt;your message&gt;</code>\n"
            "• <code>/announce nonbuyers2d &lt;your message&gt;</code> (users who did NOT purchase in last 2 days)\n\n"
            "<b>Scheduling (IST):</b>\n"
            "• <code>/announce every 10m for 2h Your message</code>\n"
            "• <code>/announce between 08:00 08:30 every 5m Your message</code>\n"
            "• <code>/announce at 08:00 Your message</code>\n"
            "• <code>/announce at 2025-12-20 08:00 Your message</code>\n\n"
            "<b>Features:</b>\n"
            "• Preserves all spacing and line breaks\n"
            "• Supports all special characters\n"
            "• Supports emojis and formatting\n"
            "• Sends to all users in parallel\n\n"
            "<b>Examples:</b>\n"
            "<code>/announce 🎉 New features are now available!</code>\n"
            "<code>/announce Line 1\nLine 2\n\nSpaced paragraph</code>\n\n"
            "💡 <b>Note:</b> Scheduled announcements are not persisted across bot restarts.",
            parse_mode=ParseMode.HTML
        )
        return

    if len(context.args) == 1 and context.args[0].lower() == "price":
        context.application.create_task(
            send_price_announcement_to_all_users(context, update.effective_user.id)
        )
        await update.message.reply_text("Starting the token price announcement in the background.")
        return

    # Get the raw announcement message by reconstructing from the original command
    # This preserves all formatting, spaces, and special characters
    message_text = update.message.text or update.message.caption or ""

    # Find the position after "/announce " to get the raw message
    command_prefix = "/announce "
    if message_text.startswith(command_prefix):
        raw_after_cmd = message_text[len(command_prefix):]
    else:
        raw_after_cmd = " ".join(context.args)

    # Scheduling shortcuts (parse from args, not raw text)
    # 1) every <interval> for <duration> <message>
    # 2) between <HH:MM> <HH:MM> every <interval> <message>   (IST)
    # 3) at <HH:MM> <message> OR at <YYYY-MM-DD> <HH:MM> <message> (IST)
    try:
        args = list(context.args or [])
        if args and args[0].lower() == 'every' and len(args) >= 4 and args[2].lower() == 'for':
            interval_s = await _parse_simple_duration_to_seconds(args[1])
            duration_s = await _parse_simple_duration_to_seconds(args[3])
            announcement = " ".join(args[4:]).strip()
            if not announcement:
                await update.message.reply_text("❌ Missing message text for scheduled announcement.")
                return
            end_ts = time.time() + max(duration_s, 1)

            job_queue = context.application.job_queue
            job_name = f"announce_every_{update.effective_user.id}_{int(time.time())}"
            job_queue.run_repeating(
                _scheduled_announcement_job,
                interval=interval_s,
                first=0,
                name=job_name,
                data={'announcement': announcement, 'admin_id': update.effective_user.id, 'end_ts': end_ts},
            )
            scheduled_announce_jobs[job_name] = {
                'type': 'every',
                'created_by': update.effective_user.id,
                'created_at': datetime.now(),
            }
            await update.message.reply_text(
                f"✅ Scheduled announcement every {args[1]} for {args[3]} (starting now).\nJob: {job_name}",
                parse_mode=ParseMode.HTML,
            )
            return

        if args and args[0].lower() == 'between' and len(args) >= 6 and args[3].lower() == 'every':
            # between 08:00 08:30 every 5m <msg>
            start_str = args[1]
            end_str = args[2]
            interval_s = await _parse_simple_duration_to_seconds(args[4])
            announcement = " ".join(args[5:]).strip()
            if not announcement:
                await update.message.reply_text("❌ Missing message text for scheduled announcement.")
                return

            ist_tz = pytz.timezone("Asia/Kolkata")
            now_ist = datetime.now(ist_tz)
            sh, sm = start_str.split(":", 1)
            eh, em = end_str.split(":", 1)
            start_ist = now_ist.replace(hour=int(sh), minute=int(sm), second=0, microsecond=0)
            end_ist = now_ist.replace(hour=int(eh), minute=int(em), second=0, microsecond=0)

            # If window already ended today, schedule for tomorrow
            if end_ist <= now_ist:
                start_ist = start_ist + timedelta(days=1)
                end_ist = end_ist + timedelta(days=1)
            # If end before start, assume crosses midnight
            if end_ist <= start_ist:
                end_ist = end_ist + timedelta(days=1)

            first_delay = max((start_ist - now_ist).total_seconds(), 0)
            end_ts = time.time() + max((end_ist - now_ist).total_seconds(), 1)

            job_queue = context.application.job_queue
            job_name = f"announce_between_{update.effective_user.id}_{int(time.time())}"
            job_queue.run_repeating(
                _scheduled_announcement_job,
                interval=interval_s,
                first=first_delay,
                name=job_name,
                data={'announcement': announcement, 'admin_id': update.effective_user.id, 'end_ts': end_ts},
            )
            scheduled_announce_jobs[job_name] = {
                'type': 'between',
                'created_by': update.effective_user.id,
                'created_at': datetime.now(),
            }
            await update.message.reply_text(
                f"✅ Scheduled announcement between {start_str}–{end_str} IST every {args[4]}.\nJob: {job_name}",
                parse_mode=ParseMode.HTML,
            )
            return

        if args and args[0].lower() == 'at' and len(args) >= 3:
            # at HH:MM <msg> OR at YYYY-MM-DD HH:MM <msg>
            # Detect if args[1] is date
            when_parts = []
            msg_start_idx = 2
            if '-' in args[1] and len(args) >= 4:
                when_parts = [args[1], args[2]]
                msg_start_idx = 3
            else:
                when_parts = [args[1]]
                msg_start_idx = 2

            run_at_ist = _parse_ist_datetime_from_parts(when_parts)
            announcement = " ".join(args[msg_start_idx:]).strip()
            if not announcement:
                await update.message.reply_text("❌ Missing message text for scheduled announcement.")
                return

            now_utc = datetime.now(timezone.utc)
            run_at_utc = run_at_ist.astimezone(timezone.utc)
            delay = max((run_at_utc - now_utc).total_seconds(), 0)

            job_queue = context.application.job_queue
            job_name = f"announce_at_{update.effective_user.id}_{int(time.time())}"
            job_queue.run_once(
                _one_time_announcement_job,
                when=delay,
                name=job_name,
                data={'announcement': announcement, 'admin_id': update.effective_user.id},
            )
            scheduled_announce_jobs[job_name] = {
                'type': 'at',
                'created_by': update.effective_user.id,
                'created_at': datetime.now(),
            }
            await update.message.reply_text(
                f"✅ Scheduled announcement at {run_at_ist.strftime('%Y-%m-%d %H:%M')} IST.\nJob: {job_name}",
                parse_mode=ParseMode.HTML,
            )
            return
    except Exception as e_sched:
        logger.warning(f"Announcement schedule parse failed, falling back to normal announce: {e_sched}")

    # Default: normal announcement content and target filter
    announcement = raw_after_cmd
    target_filter = "all"  # "all" or "nonbuyers2d"

    # Support simple filter prefix: "nonbuyers2d" <message>
    first_token, _, rest = announcement.partition(" ")
    if first_token.lower() == "nonbuyers2d":
        target_filter = "nonbuyers2d"
        announcement = rest or ""

    # Handle empty announcement after parsing
    if not announcement.strip():
        await update.message.reply_text(
            "❌ <b>Empty announcement</b>\n\n"
            "Please provide a message after <code>/announce</code>\n\n"
            "Example: <code>/announce Hello everyone! 👋</code>",
            parse_mode=ParseMode.HTML
        )
        return

    # Store the raw announcement message and target filter in context for later use
    context.user_data['pending_announcement'] = announcement
    context.user_data['pending_announcement_filter'] = target_filter

    # Human-readable target description
    if target_filter == "nonbuyers2d":
        target_label = "users who did NOT purchase in the last 2 days"
    else:
        target_label = "ALL users"

    # Confirm the announcement
    keyboard = [
        [InlineKeyboardButton("✅ Send Announcement", callback_data=f'announce_confirm_{hash(announcement)}')],
        [InlineKeyboardButton("❌ Cancel", callback_data='announce_cancel')]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)

    # Show preview using HTML parsing (much more reliable than Markdown)
    preview_message = (
        f"📢 <b>Announcement Preview:</b>\n\n{announcement}\n\n"
        f"⚠️ This will be sent to <b>{target_label}</b>. Continue?"
    )
    try:
        await update.message.reply_text(
            preview_message,
            reply_markup=reply_markup,
            parse_mode=ParseMode.HTML
        )
    except Exception as e:

        # If HTML parsing fails, fall back to no parsing to ensure message is sent
        logger.warning(f"HTML parsing failed for announcement preview: {e}")
        await update.message.reply_text(
            f"📢 Announcement Preview:\n\n{announcement}\n\n⚠️ This will be sent to ALL users. Continue?",
            reply_markup=reply_markup
        )

# ==========================================

# ULTRA-FAST IMAGE ANNOUNCEMENT SYSTEM

# Parallel processing with progress tracking

# ==========================================




# ULTRA-FAST AUDIO ANNOUNCEMENT SYSTEM





# Admin sales data command
@secure_command("sales", admin_only=True, require_concurrent_check=True)
async def sales_stats(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """
    Advanced admin command to show comprehensive sales statistics
    Usage Examples:
    /sales - Show all-time stats
    /sales after 12 pm 3 09 2025 - After specific date/time
    /sales after today - After start of today
    /sales after yesterday - After start of yesterday  
    /sales after 1h - After 1 hour ago
    /sales after 30m - After 30 minutes ago
    /sales after 2d - After 2 days ago
    /sales after week - After 1 week ago
    /sales after month - After 1 month ago
    """

    # Check if user is admin
    if update.effective_user.id not in ADMIN_IDS:
        await update.message.reply_text("❌ You don't have permission to use this command.")
        return

    # Parse the "after" parameter for date filtering
    filter_datetime = None
    filter_applied = False
    filter_description = ""

    # Quick response - don't show processing message for simple queries
    processing_msg = None
    if context.args and len(context.args) > 0:
        processing_msg = await update.message.reply_text("🔄 Processing...")
    if context.args and len(context.args) >= 2 and context.args[0].lower() == 'after':
        try:
            filter_input = context.args[1:]
            current_time = datetime.now()

            # Advanced parsing - handle multiple formats
            if len(filter_input) == 1:

                # Single word shortcuts
                shortcut = filter_input[0].lower()
                if shortcut == 'today':
                    filter_datetime = current_time.replace(hour=0, minute=0, second=0, microsecond=0)
                    filter_description = "start of today"
                elif shortcut == 'yesterday':
                    filter_datetime = (current_time - timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
                    filter_description = "start of yesterday"
                elif shortcut == 'week':
                    filter_datetime = current_time - timedelta(weeks=1)
                    filter_description = "1 week ago"
                elif shortcut == 'month':
                    filter_datetime = current_time - timedelta(days=30)
                    filter_description = "1 month ago"
                elif shortcut.endswith('h'):  # Hours: 1h, 2h, 24h
                    hours = int(shortcut[:-1])
                    if hours <= 0 or hours > 8760:  # Max 1 year in hours
                        raise ValueError(f"Invalid hours: {hours}. Use 1-8760.")
                    filter_datetime = current_time - timedelta(hours=hours)
                    filter_description = f"{hours} hour{'s' if hours > 1 else ''} ago"
                elif shortcut.endswith('m'):  # Minutes: 30m, 60m
                    minutes = int(shortcut[:-1])
                    if minutes <= 0 or minutes > 525600:  # Max 1 year in minutes
                        raise ValueError(f"Invalid minutes: {minutes}. Use 1-525600.")
                    filter_datetime = current_time - timedelta(minutes=minutes)
                    filter_description = f"{minutes} minute{'s' if minutes > 1 else ''} ago"
                elif shortcut.endswith('d'):  # Days: 1d, 7d, 30d
                    days = int(shortcut[:-1])
                    if days <= 0 or days > 365:
                        raise ValueError(f"Invalid days: {days}. Use 1-365.")
                    filter_datetime = current_time - timedelta(days=days)
                    filter_description = f"{days} day{'s' if days > 1 else ''} ago"
                else:
                    raise ValueError(f"Unknown shortcut: {shortcut}")
            elif len(filter_input) >= 5:

                # Traditional format: /sales after 12 pm 3 09 2025
                hour_str = filter_input[0]  # "12"
                ampm_str = filter_input[1].lower()  # "am" or "pm"
                day_str = filter_input[2]  # "3"
                month_str = filter_input[3]  # "09"
                year_str = filter_input[4] if len(filter_input) > 4 else str(current_time.year)

                # Validate input parameters
                if ampm_str not in ['am', 'pm']:
                    raise ValueError(f"Invalid AM/PM format: {ampm_str}. Use 'am' or 'pm'.")

                # Convert hour to 24-hour format
                hour = int(hour_str)
                if hour < 1 or hour > 12:
                    raise ValueError(f"Invalid hour: {hour}. Use 1-12 format.")
                if ampm_str == 'pm' and hour != 12:
                    hour += 12
                elif ampm_str == 'am' and hour == 12:
                    hour = 0

                # Validate and convert date components
                day = int(day_str)
                month = int(month_str)
                year = int(year_str)
                if day < 1 or day > 31:
                    raise ValueError(f"Invalid day: {day}. Use 1-31.")
                if month < 1 or month > 12:
                    raise ValueError(f"Invalid month: {month}. Use 1-12.")
                if year < 2020 or year > 2030:
                    raise ValueError(f"Invalid year: {year}. Use 2020-2030.")

                # Create datetime object
                filter_datetime = datetime(year, month, day, hour, 0, 0)
                filter_description = f"{filter_datetime.strftime('%b %d, %Y at %I:%M %p')}"
            else:
                raise ValueError("Invalid format. Use shortcuts like 'today', '1h', '30m' or full format.")
            filter_applied = True
            logger.info(f"📅 Sales filter set to after: {filter_datetime} ({filter_description})")
        except (ValueError, IndexError) as e:
            logger.error(f"Error parsing date filter: {e}")
            error_msg = (
                "❌ **Invalid Date Format**\n\n"
                "**Quick Shortcuts:**\n"
                "• `/sales after today` - From start of today\n"
                "• `/sales after yesterday` - From start of yesterday\n"
                "• `/sales after 1h` - From 1 hour ago\n"
                "• `/sales after 30m` - From 30 minutes ago\n"
                "• `/sales after 2d` - From 2 days ago\n"
                "• `/sales after week` - From 1 week ago\n"
                "• `/sales after month` - From 1 month ago\n\n"
                "**Traditional Format:**\n"
                "• `/sales after 12 pm 3 09 2025`\n"
                "• `/sales after 6 am 15 12 2024`\n\n"
                "**Time Units:**\n"
                "• `h` = hours (1h, 24h)\n"
                "• `m` = minutes (30m, 60m)\n"
                "• `d` = days (1d, 7d, 30d)\n\n"
                f"**Error:** {str(e)}"
            )
            if processing_msg:
                await processing_msg.edit_text(error_msg, parse_mode="Markdown")
            else:
                await update.message.reply_text(error_msg, parse_mode="Markdown")
            return
    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        # Optimized: Get total count only if needed (no filter applied)
        total_orders_count = 0
        if not filter_applied:
            cursor.execute("SELECT COUNT(*) FROM orders")
            total_orders_count = cursor.fetchone()[0] or 0
            logger.info(f"🔍 Total orders in database: {total_orders_count}")

        # Prepare date filter condition and parameters
        # NOTE: Use actual purchase time = COALESCE(payment_verified_at, created_at)
        date_filter_condition = ""
        date_filter_params = []
        filtered_count = 0
        if filter_datetime:
            date_filter_condition = "WHERE datetime(COALESCE(payment_verified_at, created_at)) >= ?"

            # Format datetime for SQLite compatibility
            sqlite_datetime = filter_datetime.strftime('%Y-%m-%d %H:%M:%S')
            date_filter_params = [sqlite_datetime]

            # Quick check if filter datetime is valid (same purchase time definition)
            cursor.execute(
                "SELECT COUNT(*) FROM orders WHERE datetime(COALESCE(payment_verified_at, created_at)) >= ?",
                [sqlite_datetime],
            )
            filtered_count = cursor.fetchone()[0] or 0
            logger.info(f"🔍 Orders after filter date (by purchase time): {filtered_count}")

        # Single optimized query to get all statistics at once
        if filter_applied:

            # Filtered statistics query
            # NOTE: "completed" here means actual purchase done:
            # order_status IN ('completed','verified') OR payment_verified_at IS NOT NULL
            combined_query = f"""
                SELECT 
                    -- Overall filtered stats (actual purchases)
                    COUNT(CASE WHEN (order_status IN ('completed','verified') OR payment_verified_at IS NOT NULL) THEN 1 END) as completed_orders,
                    COUNT(CASE WHEN order_status = 'pending' THEN 1 END) as pending_orders,
                    COUNT(CASE WHEN order_status = 'cancelled' THEN 1 END) as cancelled_orders,
                    COUNT(CASE WHEN order_status = 'expired' THEN 1 END) as expired_orders,
                    COALESCE(SUM(CASE WHEN (order_status IN ('completed','verified') OR payment_verified_at IS NOT NULL) THEN selected_licenses ELSE 0 END), 0) as total_licenses,
                    COALESCE(SUM(CASE WHEN (order_status IN ('completed','verified') OR payment_verified_at IS NOT NULL) THEN amount ELSE 0 END), 0) as total_revenue,
                    COUNT(*) as total_orders,
                    -- Today's stats (actual purchases based on purchase date)
                    (SELECT COUNT(CASE WHEN (order_status IN ('completed','verified') OR payment_verified_at IS NOT NULL) THEN 1 END)
                       FROM orders
                      WHERE DATE(COALESCE(payment_verified_at, created_at)) = DATE('now', 'localtime')) as today_completed,
                    (SELECT COALESCE(SUM(CASE WHEN (order_status IN ('completed','verified') OR payment_verified_at IS NOT NULL) THEN selected_licenses ELSE 0 END), 0)
                       FROM orders
                      WHERE DATE(COALESCE(payment_verified_at, created_at)) = DATE('now', 'localtime')) as today_licenses,
                    (SELECT COALESCE(SUM(CASE WHEN (order_status IN ('completed','verified') OR payment_verified_at IS NOT NULL) THEN amount ELSE 0 END), 0)
                       FROM orders
                      WHERE DATE(COALESCE(payment_verified_at, created_at)) = DATE('now', 'localtime')) as today_revenue
                FROM orders
                {date_filter_condition}
            """
            cursor.execute(combined_query, date_filter_params)
            combined_stats = cursor.fetchone()
            if combined_stats:
                stats = combined_stats[:7]  # First 7 values are overall stats
                today_stats = combined_stats[7:10]  # Next 3 values are today's stats
            else:
                stats = (0, 0, 0, 0, 0, 0, 0)
                today_stats = (0, 0, 0)
        else:

            # Unfiltered statistics query (optimized for all-time data)
            # NOTE: Same actual purchase definition for all-time stats
            combined_query = """
                SELECT 
                    COUNT(CASE WHEN (order_status IN ('completed','verified') OR payment_verified_at IS NOT NULL) THEN 1 END) as completed_orders,
                    COUNT(CASE WHEN order_status = 'pending' THEN 1 END) as pending_orders,
                    COUNT(CASE WHEN order_status = 'cancelled' THEN 1 END) as cancelled_orders,
                    COUNT(CASE WHEN order_status = 'expired' THEN 1 END) as expired_orders,
                    COALESCE(SUM(CASE WHEN (order_status IN ('completed','verified') OR payment_verified_at IS NOT NULL) THEN selected_licenses ELSE 0 END), 0) as total_licenses,
                    COALESCE(SUM(CASE WHEN (order_status IN ('completed','verified') OR payment_verified_at IS NOT NULL) THEN amount ELSE 0 END), 0) as total_revenue,
                    COUNT(*) as total_orders,
                    -- Today's stats (by purchase date)
                    COUNT(CASE WHEN (order_status IN ('completed','verified') OR payment_verified_at IS NOT NULL)
                                AND DATE(COALESCE(payment_verified_at, created_at)) = DATE('now', 'localtime') THEN 1 END) as today_completed,
                    COALESCE(SUM(CASE WHEN (order_status IN ('completed','verified') OR payment_verified_at IS NOT NULL)
                                         AND DATE(COALESCE(payment_verified_at, created_at)) = DATE('now', 'localtime') THEN selected_licenses ELSE 0 END), 0) as today_licenses,
                    COALESCE(SUM(CASE WHEN (order_status IN ('completed','verified') OR payment_verified_at IS NOT NULL)
                                         AND DATE(COALESCE(payment_verified_at, created_at)) = DATE('now', 'localtime') THEN amount ELSE 0 END), 0) as today_revenue
                FROM orders
            """
            cursor.execute(combined_query)
            combined_stats = cursor.fetchone()
            if combined_stats:
                stats = combined_stats[:7]  # First 7 values are overall stats
                today_stats = combined_stats[7:10]  # Next 3 values are today's stats
                total_orders_count = stats[6]  # Total orders from stats
            else:
                stats = (0, 0, 0, 0, 0, 0, 0)
                today_stats = (0, 0, 0)
                total_orders_count = 0

        # Ensure all stats values are not None
        stats = tuple(val or 0 for val in stats) if stats else (0, 0, 0, 0, 0, 0, 0)
        today_stats = tuple(val or 0 for val in today_stats) if today_stats else (0, 0, 0)
        logger.info(f"🔍 Combined stats result: {stats}")
        logger.info(f"🔍 Today's stats result: {today_stats}")

        # Get recent completed transactions (only top 5 for faster response)
        # Use actual purchase definition and purchase time for filtering
        recent_query = f"""
            SELECT order_id, selected_licenses, amount, created_at, payment_verified_at
            FROM orders 
            WHERE (order_status IN ('completed','verified') OR payment_verified_at IS NOT NULL)
                  {('AND datetime(COALESCE(payment_verified_at, created_at)) >= ?' if filter_datetime else '')}
            ORDER BY COALESCE(payment_verified_at, created_at) DESC 
            LIMIT 5
        """
        recent_params = [filter_datetime.strftime('%Y-%m-%d %H:%M:%S')] if filter_datetime else []
        cursor.execute(recent_query, recent_params)
        recent_transactions = cursor.fetchall() or []
        logger.info(f"🔍 Recent transactions count: {len(recent_transactions)}")
        return_db_connection(conn)

        # Format the response with optimized layout
        current_time = datetime.now().strftime('%H:%M')
        # Compact header
        stats_message = f"🧾 **Sales Dashboard** 🧾 `{current_time}`\n\n"

        # Show filter information if applied (compact format)
        if filter_applied and filter_description:
            stats_message += f"🔍 **Filter:** After {filter_description}\n"
            if filtered_count > 0:
                stats_message += f"📋 **Found:** {filtered_count} orders in period\n\n"
            else:
                stats_message += f"⚠️ **No orders found** in this period\n\n"
        else:
            stats_message += f"⏰ **Period:** All time\n\n"

        # Enhanced overall stats with metrics
        filter_label = "📈 Filtered" if filter_applied else "💯 Overall"
        stats_message += f"{filter_label}: **{stats[0]}** ✅ **{stats[4]}** 🪙 **₹{stats[5]:,}** 💰\n"
        stats_message += f"📊 Total: {stats[6]} | Pending: {stats[1]} | Cancelled: {stats[2]} | Expired: {stats[3]}\n"

        # Average license per order and revenue per license
        if stats[0] > 0:  # If there are completed orders
            avg_licenses_per_order = stats[4] / stats[0]
            avg_revenue_per_order = stats[5] / stats[0]
            avg_revenue_per_license = stats[5] / stats[4] if stats[4] > 0 else 0
            stats_message += f"📊 Avg: {avg_licenses_per_order:.1f} tokens/order | ₹{avg_revenue_per_order:,.0f}/order | ₹{avg_revenue_per_license:.0f}/token\n"
        stats_message += "\n"

        # Success rate (enhanced)
        if stats[6] > 0:
            success_rate = (stats[0] / stats[6]) * 100
            # Rate status emoji
            if success_rate >= 80:
                rate_emoji = "🚀"  # High success
            elif success_rate >= 60:
                rate_emoji = "📈"  # Good success
            elif success_rate >= 40:
                rate_emoji = "⚠️"  # Warning
            else:
                rate_emoji = "📉"  # Low success
            stats_message += f"{rate_emoji} **Success Rate:** {success_rate:.1f}%\n\n"

        # Today's performance (enhanced format)
        today_str = datetime.now().strftime('%m/%d')
        stats_message += f"📅 **Today ({today_str}):** {today_stats[0]} ✅ {today_stats[1]} 🪙 ₹{today_stats[2]:,} 💰"

        # Today's performance vs overall (if have data)
        if stats[0] > 0 and today_stats[0] > 0:
            today_percentage = (today_stats[0] / stats[0]) * 100
            if today_percentage >= 50:
                trend_emoji = "🔥"  # Hot day
            elif today_percentage >= 20:
                trend_emoji = "🚀"  # Good day
            else:
                trend_emoji = "📊"  # Normal
            stats_message += f" {trend_emoji}({today_percentage:.0f}% of total)\n\n"
        else:
            stats_message += "\n\n"

        # Recent transactions (compact, only top 5)
        if recent_transactions:
            transaction_label = "🕒 Recent" if not filter_applied else "🕒 Filtered"
            stats_message += f"{transaction_label}:\n"
            for i, transaction in enumerate(recent_transactions, 1):
                order_id, licenses, amount, created_at, payment_verified_at = transaction

                # Use payment_verified_at if available, otherwise created_at
                time_to_use = payment_verified_at if payment_verified_at else created_at

                # Format time safely (compact format)
                try:
                    if time_to_use:
                        if 'T' in time_to_use:
                            order_time = datetime.fromisoformat(time_to_use.replace('Z', '+00:00')).strftime('%m/%d %H:%M')
                        else:
                            order_time = datetime.strptime(time_to_use, '%Y-%m-%d %H:%M:%S').strftime('%m/%d %H:%M')
                    else:
                        order_time = "N/A"
                except Exception:
                    order_time = "N/A"

                # Enhanced format: show essential info with better formatting
                short_order_id = order_id[-6:] if len(order_id) > 6 else order_id
                amount_formatted = f"₹{amount:,}" if amount >= 1000 else f"₹{amount}"
                stats_message += f"`{short_order_id}` {licenses} 🪙 {amount_formatted} {order_time}\n"
        else:
            no_data_label = "🕒 No recent orders" if not filter_applied else "🕒 No orders in period"
            stats_message += f"{no_data_label}\n"

        # Add cleanup and system stats with enhanced metrics
        cleanup_stats = auto_cleanup_manager.get_cleanup_stats()
        db_stats = auto_cleanup_manager._get_database_cleanup_stats()
        security_summary = security_manager.get_security_summary()
        stats_message += f"\n🧹 **System Status:**"
        stats_message += f"\n• Cleanup: {cleanup_stats['messages_cleaned_today']} msgs today | {cleanup_stats['active_chats']} chats tracked"
        stats_message += f"\n• DB: {db_stats.get('total_tracked', 0)} messages tracked | {db_stats.get('pending_cleanup', 0)} pending cleanup"
        stats_message += f"\n• Security: {security_summary['recent_events_1h']} events/hr | {security_summary['blocked_users'] + security_summary['auto_blocked_users']} blocked"

        # Add announcement progress if any active
        active_announcements = [a for a in announcement_progress_tracker.values() if a.get('status') in ['starting', 'sending']]
        if active_announcements:
            stats_message += f"\n📢 Active announcements: {len(active_announcements)}"
        # Compact footer
        if not filter_applied:
            stats_message += f"\n🗄️ DB: {total_orders_count} total orders"

        # Send results (delete processing message if exists)
        if processing_msg:
            try:
                await processing_msg.edit_text(
                    stats_message,
                    parse_mode=ParseMode.MARKDOWN
                )
            except Exception:

                # If edit fails, send new message
                await processing_msg.delete()
                await update.message.reply_text(
                    stats_message,
                    parse_mode=ParseMode.MARKDOWN
                )
        else:
            await update.message.reply_text(
                stats_message,
                parse_mode=ParseMode.MARKDOWN
            )
        logger.info(f"✅ Sales stats successfully generated for user {update.effective_user.id}")
    except Exception as e:
        logger.error(f"❌ Error getting sales stats: {e}")

        # Send compact error information
        error_msg = (
            f"❌ **Database Error**\n\n"
            f"Failed to fetch sales data.\n"
            f"Error: `{str(e)[:100]}`\n\n"
            f"Try: `/sales` or `/sales after today`"
        )
        if processing_msg:
            try:
                await processing_msg.edit_text(error_msg, parse_mode=ParseMode.MARKDOWN)
            except Exception:
                await update.message.reply_text(error_msg, parse_mode=ParseMode.MARKDOWN)
        else:
            await update.message.reply_text(error_msg, parse_mode=ParseMode.MARKDOWN)

# Admin security monitoring command
@secure_command("security", admin_only=True, require_concurrent_check=False)
async def security_status(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """
    Admin command to show comprehensive security status
    Usage: /security
    """
    try:
        security_summary = security_manager.get_security_summary()

        # Get detailed security information
        current_time = time.time()

        # Recent critical events
        critical_events = [
            e for e in security_manager.security_events[-50:]  # Last 50 events
            if e['severity'] in ['CRITICAL', 'WARNING'] and current_time - e['timestamp'].timestamp() < 3600
        ]

        # Blocked users details
        blocked_users = []
        for user_id in security_manager.blocked_users:
            blocked_users.append(f"Manual: {user_id}")
        for user_id, activity in security_manager.suspicious_activity.items():
            if activity['blocked_until'] > current_time:
                remaining = int(activity['blocked_until'] - current_time)
                blocked_users.append(f"Auto: {user_id} ({remaining}s left, score: {activity['score']})")

        # Format the security report using HTML for better parsing reliability
        security_message = f"🔒 <b>Security Status Report</b>\n\n"
        security_message += f"📊 <b>Overview:</b>\n"
        security_message += f"• Total Events: {security_summary['total_security_events']}\n"
        security_message += f"• Events (1h): {security_summary['recent_events_1h']}\n"
        security_message += f"• Active Rate Limits: {security_summary['active_rate_limits']}\n"
        security_message += f"• Verification Blocks: {security_summary['verification_blocks']}\n"
        security_message += f"• Suspicious Users: {security_summary['suspicious_users']}\n\n"
        security_message += f"🚫 <b>Blocked Users ({security_summary['blocked_users'] + security_summary['auto_blocked_users']}):</b>\n"
        if blocked_users:
            for i, user_info in enumerate(blocked_users[:10], 1):  # Show max 10
                # Escape HTML special characters in user_info
                user_info_safe = str(user_info).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
                security_message += f"{i}. {user_info_safe}\n"
            if len(blocked_users) > 10:
                security_message += f"... and {len(blocked_users) - 10} more\n"
        else:
            security_message += "✅ No users currently blocked\n"
        security_message += f"\n⚠️ <b>Recent Critical Events:</b>\n"
        if critical_events:
            for i, event in enumerate(critical_events[-5:], 1):  # Show last 5 critical
                time_str = event['timestamp'].strftime('%H:%M:%S')
                # Escape HTML special characters in event details
                event_type_safe = str(event['type']).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
                event_details_safe = str(event['details'][:50]).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
                security_message += f"{i}. [{time_str}] {event_type_safe} - User {event['user_id']}: {event_details_safe}{'...' if len(event['details']) > 50 else ''}\n"
        else:
            security_message += "✅ No critical events in the last hour\n"

        # Add system protection status
        security_message += f"\n🛡️ <b>Protection Systems:</b>\n"
        security_message += f"• Rate Limiting: ✅ Active\n"
        security_message += f"• Input Validation: ✅ Active\n"
        security_message += f"• Attack Detection: ✅ Active\n"
        security_message += f"• Auto-blocking: ✅ Active\n"
        security_message += f"• Verification Limits: ✅ Active\n"

        # Configuration summary
        config = security_manager.config
        security_message += f"\n⚙️ <b>Configuration:</b>\n"
        security_message += f"• Commands/min: {config['max_commands_per_minute']}\n"
        security_message += f"• Verify attempts/order: {config['max_verify_attempts_per_order']}\n"
        security_message += f"• Max concurrent ops: {config['max_concurrent_operations']}\n"
        security_message += f"• Auto-block threshold: {config['suspicious_threshold']}\n"
        security_message += f"• Block duration: {config['auto_block_duration']}s\n"
        await update.message.reply_text(
            security_message,
            parse_mode=ParseMode.HTML
        )
        logger.info(f"✅ Security status report generated for admin {update.effective_user.id}")
    except Exception as e:
        logger.error(f"❌ Error generating security status: {e}")
        error_msg = str(e)[:100].replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
        await update.message.reply_text(
            f"❌ <b>Security Status Error</b>\n\n"\
            f"Failed to generate security report.\n"\
            f"Error: <code>{error_msg}</code>",
            parse_mode=ParseMode.HTML
        )


# Admin command to block a user


# Admin command to list all blocked users (permanent + temporary)


# Admin command to unblock a user


# Admin command to unblock all users at once


# Admin cleanup verification command

# Admin file sharing command









# Admin user clearing command





# Function to actually perform user data clearing (called by callback)


# Callback handlers for confirmed operations



# Admin top buyers command
@secure_command("topbuyers", admin_only=True, require_concurrent_check=True)
async def admin_top_buyers_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Show top buyers by actual spend.

    Usage examples:
      /topbuyers                - Top 10 buyers (all time)
      /topbuyers 20             - Top 20 buyers (all time)
      /topbuyers month          - Top 10 buyers in current month
      /topbuyers 20 month       - Top 20 buyers in current month
    """

    # Security decorator already enforces admin_only, but keep explicit check for clarity
    if update.effective_user.id not in ADMIN_IDS:
        await update.message.reply_text("❌ You don't have permission to use this command.")
        return

    # Parse arguments
    raw_args = context.args or []
    args = [a.lower() for a in raw_args]
    limit = 10

    # Time filter options
    use_current_month = False
    explicit_month_key: Optional[str] = None
    explicit_month_label: Optional[str] = None
    date_from: Optional[str] = None
    date_to: Optional[str] = None

    # 1) Optional numeric limit as first argument
    if args:
        try:
            maybe_limit = int(args[0])
            if 1 <= maybe_limit <= 100:
                limit = maybe_limit
                raw_args = raw_args[1:]
                args = [a.lower() for a in raw_args]
        except ValueError:
            pass

    # 2) Time filters: current month, explicit month-year, or date range
    if args:
        # /topbuyers month | thismonth | current
        if args[0] in ("month", "thismonth", "current"):
            use_current_month = True
        # /topbuyers jan 2026
        elif len(args) >= 2:
            month_names = {
                "jan": 1, "january": 1,
                "feb": 2, "february": 2,
                "mar": 3, "march": 3,
                "apr": 4, "april": 4,
                "may": 5,
                "jun": 6, "june": 6,
                "jul": 7, "july": 7,
                "aug": 8, "august": 8,
                "sep": 9, "sept": 9, "september": 9,
                "oct": 10, "october": 10,
                "nov": 11, "november": 11,
                "dec": 12, "december": 12,
            }
            m_token = args[0]
            y_token = args[1]
            if m_token in month_names and y_token.isdigit() and len(y_token) == 4:
                m_num = month_names[m_token]
                y_num = int(y_token)
                explicit_month_key = f"{y_num:04d}-{m_num:02d}"
                # Build nice label like "Jan 2026"
                explicit_month_label = datetime(y_num, m_num, 1).strftime("%b %Y")
            # /topbuyers from YYYY-MM-DD to YYYY-MM-DD
            elif "from" in args:
                try:
                    from_idx = args.index("from")
                    if from_idx + 1 < len(args):
                        date_from = args[from_idx + 1]
                    if "to" in args:
                        to_idx = args.index("to")
                        if to_idx + 1 < len(args):
                            date_to = args[to_idx + 1]
                    # Basic validation (YYYY-MM-DD)
                    if date_from:
                        datetime.strptime(date_from, "%Y-%m-%d")
                    if date_to:
                        datetime.strptime(date_to, "%Y-%m-%d")
                except Exception:
                    await update.message.reply_text(
                        "❌ Invalid date format. Use: `/topbuyers [limit] from YYYY-MM-DD to YYYY-MM-DD`",
                        parse_mode=ParseMode.MARKDOWN,
                    )
                    return

    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        # Base query: actual purchases only (completed/verified or payment_verified_at not NULL)
        base_query = """
            SELECT 
                o.telegram_id,
                COALESCE(u.username, '') AS username,
                COALESCE(u.first_name, '') AS first_name,
                COALESCE(u.last_name, '') AS last_name,
                COUNT(*) AS orders_count,
                COALESCE(SUM(o.amount), 0) AS total_spent,
                COALESCE(SUM(o.selected_licenses), 0) AS total_tokens,
                MIN(COALESCE(o.payment_verified_at, o.created_at)) AS first_purchase,
                MAX(COALESCE(o.payment_verified_at, o.created_at)) AS last_purchase
            FROM orders o
            LEFT JOIN users u ON u.user_id = o.telegram_id
            WHERE (
                    o.order_status IN ('completed','verified')
                 OR o.payment_verified_at IS NOT NULL
            )
        """
        params: list[Any] = []
        title_suffix = "(All Time)"

        # Apply time filters
        if use_current_month:
            # Filter by current calendar month, using purchase date
            now = datetime.now()
            month_key = now.strftime("%Y-%m")  # e.g. 2026-01
            base_query += " AND strftime('%Y-%m', COALESCE(o.payment_verified_at, o.created_at)) = ?"
            params.append(month_key)
            title_suffix = f"(This Month: {month_key})"
        elif explicit_month_key:
            base_query += " AND strftime('%Y-%m', COALESCE(o.payment_verified_at, o.created_at)) = ?"
            params.append(explicit_month_key)
            if explicit_month_label:
                title_suffix = f"({explicit_month_label})"
            else:
                title_suffix = f"(Month: {explicit_month_key})"
        elif date_from or date_to:
            if date_from:
                base_query += " AND date(COALESCE(o.payment_verified_at, o.created_at)) >= ?"
                params.append(date_from)
            if date_to:
                base_query += " AND date(COALESCE(o.payment_verified_at, o.created_at)) <= ?"
                params.append(date_to)
            if date_from and date_to:
                title_suffix = f"(From {date_from} to {date_to})"
            elif date_from:
                title_suffix = f"(From {date_from})"
            elif date_to:
                title_suffix = f"(Up to {date_to})"

        base_query += " GROUP BY o.telegram_id"
        base_query += " ORDER BY total_spent DESC"
        base_query += " LIMIT ?"
        params.append(limit)

        cursor.execute(base_query, params)
        rows = cursor.fetchall() or []
        return_db_connection(conn)

        if not rows:
            await update.message.reply_text(
                "🏆 **Top Buyers**\n\n"
                "No completed purchases found for the selected period.",
                parse_mode=ParseMode.MARKDOWN,
            )
            return

        # Build leaderboard message
        header = f"🏆 **Top Buyers {title_suffix}**\n\n"
        lines = []
        per_token_price = PRICE_CONFIG.get('per_key_price', 99) or 99
        for idx, row in enumerate(rows, 1):
            (
                tg_id,
                username,
                first_name,
                last_name,
                orders_count,
                total_spent,
                total_tokens,
                first_purchase,
                last_purchase,
            ) = row

            # Derive token count from total spend (more accurate when manual spends exist)
            try:
                derived_tokens = int(total_spent // per_token_price)
            except Exception:
                derived_tokens = 0

            # Build full name and username line
            full_name_parts = [p for p in [first_name, last_name] if p]
            full_name = " ".join(full_name_parts) if full_name_parts else "(no name)"
            username_label = f"@{username}" if username else "—"

            # Format dates (show only date component)
            def _fmt_date(value):
                if not value:
                    return "N/A"
                try:
                    return datetime.fromisoformat(str(value).replace('Z', '+00:00')).strftime('%Y-%m-%d')
                except Exception:
                    return str(value)[:10]

            first_str = _fmt_date(first_purchase)
            last_str = _fmt_date(last_purchase)

            lines.append(
                f"{idx}. User ID: `{tg_id}`\n"
                f"   • Name: {full_name}\n"
                f"   • Username: {username_label}\n"
                f"   • Total Spent: ₹{int(total_spent)}\n"
                f"   • Orders: {orders_count} | TOKEN (orders): {total_tokens} | TOKEN (amt/₹{per_token_price}): {derived_tokens}\n"
                f"   • First: {first_str} | Last: {last_str}"
            )

        message = header + "\n\n".join(lines)
        await update.message.reply_text(message, parse_mode=ParseMode.MARKDOWN)
    except Exception as e:
        try:
            return_db_connection(conn)
        except Exception:
            pass
        logger.error(f"Error in admin_top_buyers_command: {e}")
        await update.message.reply_text(
            "❌ Error fetching top buyers. Please try again later.",
        )

# Admin manual spend add command
@secure_command("addspend", admin_only=True, require_concurrent_check=True)
async def admin_add_manual_spend_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Manually add spend for a user (for offline/manual purchases).

    Usage:
      /addspend <user_id> <amount> [note]

    Example:
      /addspend 123456789 1500 UPI offline payment

    This creates a synthetic completed order so that all statistics
    (total spent, /topbuyers, etc.) include the manual purchase.
    """

    # Extra safety: ensure only admins can call
    if update.effective_user.id not in ADMIN_IDS:
        await update.message.reply_text("❌ You don't have permission to use this command.")
        return

    args = context.args or []
    if len(args) < 2:
        await update.message.reply_text(
            "❌ Usage: /addspend <user_id|@username> <amount> [note]",
        )
        return

    try:
        target_identifier = args[0].strip()
        target_user_id = None
        if target_identifier.lstrip('@').isdigit():
            target_user_id = int(target_identifier.lstrip('@'))
        else:
            username = target_identifier.lstrip('@')
            conn_lookup = get_db_connection()
            cursor_lookup = conn_lookup.cursor()
            cursor_lookup.execute(
                """
                SELECT user_id, username, first_name, last_name
                FROM users
                WHERE LOWER(username) = LOWER(?)
                LIMIT 1
                """,
                (username,),
            )
            row = cursor_lookup.fetchone()
            return_db_connection(conn_lookup)
            if row:
                target_user_id = int(row[0])
            else:
                await update.message.reply_text(
                    f"❌ Username `@{username}` not found in users table.\n"
                    f"Use `/user @username` first to confirm the account exists.",
                    parse_mode=ParseMode.MARKDOWN,
                )
                return
    except Exception:
        await update.message.reply_text("❌ Invalid user identifier. Provide a Telegram user ID or saved username.")
        return

    try:
        amount_raw = args[1]
        amount = int(float(amount_raw))  # allow 1500, 1500.00, -1500, etc.
        if amount == 0:
            raise ValueError
    except ValueError:
        await update.message.reply_text(
            "❌ Invalid amount. Please provide a non-zero number (in ₹). "
            "Use positive for manual spend and negative for refunds/adjustments."
        )
        return

    note = " ".join(args[2:]) if len(args) > 2 else "manual_adjustment"

    # Build synthetic manual order
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    # Ensure reasonably unique manual order_id
    rand_suffix = ''.join(random.choices(string.ascii_uppercase + string.digits, k=6))
    order_id = f"MANUAL_{target_user_id}_{int(time.time())}_{rand_suffix}"

    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        cursor.execute(
            """
            INSERT INTO orders (
                telegram_id,
                order_id,
                selected_licenses,
                amount,
                order_status,
                payment_url,
                created_at,
                payment_verified_at,
                upi_id
            )
            VALUES (?, ?, ?, ?, 'completed', ?, ?, ?, ?)
            """,
            (
                target_user_id,
                order_id,
                0,  # tokens count unknown for manual adds; keep 0 so token stats are not skewed
                amount,
                f"MANUAL:{note[:100]}",
                now,
                now,
                "MANUAL",
            ),
        )
        conn.commit()
        return_db_connection(conn)

        # Compute new total spent for confirmation
        new_total = get_total_spent_for_user(target_user_id)

        await update.message.reply_text(
            "✅ Manual spend recorded successfully.\n\n"
            f"👤 User ID: `{target_user_id}`\n"
            f"💰 Added Amount: ₹{amount}\n"
            f"🧾 Manual Order ID: `{order_id}`\n"
            f"📊 New Total Spent: ₹{new_total}",
            parse_mode=ParseMode.MARKDOWN,
        )
    except Exception as e:
        try:
            return_db_connection(conn)
        except Exception:
            pass
        logger.error(f"Error in admin_add_manual_spend_command: {e}")
        await update.message.reply_text("❌ Error recording manual spend. Please try again later.")

# Admin today stats command

async def today_stats(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """
    Admin command to show today's successful payment statistics
    Usage: /today
    """

    # Check if user is admin
    if update.effective_user.id not in ADMIN_IDS:
        await update.message.reply_text("❌ You don't have permission to use this command.")
        return
    try:

        # Get today's date in YYYY-MM-DD format
        today = datetime.now().strftime('%Y-%m-%d')

        # Query database for today's successful payments
        conn = get_db_connection()
        cursor = conn.cursor()

        # Count completed orders for today
        cursor.execute("""
            SELECT COUNT(*) as total_orders,
                   SUM(selected_licenses) as total_licenses,
                   SUM(amount) as total_amount
            FROM orders 
            WHERE DATE(created_at) = ? AND order_status = 'completed'
        """, (today,))
        result = cursor.fetchone()
        return_db_connection(conn)
        if result and result[0] > 0:
            total_orders = result[0]
            total_licenses = result[1] or 0
            total_amount = result[2] or 0

            # Get additional details
            conn = get_db_connection()
            cursor = conn.cursor()

            # Get recent completed orders for today
            cursor.execute("""
                SELECT order_id, selected_licenses, amount, created_at, telegram_id
                FROM orders 
                WHERE DATE(created_at) = ? AND order_status = 'completed'
                ORDER BY created_at DESC
                LIMIT 10
            """, (today,))
            recent_orders = cursor.fetchall()
            return_db_connection(conn)

            # Format the response
            stats_message = f"📊 **Today's Payment Statistics** 📊\n\n"
            stats_message += f"📅 **Date:** {today}\n"
            stats_message += f"✅ **Successful Orders:** {total_orders}\n"
            stats_message += f"🪙 **Total TOKEN Sold:** {total_licenses}\n"
            stats_message += f"💰 **Total Revenue:** ₹{total_amount}\n\n"
            if recent_orders:
                stats_message += f"📋 **Recent Orders (Last 10):**\n"
                for i, order in enumerate(recent_orders, 1):
                    order_id, licenses, amount, created_at, user_id = order
                    # Format time
                    order_time = datetime.fromisoformat(created_at.replace('Z', '+00:00')).strftime('%H:%M:%S')
                    stats_message += f"{i}. Order: `{order_id}` | TOKEN: {licenses} | Amount: ₹{amount} | Time: {order_time}\n"
            await update.message.reply_text(
                stats_message,
                parse_mode=ParseMode.MARKDOWN
            )
        else:
            await update.message.reply_text(
                f"📊 **Today's Payment Statistics** 📊\n\n"
                f"📅 **Date:** {today}\n"
                f"✅ **Successful Orders:** 0\n"
                f"🪙 **Total TOKEN Sold:** 0\n"
                f"💰 **Total Revenue:** ₹0\n\n"
                f"🙂 No successful payments today yet!",
                parse_mode=ParseMode.MARKDOWN
            )
    except Exception as e:
        logger.error(f"Error getting today's stats: {e}")
        await update.message.reply_text(
            f"❌ **Error getting statistics**\n\n"
            f"An error occurred while fetching today's payment statistics.\n"
            f"Error: {str(e)}",
            parse_mode=ParseMode.MARKDOWN
        )

# Admin pending orders command

async def pending_orders(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """
    Admin command to show all pending orders with quick action buttons
    Usage: /pending
    """

    # Check if user is admin
    if update.effective_user.id not in ADMIN_IDS:
        await update.message.reply_text("❌ You don't have permission to use this command.")
        return
    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        # Get all pending orders
        cursor.execute("""
            SELECT order_id, telegram_id, selected_licenses, amount, created_at, expires_at, payment_url
            FROM orders 
            WHERE order_status = 'pending'
            ORDER BY created_at DESC
            LIMIT 10
        """)
        pending_orders_data = cursor.fetchall()
        return_db_connection(conn)
        if not pending_orders_data:
            await update.message.reply_text(
                "📋 **Pending Orders**\n\n"
                "✅ No pending orders found!\n\n"
                "All orders are either completed, cancelled, or expired.",
                parse_mode=ParseMode.MARKDOWN
            )
            return

        # Format the response
        current_time = datetime.now()
        response = f"📋 **Pending Orders ({len(pending_orders_data)}):**\n\n"
        for i, order in enumerate(pending_orders_data, 1):
            order_id, user_id, licenses, amount, created_at, expires_at, payment_url = order

            # Calculate time left
            if expires_at:
                try:
                    expire_time = datetime.fromisoformat(expires_at.replace('Z', '+00:00')).replace(tzinfo=None)
                    time_left = expire_time - current_time
                    if time_left.total_seconds() > 0:
                        minutes_left = int(time_left.total_seconds() / 60)
                        time_left_str = f"{minutes_left}m left"
                    else:
                        time_left_str = "⏰ EXPIRED"
                except:
                    time_left_str = "N/A"
            else:
                time_left_str = "N/A"

            # Format created time
            try:
                created_time = datetime.fromisoformat(created_at.replace('Z', '+00:00')).strftime('%H:%M')
            except:
                created_time = "N/A"
            short_order_id = order_id[-8:] if len(order_id) > 8 else order_id
            response += f"{i}. `{short_order_id}` | User: {user_id} | 🪙 {licenses} | ₹{amount}\n"
            response += f"   ⏰ {time_left_str} | 📅 {created_time}\n\n"

        # Add action buttons for the first few orders
        keyboard = []
        for i, order in enumerate(pending_orders_data[:5]):
            order_id = order[0]
            short_id = order_id[-8:] if len(order_id) > 8 else order_id
            keyboard.append([
                InlineKeyboardButton(f"✅ Verify {short_id}", callback_data=f'admin_verify_{order_id}'),
                InlineKeyboardButton(f"👤 User Info", callback_data=f'admin_user_{order[1]}'),
                InlineKeyboardButton(f"❌ Cancel", callback_data=f'admin_cancel_{order_id}')
            ])
        # Add refresh button
        keyboard.append([InlineKeyboardButton("🔄 Refresh", callback_data='admin_refresh_pending')])
        reply_markup = InlineKeyboardMarkup(keyboard)
        await update.message.reply_text(
            response,
            reply_markup=reply_markup,
            parse_mode=ParseMode.MARKDOWN
        )
    except Exception as e:
        logger.error(f"Error in pending orders command: {e}")
        await update.message.reply_text(
            f"❌ **Error**\n\n"
            f"Failed to fetch pending orders.\n"
            f"Error: `{str(e)[:100]}`",
            parse_mode=ParseMode.MARKDOWN
        )

# Admin orders command with filters

async def orders_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """
    Admin command to show orders with various filters
    Usage: 
    /orders - Show recent orders
    /orders today - Show today's orders
    /orders user <user_id> - Show orders for specific user
    """

    # Check if user is admin
    if update.effective_user.id not in ADMIN_IDS:
        await update.message.reply_text("❌ You don't have permission to use this command.")
        return
    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        # Parse command arguments
        args = context.args
        filter_type = "recent"
        filter_value = None
        query_params = []
        if args:
            if args[0].lower() == "today":
                filter_type = "today"
            elif args[0].lower() == "user" and len(args) > 1:
                filter_type = "user"
                try:
                    filter_value = int(args[1])
                except ValueError:
                    await update.message.reply_text(
                        "❌ **Invalid User ID**\n\n"
                        "Please provide a valid numeric user ID.\n\n"
                        "Example: `/orders user 123456789`",
                        parse_mode=ParseMode.MARKDOWN
                    )
                    return_db_connection(conn)
                    return

        # Build query based on filter
        if filter_type == "today":
            query = """
                SELECT order_id, telegram_id, selected_licenses, amount, order_status,
                       created_at, payment_verified_at, expires_at
                FROM orders
                WHERE (order_status IN ('completed','verified') OR payment_verified_at IS NOT NULL)
                  AND DATE(COALESCE(payment_verified_at, created_at)) = DATE('now', 'localtime')
                ORDER BY COALESCE(payment_verified_at, created_at) DESC
                LIMIT 15
            """
            query_params = []
            title = "Today's Orders"
        elif filter_type == "user":
            query = """
                SELECT order_id, telegram_id, selected_licenses, amount, order_status, 
                       created_at, payment_verified_at, expires_at
                FROM orders 
                WHERE telegram_id = ?
                ORDER BY created_at DESC
                LIMIT 15
            """
            query_params = [filter_value]
            title = f"Orders for User {filter_value}"
        else:  # recent
            query = """
                SELECT order_id, telegram_id, selected_licenses, amount, order_status, 
                       created_at, payment_verified_at, expires_at
                FROM orders 
                ORDER BY created_at DESC
                LIMIT 15
            """
            query_params = []
            title = "Recent Orders"
        cursor.execute(query, query_params)
        orders_data = cursor.fetchall()
        return_db_connection(conn)
        if not orders_data:
            await update.message.reply_text(
                f"📋 **{title}**\n\n"
                "✅ No orders found!\n\n"
                "Try a different filter or check back later.",
                parse_mode=ParseMode.MARKDOWN
            )
            return

        # Format the response
        response = f"📋 **{title} ({len(orders_data)}):**\n\n"

        # Add statistics for the filtered results
        completed_count = sum(1 for order in orders_data if order[4] == 'completed')
        pending_count = sum(1 for order in orders_data if order[4] == 'pending')
        cancelled_count = sum(1 for order in orders_data if order[4] == 'cancelled')
        expired_count = sum(1 for order in orders_data if order[4] == 'expired')
        total_revenue = sum(order[3] for order in orders_data if order[4] == 'completed')
        response += f"📊 **Summary:** ✅{completed_count} ⏳{pending_count} ❌{cancelled_count} ⏰{expired_count}\n"
        response += f"💰 **Revenue:** ₹{total_revenue}\n\n"
        for i, order in enumerate(orders_data, 1):
            order_id, user_id, licenses, amount, status, created_at, payment_verified_at, expires_at = order

            # Format status with emoji
            status_emoji = {
                'completed': '✅',
                'pending': '⏳',
                'cancelled': '❌',
                'expired': '⏰'
            }.get(status, '❓')

            # Format created time
            try:
                if 'T' in created_at:
                    created_time = datetime.fromisoformat(created_at.replace('Z', '+00:00')).strftime('%m/%d %H:%M')
                else:
                    created_time = datetime.strptime(created_at, '%Y-%m-%d %H:%M:%S').strftime('%m/%d %H:%M')
            except:
                created_time = "N/A"
            short_order_id = order_id[-8:] if len(order_id) > 8 else order_id
            response += f"{i}. `{short_order_id}` {status_emoji} | User: {user_id}\n"
            response += f"   {licenses} 🪙 ₹{amount} | {created_time}\n"

            # Add payment verification time if completed
            if status == 'completed' and payment_verified_at:
                try:
                    if 'T' in payment_verified_at:
                        verified_time = datetime.fromisoformat(payment_verified_at.replace('Z', '+00:00')).strftime('%H:%M')
                    else:
                        verified_time = datetime.strptime(payment_verified_at, '%Y-%m-%d %H:%M:%S').strftime('%H:%M')
                    response += f"   ✅ Verified: {verified_time}\n"
                except:
                    pass
            response += "\n"

        # Add action buttons for common operations
        keyboard = [
            [InlineKeyboardButton("📋 Pending Orders", callback_data='admin_show_pending')],
            [InlineKeyboardButton("🔄 Refresh", callback_data=f'admin_orders_{filter_type}_{filter_value or ""}')] 
        ]

        # Add filter-specific buttons
        if filter_type != "today":
            keyboard.append([InlineKeyboardButton("📅 Today's Orders", callback_data='admin_orders_today_')])
        reply_markup = InlineKeyboardMarkup(keyboard)
        await update.message.reply_text(
            response,
            reply_markup=reply_markup,
            parse_mode=ParseMode.MARKDOWN
        )
    except Exception as e:
        logger.error(f"Error in orders command: {e}")
        await update.message.reply_text(
            f"❌ **Error**\n\n"
            f"Failed to fetch orders.\n"
            f"Error: `{str(e)[:100]}`",
            parse_mode=ParseMode.MARKDOWN
        )

# Admin verify payment command

async def admin_verify_payment(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """
    Admin command to manually verify a payment
    Usage: /verify <order_id>
    """

    # Check if user is admin
    if update.effective_user.id not in ADMIN_IDS:
        await update.message.reply_text("❌ You don't have permission to use this command.")
        return

    # Check if order ID is provided
    if not context.args:
        await update.message.reply_text(
            "🔧 **Manual Payment Verification**\n\n"
            "Usage: `/verify <order_id>`\n\n"
            "This will manually verify and complete a payment.\n\n"
            "Example: `/verify ABC123456789`",
            parse_mode=ParseMode.MARKDOWN
        )
        return
    order_id = context.args[0]
    try:
        conn = get_db_connection()
        order = get_order_by_id(conn, order_id)
        if not order:
            return_db_connection(conn)
            await update.message.reply_text(
                f"❌ **Order Not Found**\n\n"
                f"Order ID: `{order_id}`\n\n"
                f"Please check the order ID and try again.",
                parse_mode=ParseMode.MARKDOWN
            )
            return
        if order['order_status'] != 'pending':
            return_db_connection(conn)
            await update.message.reply_text(
                f"⚠️ **Order Not Pending**\n\n"
                f"Order ID: `{order_id}`\n"
                f"Status: {order['order_status']}\n\n"
                f"Only pending orders can be manually verified.",
                parse_mode=ParseMode.MARKDOWN
            )
            return

        # Generate TOKEN 
        license_keys = json.dumps([f"LICENSE_{order_id}_{i}" for i in range(order['selected_licenses'])])

        # Mark order as completed
        if verify_payment(conn, order_id, license_keys):

            # Stop countdown timer since payment is verified
            stop_countdown_timer(order_id)

            # Clean up verify attempts for this order
            if order_id in verify_attempts:
                del verify_attempts[order_id]

            # Add message to queue for bot-to-bot communication
            message_text = f"/create {order['telegram_id']} {order['selected_licenses']}"
            add_message_to_queue(conn, order_id, order['telegram_id'], order['amount'], 
                               order['selected_licenses'], license_keys, "@LicenseProviderBot", message_text)
            return_db_connection(conn)

            # Send success message to user
            try:
                await safe_send_message(
                context,
                chat_id=order['telegram_id'],
                text=f"✅ **Payment Manually Verified!** 🎉\n\n"
                     f"🪙 TOKEN: {order['selected_licenses']} TOKEN\n"
                     f"💰 Amount: ₹{order['amount']}\n"
                     f"📱 Order ID: {order_id}\n\n"
                     f"Thank you for your purchase! 💖",
                parse_mode=ParseMode.MARKDOWN
            )
            except Exception as e:
                logger.warning(f"Could not send verification message to user: {e}")

            # Clean up user's chat messages
            try:

                # Get message IDs from database
                conn2 = get_db_connection()
                message_ids = get_order_message_ids(conn2, order_id)
                return_db_connection(conn2)

                # Delete payment message if we have its ID
                if message_ids and message_ids.get('payment_message_id'):
                    try:
                        await context.bot.delete_message(
                            chat_id=order['telegram_id'],
                            message_id=message_ids['payment_message_id']
                        )
                        logger.info(f"Deleted payment message for manually verified order {order_id}")
                    except Exception as e:
                        logger.warning(f"Could not delete payment message: {e}")

                # Delete existing order message if we have its ID
                if message_ids and message_ids.get('existing_order_message_id'):
                    try:
                        await context.bot.delete_message(
                            chat_id=order['telegram_id'],
                            message_id=message_ids['existing_order_message_id']
                        )
                        logger.info(f"Deleted existing order message for manually verified order {order_id}")
                    except Exception as e:
                        logger.warning(f"Could not delete existing order message: {e}")
            except Exception as e:
                logger.error(f"Error cleaning up messages for manually verified order {order_id}: {e}")

            # Send confirmation to admin
            await update.message.reply_text(
                f"✅ **Payment Verified Successfully!**\n\n"
                f"Order ID: `{order_id}`\n"
                f"User ID: `{order['telegram_id']}`\n"
                f"Amount: ₹{order['amount']}\n"
                f"TOKEN: {order['selected_licenses']}\n\n"
                f"The user has been notified and TOKEN  generated.",
                parse_mode=ParseMode.MARKDOWN
            )
            logger.info(f"Admin {update.effective_user.id} manually verified order {order_id}")
        else:
            return_db_connection(conn)
            await update.message.reply_text(
                f"❌ **Failed to Verify Payment**\n\n"
                f"Order ID: `{order_id}`\n\n"
                f"Database error occurred. Please try again.",
                parse_mode=ParseMode.MARKDOWN
            )
    except Exception as e:
        logger.error(f"Error in manual payment verification: {e}")
        await update.message.reply_text(
            f"❌ **Error**\n\n"
            f"Failed to verify payment for order `{order_id}`.\n"
            f"Error: `{str(e)[:100]}`",
            parse_mode=ParseMode.MARKDOWN
        )

# Admin user lookup command


def _admin_user_order_status(status, payment_verified_at=None) -> tuple[str, str]:
    """Normalize order status for admin dashboards.

    Real purchases can appear as order_status=completed, order_status=verified,
    or with payment_verified_at populated. Treat all of them as completed so
    the UI never shows a question mark for successful orders.
    """
    normalized = str(status or '').strip().lower()
    if normalized in ('completed', 'verified', 'success') or payment_verified_at:
        return '✅', 'Completed'
    if normalized == 'pending':
        return '⏳', 'Pending'
    if normalized in ('cancelled', 'canceled'):
        return '❌', 'Cancelled'
    if normalized == 'expired':
        return '⏰', 'Expired'
    return 'ℹ️', normalized.title() if normalized else 'Unknown'


def _admin_user_format_date(value, fmt='%d %b %Y, %H:%M') -> str:
    if not value:
        return 'NA'
    text = str(value)
    try:
        return datetime.fromisoformat(text.replace('Z', '+00:00')).strftime(fmt)
    except Exception:
        try:
            return datetime.strptime(text, '%Y-%m-%d %H:%M:%S').strftime(fmt)
        except Exception:
            return text[:16]



async def _ensure_admin_user_identity(context: ContextTypes.DEFAULT_TYPE, user_id: int) -> dict:
    """Return best-known Telegram identity for admin /user views and persist it."""
    identity = {'username': '', 'first_name': '', 'last_name': ''}
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        identity = _resolve_admin_user_identity(cursor, user_id)
    except Exception as e:
        logger.debug(f"Could not read identity for {user_id}: {e}")
    finally:
        if conn is not None:
            return_db_connection(conn)

    if identity.get('username') and (identity.get('first_name') or identity.get('last_name')):
        return identity

    try:
        chat = await context.bot.get_chat(user_id)
        tg_identity = {
            'username': getattr(chat, 'username', None) or identity.get('username', ''),
            'first_name': getattr(chat, 'first_name', None) or identity.get('first_name', ''),
            'last_name': getattr(chat, 'last_name', None) or identity.get('last_name', ''),
        }
        conn = get_db_connection()
        try:
            track_user(
                conn,
                user_id,
                tg_identity.get('username') or None,
                tg_identity.get('first_name') or None,
                tg_identity.get('last_name') or None,
            )
        finally:
            return_db_connection(conn)
        return tg_identity
    except Exception as e:
        logger.debug(f"Telegram get_chat identity lookup failed for {user_id}: {e}")
        return identity


def _resolve_admin_user_identity(cursor, user_id: int) -> dict:
    identity = {'username': '', 'first_name': '', 'last_name': ''}
    try:
        cursor.execute(
            """
            SELECT username, first_name, last_name
            FROM users
            WHERE user_id = ?
            LIMIT 1
            """,
            (user_id,),
        )
        row = cursor.fetchone()
        if row:
            identity['username'] = row[0] or ''
            identity['first_name'] = row[1] or ''
            identity['last_name'] = row[2] or ''
    except Exception as e:
        logger.debug(f"Could not load user identity for {user_id}: {e}")
    return identity


def _build_admin_user_info_view(user_id: int) -> tuple[str, InlineKeyboardMarkup]:
    """Build a clean admin dashboard for a single user's order profile."""
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        identity = _resolve_admin_user_identity(cursor, user_id)
        cursor.execute(
            """
            SELECT order_id, selected_licenses, amount, order_status,
                   created_at, payment_verified_at, expires_at
            FROM orders
            WHERE telegram_id = ?
            ORDER BY created_at DESC
            LIMIT 20
            """,
            (user_id,),
        )
        user_orders = cursor.fetchall()

        cursor.execute(
            """
            SELECT
                COUNT(*) AS total_orders,
                COUNT(CASE WHEN order_status IN ('completed','verified') OR payment_verified_at IS NOT NULL THEN 1 END) AS completed_orders,
                COUNT(CASE WHEN order_status = 'pending' THEN 1 END) AS pending_orders,
                COUNT(CASE WHEN order_status IN ('cancelled','canceled') THEN 1 END) AS cancelled_orders,
                COUNT(CASE WHEN order_status = 'expired' THEN 1 END) AS expired_orders,
                COALESCE(SUM(CASE WHEN order_status IN ('completed','verified') OR payment_verified_at IS NOT NULL THEN selected_licenses ELSE 0 END), 0) AS total_licenses,
                COALESCE(SUM(CASE WHEN order_status IN ('completed','verified') OR payment_verified_at IS NOT NULL THEN amount ELSE 0 END), 0) AS total_spent,
                MIN(created_at) AS first_order_date,
                MAX(COALESCE(payment_verified_at, created_at)) AS last_order_date,
                COALESCE(SUM(CASE WHEN order_status = 'pending' THEN amount ELSE 0 END), 0) AS pending_amount
            FROM orders
            WHERE telegram_id = ?
            """,
            (user_id,),
        )
        stats = cursor.fetchone()
    finally:
        return_db_connection(conn)

    username = identity.get('username') or ''
    full_name = ' '.join(part for part in [identity.get('first_name'), identity.get('last_name')] if part) or 'NA'
    username_line = f"@{html.escape(username)}" if username else 'NA'

    keyboard = [
        [InlineKeyboardButton(f"📋 Orders", callback_data=f'admin_orders_user_{user_id}')],
        [InlineKeyboardButton("🔄 Refresh", callback_data=f'admin_user_refresh_{user_id}')],
    ]

    if not stats or int(stats[0] or 0) == 0:
        text = (
            "👤 <b>User Dashboard</b>\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            f"🆔 <b>User ID:</b> <code>{user_id}</code>\n"
            f"👤 <b>Name:</b> {html.escape(full_name)}\n"
            f"🔗 <b>Username:</b> {username_line}\n\n"
            "📭 <b>No orders found</b>\n"
            "This user has not placed any order yet."
        )
        return text, InlineKeyboardMarkup(keyboard)

    total_orders, completed, pending, cancelled, expired, total_licenses, total_spent, first_order, last_order, pending_amount = stats
    total_orders = int(total_orders or 0)
    completed = int(completed or 0)
    pending = int(pending or 0)
    cancelled = int(cancelled or 0)
    expired = int(expired or 0)
    total_licenses = int(total_licenses or 0)
    total_spent = int(total_spent or 0)
    pending_amount = int(pending_amount or 0)
    success_rate = (completed / total_orders * 100) if total_orders else 0
    avg_order = (total_spent / completed) if completed else 0

    text = (
        "👤 <b>User Dashboard</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        f"🆔 <b>User ID:</b> <code>{user_id}</code>\n"
        f"👤 <b>Name:</b> {html.escape(full_name)}\n"
        f"🔗 <b>Username:</b> {username_line}\n\n"
        "📊 <b>Order Summary</b>\n"
        f"• Total: <b>{total_orders}</b>\n"
        f"• Completed: <b>{completed}</b>\n"
        f"• Pending: <b>{pending}</b>\n"
        f"• Cancelled: <b>{cancelled}</b>\n"
        f"• Expired: <b>{expired}</b>\n"
        f"• Success rate: <b>{success_rate:.1f}%</b>\n\n"
        "💰 <b>Purchase Value</b>\n"
        f"• Total spent: <b>₹{total_spent:,}</b>\n"
        f"• Total TOKEN: <b>{total_licenses}</b>\n"
        f"• Avg completed order: <b>₹{avg_order:,.0f}</b>\n"
        f"• Pending amount: <b>₹{pending_amount:,}</b>\n\n"
        "📅 <b>Timeline</b>\n"
        f"• First order: <code>{_admin_user_format_date(first_order, '%d %b %Y')}</code>\n"
        f"• Last activity: <code>{_admin_user_format_date(last_order)}</code>\n"
    )

    if user_orders:
        text += "\n🧾 <b>Recent Orders</b>\n"
        for i, order in enumerate(user_orders[:10], 1):
            order_id, licenses, amount, status, created_at, payment_verified_at, expires_at = order
            emoji, label = _admin_user_order_status(status, payment_verified_at)
            short_order_id = str(order_id)[-8:] if len(str(order_id)) > 8 else str(order_id)
            time_value = payment_verified_at or created_at
            text += (
                f"{i}. <code>{html.escape(short_order_id)}</code> {emoji} <b>{label}</b> "
                f"| {int(licenses or 0)} TOKEN | ₹{int(amount or 0):,}\n"
                f"   <code>{_admin_user_format_date(time_value)}</code>\n"
            )

    return text, InlineKeyboardMarkup(keyboard)


async def admin_user_lookup(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Admin command to show a polished user dashboard.

    Usage: /user <user_id> or /user @username
    """
    if update.effective_user.id not in ADMIN_IDS:
        await update.message.reply_text("❌ You don't have permission to use this command.")
        return

    if not context.args:
        await update.message.reply_text(
            "👤 <b>User Lookup</b>\n\n"
            "Usage: <code>/user &lt;user_id&gt;</code> or <code>/user @username</code>\n\n"
            "Shows order count, completed purchases, revenue, tokens, and recent orders.",
            parse_mode=ParseMode.HTML,
        )
        return

    raw_identifier = context.args[0].strip()
    resolved_user_id: Optional[int] = None
    numeric_candidate = raw_identifier.lstrip('@')
    if numeric_candidate.isdigit():
        try:
            resolved_user_id = int(numeric_candidate)
        except ValueError:
            resolved_user_id = None

    if resolved_user_id is None:
        username = raw_identifier.lstrip('@')
        conn_lookup = None
        try:
            conn_lookup = get_db_connection()
            cur_lookup = conn_lookup.cursor()
            cur_lookup.execute(
                """
                SELECT user_id
                FROM users
                WHERE LOWER(username) = LOWER(?)
                LIMIT 1
                """,
                (username,),
            )
            row = cur_lookup.fetchone()
        except Exception as e:
            logger.error(f"Error resolving username in /user: {e}")
            row = None
        finally:
            if conn_lookup:
                return_db_connection(conn_lookup)

        if not row:
            try:
                chat = await context.bot.get_chat(f"@{username}")
                resolved_user_id = int(chat.id)
                conn_save = get_db_connection()
                try:
                    track_user(
                        conn_save,
                        resolved_user_id,
                        getattr(chat, 'username', None) or username,
                        getattr(chat, 'first_name', None) or None,
                        getattr(chat, 'last_name', None) or None,
                    )
                finally:
                    return_db_connection(conn_save)
            except Exception:
                await update.message.reply_text(
                    "❌ <b>User Not Found</b>\n\n"
                    f"No user found with username <code>@{html.escape(username)}</code>.\n"
                    "Tip: user must have interacted with the bot, or Telegram must allow bot to resolve that username.",
                    parse_mode=ParseMode.HTML,
                )
                return
        else:
            resolved_user_id = int(row[0])

    processing_msg = await update.message.reply_text("🔎 Loading user dashboard...")
    try:
        await _ensure_admin_user_identity(context, resolved_user_id)
        text, reply_markup = _build_admin_user_info_view(resolved_user_id)
        await processing_msg.edit_text(text, reply_markup=reply_markup, parse_mode=ParseMode.HTML)
        logger.info(f"Admin {update.effective_user.id} looked up user {resolved_user_id}")
    except Exception as e:
        logger.error(f"Error in user lookup command: {e}")
        await processing_msg.edit_text(
            "❌ <b>Error</b>\n\n"
            f"Failed to lookup user <code>{resolved_user_id}</code>.\n"
            f"Error: <code>{html.escape(str(e)[:100])}</code>",
            parse_mode=ParseMode.HTML,
        )

def _build_pending_orders_view(limit: int = 5) -> tuple[str, InlineKeyboardMarkup]:
    """Build the pending orders summary and quick-action keyboard."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT order_id, telegram_id, selected_licenses, amount, created_at, expires_at
        FROM orders
        WHERE order_status = 'pending'
        ORDER BY created_at ASC
    """)
    pending_orders_data = cursor.fetchall()
    return_db_connection(conn)

    if not pending_orders_data:
        text = (
            "✅ No pending orders found!\n\n"
            "All orders are either completed, cancelled, or expired."
        )
        return text, InlineKeyboardMarkup([[InlineKeyboardButton("🔄 Refresh", callback_data='admin_refresh_pending')]])

    response = f"📋 **Pending Orders ({len(pending_orders_data)}):**\n\n"
    for i, order in enumerate(pending_orders_data, 1):
        order_id, user_id, licenses, amount, created_at, expires_at = order
        try:
            if expires_at and datetime.fromisoformat(expires_at) > datetime.now():
                time_left = datetime.fromisoformat(expires_at) - datetime.now()
                minutes_left = int(time_left.total_seconds() / 60)
                time_left_str = f"{minutes_left}m left"
            else:
                time_left_str = "⏰ EXPIRED"
        except Exception:
            time_left_str = "N/A"
        try:
            created_time = datetime.fromisoformat(created_at.replace('Z', '+00:00')).strftime('%H:%M')
        except Exception:
            created_time = "N/A"
        short_order_id = order_id[-8:] if len(order_id) > 8 else order_id
        response += f"{i}. `{short_order_id}` | User: {user_id} | {licenses} 🪙 ₹{amount}\n"
        response += f"   ⏰ {time_left_str} | 📅 {created_time}\n\n"

    keyboard = []
    for i, order in enumerate(pending_orders_data[:limit]):
        order_id, user_id, *_rest = order
        short_id = order_id[-8:] if len(order_id) > 8 else order_id
        keyboard.append([
            InlineKeyboardButton(f"✅ Verify {short_id}", callback_data=f'admin_verify_{order_id}'),
            InlineKeyboardButton("👤 User Info", callback_data=f'admin_user_{user_id}'),
            InlineKeyboardButton("❌ Cancel", callback_data=f'admin_cancel_{order_id}')
        ])
    keyboard.append([InlineKeyboardButton("🔄 Refresh", callback_data='admin_refresh_pending')])
    return response, InlineKeyboardMarkup(keyboard)

def _build_admin_orders_view(filter_type: str = "recent", filter_value: int | None = None) -> tuple[str, InlineKeyboardMarkup]:
    """Build the orders summary and keyboard for the admin callbacks."""
    conn = get_db_connection()
    cursor = conn.cursor()

    if filter_type == "today":
        query = """
            SELECT order_id, telegram_id, selected_licenses, amount, order_status,
                   created_at, payment_verified_at, expires_at
            FROM orders
            WHERE (order_status IN ('completed','verified') OR payment_verified_at IS NOT NULL)
              AND DATE(COALESCE(payment_verified_at, created_at)) = DATE('now', 'localtime')
            ORDER BY COALESCE(payment_verified_at, created_at) DESC
            LIMIT 15
        """
        params = []
        title = "Today's Orders"
    elif filter_type == "user" and filter_value is not None:
        query = """
            SELECT order_id, telegram_id, selected_licenses, amount, order_status,
                   created_at, payment_verified_at, expires_at
            FROM orders
            WHERE telegram_id = ?
            ORDER BY created_at DESC
            LIMIT 15
        """
        params = [filter_value]
        title = f"Orders for User {filter_value}"
    else:
        query = """
            SELECT order_id, telegram_id, selected_licenses, amount, order_status,
                   created_at, payment_verified_at, expires_at
            FROM orders
            ORDER BY created_at DESC
            LIMIT 15
        """
        params = []
        title = "Recent Orders"

    cursor.execute(query, params)
    orders_data = cursor.fetchall()
    return_db_connection(conn)

    if not orders_data:
        text = f"📋 **{title}**\n\n✅ No orders found!\n\nTry a different filter or check back later."
        keyboard = [[InlineKeyboardButton("🔄 Refresh", callback_data=f"admin_orders_{filter_type}_{filter_value or ''}")]]
        if filter_type != "today":
            keyboard.append([InlineKeyboardButton("📅 Today's Orders", callback_data='admin_orders_today_')])
        keyboard.append([InlineKeyboardButton("📋 Pending Orders", callback_data='admin_show_pending')])
        return text, InlineKeyboardMarkup(keyboard)

    completed_count = sum(1 for order in orders_data if order[4] == 'completed')
    pending_count = sum(1 for order in orders_data if order[4] == 'pending')
    cancelled_count = sum(1 for order in orders_data if order[4] == 'cancelled')
    expired_count = sum(1 for order in orders_data if order[4] == 'expired')
    total_revenue = sum(order[3] for order in orders_data if order[4] == 'completed')

    response = f"📋 **{title} ({len(orders_data)}):**\n\n"
    response += f"📊 **Summary:** ✅{completed_count} ⏳{pending_count} ❌{cancelled_count} ⏰{expired_count}\n"
    response += f"💰 **Revenue:** ₹{total_revenue}\n\n"

    for i, order in enumerate(orders_data, 1):
        order_id, user_id, licenses, amount, status, created_at, payment_verified_at, expires_at = order
        status_emoji = {
            'completed': '✅',
            'pending': '⏳',
            'cancelled': '❌',
            'expired': '⏰'
        }.get(status, '❓')
        try:
            created_time = datetime.fromisoformat(created_at.replace('Z', '+00:00')).strftime('%m/%d %H:%M')
        except Exception:
            created_time = "N/A"
        short_order_id = order_id[-8:] if len(order_id) > 8 else order_id
        response += f"{i}. `{short_order_id}` {status_emoji} | User: {user_id}\n"
        response += f"   {licenses} 🪙 ₹{amount} | {created_time}\n"
        if status == 'completed' and payment_verified_at:
            try:
                verified_time = datetime.fromisoformat(payment_verified_at.replace('Z', '+00:00')).strftime('%H:%M')
                response += f"   ✅ Verified: {verified_time}\n"
            except Exception:
                pass
        response += "\n"

    keyboard = [
        [InlineKeyboardButton("📋 Pending Orders", callback_data='admin_show_pending')],
        [InlineKeyboardButton("🔄 Refresh", callback_data=f'admin_orders_{filter_type}_{filter_value or ""}')]
    ]
    if filter_type != "today":
        keyboard.append([InlineKeyboardButton("📅 Today's Orders", callback_data='admin_orders_today_')])
    return response, InlineKeyboardMarkup(keyboard)

# Admin order lookup command

async def admin_order_lookup(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """
    Admin command to get detailed order information
    Usage: /order <order_id>
    """

    # Check if user is admin
    if update.effective_user.id not in ADMIN_IDS:
        await update.message.reply_text("❌ You don't have permission to use this command.")
        return

    # Check if order ID is provided
    if not context.args:
        await update.message.reply_text(
            "📦 **Order Lookup**\n\n"
            "Usage: `/order <order_id>`\n\n"
            "This will show complete order details including:\n"
            "• Order status and timeline\n"
            "• Payment information\n"
            "• User details\n"
            "• TOKEN  (if completed)\n\n"
            "Example: `/order ABC123456789`",
            parse_mode=ParseMode.MARKDOWN
        )
        return
    order_id = context.args[0]
    try:

        # Show processing message
        processing_msg = await update.message.reply_text("🔎 Looking up order information...")
        conn = get_db_connection()
        order = get_order_by_id(conn, order_id)
        return_db_connection(conn)
        if not order:
            await processing_msg.edit_text(
                f"📦 **Order Lookup: {order_id}**\n\n"
                f"❌ Order not found.\n\n"
                f"Please check the order ID and try again.",
                parse_mode=ParseMode.MARKDOWN
            )
            return

        # Format order information
        order_info = f"📦 **Order Details: {order_id}**\n\n"
        # Status with emoji
        status_emoji = {
            'completed': '✅',
            'pending': '⏳',
            'cancelled': '❌',
            'expired': '⏰'
        }.get(order['order_status'], '❓')
        order_info += f"📊 **Status:** {status_emoji} {order['order_status'].title()}\n\n"

        # Basic order information
        order_info += f"👤 **User ID:** `{order['telegram_id']}`\n"
        order_info += f"🪙 **TOKEN:** {order['selected_licenses']}\n"
        order_info += f"💰 **Amount:** ₹{order['amount']}\n"
        if order.get('upi_id'):
            order_info += f"🏦 **UPI ID:** `{order['upi_id']}`\n"
        order_info += "\n"

        # Timeline information
        order_info += f"📅 **Timeline:**\n"
        if order.get('created_at'):
            try:
                created_time = datetime.fromisoformat(order['created_at'].replace('Z', '+00:00')).strftime('%Y-%m-%d %H:%M:%S')
                order_info += f"• Created: {created_time}\n"
            except:
                order_info += f"• Created: {order['created_at']}\n"
        if order.get('payment_verified_at'):
            try:
                verified_time = datetime.fromisoformat(order['payment_verified_at'].replace('Z', '+00:00')).strftime('%Y-%m-%d %H:%M:%S')
                order_info += f"• Verified: {verified_time}\n"
            except:
                order_info += f"• Verified: {order['payment_verified_at']}\n"
        if order.get('expires_at'):
            try:
                expires_time = datetime.fromisoformat(order['expires_at'].replace('Z', '+00:00')).strftime('%Y-%m-%d %H:%M:%S')
                order_info += f"• Expires: {expires_time}\n"
            except:
                order_info += f"• Expires: {order['expires_at']}\n"
        if order.get('cancelled_at'):
            try:
                cancelled_time = datetime.fromisoformat(order['cancelled_at'].replace('Z', '+00:00')).strftime('%Y-%m-%d %H:%M:%S')
                order_info += f"• Cancelled: {cancelled_time}\n"
            except:
                order_info += f"• Cancelled: {order['cancelled_at']}\n"
        order_info += "\n"

        # TOKEN  (if completed)
        if order['order_status'] == 'completed' and order.get('license_keys'):
            try:
                license_keys = json.loads(order['license_keys'])
                order_info += f"🪙 **TOKEN :**\n"
                for i, key in enumerate(license_keys[:5], 1):  # Show first 5 keys
                    order_info += f"{i}. `{key}`\n"
                if len(license_keys) > 5:
                    order_info += f"... and {len(license_keys) - 5} more tokens\n"
                order_info += "\n"
            except:
                order_info += f"🪙 **TOKEN :** {order['license_keys'][:100]}...\n\n"

        # Payment URL (shortened)
        if order.get('payment_url'):
            short_url = order['payment_url'][:50] + "..." if len(order['payment_url']) > 50 else order['payment_url']
            order_info += f"🔗 **Payment URL:** `{short_url}`\n\n"

        # Action buttons based on order status
        keyboard = []
        if order['order_status'] == 'pending':
            keyboard.extend([
                [InlineKeyboardButton("✅ Manual Verify", callback_data=f'admin_verify_{order_id}')],
                [InlineKeyboardButton("🔄 Force Override", callback_data=f'admin_override_confirm_{order_id}')]
            ])
        keyboard.extend([
            [InlineKeyboardButton(f"👤 User Info: {order['telegram_id']}", callback_data=f"admin_user_info_{order['telegram_id']}")],
            [InlineKeyboardButton("🔄 Refresh Order", callback_data=f'admin_order_refresh_{order_id}')]
        ])
        reply_markup = InlineKeyboardMarkup(keyboard)
        await processing_msg.edit_text(
            order_info,
            reply_markup=reply_markup,
            parse_mode=ParseMode.MARKDOWN
        )
        logger.info(f"Admin {update.effective_user.id} looked up order {order_id}")
    except Exception as e:
        logger.error(f"Error in order lookup command: {e}")
        try:
            await processing_msg.edit_text(
                f"❌ **Error**\n\n"
                f"Failed to lookup order `{order_id}`.\n"
                f"Error: `{str(e)[:100]}`",
                parse_mode=ParseMode.MARKDOWN
            )
        except:
            await update.message.reply_text(
                f"❌ **Error**\n\n"
                f"Failed to lookup order `{order_id}`.\n"
                f"Error: `{str(e)[:100]}`",
                parse_mode=ParseMode.MARKDOWN
            )

# Admin export orders command

async def export_orders(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """
    Admin command to export order data in CSV format
    Usage: 
    /export - Export only successful (completed) orders (DEFAULT)
    /export all - Export all orders (all statuses)
    /export today - Export today's successful orders
    /export pending - Export only pending orders
    /export cancelled - Export only cancelled orders
    /export expired - Export only expired orders
    /export csv - Export as CSV (default)
    /export json - Export as JSON
    """

    # Check if user is admin
    if update.effective_user.id not in ADMIN_IDS:
        await update.message.reply_text("❌ You don't have permission to use this command.")
        return
    # Parse arguments
    export_format = "csv"  # default
    filter_type = "completed"  # DEFAULT: Only export successful orders
    if context.args:
        for arg in context.args:
            arg_lower = arg.lower()
            if arg_lower in ["csv", "json"]:
                export_format = arg_lower
            elif arg_lower in ["all", "today", "completed", "pending", "cancelled", "expired"]:
                filter_type = arg_lower
    try:

        # Show processing message
        processing_msg = await update.message.reply_text("🔄 Processing export...")
        conn = get_db_connection()
        cursor = conn.cursor()

        # Build query based on filter
        base_query = """
            SELECT
                order_id,
                telegram_id,
                selected_licenses,
                amount,
                order_status,
                created_at,
                payment_verified_at,
                expires_at,
                payment_url,
                upi_id,
                license_keys,
                cancelled_at
            FROM orders
        """
        where_clauses: list[str] = []
        params: list[Any] = []

        # "Actual purchase" = orders that are completed/verified or have a
        # non-null payment_verified_at timestamp.
        purchase_done_clause = "(order_status IN ('completed','verified') OR payment_verified_at IS NOT NULL)"

        if filter_type == "today":
            # Today's successful purchases only, based on payment/verification date
            where_clauses.append(purchase_done_clause)
            where_clauses.append("DATE(COALESCE(payment_verified_at, created_at)) = DATE('now', 'localtime')")
        elif filter_type == "all":
            # All orders regardless of status
            pass
        elif filter_type == "completed":
            where_clauses.append(purchase_done_clause)
        elif filter_type in ["pending", "cancelled", "expired"]:
            where_clauses.append("order_status = ?")
            params.append(filter_type)

        if where_clauses:
            base_query += " WHERE " + " AND ".join(where_clauses)

        base_query += " ORDER BY COALESCE(payment_verified_at, created_at) DESC"
        cursor.execute(base_query, params)
        orders = cursor.fetchall()
        return_db_connection(conn)
        if not orders:
            await processing_msg.edit_text(
                f"📤 **Export Result**\n\n"
                f"⚠️ No orders found for filter: `{filter_type}`\n\n"
                f"**Available filters:**\n"
                f"• `/export` - Successful orders (default)\n"
                f"• `/export all` - All orders\n"
                f"• `/export today` - Today's successful orders\n"
                f"• `/export pending` - Pending orders\n"
                f"• `/export json` - JSON format\n\n"
                f"Try a different filter or check back later.",
                parse_mode=ParseMode.MARKDOWN
            )
            return
        # Prepare data
        export_data = []
        total_orders = len(orders)
        # Keep orders in the same (most recent first) order for readability,
        # but number them by chronological order (oldest order = 1).
        for idx, order in enumerate(orders, start=1):
            s_no = total_orders - idx + 1  # so oldest order by date gets serial 1
            order_dict = {
                's_no': s_no,
                'order_id': order[0],
                'user_id': order[1],
                'licenses': order[2],
                'amount': order[3],
                'status': order[4],
                'created_at': order[5],
                'verified_at': order[6],
                # expires_at, upi_id, license_keys removed from export as requested
                'cancelled_at': order[11]
            }
            export_data.append(order_dict)
        # Generate filename
        from datetime import datetime
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        filename = f"orders_export_{filter_type}_{timestamp}.{export_format}"
        if export_format == "csv":
            # Generate CSV
            import csv
            from io import StringIO
            output = StringIO()
            if export_data:
                writer = csv.DictWriter(output, fieldnames=export_data[0].keys())
                writer.writeheader()
                writer.writerows(export_data)
            csv_content = output.getvalue()
            output.close()

            # Create BytesIO for file upload
            from io import BytesIO
            file_buffer = BytesIO(csv_content.encode('utf-8'))
            file_buffer.name = filename
            # Send file
            await context.bot.send_document(
                chat_id=update.message.chat_id,
                document=file_buffer,
                filename=filename,
                caption=f"📤 **Order Export Complete**\n\n"
                        f"📅 **Filter:** {filter_type}\n"
                        f"📄 **Format:** {export_format.upper()}\n"
                        f"📊 **Records:** {len(export_data)}\n"
                        f"🕰️ **Generated:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
                parse_mode=ParseMode.MARKDOWN
            )
        else:  # JSON format
            import json
            json_content = json.dumps(export_data, indent=2, ensure_ascii=False)

            # Create BytesIO for file upload
            file_buffer = BytesIO(json_content.encode('utf-8'))
            file_buffer.name = filename
            # Send file
            await context.bot.send_document(
                chat_id=update.message.chat_id,
                document=file_buffer,
                filename=filename,
                caption=f"📤 **Order Export Complete** ✅\n\n"
                        f"📅 **Filter:** {filter_type.title()} Orders\n"
                        f"📄 **Format:** {export_format.upper()}\n"
                        f"📊 **Records:** {len(export_data)}\n"
                        f"💰 **Revenue:** ₹{sum(order.get('amount', 0) for order in export_data if order.get('status') == 'completed')}\n"
                        f"🕰️ **Generated:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
                parse_mode=ParseMode.MARKDOWN
            )

        # Delete processing message
        await processing_msg.delete()
        logger.info(f"Admin {update.effective_user.id} exported {len(export_data)} orders ({filter_type}, {export_format})")
    except Exception as e:
        logger.error(f"Error in export command: {e}")
        try:
            await processing_msg.edit_text(
                f"❌ **Export Failed**\n\n"
                f"An error occurred while generating the export.\n"
                f"Error: `{str(e)[:100]}`",
                parse_mode=ParseMode.MARKDOWN
            )
        except:
            await update.message.reply_text(
                f"❌ **Export Failed**\n\n"
                f"An error occurred while generating the export.\n"
                f"Error: `{str(e)[:100]}`",
                parse_mode=ParseMode.MARKDOWN
            )

# Admin export users by total purchase (CSV)

async def export_users_by_purchase_csv(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """
    Admin command to export all users with their total purchase amount, sorted descending, as CSV.
    Usage: /userscsv
    Columns: user_id, username, total_purchase
    Notes: total_purchase = sum(gross order amount) for paid orders. Discounts are NOT subtracted.
    """
    # Admin check
    if update.effective_user.id not in ADMIN_IDS:
        await update.message.reply_text("❌ You don't have permission to use this command.")
        return

    processing_msg = await update.message.reply_text("⏳ Generating users CSV...")

    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        # Detect schema
        cursor.execute("PRAGMA table_info(orders)")
        order_cols = {row[1] for row in (cursor.fetchall() or [])}
        amount_col = 'amount' if 'amount' in order_cols else ('total_amount' if 'total_amount' in order_cols else None)

        if amount_col is None:
            # No amount column; export zeros but still list users
            amount_col = 'amount'  # placeholder for SQL

        # Load usernames (if table exists)
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='users'")
        users_exists = cursor.fetchone() is not None
        usernames = {}
        if users_exists:
            cursor.execute("SELECT user_id, username FROM users")
            for uid, uname in cursor.fetchall() or []:
                usernames[int(uid)] = uname

        # Fetch paid orders and accumulate in Python for robust numeric parsing
        paid_where = "(order_status IN ('completed','verified') OR payment_verified_at IS NOT NULL)"
        cursor.execute(f"SELECT telegram_id, {amount_col} FROM orders WHERE {paid_where}")
        rows = cursor.fetchall() or []

        # Aggregate totals per user
        totals = {}
        import re
        def parse_amount(val) -> int:
            if val is None:
                return 0
            if isinstance(val, (int, float)):
                try:
                    return int(round(float(val)))
                except Exception:
                    return 0
            s = str(val).strip()
            # Remove common symbols/commas
            s = s.replace('₹', '').replace(',', '').replace('\u20b9', '')
            m = re.search(r"-?\d+(?:\.\d+)?", s)
            if not m:
                return 0
            try:
                return int(float(m.group(0)))
            except Exception:
                return 0

        for uid, amt in rows:
            if uid is None:
                continue
            uid = int(uid)
            totals[uid] = totals.get(uid, 0) + parse_amount(amt)

        # Ensure all known users appear (with 0 if no purchases)
        for uid in usernames.keys():
            totals.setdefault(int(uid), 0)

        # Build sorted list
        sorted_users = sorted(totals.items(), key=lambda kv: (-kv[1], kv[0]))

        # Optional limit via first argument (e.g., /userscsv 2100 or /userscsv limit=2100)
        limit = None
        try:
            if context.args and len(context.args) >= 1:
                arg0 = str(context.args[0]).strip()
                if arg0.isdigit():
                    limit = int(arg0)
                elif arg0.lower().startswith('limit='):
                    v = arg0.split('=', 1)[1]
                    if v.isdigit():
                        limit = int(v)
        except Exception:
            limit = None
        if limit and limit > 0:
            sorted_users = sorted_users[:limit]

        # Build CSV
        import csv
        from io import StringIO, BytesIO
        from datetime import datetime

        output = StringIO()
        writer = csv.writer(output)
        writer.writerow(["user_id", "username", "total_purchase"])
        grand_total = 0
        for uid, total in sorted_users:
            uname = usernames.get(int(uid), "")
            writer.writerow([uid, uname or "", int(total or 0)])
            grand_total += int(total or 0)
        csv_content = output.getvalue()
        output.close()

        # Prepare file for upload
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        filename = f"users_by_purchase_{timestamp}.csv"
        file_buffer = BytesIO(csv_content.encode('utf-8'))
        file_buffer.name = filename

        await context.bot.send_document(
            chat_id=update.message.chat_id,
            document=file_buffer,
            filename=filename,
            caption=(
                "📤 Users export complete\n\n"
                f"Records: {len(sorted_users)}\n"
                f"Total (sum of all users): ₹{grand_total:,}\n"
                f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
            )
        )

        await processing_msg.delete()
    except Exception as e:
        try:
            await processing_msg.edit_text(
                "❌ Export failed. Please try again later."
            )
        except Exception:
            pass
        raise

# Toggle selling for new users (admin)

async def admin_toggle_new_user_selling_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """
    Admin command to enable/disable selling for users who have never purchased.
    Usage: /togglenewusers [on|off]
    Without args: shows current status and instructions.
    """
    if update.effective_user.id not in ADMIN_IDS:
        await update.message.reply_text("❌ You don't have permission to use this command.")
        return

    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        # Read current status
        cursor.execute(
            "SELECT setting_value FROM system_settings WHERE setting_key = 'selling_new_users_enabled'"
        )
        row = cursor.fetchone()
        current_status = (row[0] if row and row[0] is not None else 'true').lower()

        # No args: show status and usage
        if not context.args:
            status_emoji = "✅" if current_status == 'true' else "⛔"
            status_text = "ENABLED" if current_status == 'true' else "DISABLED"
            await update.message.reply_text(
                f"🛒 Selling for new users is currently: {status_emoji} {status_text}\n\n"
                "Use: /togglenewusers on  — allow new users to buy\n"
                "Use: /togglenewusers off — block users with no prior purchases"
            )
            return_db_connection(conn)
            return

        # Parse arg
        action = context.args[0].strip().lower()
        if action not in ['on', 'off', 'enable', 'disable']:
            await update.message.reply_text(
                "❌ Invalid argument. Use: /togglenewusers [on|off]"
            )
            return_db_connection(conn)
            return

        new_status = 'true' if action in ['on', 'enable'] else 'false'
        cursor.execute(
            """
            INSERT OR REPLACE INTO system_settings (setting_key, setting_value, updated_at, updated_by)
            VALUES ('selling_new_users_enabled', ?, CURRENT_TIMESTAMP, ?)
            """,
            (new_status, update.effective_user.id)
        )
        conn.commit()
        return_db_connection(conn)

        if new_status == 'true':
            await update.message.reply_text(
                "✅ New user purchases ENABLED.\nNew users can buy again."
            )
        else:
            await update.message.reply_text(
                "⛔ New user purchases DISABLED.\nUsers with no prior purchases will be blocked at checkout."
            )
    except Exception as e:
        try:
            return_db_connection(conn)
        except Exception:
            pass
        await update.message.reply_text("❌ Error toggling setting. Please try again.")
        logger.error(f"Error in admin_toggle_new_user_selling_command: {e}")

# List current chat sessions (admin)
async def admin_list_chats(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.effective_user.id not in ADMIN_IDS:
        await update.message.reply_text("❌ You don't have permission to use this command.")
        return
    admin_id = update.effective_user.id
    session = active_admin_chats.get(admin_id)
    if not session or not session.get('targets'):
        await update.message.reply_text("ℹ️ No active chats. Use /chat <user_id> to start.")
        return
    active = session.get('active')
    targets = list(session['targets'])
    lines = ["💬 Active chat targets:"]
    for uid in targets:
        marker = "⭐" if uid == active else "•"
        lines.append(f"{marker} {uid}")
    await update.message.reply_text("\n".join(lines))

# Switch active chat target (admin)
async def admin_switch_chat(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.effective_user.id not in ADMIN_IDS:
        await update.message.reply_text("❌ You don't have permission to use this command.")
        return
    if not context.args:
        await update.message.reply_text("Usage: /switchchat <user_id>")
        return
    try:
        uid = int(context.args[0])
    except ValueError:
        await update.message.reply_text("❌ Invalid user_id.")
        return
    admin_id = update.effective_user.id
    session = active_admin_chats.get(admin_id)
    if not session or uid not in session.get('targets', set()):
        await update.message.reply_text("ℹ️ Not chatting with this user. Use /chat <user_id> first.")
        return
    session['active'] = uid
    await update.message.reply_text(f"✅ Active chat switched to {uid}")

# Admin override payment command

async def admin_override_payment(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """
    Admin command to override and force complete a payment
    Usage: /override <order_id>
    """

    # Check if user is admin
    if update.effective_user.id not in ADMIN_IDS:
        await update.message.reply_text("❌ You don't have permission to use this command.")
        return

    # Check if order ID is provided
    if not context.args:
        await update.message.reply_text(
            "⚠️ **Payment Override**\n\n"
            "Usage: `/override <order_id>`\n\n"
            "🚨 **WARNING:** This will force complete a payment \n"
            "even if it wasn't actually paid!\n\n"
            "Only use this for refunds, corrections, or special cases.\n\n"
            "Example: `/override ABC123456789`",
            parse_mode=ParseMode.MARKDOWN
        )
        return
    order_id = context.args[0]
    # Confirmation step
    keyboard = [
        [InlineKeyboardButton("✅ Yes, Override Payment", callback_data=f'admin_override_confirm_{order_id}')],
        [InlineKeyboardButton("❌ Cancel", callback_data='admin_override_cancel')]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    try:
        conn = get_db_connection()
        order = get_order_by_id(conn, order_id)
        return_db_connection(conn)
        if not order:
            await update.message.reply_text(
                f"❌ **Order Not Found**\n\n"
                f"Order ID: `{order_id}`\n\n"
                f"Please check the order ID and try again.",
                parse_mode=ParseMode.MARKDOWN
            )
            return
        await update.message.reply_text(
            f"⚠️ **CONFIRM PAYMENT OVERRIDE** ⚠️\n\n"
            f"Order ID: `{order_id}`\n"
            f"User ID: `{order['telegram_id']}`\n"
            f"Amount: ₹{order['amount']}\n"
            f"TOKEN: {order['selected_licenses']}\n"
            f"Status: {order['order_status']}\n\n"
            f"🚨 **This will force complete the order regardless of payment status!**\n\n"
            f"Are you absolutely sure?",
            reply_markup=reply_markup,
            parse_mode=ParseMode.MARKDOWN
        )
    except Exception as e:
        logger.error(f"Error in payment override: {e}")
        await update.message.reply_text(
            f"❌ **Error**\n\n"
            f"Failed to process override for order `{order_id}`.\n"
            f"Error: `{str(e)[:100]}`",
            parse_mode=ParseMode.MARKDOWN
        )

# Admin config command for comprehensive bot configuration

async def admin_config(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Advanced admin command for pricing and bot configuration."""
    global PRICE_CONFIG, ADMIN_IDS

    if update.effective_user.id not in ADMIN_IDS:
        await update.message.reply_text("❌ You don't have permission to use this command.")
        return

    def package_lines() -> str:
        lines = []
        for count, package_info in sorted(PRICE_CONFIG.get('custom_packages', {}).items()):
            lines.append(
                f"• <code>{count}</code> TOKEN: <b>{PRICE_CONFIG['currency_symbol']}{package_info['price']}</b> "
                f"({html.escape(str(package_info.get('display_name', f'{count} TOKEN')))})"
            )
        return "\n".join(lines) or "No packages configured."

    async def send_overview() -> None:
        cashback_status = "unknown"
        new_user_selling = "unknown"
        try:
            conn = get_db_connection()
            cashback_status = get_setting(conn, 'cashback_enabled', 'true') or 'true'
            new_user_selling = get_setting(conn, 'selling_new_users_enabled', 'true') or 'true'
            return_db_connection(conn)
        except Exception as e:
            logger.warning(f"Config overview settings lookup failed: {e}")

        message = (
            "⚙️ <b>Admin Config Center</b>\n\n"
            "💵 <b>Pricing</b>\n"
            f"• Token price: <b>{PRICE_CONFIG['currency_symbol']}{PRICE_CONFIG['per_key_price']}</b>\n"
            f"• Show token price: <b>{'ON' if PRICE_CONFIG.get('show_per_key_price') else 'OFF'}</b>\n"
            f"• Currency: <b>{html.escape(PRICE_CONFIG['currency_symbol'])}</b>\n\n"
            "📦 <b>Packages</b>\n"
            f"{package_lines()}\n\n"
            "🧩 <b>System</b>\n"
            f"• Cashback: <b>{'ON' if str(cashback_status).lower() == 'true' else 'OFF'}</b>\n"
            f"• New user selling: <b>{'ON' if str(new_user_selling).lower() == 'true' else 'OFF'}</b>\n"
            f"• Admins: <code>{', '.join(map(str, ADMIN_IDS))}</code>\n"
            f"• Last update: <code>{PRICE_CONFIG.get('last_updated') or 'Never'}</code>\n"
            f"• Updated by: <code>{PRICE_CONFIG.get('updated_by') or 'System'}</code>\n\n"
            "🛠 <b>Commands</b>\n"
            "• <code>/config price 120</code> - set per-token price and recalc packages\n"
            "• <code>/config package 10 999 10+2 TOKEN</code> - set one package\n"
            "• <code>/config remove 10</code> - hide/remove package\n"
            "• <code>/config packages 5:495 10:990 15:1485</code> - bulk set packages\n"
            "• <code>/config showprice on</code> - show/hide per-token line\n"
            "• <code>/config currency ₹</code> - change currency symbol\n"
            "• <code>/config cashback</code> - cashback admin guide\n"
            "• <code>/config save</code> - force-save current config\n"
            "• <code>/config reset</code> - reset pricing defaults"
        )
        await update.message.reply_text(message, parse_mode=ParseMode.HTML)

    if not context.args:
        await send_overview()
        return

    command = context.args[0].lower()
    admin_id = update.effective_user.id
    admin_name = update.effective_user.first_name or str(admin_id)

    try:
        if command == "price":
            if len(context.args) < 2:
                await update.message.reply_text(
                    "❌ <b>Usage:</b> <code>/config price &lt;amount&gt;</code>\n"
                    f"Current: <b>{PRICE_CONFIG['currency_symbol']}{PRICE_CONFIG['per_key_price']}</b>",
                    parse_mode=ParseMode.HTML,
                )
                return
            new_price = int(float(context.args[1]))
            if new_price <= 0:
                raise ValueError("Price must be positive")
            old_price = PRICE_CONFIG['per_key_price']
            PRICE_CONFIG['per_key_price'] = new_price
            for count in list(PRICE_CONFIG['custom_packages'].keys()):
                PRICE_CONFIG['custom_packages'][count]['price'] = int(count * new_price)
            PRICE_CONFIG['last_updated'] = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            PRICE_CONFIG['updated_by'] = admin_name
            saved = save_price_config_to_db(admin_id)
            rebuild_pricing_cache()
            await update.message.reply_text(
                "✅ <b>Token Price Updated</b>\n\n"
                f"Old: <b>{PRICE_CONFIG['currency_symbol']}{old_price}</b>\n"
                f"New: <b>{PRICE_CONFIG['currency_symbol']}{new_price}</b>\n"
                f"Saved: <b>{'Yes' if saved else 'No'}</b>\n\n"
                f"{package_lines()}",
                parse_mode=ParseMode.HTML,
            )

        elif command == "package":
            if len(context.args) < 3:
                await update.message.reply_text(
                    "❌ <b>Usage:</b> <code>/config package &lt;count&gt; &lt;price&gt; [display name]</code>\n\n"
                    f"{package_lines()}",
                    parse_mode=ParseMode.HTML,
                )
                return
            count = int(context.args[1])
            price = int(float(context.args[2]))
            if count <= 0 or price <= 0:
                raise ValueError("Count and price must be positive")
            display_name = " ".join(context.args[3:]).strip() or f"{count} TOKEN"
            old_price = PRICE_CONFIG['custom_packages'].get(count, {}).get('price')
            PRICE_CONFIG['custom_packages'][count] = {'price': price, 'display_name': display_name}
            PRICE_CONFIG['last_updated'] = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            PRICE_CONFIG['updated_by'] = admin_name
            saved = save_price_config_to_db(admin_id)
            rebuild_pricing_cache()
            await update.message.reply_text(
                "✅ <b>Package Updated</b>\n\n"
                f"Package: <b>{count} TOKEN</b>\n"
                f"Old: <b>{PRICE_CONFIG['currency_symbol']}{old_price if old_price is not None else 'N/A'}</b>\n"
                f"New: <b>{PRICE_CONFIG['currency_symbol']}{price}</b>\n"
                f"Name: <b>{html.escape(display_name)}</b>\n"
                f"Saved: <b>{'Yes' if saved else 'No'}</b>",
                parse_mode=ParseMode.HTML,
            )

        elif command == "packages":
            if len(context.args) < 2:
                await update.message.reply_text(
                    "❌ <b>Usage:</b> <code>/config packages 5:495 10:990 15:1485</code>",
                    parse_mode=ParseMode.HTML,
                )
                return
            updated = []
            for item in context.args[1:]:
                if ':' not in item:
                    continue
                count_s, price_s = item.split(':', 1)
                count = int(count_s)
                price = int(float(price_s))
                if count <= 0 or price <= 0:
                    continue
                display_name = PRICE_CONFIG['custom_packages'].get(count, {}).get('display_name') or f"{count} TOKEN"
                PRICE_CONFIG['custom_packages'][count] = {'price': price, 'display_name': display_name}
                updated.append(f"{count}:{PRICE_CONFIG['currency_symbol']}{price}")
            if not updated:
                await update.message.reply_text("❌ No valid package pairs found. Use count:price format.")
                return
            PRICE_CONFIG['last_updated'] = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            PRICE_CONFIG['updated_by'] = admin_name
            saved = save_price_config_to_db(admin_id)
            rebuild_pricing_cache()
            await update.message.reply_text(
                "✅ <b>Bulk Packages Updated</b>\n\n"
                f"Updated: <code>{', '.join(updated)}</code>\n"
                f"Saved: <b>{'Yes' if saved else 'No'}</b>",
                parse_mode=ParseMode.HTML,
            )

        elif command in ("remove", "delete"):
            if len(context.args) < 2:
                await update.message.reply_text("❌ Usage: <code>/config remove &lt;count&gt;</code>", parse_mode=ParseMode.HTML)
                return
            count = int(context.args[1])
            removed = PRICE_CONFIG['custom_packages'].pop(count, None)
            if not removed:
                await update.message.reply_text(f"⚠️ Package {count} TOKEN was not configured.")
                return
            PRICE_CONFIG['last_updated'] = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            PRICE_CONFIG['updated_by'] = admin_name
            saved = save_price_config_to_db(admin_id)
            rebuild_pricing_cache()
            await update.message.reply_text(
                f"✅ Removed <b>{count} TOKEN</b> package. Saved: <b>{'Yes' if saved else 'No'}</b>",
                parse_mode=ParseMode.HTML,
            )

        elif command == "currency":
            if len(context.args) < 2:
                await update.message.reply_text(
                    f"❌ Usage: <code>/config currency &lt;symbol&gt;</code>\nCurrent: <b>{html.escape(PRICE_CONFIG['currency_symbol'])}</b>",
                    parse_mode=ParseMode.HTML,
                )
                return
            old_currency = PRICE_CONFIG['currency_symbol']
            PRICE_CONFIG['currency_symbol'] = context.args[1]
            PRICE_CONFIG['last_updated'] = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            PRICE_CONFIG['updated_by'] = admin_name
            saved = save_price_config_to_db(admin_id)
            rebuild_pricing_cache()
            await update.message.reply_text(
                f"✅ Currency updated: <b>{html.escape(old_currency)}</b> → <b>{html.escape(PRICE_CONFIG['currency_symbol'])}</b>\nSaved: <b>{'Yes' if saved else 'No'}</b>",
                parse_mode=ParseMode.HTML,
            )

        elif command == "showprice":
            if len(context.args) < 2:
                current_status = "ON" if PRICE_CONFIG['show_per_key_price'] else "OFF"
                await update.message.reply_text(
                    f"❌ Usage: <code>/config showprice on|off</code>\nCurrent: <b>{current_status}</b>",
                    parse_mode=ParseMode.HTML,
                )
                return
            value = context.args[1].lower()
            if value in ['yes', 'true', '1', 'on', 'enable']:
                PRICE_CONFIG['show_per_key_price'] = True
            elif value in ['no', 'false', '0', 'off', 'disable']:
                PRICE_CONFIG['show_per_key_price'] = False
            else:
                await update.message.reply_text("❌ Invalid value. Use on/off.")
                return
            PRICE_CONFIG['last_updated'] = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            PRICE_CONFIG['updated_by'] = admin_name
            saved = save_price_config_to_db(admin_id)
            rebuild_pricing_cache()
            await update.message.reply_text(
                f"✅ Price display is now <b>{'ON' if PRICE_CONFIG['show_per_key_price'] else 'OFF'}</b>. Saved: <b>{'Yes' if saved else 'No'}</b>",
                parse_mode=ParseMode.HTML,
            )

        elif command == "cashback":
            await update.message.reply_text(
                "💰 <b>Cashback Admin Guide</b>\n\n"
                "<b>Main controls</b>\n"
                "• <code>/togglecashback</code> - show ON/OFF buttons\n"
                "• <code>/togglecashback on</code> - enable new cashback earning\n"
                "• <code>/togglecashback off</code> - stop new earning, old points still redeemable\n\n"
                "<b>Reports</b>\n"
                "• <code>/cashbackstats</code> - full cashback stats\n"
                "• <code>/cashbackleaderboard</code> - users near redeem\n"
                "• <code>/cashbackusers 50</code> - top users with points\n"
                "• <code>/revenuestatus</code> - revenue and cashback budget health\n\n"
                "<b>Manual actions</b>\n"
                "• <code>/addcashback user_id 50 reason</code>\n"
                "• <code>/addcashback @username 50 reason</code>\n"
                "• <code>/resetpoints user_id</code>\n\n"
                "<i>Dashboard 💰 cashback button opens this admin guide. Use /togglecashback for ON/OFF buttons.</i>",
                parse_mode=ParseMode.HTML,
            )

        elif command == "admin":
            if len(context.args) < 3:
                await update.message.reply_text(
                    "❌ <b>Usage:</b> <code>/config admin add|remove &lt;user_id&gt;</code>\n"
                    f"Current: <code>{', '.join(map(str, ADMIN_IDS))}</code>",
                    parse_mode=ParseMode.HTML,
                )
                return
            action = context.args[1].lower()
            user_id = int(context.args[2])
            if action == "add":
                if user_id not in ADMIN_IDS:
                    ADMIN_IDS.append(user_id)
                await update.message.reply_text(f"✅ Admin list: <code>{', '.join(map(str, ADMIN_IDS))}</code>", parse_mode=ParseMode.HTML)
            elif action == "remove":
                if user_id not in ADMIN_IDS:
                    await update.message.reply_text(f"⚠️ User {user_id} is not an admin.")
                elif len(ADMIN_IDS) <= 1:
                    await update.message.reply_text("❌ Cannot remove the last admin.")
                else:
                    ADMIN_IDS.remove(user_id)
                    await update.message.reply_text(f"✅ Admin list: <code>{', '.join(map(str, ADMIN_IDS))}</code>", parse_mode=ParseMode.HTML)
            else:
                await update.message.reply_text("❌ Invalid action. Use add/remove.")

        elif command == "save":
            saved = save_price_config_to_db(admin_id)
            await update.message.reply_text(
                f"{'✅' if saved else '❌'} Config save {'completed' if saved else 'failed'}.",
            )

        elif command == "reset":
            PRICE_CONFIG = _normalize_price_config(copy.deepcopy(DEFAULT_PRICE_CONFIG))
            PRICE_CONFIG['last_updated'] = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            PRICE_CONFIG['updated_by'] = admin_name
            saved = save_price_config_to_db(admin_id)
            rebuild_pricing_cache()
            await update.message.reply_text(
                "✅ <b>Pricing Reset Complete</b>\n\n"
                f"Saved: <b>{'Yes' if saved else 'No'}</b>\n\n"
                f"{package_lines()}",
                parse_mode=ParseMode.HTML,
            )

        elif command == "backup":
            backup_data = {
                'price_config': PRICE_CONFIG.copy(),
                'admin_ids': ADMIN_IDS.copy(),
                'backup_created': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                'backup_by': admin_name,
            }
            backup_json = json.dumps(backup_data, indent=2, ensure_ascii=False)
            from io import BytesIO
            backup_file = BytesIO(backup_json.encode('utf-8'))
            backup_filename = f"bot_config_backup_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
            backup_file.name = backup_filename
            await context.bot.send_document(
                chat_id=update.message.chat_id,
                document=backup_file,
                filename=backup_filename,
                caption=f"💾 <b>Configuration Backup Created</b>\n<code>{backup_filename}</code>",
                parse_mode=ParseMode.HTML,
            )

        else:
            await update.message.reply_text(
                f"❌ Unknown config option: <code>{html.escape(command)}</code>\n\nUse <code>/config</code> for the advanced admin panel.",
                parse_mode=ParseMode.HTML,
            )
    except ValueError as e:
        await update.message.reply_text(f"❌ Invalid config value: <code>{html.escape(str(e))}</code>", parse_mode=ParseMode.HTML)
    except Exception as e:
        logger.error(f"Error in config command: {e}")
        await update.message.reply_text(
            f"❌ <b>Configuration Error</b>\n\n<code>{html.escape(str(e)[:200])}</code>",
            parse_mode=ParseMode.HTML,
        )

# Admin chat command to message users directly

async def admin_chat(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """
    Admin command to send a direct message to a specific user
    Usage: /chat <user_id> <message>
    """

    # Check if user is admin
    if update.effective_user.id not in ADMIN_IDS:
        await update.message.reply_text("❌ You don't have permission to use this command.")
        return

    # Check if user ID is provided
    if not context.args or len(context.args) < 1:
        await update.message.reply_text(
            "💬 <b>Admin Chat Command</b>\n\n"
            "<b>Usage:</b> <code>/chat &lt;user_id&gt; [message]</code>\n\n"
            "<b>Examples:</b>\n"
            "• <code>/chat 123456789</code> (enter chat mode)\n"
            "• <code>/chat 123456789 Hello! How can I help you?</code>\n\n"
            "<b>Features:</b>\n"
            "• Enter a live chat session with a user\n"
            "• Send messages by just typing (no extra commands)\n"
            "• User replies are forwarded to you\n"
            "• Use <code>/endchat</code> to exit\n\n"
            "<b>Note:</b> Make sure the user_id is correct!",
            parse_mode=ParseMode.HTML
        )
        return
    try:
        user_id = int(context.args[0])
    except ValueError:
        await update.message.reply_text(
            "❌ <b>Invalid User ID</b>\n\n"
            "Please provide a valid numeric user ID.\n\n"
            "Example: <code>/chat 123456789 Hello there!</code>",
            parse_mode=ParseMode.HTML
        )
        return

    # Extract optional initial message (everything after user_id)
    message_text = " ".join(context.args[1:]).strip()

    # Store the conversation(s) and enter/extend chat mode
    admin_id = update.effective_user.id
    session = active_admin_chats.get(admin_id)
    if not session:
        session = {
            'targets': set(),
            'active': None,
            'conversations': {},
            'started_at': datetime.now()
        }
        active_admin_chats[admin_id] = session

    # Enforce a limit of 10 parallel targets per admin
    if user_id not in session['targets'] and len(session['targets']) >= 10:
        await update.message.reply_text(
            "❌ You already have 10 parallel chats. Use /endchat <user_id> or /endchat all to free a slot."
        )
        return

    session['targets'].add(user_id)
    session['active'] = user_id  # make this target active
    session['conversations'].setdefault(user_id, {'started': datetime.now()})

    if not message_text:
        await update.message.reply_text(
            f"✅ <b>Chat mode started</b> with <code>{user_id}</code>\n\n"
            "Just type to send messages.\n"
            "Use <code>/endchat</code> to finish.",
            parse_mode=ParseMode.HTML
        )
        return

    # Send the initial message to the user
    success = await send_admin_message_to_user(context, user_id, message_text, update.effective_user.id)
    if success:
        message_safe = message_text[:100].replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
        await update.message.reply_text(
            f"✅ <b>Message Sent</b> to <code>{user_id}</code>\n"
            f"{message_safe}{'...' if len(message_text) > 100 else ''}\n\n"
            f"💬 Chat mode is active. Type to continue, or use <code>/endchat</code>.",
            parse_mode=ParseMode.HTML
        )
    else:
        # Remove from active chats if sending failed
        if update.effective_user.id in active_admin_chats:
            del active_admin_chats[update.effective_user.id]
        await update.message.reply_text(
            f"❌ <b>Failed to Send Message</b>\n\n"
            f"Could not deliver message to user <code>{user_id}</code>.\n\n"
            f"<b>Possible reasons:</b>\n"
            f"• User has blocked the bot\n"
            f"• Invalid user ID\n"
            f"• User hasn't started the bot yet\n\n"
            f"Please verify the user ID and try again.",
            parse_mode=ParseMode.HTML
        )

async def admin_end_chat(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """
    Admin command to end an active chat conversation
    Usage: /endchat
    """

    # Check if user is admin
    if update.effective_user.id not in ADMIN_IDS:
        await update.message.reply_text("❌ You don't have permission to use this command.")
        return
    admin_id = update.effective_user.id
    if admin_id not in active_admin_chats:
        await update.message.reply_text(
            "ℹ️ <b>No Active Chat</b>\n\n"
            "You don't have any active chat conversations.\n\n"
            "Use <code>/chat &lt;user_id&gt; [message]</code> to start.",
            parse_mode=ParseMode.HTML
        )
        return

    session = active_admin_chats[admin_id]

    # Optional argument: user_id to close or 'all'
    target_arg = None
    if context.args and len(context.args) >= 1:
        target_arg = context.args[0].strip().lower()

    ended_users = []
    if target_arg and target_arg != 'all':
        try:
            uid = int(target_arg)
            if uid in session['targets']:
                session['targets'].discard(uid)
                session['conversations'].pop(uid, None)
                if session.get('active') == uid:
                    session['active'] = next(iter(session['targets']), None)
                ended_users.append(uid)
        except ValueError:
            await update.message.reply_text("❌ Invalid user_id. Use /endchat <user_id> or /endchat all.")
            return
    else:
        # End all
        ended_users = list(session['targets'])
        active_admin_chats.pop(admin_id, None)

    if ended_users:
        await update.message.reply_text(
            "✅ <b>Chat ended</b>\n" +
            ("Closed with: " + ", ".join(f"<code>{u}</code>" for u in ended_users) if target_arg and target_arg != 'all' else
             "Closed all active conversations."),
            parse_mode=ParseMode.HTML
        )
    else:
        await update.message.reply_text("ℹ️ No matching chat found to close.")

async def send_admin_message_to_user(context: ContextTypes.DEFAULT_TYPE, user_id: int, message_text: str, admin_id: int) -> bool:
    """
    Send a message from admin to user through the bot
    Args:
        context: Telegram context
        user_id: Target user ID
        message_text: Message to send
        admin_id: Admin who sent the message
    Returns:
        bool: True if message was sent successfully, False otherwise
    """
    try:
        # Clean, simple message format with HTML escaping
        message_safe = message_text.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
        # Make admin replies visually clear for users (bold message body)
        # Format:
        #   (blank line)
        #   "Support"
        #   (blank line)
        #   admin message
        formatted_message = f"💬 <b>Support:-</b>\n\n<b>{message_safe}</b>"
        await safe_send_message(
            context,
            chat_id=user_id,
            text=formatted_message,
            parse_mode=ParseMode.HTML
        )
        logger.info(f"Admin {admin_id} sent message to user {user_id}")
        return True
    except Exception as e:
        logger.error(f"Failed to send admin message to user {user_id}: {e}")
        return False

# Admin command execution command

async def handle_photo_router(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """
    Route photos between admins and users.

    Priority:
    1) Admin replying to a forwarded support message with a photo -> send to that user.
    2) Admin live chat mode photo -> send to active user.
    3) User in active chat session photo -> send to that admin.
    4) Otherwise falls back to screenshot handler.
    """
    try:
        if not update.message or not update.message.photo:
            return
        sender_id = update.effective_user.id
        caption = update.message.caption or ""
        # Largest photo variant
        photo = update.message.photo[-1]
        file_id = photo.file_id

        # 1) Admin reply-to-support (photo)
        try:
            if (
                sender_id in ADMIN_IDS
                and update.message.reply_to_message is not None
            ):
                key = (sender_id, update.message.reply_to_message.message_id)
                target_user_id = support_reply_map.get(key)
                if target_user_id:
                    try:
                        await context.bot.send_photo(
                            chat_id=target_user_id,
                            photo=file_id,
                            caption=(f"💬 Support\n\n{caption}" if caption else None),
                        )
                        await update.message.reply_text(
                            f"✅ Delivered photo to <code>{target_user_id}</code>",
                            parse_mode=ParseMode.HTML,
                        )
                    except Exception as e2:
                        logger.error(f"Failed delivering admin photo reply to user {target_user_id}: {e2}")
                        await update.message.reply_text(
                            f"❌ Delivery FAILED to <code>{target_user_id}</code>",
                            parse_mode=ParseMode.HTML,
                        )
                    return
        except Exception as e:
            logger.error(f"Admin photo reply-to-support routing failed: {e}")

        # Admin -> User
        if sender_id in ADMIN_IDS and sender_id in active_admin_chats:
            session = active_admin_chats[sender_id]
            target_user_id = session.get('active') or (next(iter(session['targets'])) if session['targets'] else None)
            if target_user_id:
                try:
                    await context.bot.send_photo(
                        chat_id=target_user_id,
                        photo=file_id,
                        caption=caption
                    )
                    return
                except Exception as e:
                    logger.error(f"Failed to forward admin photo to user {target_user_id}: {e}")
                    await update.message.reply_text("❌ Could not deliver photo to user.")
                    return
            else:
                await update.message.reply_text("ℹ️ You are in chat mode but no active user selected. Use /chat <user_id> or /switchchat <user_id>.")
                return

        # User -> Admin
        if sender_id not in ADMIN_IDS:
            # If the user has a pending payment approval, treat as screenshot
            try:
                pending_for_user = any(
                    (data or {}).get('user_id') == sender_id
                    for data in (pending_admin_approvals or {}).values()
                )
            except Exception:
                pending_for_user = False

            if pending_for_user:
                await handle_screenshot(update, context)
                return

            # If user is in a live chat session with an admin, send to that admin only.
            for admin_id, session in active_admin_chats.items():
                try:
                    if sender_id in session.get('targets', set()):
                        user_name = update.message.from_user.first_name or "User"
                        header = f"🖼️ Photo from {user_name} ({sender_id})"
                        await context.bot.send_message(chat_id=admin_id, text=header)
                        sent_photo = await context.bot.send_photo(
                            chat_id=admin_id,
                            photo=file_id,
                            caption=caption
                        )
                        # Allow admin reply on the photo itself
                        try:
                            support_reply_map[(admin_id, sent_photo.message_id)] = sender_id
                            if len(support_reply_map) > 20000:
                                support_reply_map.clear()
                        except Exception:
                            pass
                        return
                except Exception:
                    continue

            # Otherwise: support inbox broadcast to all admins
            try:
                from_user = update.message.from_user
                user_name = (from_user.first_name or "").strip() or "User"
                username = (from_user.username or "").strip()
                username_part = f"@{username}" if username else "—"
                total_spent = get_total_spent_for_user(sender_id)

                support_caption = (
                    "📩 <b>Support photo</b>\n"
                    f"👤 <b>From:</b> {html.escape(user_name)} ({html.escape(username_part)})\n"
                    f"🆔 <b>User ID:</b> <code>{sender_id}</code>\n"
                    f"💰 <b>Total spent:</b> ₹{total_spent}\n\n"
                    f"{html.escape(caption) if caption else ''}\n\n"
                    "↩️ <i>Reply to this photo to answer the user.</i>"
                )

                for admin_id in ADMIN_IDS:
                    try:
                        sent_photo = await safe_send_photo(
                            context,
                            chat_id=admin_id,
                            photo=file_id,
                            caption=support_caption,
                            parse_mode=ParseMode.HTML,
                        )
                        try:
                            support_reply_map[(admin_id, sent_photo.message_id)] = sender_id
                            if len(support_reply_map) > 20000:
                                support_reply_map.clear()
                        except Exception:
                            pass
                    except Exception as e_admin:
                        logger.warning(f"Failed to forward support photo to admin {admin_id}: {e_admin}")
                return
            except Exception as e:
                logger.error(f"Support photo inbox forwarding failed: {e}")
                return

        # Fallback to screenshot handler if not in chat (admins)
        await handle_screenshot(update, context)
    except Exception as e:
        logger.error(f"Photo router error: {e}")



async def send_announcement_to_all_users(context: ContextTypes.DEFAULT_TYPE, message: str, admin_id: int, target: str = "all") -> None:
    """
    Send announcement message to users with preserved formatting and detailed progress tracking.

    target:
      - "all"         → all known users (default)
      - "nonbuyers2d" → users who have NOT purchased in the last 2 days
    """
    announcement_id = f"announce_{int(time.time())}"
    start_time = time.time()
    try:

        # Get all unique user IDs from the database
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT DISTINCT telegram_id FROM orders")
        all_user_ids = [row[0] for row in cursor.fetchall()]

        # Apply target filter if needed
        user_ids = []
        if target == "nonbuyers2d":
            from db.functions import has_purchased_in_last_n_days
            for uid in all_user_ids:
                try:
                    if not has_purchased_in_last_n_days(conn, uid, days=2):
                        user_ids.append(uid)
                except Exception as e:
                    logger.warning(f"Filter nonbuyers2d: error checking user {uid}: {e}")
        else:
            user_ids = all_user_ids

        return_db_connection(conn)
        if not user_ids:
            await context.bot.send_message(
                chat_id=admin_id,
                text="❌ No users found in database."
            )
            return

        # Initialize progress tracking
        progress_data = {
            'announcement_id': announcement_id,
            'start_time': start_time,
            'total_users': len(user_ids),
            'sent_count': 0,
            'failed_count': 0,
            'progress_percent': 0,
            'status': 'starting',
            'message_preview': message[:50] + '...' if len(message) > 50 else message,
            'admin_id': admin_id,
            'failed_users': []
        }
        announcement_progress_tracker[announcement_id] = progress_data

        # Send detailed progress message to admin
        progress_msg = await context.bot.send_message(
            chat_id=admin_id,
            text=f"📢 <b>Text Announcement Started</b>\n\n"
                 f" <b>ID:</b> <code>{announcement_id}</code>\n"
                 f"👥 <b>Total Users:</b> {len(user_ids)}\n"
                 f"📝 <b>Message:</b> {progress_data['message_preview']}\n\n"
                 f"📊 <b>Progress:</b> 0% (Starting...)\n"
                 f"⏱️ <b>Started:</b> {datetime.now().strftime('%H:%M:%S')}",
            parse_mode=ParseMode.HTML
        )

        # Track the progress message for cleanup
        auto_cleanup_manager.track_message(admin_id, progress_msg.message_id, "announcement_progress")

        # Function to send message to a single user

        async def send_to_user(user_id):
            try:
                # Build personalized message: "<FullName or 'User'> Ji" on first line
                # Full name = first name + last name (if available)
                first_name = "User"
                last_name = ""
                try:
                    chat = await context.bot.get_chat(user_id)
                    if getattr(chat, "first_name", None):
                        first_name = chat.first_name
                    if getattr(chat, "last_name", None):
                        last_name = chat.last_name
                except Exception as name_error:
                    # If we can't fetch the name, silently fall back to generic "User"
                    logger.debug(f"Could not fetch name for user {user_id}: {name_error}")

                full_name = first_name.strip()
                if last_name:
                    full_name = f"{full_name} {last_name.strip()}" if full_name else last_name.strip()

                # Escape name for HTML while keeping the original announcement formatting intact
                safe_name = html.escape(full_name or "User")
                # First line bold: "<FullName> Ji" in bold, blank second line, then original message on third line
                personalized_html = f"<b>{safe_name} Ji</b>\n\n{message}"
                personalized_plain = f"{full_name or 'User'} Ji\n\n{message}"

                sent_message = None
                # Try HTML parsing first, then fall back to no parsing
                try:
                    sent_message = await context.bot.send_message(
                        chat_id=user_id,
                        text=personalized_html,
                        parse_mode=ParseMode.HTML,
                    )
                except Exception:
                    # If HTML parsing fails, try without any parsing
                    sent_message = await context.bot.send_message(
                        chat_id=user_id,
                        text=personalized_plain,
                    )

                # Schedule auto-deletion of this announcement after configured TTL
                if sent_message is not None:
                    auto_cleanup_manager.track_message(
                        chat_id=user_id,
                        message_id=sent_message.message_id,
                        message_type="announcement_text",
                        ttl_seconds=ANNOUNCEMENT_TTL_SECONDS,
                    )

                return user_id, True, None
            except Exception as e:
                return user_id, False, str(e)

        # Send messages in parallel using asyncio.gather with semaphore for rate limiting
        semaphore = asyncio.Semaphore(10)  # Limit to 10 concurrent sends

        async def rate_limited_send(user_id):
            async with semaphore:
                result = await send_to_user(user_id)
                await asyncio.sleep(0.05)  # Small delay to avoid rate limits
                return result

        # Execute sends with real-time progress updates
        progress_data['status'] = 'sending'
        batch_size = 50  # Process in batches for progress updates
        success_count = 0
        failed_count = 0
        failed_users = []
        for i in range(0, len(user_ids), batch_size):
            batch = user_ids[i:i + batch_size]

            # Send batch in parallel
            batch_results = await asyncio.gather(
                *[rate_limited_send(user_id) for user_id in batch],
                return_exceptions=True
            )

            # Process batch results
            for result in batch_results:
                if isinstance(result, Exception):
                    failed_count += 1
                    failed_users.append("Unknown")
                else:
                    user_id, success, error = result
                    if success:
                        success_count += 1
                    else:
                        failed_count += 1
                        failed_users.append(str(user_id))
            # Update progress
            progress_percent = ((success_count + failed_count) / len(user_ids)) * 100
            elapsed_time = time.time() - start_time

            # Update progress tracking data
            progress_data['sent_count'] = success_count
            progress_data['failed_count'] = failed_count
            progress_data['progress_percent'] = progress_percent
            progress_data['failed_users'] = failed_users[:10]  # Keep only first 10

            # Update progress message
            try:
                progress_text = (
                    f"📢 <b>Text Announcement Progress</b>\n\n"
                    f" <b>ID:</b> <code>{announcement_id}</code>\n"
                    f"📊 <b>Progress:</b> {progress_percent:.1f}%\n"
                    f"✅ <b>Sent:</b> {success_count}\n"
                    f"❌ <b>Failed:</b> {failed_count}\n"
                    f"👥 <b>Total:</b> {len(user_ids)}\n\n"
                    f"⏱️ <b>Elapsed:</b> {elapsed_time:.1f}s\n"
                    f"⚡ <b>Rate:</b> {(success_count + failed_count) / elapsed_time:.1f} msg/s"
                )
                await progress_msg.edit_text(progress_text, parse_mode=ParseMode.HTML)
            except Exception:
                pass  # Ignore edit failures

        # Final completion update
        total_time = time.time() - start_time
        success_rate = (success_count / len(user_ids) * 100) if len(user_ids) > 0 else 0

        # Update final progress data
        progress_data['status'] = 'completed'
        progress_data['total_time'] = total_time
        progress_data['success_rate'] = success_rate

        # Create comprehensive completion message
        completion_message = (
            f"🎉 <b>Text Announcement Complete!</b>\n\n"
            f" <b>ID:</b> <code>{announcement_id}</code>\n"
            f"📊 <b>Results:</b>\n"
            f"✅ Successfully sent: <b>{success_count}</b>\n"
            f"❌ Failed: <b>{failed_count}</b>\n"
            f"👥 Total users: <b>{len(user_ids)}</b>\n"
            f"📈 Success rate: <b>{success_rate:.1f}%</b>\n\n"
            f"⚡ <b>Performance:</b>\n"
            f"• Total time: {total_time:.1f}s\n"
            f"• Average rate: {len(user_ids) / total_time:.1f} msg/s\n\n"
            f"📝 <b>Message:</b> {progress_data['message_preview']}\n"
            f"🕐 <b>Completed:</b> {datetime.now().strftime('%H:%M:%S')}"
        )
        if failed_count > 0 and failed_users:
            sample_failed = failed_users[:5]
            completion_message += f"\n\n⚠️ <b>Sample failed users:</b> {', '.join(sample_failed)}"
        await progress_msg.edit_text(completion_message, parse_mode=ParseMode.HTML)
        logger.info(f"Text announcement {announcement_id} completed: {success_count} success, {failed_count} failed")

        # Clean up old progress data (keep only last 10)
        if len(announcement_progress_tracker) > 10:
            oldest_keys = sorted(announcement_progress_tracker.keys())[:len(announcement_progress_tracker) - 10]
            for old_key in oldest_keys:
                del announcement_progress_tracker[old_key]
    except Exception as e:
        logger.error(f"Error in parallel announcement: {e}")
        try:
            await context.bot.send_message(
                chat_id=admin_id,
                text=f"❌ Announcement failed: {str(e)}"
            )
        except:
            pass

# ==========================================

# ANNOUNCEMENT PROGRESS AND SYSTEM STATUS COMMANDS

# ==========================================

async def announcement_progress(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """
    Admin command to check announcement progress
    Usage: /progress [announcement_id]
    """
    if update.effective_user.id not in ADMIN_IDS:
        await update.message.reply_text("❌ You don't have permission to use this command.")
        return
    try:
        if context.args and len(context.args) > 0:

            # Check specific announcement
            announcement_id = context.args[0]
            if announcement_id in announcement_progress_tracker:
                progress_data = announcement_progress_tracker[announcement_id]

                # Create detailed progress message
                elapsed_time = time.time() - progress_data['start_time']
                announcement_type = progress_data.get('type', 'text')

                # Use appropriate emoji and title based on type
                if announcement_type == 'image':
                    title_emoji = "🖼️"
                    title_text = "Image Announcement Progress"
                    content_key = 'image_preview'
                    content_label = "Image"
                else:
                    title_emoji = "📢"
                    title_text = "Text Announcement Progress"
                    content_key = 'message_preview'
                    content_label = "Message"
                progress_message = (
                    f"{title_emoji} <b>{title_text}</b>\n\n"
                    f"🆔 <b>ID:</b> <code>{announcement_id}</code>\n"
                    f"📋 <b>Status:</b> {progress_data['status'].title()}\n"
                    f"📊 <b>Progress:</b> {progress_data.get('progress_percent', 0):.1f}%\n\n"
                    f"👥 <b>Total Users:</b> {progress_data['total_users']}\n"
                    f"✅ <b>Sent:</b> {progress_data['sent_count']}\n"
                    f"❌ <b>Failed:</b> {progress_data['failed_count']}\n\n"
                    f"⏱️ <b>Elapsed:</b> {elapsed_time:.1f}s\n"
                )

                # Add current speed if in progress
                if progress_data['status'] in ['sending']:
                    current_rate = (progress_data['sent_count'] + progress_data['failed_count']) / elapsed_time if elapsed_time > 0 else 0
                    progress_message += f"⚡ <b>Rate:</b> {current_rate:.1f} msg/s\n"

                # Add content info based on type
                if announcement_type == 'image':
                    file_size = progress_data.get('file_size', 0)
                    file_ext = progress_data.get('file_extension', '').upper()
                    progress_message += f"🖼️ <b>Image:</b> {file_size / 1024 / 1024:.2f}MB {file_ext}"
                else:
                    progress_message += f"📝 <b>Message:</b> {progress_data.get(content_key, 'N/A')}"

                # Add performance stats if completed
                if progress_data['status'] == 'completed':
                    success_rate = progress_data.get('success_rate', 0)
                    total_time = progress_data.get('total_time', elapsed_time)
                    avg_rate = progress_data['total_users'] / total_time if total_time > 0 else 0
                    progress_message += f"\n\n📈 <b>Final Results:</b>\n"
                    progress_message += f"• Success Rate: {success_rate:.1f}%\n"
                    progress_message += f"• Total Time: {total_time:.1f}s\n"
                    progress_message += f"• Average Rate: {avg_rate:.1f} msg/s"
                if progress_data['status'] == 'completed':
                    progress_message += f"\n\n📈 <b>Success Rate:</b> {progress_data.get('success_rate', 0):.1f}%"
                    progress_message += f"\n⚡ <b>Total Time:</b> {progress_data.get('total_time', 0):.1f}s"
                await update.message.reply_text(progress_message, parse_mode=ParseMode.HTML)
            else:
                await update.message.reply_text(
                    f"❌ Announcement ID `{announcement_id}` not found.\n\n"
                    "Use `/progress` to see all active announcements.",
                    parse_mode=ParseMode.MARKDOWN
                )
        else:

            # Show all announcements
            if not announcement_progress_tracker:
                await update.message.reply_text("💬 No announcement data available.")
                return

            # Create summary of all announcements
            summary_message = "📢 <b>Announcement Summary</b>\n\n"
            active_count = 0
            completed_count = 0
            text_count = 0
            image_count = 0
            for announcement_id, progress_data in list(announcement_progress_tracker.items()):
                status = progress_data.get('status', 'unknown')
                announcement_type = progress_data.get('type', 'text')
                if status in ['starting', 'sending']:
                    active_count += 1
                elif status == 'completed':
                    completed_count += 1
                if announcement_type == 'image':
                    image_count += 1
                else:
                    text_count += 1

                # Add summary line with type indicator
                elapsed_time = time.time() - progress_data['start_time']
                short_id = announcement_id[-8:]
                type_emoji = "🖼️" if announcement_type == 'image' else "📝"
                if status == 'completed':
                    success_rate = progress_data.get('success_rate', 0)
                    total_time = progress_data.get('total_time', elapsed_time)
                    summary_message += f"{type_emoji}✅ <code>{short_id}</code> - {success_rate:.1f}% - {progress_data['sent_count']}/{progress_data['total_users']} ({total_time:.1f}s)\n"
                else:
                    progress_percent = progress_data.get('progress_percent', 0)
                    summary_message += f"{type_emoji}🔄 <code>{short_id}</code> - {progress_percent:.1f}% - {progress_data['sent_count']}/{progress_data['total_users']} ({elapsed_time:.1f}s)\n"
            summary_message += f"\n📊 <b>Summary:</b>\n"
            summary_message += f"• Active: {active_count} | Completed: {completed_count}\n"
            summary_message += f"• Text: {text_count} | Images: {image_count}\n\n"
            summary_message += f"📝 Use <code>/progress &lt;id&gt;</code> for details"
            await update.message.reply_text(summary_message, parse_mode=ParseMode.HTML)
    except Exception as e:
        logger.error(f"Error in announcement progress: {e}")
        await update.message.reply_text(f"❌ Error getting progress: {str(e)[:100]}")


# Generate random order ID (alphanumeric) and customer mobile (numeric digits only)

def generate_random_id(length=12):
    return ''.join(random.choices(string.ascii_uppercase + string.digits, k=length))

def generate_random_mobile(length=10):
    return ''.join(random.choices(string.digits, k=length))


def extract_qr_code_from_page(html_content: str) -> BytesIO:
    """
    Extract QR code from payment page HTML content
    Handles both page types:
    1. First page: QR code in img src with URL
    2. Second page: QR code in img src with base64 data
    Args:
        html_content: HTML content of the payment page
    Returns:
        BytesIO: QR code image data or None if not found
    """
    try:
        soup = BeautifulSoup(html_content, 'html.parser')

        # Method 1: Try to find QR code by ID (second page type)
        qr_img = soup.find('img', id='qr-image')
        if qr_img:
            logger.info("Found QR code with id='qr-image'")

        # Method 2: Try to find QR code by src containing 'qr' (first page type)
        if not qr_img:
            qr_img = soup.find('img', src=lambda x: x and 'qr' in x.lower())
            if qr_img:
                logger.info("Found QR code with 'qr' in src attribute")

        # Method 3: Try to find any img with base64 data
        if not qr_img:
            qr_img = soup.find('img', src=lambda x: x and x.startswith('data:image'))
            if qr_img:
                logger.info("Found QR code with base64 data")
        if qr_img and 'src' in qr_img.attrs:
            qr_src = qr_img['src']
            logger.info(f"QR source found: {qr_src[:50]}...")

            # Handle base64 encoded QR code (second page type)
            if qr_src.startswith('data:image'):
                try:

                    # Extract base64 data
                    if ',' in qr_src:
                        qr_base64 = qr_src.split(',')[1]
                    else:
                        qr_base64 = qr_src
                    qr_data = base64.b64decode(qr_base64)
                    qr_image = BytesIO(qr_data)
                    qr_image.name = 'qr_code.png'
                    logger.info("QR code extracted from base64 data successfully")
                    return qr_image
                except Exception as e:
                    logger.error(f"Error processing base64 QR code: {e}")

            # Handle URL-based QR code (first page type)
            else:
                try:

                    # Download QR code from URL - use persistent session
                    logger.info(f"Downloading QR code from URL: {qr_src}")
                    qr_response = http_session.get(qr_src, verify=False, timeout=10)
                    if qr_response.status_code == 200:
                        qr_image = BytesIO(qr_response.content)
                        qr_image.name = 'qr_code.png'
                        logger.info("QR code downloaded from URL successfully")
                        return qr_image
                    else:
                        logger.error(f"Failed to download QR code from URL: {qr_response.status_code}")
                except Exception as e:
                    logger.error(f"Error downloading QR code from URL: {e}")

        # Log all img tags for debugging
        all_imgs = soup.find_all('img')
        logger.info(f"Found {len(all_imgs)} img tags on the page")
        for i, img in enumerate(all_imgs[:3]):  # Log first 3 images
            src = img.get('src', 'No src')
            img_id = img.get('id', 'No id')
            logger.info(f"Image {i+1}: id='{img_id}', src='{src[:50]}...'")
        logger.warning("No QR code found in the page")
        return None
    except Exception as e:
        logger.error(f"Error extracting QR code: {e}")
        return None

def extract_upi_id_from_page(html_content: str) -> str:
    """
    Extract UPI ID from payment page HTML content
    Args:
        html_content: HTML content of the payment page
    Returns:
        str: UPI ID or default value if not found
    """
    try:
        soup = BeautifulSoup(html_content, 'html.parser')

        # Method 1: Look for input field with UPI ID
        upi_input = soup.find('input', {'id': 'upiId'})
        if upi_input and upi_input.get('value'):
            return upi_input.get('value')

        # Method 2: Look for any text containing @ symbol (UPI format)
        text_content = soup.get_text()
        import re
        upi_pattern = r'[A-Z0-9]+@[A-Za-z]+'
        upi_matches = re.findall(upi_pattern, text_content)
        if upi_matches:
            return upi_matches[0]

        # Method 3: Look for specific UPI patterns
        upi_patterns = [
            r'BHARATPE\d+@[A-Za-z]+',
            r'[A-Z0-9]+@yesbankltd',
            r'[A-Z0-9]+@[A-Za-z]+ltd'
        ]
        for pattern in upi_patterns:
            matches = re.findall(pattern, text_content)
            if matches:
                return matches[0]
        return "BHARATPE09911270003@yesbankltd"  # Default fallback
    except Exception as e:
        logger.error(f"Error extracting UPI ID: {e}")
        return "BHARATPE09911270003@yesbankltd"  # Default fallback


def create_custom_payment_image(qr_image: BytesIO, amount: str, merchant: str = "PAY FOR GAME", order_id: str = "", upi_id: str = "", page_features: dict = None) -> BytesIO:
    """
    Create a custom payment image similar to BharatPe interface
    with merchant name, amount, and QR code
    Args:
        qr_image: QR code image as BytesIO
        amount: Payment amount (e.g., "₹99.02")
        merchant: Merchant name (default: "BharatPe")
        order_id: Order ID for reference
        upi_id: UPI ID if available
        page_features: Dictionary with detected page features
    Returns:
        BytesIO: Custom payment image
    """
    if not PILLOW_AVAILABLE:
        logger.warning("Pillow not available, cannot create custom payment image")
        return qr_image

    # Default page features if not provided
    if page_features is None:
        page_features = {
            'has_manual_pay': False,
            'has_upi_section': False,
            'has_qr_code': True,
            'has_timer': False
        }
    try:
        # Open QR code image
        qr_img = Image.open(qr_image)

        # Resize QR code to standard size
        qr_size = (220, 220)
        qr_img = qr_img.resize(qr_size, Image.Resampling.LANCZOS)

        # Calculate image height based on features
        base_height = 400  # Header + QR code + basic spacing
        if page_features.get('has_timer', False):
            base_height += 30
        if page_features.get('has_manual_pay', False):
            base_height += 60  # Manual Pay section
            if page_features.get('has_upi_section', False) and upi_id and upi_id != "BHARATPE09911270003@yesbankltd":
                base_height += 30  # UPI ID line
            base_height += 30  # Note line
        base_height += 30  # Order ID at bottom

        # Create main image with BharatPe-style design
        img_width = 400
        img_height = base_height
        img = Image.new('RGB', (img_width, img_height), color='white')
        draw = ImageDraw.Draw(img)

        # Try to load fonts, fallback to default if not available
        try:

            # Try to use system fonts that support basic characters well
            font_paths = [
                "/System/Library/Fonts/Helvetica.ttc",  # macOS - good for basic text
                "/System/Library/Fonts/Arial.ttf",  # macOS
                "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",  # Linux - good Unicode support
                "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",  # Linux
                "C:/Windows/Fonts/arial.ttf",  # Windows
                "C:/Windows/Fonts/calibri.ttf",  # Windows
                "C:/Windows/Fonts/segoeui.ttf",  # Windows
            ]
            title_font = None
            amount_font = None
            section_font = None
            small_font = None
            for font_path in font_paths:
                if os.path.exists(font_path):
                    try:

                        # For .ttc files (like Apple Color Emoji), we need to specify the index
                        if font_path.endswith('.ttc'):
                            title_font = ImageFont.truetype(font_path, 24, index=0)
                            amount_font = ImageFont.truetype(font_path, 32, index=0)
                            section_font = ImageFont.truetype(font_path, 20, index=0)
                            small_font = ImageFont.truetype(font_path, 14, index=0)
                        else:
                            title_font = ImageFont.truetype(font_path, 24)
                            amount_font = ImageFont.truetype(font_path, 32)
                            section_font = ImageFont.truetype(font_path, 20)
                            small_font = ImageFont.truetype(font_path, 14)
                        logger.info(f"Using font: {font_path}")
                        break
                    except Exception as e:
                        logger.warning(f"Failed to load font {font_path}: {e}")
                        continue

            # If no fonts loaded, use default
            if not title_font:
                title_font = ImageFont.load_default()
                amount_font = ImageFont.load_default()
                section_font = ImageFont.load_default()
                small_font = ImageFont.load_default()
                logger.warning("Using default font")
        except Exception as e:
            logger.error(f"Font loading error: {e}")
            title_font = ImageFont.load_default()
            amount_font = ImageFont.load_default()
            section_font = ImageFont.load_default()
            small_font = ImageFont.load_default()

        # Create header with gradient effect (simplified)
        header_height = 80
        header_rect = [(0, 0), (img_width, header_height)]
        draw.rectangle(header_rect, fill='#6366f1')  # Purple-blue color

        # Add merchant name (left side of header)
        merchant_text = BRAND_NAME
        merchant_bbox = draw.textbbox((0, 0), merchant_text, font=title_font)
        merchant_width = merchant_bbox[2] - merchant_bbox[0]
        merchant_x = 20
        merchant_y = (header_height - (merchant_bbox[3] - merchant_bbox[1])) // 2

        # Try to render emoji with Pilmoji (colored emoji). Fallback to plain text if not available.
        try:
            from pilmoji import Pilmoji
            with Pilmoji(img) as pilmoji:
                pilmoji.text((merchant_x, merchant_y), merchant_text, fill='white', font=title_font)
        except Exception:
            draw.text((merchant_x, merchant_y), merchant_text, fill='white', font=title_font)

        # Add amount (right side of header) - Fix rupee symbol

        # Try different rupee symbol representations
        rupee_symbols = ["₹", "Rs.", "INR", "Rs"]
        amount_text = amount

        # If amount doesn't start with a rupee symbol, add one
        if not any(amount.startswith(symbol) for symbol in rupee_symbols):
            amount_text = f"₹{amount}"

        # Test if the font can render the rupee symbol
        try:
            amount_bbox = draw.textbbox((0, 0), amount_text, font=amount_font)
        except Exception:

            # If rupee symbol fails, use "Rs." instead
            amount_text = f"Rs. {amount.replace('₹', '').replace('Rs.', '').replace('INR', '').replace('Rs', '').strip()}"
            amount_bbox = draw.textbbox((0, 0), amount_text, font=amount_font)
        amount_width = amount_bbox[2] - amount_bbox[0]
        amount_x = img_width - amount_width - 20
        amount_y = (header_height - (amount_bbox[3] - amount_bbox[1])) // 2
        draw.text((amount_x, amount_y), amount_text, fill='white', font=amount_font)

        # Add "Scan & Pay" section
        scan_y = header_height + 52
        draw.text((img_width//2, scan_y), "Scan & Pay", fill='black', font=section_font, anchor="mm")
        
        # Cashback badge (top-right under header)
        try:
            badge_text = f"{BRAND_NAME} Verified"
            badge_padding_x = 10
            badge_padding_y = 6
            badge_font = small_font
            bt_bbox = draw.textbbox((0, 0), badge_text, font=badge_font)
            bt_w = bt_bbox[2] - bt_bbox[0]
            bt_h = bt_bbox[3] - bt_bbox[1]
            badge_w = bt_w + badge_padding_x * 2
            badge_h = bt_h + badge_padding_y * 2
            badge_x = img_width - badge_w - 20
            badge_y = header_height + 10
            # Badge background
            draw.rounded_rectangle([(badge_x, badge_y), (badge_x + badge_w, badge_y + badge_h)], radius=10, fill="#16a34a")
            # Badge text (white)
            draw.text((badge_x + badge_padding_x, badge_y + badge_padding_y), badge_text, fill='white', font=badge_font)
        except Exception as _:
            pass
        
        # Add QR code
        qr_x = (img_width - qr_size[0]) // 2
        qr_y = scan_y + 40
        img.paste(qr_img, (qr_x, qr_y))

        # Add timer section only if detected
        current_y = qr_y + qr_size[1] + 20
        if page_features.get('has_timer', False):
            draw.text((img_width//2, current_y), "Time left: 05:00", fill='#666666', font=small_font, anchor="mm")
            current_y += 30

        # Add Manual Pay section only if detected
        if page_features.get('has_manual_pay', False):
            # Add divider line
            draw.line([(20, current_y), (img_width-20, current_y)], fill='#e5e7eb', width=1)
            current_y += 30

            # Add "Manual Pay" section
            draw.text((img_width//2, current_y), "Manual Pay", fill='black', font=section_font, anchor="mm")
            current_y += 30

            # Add UPI ID only if we have a valid one and UPI section is detected
            if page_features.get('has_upi_section', False) and upi_id and upi_id != "BHARATPE09911270003@yesbankltd":
                draw.text((img_width//2, current_y), upi_id, fill='#666666', font=small_font, anchor="mm")
                current_y += 30
            # Add note
            draw.text((img_width//2, current_y), "Do not reuse—amount changes every time.", fill='#f97316', font=small_font, anchor="mm")
            current_y += 30

        # Add order ID at bottom
        if order_id:
            order_y = img_height - 30
            draw.text((img_width//2, order_y), f"Order: {order_id}", fill='#9ca3af', font=small_font, anchor="mm")
        # Convert to BytesIO
        output = BytesIO()
        img.save(output, format='PNG', quality=95)
        output.seek(0)
        output.name = f'custom_payment_{order_id}.png'
        logger.info(f"Custom payment image created successfully for order {order_id}")
        return output
    except Exception as e:
        logger.error(f"Error creating custom payment image: {e}")
        return qr_image  # Return original QR code if custom image fails

def extract_payment_status_details(html_content: str) -> dict:
    """
    Extract payment status check data from payment page HTML (Payment2)
    Args:
        html_content: HTML content of the payment page
    Returns:
        dict: Dictionary with 'data' for payment status check
    """
    try:
        import re

        # Look for the byte_order_status in the data parameter
        pattern = r"data:\s*['\"]([^'\"]+)['\"]"
        match = re.search(pattern, html_content, re.DOTALL | re.IGNORECASE)
        if match:
            data = match.group(1)
            logger.info(f"Extracted Payment2 data: {data}")
            return {
                'data': data
            }

        # Alternative pattern for different format
        pattern2 = r"byte_order_status=([A-Z0-9]+)"
        match2 = re.search(pattern2, html_content, re.IGNORECASE)
        if match2:
            byte_order_status = match2.group(1)
            data = f"byte_order_status={byte_order_status}"
            logger.info(f"Extracted Payment2 byte_order_status: {byte_order_status}")
            return {
                'data': data
            }
        logger.warning("Could not extract Payment2 data from HTML")
        return None
    except Exception as e:
        logger.error(f"Error extracting Payment2 details: {e}")
        return None

async def check_payment_status_direct(payment_url: str) -> bool:
    """
    Check payment status directly using the payment page's status endpoint (Payment2)
    Args:
        payment_url: Payment URL to check
    Returns:
        bool: True if payment is successful, False otherwise
    """
    try:

        # First, get the payment page HTML
        response = requests.get(payment_url, verify=False, timeout=10)
        logger.debug("Loaded Payment2 page for direct status check")
        if response.status_code != 200:
            logger.error(f"Failed to get payment page: {response.status_code}")
            return False

        # Extract payment status details from HTML
        status_details = extract_payment_status_details(response.text)
        if not status_details:
            logger.warning("Could not extract Payment2 data, skipping direct check")
            return False

        # Always use the fixed URL for Payment2
        fixed_url = "https://habibienterprises.in/order5/payment-status"

        # Make direct request to payment status endpoint
        headers = {
            "Content-Type": "application/x-www-form-urlencoded",
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
        }
        status_response = requests.post(
            fixed_url, 
            data=status_details['data'], 
            headers=headers, 
            verify=False, 
            timeout=10
        )
        if status_response.status_code == 200:
            status_result = status_response.text.strip()
            logger.info(f"Payment2 status check result: {status_result}")
            if status_result == 'success':
                logger.info("✅ Payment2 status check: SUCCESS")
                return True
            elif status_result == 'FAILURE':
                logger.warning("❌ Payment2 status check: FAILURE")
                return False
            else:
                logger.warning(f"⚠️ Unknown Payment2 status: {status_result}")
                return False
        else:
            logger.error(f"Payment2 status check failed: {status_response.status_code}")
            return False
    except Exception as e:
        logger.error(f"Error in Payment2 status check: {e}")
        return False

def extract_payment3_details(html_content: str) -> dict:
    """
    Extract payment3 status check details from payment page HTML
    Args:
        html_content: HTML content of the payment page
    Returns:
        dict: Dictionary with 'byte_order_status' for payment3 status check
    """
    try:
        import re

        # Look for the byte_order_status in the data parameter
        pattern = r"data:\s*['\"]([^'\"]+)['\"]"
        match = re.search(pattern, html_content, re.DOTALL | re.IGNORECASE)
        if match:
            data = match.group(1)
            logger.info(f"Extracted payment3 data: {data}")
            return {
                'data': data
            }

        # Alternative pattern for different format
        pattern2 = r"byte_order_status=([A-Z0-9]+)"
        match2 = re.search(pattern2, html_content, re.IGNORECASE)
        if match2:
            byte_order_status = match2.group(1)
            data = f"byte_order_status={byte_order_status}"
            logger.info(f"Extracted payment3 byte_order_status: {byte_order_status}")
            return {
                'data': data
            }
        logger.warning("Could not extract payment3 data from HTML")
        return None
    except Exception as e:
        logger.error(f"Error extracting payment3 details: {e}")
        return None

def extract_payment4_details(html_content: str) -> dict:
    """
    Extract payment4 status check details from payment page HTML
    Args:
        html_content: HTML content of the payment page
    Returns:
        dict: Dictionary with 'order_id' for payment4 status check
    """
    try:
        import re

        # Look for the orderId variable in JavaScript
        pattern = r'const orderId\s*=\s*["\']([^"\']+)["\']'
        match = re.search(pattern, html_content, re.IGNORECASE)
        if match:
            order_id = match.group(1)
            logger.info(f"Extracted payment4 order ID: {order_id}")
            return {
                'order_id': order_id
            }

        # Alternative pattern for different format
        pattern2 = r'orderId\s*=\s*["\']([^"\']+)["\']'
        match2 = re.search(pattern2, html_content, re.IGNORECASE)
        if match2:
            order_id = match2.group(1)
            logger.info(f"Extracted payment4 order ID (alt): {order_id}")
            return {
                'order_id': order_id
            }
        logger.warning("Could not extract payment4 order ID from HTML")
        return None
    except Exception as e:
        logger.error(f"Error extracting payment4 details: {e}")
        return None

async def check_payment3_status(payment_url: str) -> bool:
    """
    Check payment3 status directly using the order3/payment-status endpoint
    Args:
        payment_url: Payment URL to check
    Returns:
        bool: True if payment is successful, False otherwise
    """
    try:

        # First, get the payment page HTML
        response = requests.get(payment_url, verify=False, timeout=10)
        logger.debug("Loaded payment3 page for direct status check")
        if response.status_code != 200:
            logger.error(f"Failed to get payment3 page: {response.status_code}")
            return False

        # Extract payment3 details from HTML
        payment3_details = extract_payment3_details(response.text)
        if not payment3_details:
            logger.warning("Could not extract payment3 data, skipping direct check")
            return False

        # Always use the fixed URL for payment3
        fixed_url = "https://habibienterprises.in/order3/payment-status"

        # Make direct request to payment3 status endpoint
        headers = {
            "Content-Type": "application/x-www-form-urlencoded",
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
        }
        status_response = requests.post(
            fixed_url, 
            data=payment3_details['data'], 
            headers=headers, 
            verify=False, 
            timeout=10
        )
        if status_response.status_code == 200:
            status_result = status_response.text.strip()
            logger.info(f"Payment3 status check result: {status_result}")
            if status_result == 'success':
                logger.info("✅ Payment3 status check: SUCCESS")
                return True
            elif status_result == 'FAILURE':
                logger.warning("❌ Payment3 status check: FAILURE")
                return False
            else:
                logger.warning(f"⚠️ Unknown payment3 status: {status_result}")
                return False
        else:
            logger.error(f"Payment3 status check failed: {status_response.status_code}")
            return False
    except Exception as e:
        logger.error(f"Error in payment3 status check: {e}")
        return False

def extract_payment9_details(html_content: str) -> dict:
    """
    Extract payment9 status check details from payment page HTML.
    Payment9 uses a JS object with 'order_id' and 'user_token' fields
    (not byte_order_status like payment3).
    Args:
        html_content: HTML content of the payment page
    Returns:
        dict: Dictionary with 'order_id' and 'user_token' for payment9 status check
    """
    try:
        import re

        # Payment9 pages send data as: {'order_id': 'XXX', 'user_token': 'YYY'}
        order_id_pattern = r"['\"]order_id['\"]\s*:\s*['\"]([^'\"]+)['\"]"
        user_token_pattern = r"['\"]user_token['\"]\s*:\s*['\"]([^'\"]+)['\"]"

        order_match = re.search(order_id_pattern, html_content, re.IGNORECASE)
        token_match = re.search(user_token_pattern, html_content, re.IGNORECASE)

        if order_match and token_match:
            order_id = order_match.group(1)
            user_token = token_match.group(1)
            logger.info(f"Extracted payment9 order_id: {order_id}")
            return {
                'order_id': order_id,
                'user_token': user_token
            }

        # Fallback: try to find just order_id
        if order_match:
            order_id = order_match.group(1)
            logger.info(f"Extracted payment9 order_id (no token): {order_id}")
            return {
                'order_id': order_id,
                'user_token': ''
            }

        logger.warning("Could not extract payment9 order_id from HTML")
        return None
    except Exception as e:
        logger.error(f"Error extracting payment9 details: {e}")
        return None

async def check_payment9_status(payment_url: str) -> bool:
    """
    Check payment9 status directly using the order9/payment-status endpoint.
    Payment9 POSTs order_id + user_token (not byte_order_status).
    Args:
        payment_url: Payment URL to check
    Returns:
        bool: True if payment is successful, False otherwise
    """
    try:
        # First, get the payment page HTML
        response = requests.get(payment_url, verify=False, timeout=10)
        if response.status_code != 200:
            logger.error(f"Failed to get payment9 page: {response.status_code}")
            return False

        # Extract payment9 details from HTML
        payment9_details = extract_payment9_details(response.text)
        if not payment9_details:
            logger.warning("Could not extract payment9 data, skipping direct check")
            return False

        # Always use the fixed URL for Payment9
        fixed_url = "https://habibienterprises.in/order9/payment-status"

        # Make direct request to payment9 status endpoint
        headers = {
            "Content-Type": "application/x-www-form-urlencoded",
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
        }
        post_data = {
            'order_id': payment9_details['order_id'],
            'user_token': payment9_details['user_token']
        }
        status_response = requests.post(
            fixed_url,
            data=post_data,
            headers=headers,
            verify=False,
            timeout=10
        )
        if status_response.status_code == 200:
            status_result = status_response.text.strip()
            logger.info(f"Payment9 status check result: {status_result}")
            if status_result == 'success':
                logger.info("✅ Payment9 status check: SUCCESS")
                return True
            elif status_result == 'FAILURE' or status_result == 'FAILED':
                logger.warning("❌ Payment9 status check: FAILURE")
                return False
            else:
                logger.warning(f"⚠️ Unknown payment9 status: {status_result}")
                return False
        else:
            logger.error(f"Payment9 status check failed: {status_response.status_code}")
            return False
    except Exception as e:
        logger.error(f"Error in payment9 status check: {e}")
        return False

async def check_payment4_status(payment_url: str) -> bool:
    """
    Check payment4 status directly using the status.php endpoint
    Args:
        payment_url: Payment URL to check
    Returns:
        bool: True if payment is successful, False otherwise
    """
    try:

        # First, get the payment page HTML with redirect handling
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.5",
            "Accept-Encoding": "gzip, deflate",
            "Connection": "keep-alive",
            "Upgrade-Insecure-Requests": "1"
        }

        # Follow redirects and get the final page
        response = requests.get(
            payment_url, 
            headers=headers, 
            verify=False, 
            timeout=15,  # Increased timeout for redirects
            allow_redirects=True  # Allow redirects
        )
        logger.debug("Loaded payment4 page for direct status check")
        if response.status_code != 200:
            logger.error(f"Failed to get payment4 page after redirects: {response.status_code}")
            logger.error(f"Final URL: {response.url}")
            return False
        logger.info(f"Successfully loaded payment4 page after redirects. Final URL: {response.url}")

        # Extract payment4 details from HTML
        payment4_details = extract_payment4_details(response.text)
        if not payment4_details:
            logger.warning("Could not extract payment4 details, skipping direct check")
            return False

        # Construct status.php URL (relative to the final URL after redirects)
        from urllib.parse import urljoin
        status_url = urljoin(response.url, 'status.php')
        logger.info(f"Status URL: {status_url}")

        # Make direct request to payment4 status endpoint
        status_headers = {
            "Content-Type": "application/json",
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Referer": response.url  # Add referer from the payment page
        }
        json_data = {"order_id": payment4_details['order_id']}
        status_response = requests.post(
            status_url, 
            json=json_data, 
            headers=status_headers, 
            verify=False, 
            timeout=30
        )
        logger.debug(f"Payment4 status endpoint responded with {status_response.status_code}")
        if status_response.status_code == 200:
            try:
                status_result = status_response.json()
                logger.info(f"Payment4 status check result: {status_result}")
                if status_result.get('status') == 'SUCCESS':
                    logger.info("✅ Payment4 status check: SUCCESS")
                    return True
                elif status_result.get('status') == 'FAILURE':
                    logger.warning("❌ Payment4 status check: FAILURE")
                    return False
                elif status_result.get('status') == 'PENDING':
                    logger.info("⏳ Payment4 status check: PENDING - Payment not completed yet")
                    return False
                else:
                    logger.warning(f"⚠️ Unknown payment4 status: {status_result}")
                    return False
            except Exception as e:
                logger.error(f"Error parsing payment4 JSON response: {e}")
                return False
        else:
            logger.error(f"Payment4 status check failed: {status_response.status_code}")
            logger.error(f"Status response: {status_response.text}")
            return False
    except Exception as e:
        logger.error(f"Error in payment4 status check: {e}")
        return False

# Handle button clicks and API request
@secure_callback("button", require_verification_check=True)
async def button(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    global verify_attempts, pending_admin_approvals, active_order_timers
    query = update.callback_query

    # Helper function to safely answer callback queries

    async def safe_answer_callback(text: str, show_alert: bool = False):
        try:
            await query.answer(text, show_alert=show_alert)
        except Exception as e:
            logger.warning(f"Could not answer callback query: {e}")

            # Fallback: send a new message instead
            try:
                await query.message.reply_text(text)
            except Exception as e2:
                logger.error(f"Could not send fallback message: {e2}")

                # Last resort: try to edit the original message
                try:
                    await query.edit_message_text(text)
                except Exception as e3:
                    logger.error(f"Could not edit message either: {e3}")

    # Run button handler in a separate task to avoid blocking other operations

    async def handle_button_async():
        try:
            await _handle_button_logic(update, context, query, safe_answer_callback)
        except Exception as e:
            logger.error(f"Error in button handler: {e}")
            try:
                await safe_answer_callback("❌ An error occurred. Please try again.", show_alert=True)
            except:
                pass

    # Create task to handle button press without blocking
    asyncio.create_task(handle_button_async())

# Separate function for button logic to enable async handling

async def _handle_button_logic(update: Update, context: ContextTypes.DEFAULT_TYPE, query, safe_answer_callback) -> None:
    global verify_attempts, pending_admin_approvals, active_order_timers, PRICE_CONFIG
    
    # Handle GoLogin cancel callback
    if query.data == 'gologin_cancel':
        await cancel_gologin(update, context)
        return
    
    # Handle verify payment button
    if query.data.startswith('verify_'):

        # Rate limiting for verify payment button
        user_id = query.from_user.id
        current_time = time.time()
        if user_id in verify_button_cooldowns:
            time_since_last_verify = current_time - verify_button_cooldowns[user_id]
            if time_since_last_verify < 15:  # 15 seconds cooldown
                remaining_time = int(15 - time_since_last_verify)
                await safe_answer_callback(f"⏳ Please wait {remaining_time} seconds before trying again.", show_alert=True)
                return
        # Update cooldown
        verify_button_cooldowns[user_id] = current_time
        # Extract order ID
        order_id = query.data.split('_', 1)[1]

        # Track verify attempts
        if order_id not in verify_attempts:
            verify_attempts[order_id] = 0
        verify_attempts[order_id] += 1
        # Get order details
        conn = get_db_connection()
        order = get_order_by_id(conn, order_id)
        return_db_connection(conn)
        if not order:
            await safe_answer_callback("❌ Order not found.", show_alert=True)
            return

        # Check if order belongs to user
        if order['telegram_id'] != query.from_user.id:
            await safe_answer_callback("❌ This order doesn't belong to you.", show_alert=True)
            return
        # Check order status
        if order['order_status'] != 'pending':
            if order['order_status'] == 'cancelled':
                await safe_answer_callback("❌ Order was already canceled.", show_alert=True)
            elif order['order_status'] == 'completed':
                await safe_answer_callback("✅ Order was already completed.", show_alert=True)
            elif order['order_status'] == 'expired':
                await safe_answer_callback("⏰ Order has expired.", show_alert=True)
            return

        # Check if order has expired
        if order['expires_at'] and datetime.fromisoformat(order['expires_at']) < datetime.now():
            await safe_answer_callback("⏰ Order has expired.", show_alert=True)
            return
        await safe_answer_callback("⏳ Verifying payment...", show_alert=True)

        # Show typing indicator
        await context.bot.send_chat_action(chat_id=query.message.chat_id, action="typing")
        # Verify payment
        payment_verified = await verify_payment_logic(order, context)
        if payment_verified:

            # Stop countdown timer since payment is verified
            stop_countdown_timer(order_id)

            # Reset verify attempts on success
            if order_id in verify_attempts:
                del verify_attempts[order_id]

            # DELETE QR MESSAGE INSTANTLY FIRST
            try:
                await query.message.delete()
                logger.info(f"⚡ INSTANT: QR message deleted immediately after verification for order {order_id}")
            except Exception as e:
                logger.warning(f"Could not delete QR message: {e}")

            # Generate TOKEN  (you can implement your own logic)
            license_keys = json.dumps([f"LICENSE_{order_id}_{i}" for i in range(order['selected_licenses'])])

            # Mark order as completed
            conn = get_db_connection()
            if verify_payment(conn, order_id, license_keys):

                # Add message to queue for bot-to-bot communication
                message_text = f"/create {order['telegram_id']} {order['selected_licenses']}"
                add_message_to_queue(conn, order_id, order['telegram_id'], order['amount'], 
                                   order['selected_licenses'], license_keys, "@LicenseProviderBot", message_text)
                
                # Award cashback points or instant discount
                cashback_result = award_cashback_points(conn, order['telegram_id'], order['selected_licenses'], order_id)
                return_db_connection(conn)
                
                # Build success message with cashback info (NO DUPLICATES)
                success_message = (
                    f"✅ Payment Successful! 🎉\n\n"
f"🪙 TOKEN: {order['selected_licenses']} TOKEN\n"
                    f"💵 Amount: ₹{order['amount']}\n"
                    f"🧾 Order ID: {order_id}\n"
                )
                
                # Add cashback/discount information ONLY ONCE
                if cashback_result['instant_discount'] > 0:
                    success_message += f"\n🎁 {cashback_result['message']}"
                elif cashback_result['points'] > 0:
                    # Get updated user points
                    conn = get_db_connection()
                    user_points_data = get_user_points(conn, order['telegram_id'])
                    return_db_connection(conn)
                    
                    if user_points_data:
                        total_points = user_points_data['total_points']
                        success_message += f"\n🌟 {cashback_result['message']}\n"
                        success_message += f"💰 Total Points: {total_points}/100"
                        
                        if total_points >= 100:
                            success_message += f"\n🎊 Use your points for ₹{total_points} OFF next time!"
                        else:
                            points_needed = 100 - total_points
                            success_message += f"\n🎯 {points_needed} points to unlock cashback!"
                
                success_message += "\n\nThank you! ❤️"
                
                # Send success message (QR already deleted above)
                await query.message.reply_text(success_message)
            else:
                return_db_connection(conn)
                await safe_answer_callback("❌ Failed to update order status.", show_alert=True)
        else:

            # Check if this is the 2nd attempt (after internal retries)
            attempt_count = verify_attempts.get(order_id, 0)
            if attempt_count >= 2:

                # Suggest admin approval after second failed attempt (after internal retries)
                suggestion_message = (
                    f"❌ **Payment verification failed**\n\n"
                    f"📠 Automatic verification isn't working.\n\n"
                    f"🧑‍💼 **Try admin approval instead:**\n"
                    f"📸 Send payment screenshot for manual verification\n\n"
                    f"⬇️ Click the button below to proceed"
                )

                # Create keyboard with admin approval highlighted
                keyboard = [
                    [InlineKeyboardButton("📸 Admin Approval (Screenshot)", callback_data=f'admin_approval_{order_id}')],
                    [InlineKeyboardButton("🔄 Try Verify Again", callback_data=f'verify_{order_id}')],
                    [InlineKeyboardButton("❌ Cancel Order", callback_data=f'cancel_{order_id}')]
                ]
                reply_markup = InlineKeyboardMarkup(keyboard)

                # Send suggestion message
                suggestion_msg = await query.message.reply_text(
                    suggestion_message,
                    reply_markup=reply_markup,
                    parse_mode=ParseMode.MARKDOWN
                )

                # Track suggestion message for cleanup
                if order_id not in order_related_messages:
                    order_related_messages[order_id] = {'suggestion_messages': [], 'other_messages': []}
                order_related_messages[order_id]['suggestion_messages'].append(suggestion_msg.message_id)

                # Schedule auto-deletion after 7 minutes (420 seconds)

                async def delete_suggestion_message():
                    try:
                        await asyncio.sleep(420)  # 7 minutes

                        # Check if order is still pending before deleting
                        conn = get_db_connection()
                        order = get_order_by_id(conn, order_id)
                        return_db_connection(conn)
                        if order and order['order_status'] == 'pending':

                            # Only delete if order is still pending
                            await suggestion_msg.delete()
                            logger.info(f"Auto-deleted suggestion message for order {order_id} after 7 minutes")
                    except Exception as e:
                        logger.error(f"Error in auto-delete for suggestion message: {e}")

                # Create a task for auto-deletion but don't await it
                asyncio.create_task(delete_suggestion_message())
                await safe_answer_callback(f"❌ Verification failed. Try admin approval!", show_alert=True)
            else:

                # Regular failure message for first attempt
                await safe_answer_callback(f"❌ Payment verification failed. Please try again later.", show_alert=True)
    elif query.data.startswith('admin_approval_'):

        # Handle admin approval request
        order_id = query.data.split('_', 2)[2]
        # Get order details
        conn = get_db_connection()
        order = get_order_by_id(conn, order_id)
        return_db_connection(conn)
        if not order:
            await safe_answer_callback("❌ Order not found.", show_alert=True)
            return

        # Check if order belongs to user
        if order['telegram_id'] != query.from_user.id:
            await safe_answer_callback("❌ This order doesn't belong to you.", show_alert=True)
            return
        # Check order status
        if order['order_status'] != 'pending':
            if order['order_status'] == 'cancelled':
                await safe_answer_callback("❌ Order was already canceled.", show_alert=True)
            elif order['order_status'] == 'completed':
                await safe_answer_callback("✅ Order was already completed.", show_alert=True)
            elif order['order_status'] == 'expired':
                await safe_answer_callback("⏰ Order has expired.", show_alert=True)
            return

        # Check if order has expired
        if order['expires_at'] and datetime.fromisoformat(order['expires_at']) < datetime.now():
            await safe_answer_callback("⏰ Order has expired.", show_alert=True)
            return

        # Store approval request
        pending_admin_approvals[order_id] = {
            'user_id': query.from_user.id,
            'order_id': order_id,
            'amount': order['amount'],
            'licenses': order['selected_licenses'],
            'payment_url': order['payment_url'],
            'timestamp': datetime.now()
        }
        await safe_answer_callback("📷 Please send the payment screenshot now.", show_alert=True)

        # Send instruction message
        await query.message.reply_text(
            "🧑‍💼 **Admin Approval Request**\n\n"
            "apne payment app se payment ka screenshot (photo) bhejo.\n\n"
            "The screenshot will be sent to admin for approval.\n\n"
            "⚠️ **Note:** Only send the screenshot, no other messages.",
            parse_mode=ParseMode.MARKDOWN
        )
    elif query.data.startswith('cancel_'):
        order_id = query.data.split('_')[1]
        user_id = query.from_user.id

        # First check if order exists and its status
        conn = get_db_connection()
        order = get_order_by_id(conn, order_id)
        return_db_connection(conn)
        if not order:
            await safe_answer_callback("❌ Order not found!", show_alert=True)
            return

        # Check if order is already canceled
        if order['order_status'] == 'cancelled':

            # Calculate how long ago the order was canceled
            cancelled_time = datetime.fromisoformat(order['cancelled_at'].replace('Z', '+00:00'))
            current_time = datetime.now()
            time_diff = current_time - cancelled_time.replace(tzinfo=None)
            minutes_ago = int(time_diff.total_seconds() / 60)

            # Show alert popup BEFORE deleting the message
            await safe_answer_callback(f"🚨 Order was already canceled {minutes_ago} minutes ago!", show_alert=True)

            # Delete the message that contains the cancel button
            try:
                await query.message.delete()
            except Exception as e:
                logger.warning(f"Could not delete cancel message: {e}")
            return

        # Check if order is already completed
        if order['order_status'] == 'completed':
            await safe_answer_callback("✅ Order was already completed!", show_alert=True)
            return

        # Check if order is expired
        if order['order_status'] == 'expired':
            expired_time = datetime.fromisoformat(order['expires_at'].replace('Z', '+00:00'))
            current_time = datetime.now()
            time_diff = current_time - expired_time.replace(tzinfo=None)
            minutes_ago = int(time_diff.total_seconds() / 60)
            await safe_answer_callback(f"⏰ Order expired {minutes_ago} minutes ago!", show_alert=True)
            return

        # Cancel order in database
        conn = get_db_connection()
        if cancel_order(conn, order_id, user_id):

            # Stop countdown timer since order is cancelled
            stop_countdown_timer(order_id)

            # Clean up verify attempts for this order
            if order_id in verify_attempts:
                del verify_attempts[order_id]

            # Get message IDs to delete
            message_ids = get_order_message_ids(conn, order_id)
            return_db_connection(conn)

            # Show success popup BEFORE deleting messages
            await safe_answer_callback("✅ Order cancelled successfully! You can now create a new order.", show_alert=True)

            # Delete the current message (the one with cancel button)
            try:
                await query.message.delete()
                logger.info(f"Deleted cancel message for order {order_id}")
            except Exception as e:
                logger.warning(f"Could not delete cancel message: {e}")

            # Delete the original payment message if we have its ID
            if message_ids and message_ids.get('payment_message_id'):
                try:
                    await context.bot.delete_message(
                        chat_id=query.message.chat_id,
                        message_id=message_ids['payment_message_id']
                    )
                    logger.info(f"Deleted payment message {message_ids['payment_message_id']} for order {order_id}")
                except Exception as e:
                    logger.warning(f"Could not delete payment message: {e}")

            # Delete the existing order message if we have its ID
            if message_ids and message_ids.get('existing_order_message_id'):
                try:
                    await context.bot.delete_message(
                        chat_id=query.message.chat_id,
                        message_id=message_ids['existing_order_message_id']
                    )
                    logger.info(f"Deleted existing order message {message_ids['existing_order_message_id']} for order {order_id}")
                except Exception as e:
                    logger.warning(f"Could not delete existing order message: {e}")

            # Delete all order-related messages for complete cleanup
            if order_id in order_related_messages:
                order_messages = order_related_messages[order_id]

                # Delete suggestion messages
                for msg_id in order_messages.get('suggestion_messages', []):
                    try:
                        await context.bot.delete_message(
                            chat_id=query.message.chat_id,
                            message_id=msg_id
                        )
                        logger.info(f"Deleted suggestion message {msg_id} for order {order_id}")
                    except Exception as e:
                        logger.warning(f"Could not delete suggestion message {msg_id}: {e}")

                # Delete other order-related messages
                for msg_id in order_messages.get('other_messages', []):
                    try:
                        await context.bot.delete_message(
                            chat_id=query.message.chat_id,
                            message_id=msg_id
                        )
                        logger.info(f"Deleted other message {msg_id} for order {order_id}")
                    except Exception as e:
                        logger.warning(f"Could not delete other message {msg_id}: {e}")

                # Remove order from tracking after cleanup
                del order_related_messages[order_id]
                logger.info(f"Completed message cleanup for order {order_id}")
        else:
            return_db_connection(conn)
            await safe_answer_callback("❌ Failed to cancel order. Order may not exist or already be processed.", show_alert=True)
        return
    elif query.data.startswith('announce_confirm_'):

        # Handle announcement confirmation
        announcement_hash = query.data.split('_', 2)[2]

        # Get the announcement message from context
        announcement_message = context.user_data.get('pending_announcement', '')
        if not announcement_message:
            await safe_answer_callback("❌ Announcement message not found. Please try again.", show_alert=True)
            return
        await safe_answer_callback("📢 Sending announcement to all users...", show_alert=True)

        # Determine target filter stored during preview
        target_filter = context.user_data.get('pending_announcement_filter', 'all')

        # Send the actual announcement
        await send_announcement_to_all_users(context, announcement_message, query.from_user.id, target=target_filter)

        # Clear the stored announcement
        context.user_data.pop('pending_announcement', None)
        context.user_data.pop('pending_announcement_filter', None)

        # Delete the confirmation message
        try:
            await query.message.delete()
        except Exception as e:
            logger.warning(f"Could not delete announcement confirmation message: {e}")
        return
    elif query.data.startswith('approve_'):

        # Handle admin approval
        order_id = query.data.split('_', 1)[1]

        # Check if user is admin
        if query.from_user.id not in ADMIN_IDS:
            await safe_answer_callback("❌ You don't have permission to approve orders.", show_alert=True)
            return
        # Get order details
        conn = get_db_connection()
        order = get_order_by_id(conn, order_id)
        if not order:
            return_db_connection(conn)
            await safe_answer_callback("❌ Order not found.", show_alert=True)
            return
        if order['order_status'] != 'pending':
            return_db_connection(conn)
            await safe_answer_callback("❌ Order is no longer pending.", show_alert=True)
            return

        # Generate TOKEN 
        license_keys = json.dumps([f"LICENSE_{order_id}_{i}" for i in range(order['selected_licenses'])])

        # Mark order as completed
        if verify_payment(conn, order_id, license_keys):

            # Stop countdown timer since payment is approved
            stop_countdown_timer(order_id)

            # Clean up verify attempts for this order
            if order_id in verify_attempts:
                del verify_attempts[order_id]

            # Add message to queue for bot-to-bot communication
            message_text = f"/create {order['telegram_id']} {order['selected_licenses']}"
            add_message_to_queue(conn, order_id, order['telegram_id'], order['amount'], 
                               order['selected_licenses'], license_keys, "@LicenseProviderBot", message_text)
            return_db_connection(conn)

            # Send success message to user FIRST (before deleting other messages)
            try:
                await safe_send_message(
                    context,
                    chat_id=order['telegram_id'],
                    text=f"✅ **Payment Approved!** 😊\n\n"
                         f"🪙 TOKEN: {order['selected_licenses']} TOKEN\n"
                         f"💵 Amount: ₹{order['amount']}\n"
                         f"🧾 Order ID: {order_id}\n\n"
                         f"Thank you for your purchase! ❤️",
                    parse_mode=ParseMode.MARKDOWN
                )
            except Exception as e:
                logger.warning(f"Could not send approval message to user: {e}")

            # Now delete all order-related messages from user's chat for cleanup
            try:

                # Get message IDs from database
                conn2 = get_db_connection()
                message_ids = get_order_message_ids(conn2, order_id)
                return_db_connection(conn2)

                # Delete the original payment message if we have its ID
                if message_ids and message_ids.get('payment_message_id'):
                    try:
                        await context.bot.delete_message(
                            chat_id=order['telegram_id'],
                            message_id=message_ids['payment_message_id']
                        )
                        logger.info(f"Deleted payment message {message_ids['payment_message_id']} for approved order {order_id}")
                    except Exception as e:
                        logger.warning(f"Could not delete payment message for approved order: {e}")

                # Delete the existing order message if we have its ID
                if message_ids and message_ids.get('existing_order_message_id'):
                    try:
                        await context.bot.delete_message(
                            chat_id=order['telegram_id'],
                            message_id=message_ids['existing_order_message_id']
                        )
                        logger.info(f"Deleted existing order message {message_ids['existing_order_message_id']} for approved order {order_id}")
                    except Exception as e:
                        logger.warning(f"Could not delete existing order message for approved order: {e}")

                # Delete all tracked order-related messages
                if order_id in order_related_messages:
                    order_messages = order_related_messages[order_id]

                    # Delete suggestion messages
                    for msg_id in order_messages.get('suggestion_messages', []):
                        try:
                            await context.bot.delete_message(
                                chat_id=order['telegram_id'],
                                message_id=msg_id
                            )
                            logger.info(f"Deleted suggestion message {msg_id} for approved order {order_id}")
                        except Exception as e:
                            logger.warning(f"Could not delete suggestion message {msg_id} for approved order: {e}")

                    # Delete other order-related messages
                    for msg_id in order_messages.get('other_messages', []):
                        try:
                            await context.bot.delete_message(
                                chat_id=order['telegram_id'],
                                message_id=msg_id
                            )
                            logger.info(f"Deleted other message {msg_id} for approved order {order_id}")
                        except Exception as e:
                            logger.warning(f"Could not delete other message {msg_id} for approved order: {e}")

                    # Remove order from tracking after cleanup
                    del order_related_messages[order_id]
                    logger.info(f"Completed message cleanup for approved order {order_id}")
            except Exception as e:
                logger.error(f"Error during message cleanup for approved order {order_id}: {e}")

            # Update admin message
            try:
                await query.edit_message_caption(
                    caption=f"✅ <b>APPROVED</b> ✅\n\n"
                            f"Order ID: <code>{order_id}</code>\n"
                            f"User ID: <code>{order['telegram_id']}</code>\n"
                            f"Amount: ₹{order['amount']}\n"
                            f"TOKEN: {order['selected_licenses']}\n\n"
                            f"Approved by: {query.from_user.first_name}",
                    parse_mode=ParseMode.HTML
                )
            except Exception as e:
                logger.warning(f"Could not update admin message caption: {e}")

            # Remove approval buttons
            try:
                await query.edit_message_reply_markup(reply_markup=None)
            except Exception as e:
                logger.warning(f"Could not remove reply markup: {e}")
            await safe_answer_callback("✅ Order approved successfully!", show_alert=True)
        else:
            return_db_connection(conn)
            await safe_answer_callback("❌ Failed to update order status.", show_alert=True)
    elif query.data.startswith('decline_'):

        # Handle admin decline
        order_id = query.data.split('_', 1)[1]

        # Check if user is admin
        if query.from_user.id not in ADMIN_IDS:
            await safe_answer_callback("❌ You don't have permission to decline orders.", show_alert=True)
            return
        # Get order details
        conn = get_db_connection()
        order = get_order_by_id(conn, order_id)
        if not order:
            return_db_connection(conn)
            await safe_answer_callback("❌ Order not found.", show_alert=True)
            return
        if order['order_status'] != 'pending':
            return_db_connection(conn)
            await safe_answer_callback("❌ Order is no longer pending.", show_alert=True)
            return

        # Mark order as cancelled
        if cancel_order(conn, order_id, order['telegram_id']):

            # Stop countdown timer since order is declined
            stop_countdown_timer(order_id)

            # Clean up verify attempts for this order
            if order_id in verify_attempts:
                del verify_attempts[order_id]
            return_db_connection(conn)

            # Send decline message to user FIRST (before deleting other messages)
            try:
                await safe_send_message(
                    context,
                    chat_id=order['telegram_id'],
                    text=f"❌ <b>Payment Declined</b> ❌\n\n"
                         f"Order ID: <code>{order_id}</code>\n"
                         f"Amount: ₹{order['amount']}\n\n"
                         f"Your payment screenshot was not approved. \n\n"
                         f"If you believe this is an error, please contact support {SUPPORT_CONTACT}",
                    parse_mode=ParseMode.HTML
                )
            except Exception as e:
                logger.warning(f"Could not send decline message to user: {e}")

            # Now delete all order-related messages from user's chat for cleanup
            try:

                # Get message IDs from database
                conn2 = get_db_connection()
                message_ids = get_order_message_ids(conn2, order_id)
                return_db_connection(conn2)

                # Delete the original payment message if we have its ID
                if message_ids and message_ids.get('payment_message_id'):
                    try:
                        await context.bot.delete_message(
                            chat_id=order['telegram_id'],
                            message_id=message_ids['payment_message_id']
                        )
                        logger.info(f"Deleted payment message {message_ids['payment_message_id']} for declined order {order_id}")
                    except Exception as e:
                        logger.warning(f"Could not delete payment message for declined order: {e}")

                # Delete the existing order message if we have its ID
                if message_ids and message_ids.get('existing_order_message_id'):
                    try:
                        await context.bot.delete_message(
                            chat_id=order['telegram_id'],
                            message_id=message_ids['existing_order_message_id']
                        )
                        logger.info(f"Deleted existing order message {message_ids['existing_order_message_id']} for declined order {order_id}")
                    except Exception as e:
                        logger.warning(f"Could not delete existing order message for declined order: {e}")

                # Delete all tracked order-related messages
                if order_id in order_related_messages:
                    order_messages = order_related_messages[order_id]

                    # Delete suggestion messages
                    for msg_id in order_messages.get('suggestion_messages', []):
                        try:
                            await context.bot.delete_message(
                                chat_id=order['telegram_id'],
                                message_id=msg_id
                            )
                            logger.info(f"Deleted suggestion message {msg_id} for declined order {order_id}")
                        except Exception as e:
                            logger.warning(f"Could not delete suggestion message {msg_id} for declined order: {e}")

                    # Delete other order-related messages
                    for msg_id in order_messages.get('other_messages', []):
                        try:
                            await context.bot.delete_message(
                                chat_id=order['telegram_id'],
                                message_id=msg_id
                            )
                            logger.info(f"Deleted other message {msg_id} for declined order {order_id}")
                        except Exception as e:
                            logger.warning(f"Could not delete other message {msg_id} for declined order: {e}")

                    # Remove order from tracking after cleanup
                    del order_related_messages[order_id]
                    logger.info(f"Completed message cleanup for declined order {order_id}")
            except Exception as e:
                logger.error(f"Error during message cleanup for declined order {order_id}: {e}")

            # Update admin message
            try:
                await query.edit_message_caption(
                    caption=f"❌ <b>DECLINED</b> ❌\n\n"
                            f"Order ID: <code>{order_id}</code>\n"
                            f"User ID: <code>{order['telegram_id']}</code>\n"
                            f"Amount: ₹{order['amount']}\n"
                            f"TOKEN: {order['selected_licenses']}\n\n"
                            f"Declined by: {query.from_user.first_name}",
                    parse_mode=ParseMode.HTML
                )
            except Exception as e:
                logger.warning(f"Could not update admin message caption: {e}")

            # Remove approval buttons
            try:
                await query.edit_message_reply_markup(reply_markup=None)
            except Exception as e:
                logger.warning(f"Could not remove reply markup: {e}")
            await safe_answer_callback("❌ Order declined successfully!", show_alert=True)
        else:
            return_db_connection(conn)
            await safe_answer_callback("❌ Failed to update order status.", show_alert=True)
    elif query.data == 'announce_cancel':

        # Handle announcement cancellation
        await safe_answer_callback("❌ Announcement cancelled.", show_alert=True)

        # Delete the confirmation message
        try:
            await query.message.delete()
        except Exception as e:
            logger.warning(f"Could not delete announcement confirmation message: {e}")
        return

    elif query.data.startswith('admin_override_confirm_'):

        # Handle admin override confirmation
        order_id = query.data.split('_', 3)[3]

        # Check if user is admin
        if query.from_user.id not in ADMIN_IDS:
            await safe_answer_callback("❌ You don't have permission to override orders.", show_alert=True)
            return
        try:
            conn = get_db_connection()
            order = get_order_by_id(conn, order_id)
            if not order:
                return_db_connection(conn)
                await safe_answer_callback("❌ Order not found.", show_alert=True)
                return

            # Generate TOKEN 
            license_keys = json.dumps([f"LICENSE_{order_id}_{i}" for i in range(order['selected_licenses'])])

            # Mark order as completed
            if verify_payment(conn, order_id, license_keys):

                # Stop countdown timer since payment is overridden
                stop_countdown_timer(order_id)

                # Clean up verify attempts for this order
                if order_id in verify_attempts:
                    del verify_attempts[order_id]

                # Add message to queue for bot-to-bot communication
                message_text = f"/create {order['telegram_id']} {order['selected_licenses']}"
                add_message_to_queue(conn, order_id, order['telegram_id'], order['amount'], 
                                   order['selected_licenses'], license_keys, "@LicenseProviderBot", message_text)
                return_db_connection(conn)

                # Send success message to user
                try:
                    await safe_send_message(
                    context,
                        chat_id=order['telegram_id'],
                        text=f"✅ **Payment Override Complete!** 🎉\n\n"
                         f"🪙 TOKEN: {order['selected_licenses']} TOKEN\n"
                         f"💰 Amount: ₹{order['amount']}\n"
                         f"🧾 Order ID: {order_id}\n\n"
                         f"Thank you for your purchase! ❤️",
                        parse_mode=ParseMode.MARKDOWN
                )
                except Exception as e:
                    logger.warning(f"Could not send override message to user: {e}")

                # Clean up user's chat messages
                try:

                    # Get message IDs from database
                    conn2 = get_db_connection()
                    message_ids = get_order_message_ids(conn2, order_id)
                    return_db_connection(conn2)

                    # Delete payment message if we have its ID
                    if message_ids and message_ids.get('payment_message_id'):
                        try:
                            await context.bot.delete_message(
                                chat_id=order['telegram_id'],
                                message_id=message_ids['payment_message_id']
                            )
                            logger.info(f"Deleted payment message for overridden order {order_id}")
                        except Exception as e:
                            logger.warning(f"Could not delete payment message: {e}")

                    # Delete existing order message if we have its ID
                    if message_ids and message_ids.get('existing_order_message_id'):
                        try:
                            await context.bot.delete_message(
                                chat_id=order['telegram_id'],
                                message_id=message_ids['existing_order_message_id']
                            )
                            logger.info(f"Deleted existing order message for overridden order {order_id}")
                        except Exception as e:
                            logger.warning(f"Could not delete existing order message: {e}")
                except Exception as e:
                    logger.error(f"Error cleaning up messages for overridden order {order_id}: {e}")

                # Update admin message
                await query.edit_message_text(
                    f"✅ **PAYMENT OVERRIDE COMPLETE** ✅\n\n"
                    f"Order ID: `{order_id}`\n"
                    f"User ID: `{order['telegram_id']}`\n"
                    f"Amount: ₹{order['amount']}\n"
                    f"TOKEN: {order['selected_licenses']}\n\n"
                    f"Override by: {query.from_user.first_name}\n\n"
                    f"⚠️ This order was force completed without payment verification.",
                    parse_mode=ParseMode.MARKDOWN
                )
                await safe_answer_callback("✅ Payment override completed successfully!", show_alert=True)
                logger.info(f"Admin {query.from_user.id} overrode payment for order {order_id}")
            else:
                return_db_connection(conn)
                await safe_answer_callback("❌ Failed to override payment.", show_alert=True)
        except Exception as e:
            logger.error(f"Error in payment override confirmation: {e}")
            await safe_answer_callback(f"❌ Error processing override: {str(e)[:50]}", show_alert=True)
        return
    elif query.data == 'admin_refresh_pending':
        if query.from_user.id not in ADMIN_IDS:
            await safe_answer_callback("❌ You don't have permission to use this action.", show_alert=True)
            return
        text, reply_markup = _build_pending_orders_view()
        await query.message.edit_text(text, reply_markup=reply_markup, parse_mode=ParseMode.MARKDOWN)
        await safe_answer_callback("✅ Pending list refreshed.", show_alert=False)
        return
    elif query.data == 'admin_show_pending':
        if query.from_user.id not in ADMIN_IDS:
            await safe_answer_callback("❌ You don't have permission to use this action.", show_alert=True)
            return
        text, reply_markup = _build_pending_orders_view()
        await query.message.edit_text(text, reply_markup=reply_markup, parse_mode=ParseMode.MARKDOWN)
        await safe_answer_callback("✅ Pending list opened.", show_alert=False)
        return
    elif query.data.startswith('admin_orders_'):
        if query.from_user.id not in ADMIN_IDS:
            await safe_answer_callback("❌ You don't have permission to use this action.", show_alert=True)
            return
        payload = query.data.replace('admin_orders_', '', 1)
        if payload.startswith('today'):
            filter_type = "today"
            filter_value = None
        elif payload.startswith('user_'):
            filter_type = "user"
            try:
                filter_value = int(payload.replace('user_', '', 1))
            except ValueError:
                await safe_answer_callback("❌ Invalid user filter.", show_alert=True)
                return
        elif payload.startswith('recent'):
            filter_type = "recent"
            filter_value = None
        else:
            filter_type = "recent"
            filter_value = None
        text, reply_markup = _build_admin_orders_view(filter_type, filter_value)
        await query.message.edit_text(text, reply_markup=reply_markup, parse_mode=ParseMode.MARKDOWN)
        await safe_answer_callback("✅ Orders refreshed.", show_alert=False)
        return
    elif query.data.startswith('admin_verify_'):
        if query.from_user.id not in ADMIN_IDS:
            await safe_answer_callback("❌ You don't have permission to verify orders.", show_alert=True)
            return
        order_id = query.data.split('_', 2)[2]
        conn = get_db_connection()
        order = get_order_by_id(conn, order_id)
        if not order:
            return_db_connection(conn)
            await safe_answer_callback("❌ Order not found.", show_alert=True)
            return
        if order['order_status'] != 'pending':
            return_db_connection(conn)
            await safe_answer_callback("❌ Order is no longer pending.", show_alert=True)
            return

        license_keys = json.dumps([f"LICENSE_{order_id}_{i}" for i in range(order['selected_licenses'])])
        if verify_payment(conn, order_id, license_keys):
            stop_countdown_timer(order_id)
            if order_id in verify_attempts:
                del verify_attempts[order_id]
            message_text = f"/create {order['telegram_id']} {order['selected_licenses']}"
            add_message_to_queue(conn, order_id, order['telegram_id'], order['amount'],
                                 order['selected_licenses'], license_keys, "@LicenseProviderBot", message_text)
            return_db_connection(conn)
            try:
                await safe_send_message(
                    context,
                    chat_id=order['telegram_id'],
                    text=(
                        f"✅ **Payment Approved!**\n\n"
                        f"🪙 TOKEN: {order['selected_licenses']} TOKEN\n"
                        f"💵 Amount: ₹{order['amount']}\n"
                        f"🧾 Order ID: {order_id}\n\n"
                        f"Thank you for your purchase! ❤️"
                    ),
                    parse_mode=ParseMode.MARKDOWN,
                )
            except Exception as e:
                logger.warning(f"Could not send admin verification message to user: {e}")
            try:
                await query.message.edit_text(
                    f"✅ **VERIFIED**\n\nOrder ID: `{order_id}`\nUser ID: `{order['telegram_id']}`\nAmount: ₹{order['amount']}",
                    parse_mode=ParseMode.MARKDOWN,
                )
            except Exception:
                pass
            await safe_answer_callback("✅ Order verified successfully.", show_alert=True)
        else:
            return_db_connection(conn)
            await safe_answer_callback("❌ Failed to verify payment.", show_alert=True)
        return
    elif query.data.startswith('admin_cancel_'):
        if query.from_user.id not in ADMIN_IDS:
            await safe_answer_callback("❌ You don't have permission to cancel orders.", show_alert=True)
            return
        order_id = query.data.split('_', 2)[2]
        conn = get_db_connection()
        order = get_order_by_id(conn, order_id)
        if not order:
            return_db_connection(conn)
            await safe_answer_callback("❌ Order not found.", show_alert=True)
            return
        if order['order_status'] == 'cancelled':
            return_db_connection(conn)
            await safe_answer_callback("✅ Order is already cancelled.", show_alert=True)
            return
        if order['order_status'] == 'completed':
            return_db_connection(conn)
            await safe_answer_callback("✅ Order is already completed.", show_alert=True)
            return
        if cancel_order(conn, order_id, order['telegram_id']):
            stop_countdown_timer(order_id)
            if order_id in verify_attempts:
                del verify_attempts[order_id]
            message_ids = get_order_message_ids(conn, order_id)
            return_db_connection(conn)
            try:
                await safe_send_message(
                    context,
                    chat_id=order['telegram_id'],
                    text=(
                        f"❌ **Order Cancelled**\n\n"
                        f"Order ID: `{order_id}`\n"
                        f"Amount: ₹{order['amount']}\n\n"
                        f"If this was a mistake, create a new order."
                    ),
                    parse_mode=ParseMode.MARKDOWN,
                )
            except Exception as e:
                logger.warning(f"Could not send admin cancellation message to user: {e}")
            try:
                if message_ids and message_ids.get('payment_message_id'):
                    await context.bot.delete_message(chat_id=order['telegram_id'], message_id=message_ids['payment_message_id'])
                if message_ids and message_ids.get('existing_order_message_id'):
                    await context.bot.delete_message(chat_id=order['telegram_id'], message_id=message_ids['existing_order_message_id'])
            except Exception as e:
                logger.warning(f"Could not delete order messages for admin cancel {order_id}: {e}")
            try:
                await query.message.edit_text(
                    f"❌ **CANCELLED**\n\nOrder ID: `{order_id}`\nUser ID: `{order['telegram_id']}`\nAmount: ₹{order['amount']}",
                    parse_mode=ParseMode.MARKDOWN,
                )
            except Exception:
                pass
            await safe_answer_callback("✅ Order cancelled successfully.", show_alert=True)
        else:
            return_db_connection(conn)
            await safe_answer_callback("❌ Failed to cancel order.", show_alert=True)
        return
    elif query.data.startswith('admin_user_refresh_') or query.data.startswith('admin_user_info_') or query.data.startswith('admin_user_'):
        if query.from_user.id not in ADMIN_IDS:
            await safe_answer_callback("❌ You don't have permission to view user info.", show_alert=True)
            return
        if query.data.startswith('admin_user_refresh_'):
            user_id = int(query.data.replace('admin_user_refresh_', ''))
        elif query.data.startswith('admin_user_info_'):
            user_id = int(query.data.replace('admin_user_info_', ''))
        else:
            user_id = int(query.data.replace('admin_user_', ''))
        await _ensure_admin_user_identity(context, user_id)
        text, reply_markup = _build_admin_user_info_view(user_id)
        try:
            await query.message.reply_text(text, reply_markup=reply_markup, parse_mode=ParseMode.HTML)
        except Exception:
            await query.message.edit_text(text, reply_markup=reply_markup, parse_mode=ParseMode.HTML)
        await safe_answer_callback("✅ User info loaded.", show_alert=False)
        return
    elif query.data.startswith('admin_orders_user_'):
        if query.from_user.id not in ADMIN_IDS:
            await safe_answer_callback("❌ You don't have permission to view orders.", show_alert=True)
            return
        user_id = int(query.data.replace('admin_orders_user_', ''))
        await _ensure_admin_user_identity(context, user_id)
        text, reply_markup = _build_admin_user_info_view(user_id)
        await query.message.reply_text(text, reply_markup=reply_markup, parse_mode=ParseMode.HTML)
        await safe_answer_callback("✅ Use /user command opened.", show_alert=False)
        return
    elif query.data.startswith('admin_order_refresh_'):
        if query.from_user.id not in ADMIN_IDS:
            await safe_answer_callback("❌ You don't have permission to refresh this order.", show_alert=True)
            return
        order_id = query.data.replace('admin_order_refresh_', '')
        await query.message.reply_text(f"🔄 Refresh requested for order `{order_id}`. Use `/order {order_id}` for the latest details.", parse_mode=ParseMode.MARKDOWN)
        await safe_answer_callback("✅ Order refresh sent.", show_alert=False)
        return
    elif query.data == 'config_reset_confirm':

        # Handle configuration reset confirmation

        # Check if user is admin
        if query.from_user.id not in ADMIN_IDS:
            await safe_answer_callback("❌ You don't have permission to reset configuration.", show_alert=True)
            return
        await safe_answer_callback(" Resetting configuration...", show_alert=True)
        try:

            # Reset to default configuration (preserve admin list)
            PRICE_CONFIG = {
                'per_key_price': 99,  # Default price per license key
                'custom_packages': {
                    # NOTE: Minimum visible package is 5 tokens; smaller packages are disabled
                    5: {'price': 495, 'display_name': '5 TOKEN'},
                    10: {'price': 990, 'display_name': '10+2 TOKEN'},
                    15: {'price': 1485, 'display_name': '15+3 TOKEN'},
                    25: {'price': 2475, 'display_name': '25+5 TOKEN'},
                    40: {'price': 3960, 'display_name': '40+8 TOKEN'},
                    60: {'price': 5940, 'display_name': '60+12 TOKEN'},
                    80: {'price': 7920, 'display_name': '80+16 TOKEN'},
                },
                'show_per_key_price': True,  # Whether to show "Price per key" message
                'currency_symbol': '₹',  # Currency symbol
                'last_updated': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                'updated_by': query.from_user.first_name
            }

            # Rebuild ultra-fast start cache after reset
            try:
                ultra_cache._build_ultra_cache()
            except Exception as cache_err:
                logger.warning(f"Failed to rebuild ultra cache after config reset: {cache_err}")

            # Update message to show success
            await query.edit_message_text(
                "✅ **CONFIGURATION RESET COMPLETE** ✅\n\n"
                "All configuration has been reset to default values:\n"
                "• Price per token: ₹99\n"
                "• Currency symbol: ₹\n"
                "• Package prices: Default calculation\n"
                "• Show price per token: Yes\n\n"
                "✅ **Admin list was preserved**\n\n"
                f"**Reset by:** {query.from_user.first_name}\n"
                f"**Reset time:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
                parse_mode=ParseMode.MARKDOWN
            )
            logger.info(f"Admin {query.from_user.id} ({query.from_user.first_name}) reset bot configuration")
        except Exception as e:
            logger.error(f"Error resetting configuration: {e}")
            await query.edit_message_text(
                f"❌ **Error resetting configuration**\n\n"
                f"An error occurred while resetting configuration.\n"
                f"Error: {str(e)}",
                parse_mode=ParseMode.MARKDOWN
            )
        return
    elif query.data == 'config_reset_cancel':

        # Handle configuration reset cancellation
        await safe_answer_callback("✅ Configuration reset cancelled.", show_alert=True)
        await query.edit_message_text(
            "✅ **Configuration Reset Cancelled**\n\n"
            "No configuration changes were made. All settings remain intact.",
            parse_mode=ParseMode.MARKDOWN
        )
        return
    elif query.data == 'admin_override_cancel':

        # Handle admin override cancellation
        await safe_answer_callback("❌ Payment override cancelled.", show_alert=True)
        await query.edit_message_text(
            "❌ **Payment Override Cancelled**\n\n"
            "No changes were made to the order.",
            parse_mode=ParseMode.MARKDOWN
        )
        return
    elif query.data.startswith('cashback_toggle_'):
        # Cashback toggle callbacks are handled by dedicated handler
        # This should not be reached due to pattern-based handler registration
        logger.info(f"Cashback toggle callback received in main button handler: {query.data}")
        return
    else:
        # Check if callback data is numeric (license selection)
        if query.data.isdigit():
            # Handle license selection
            selected = int(query.data)

            # Enforce allowed token packages (no 1-token orders, only configured packages)
            if selected not in PRICE_CONFIG['custom_packages'] or selected < 5:
                await safe_answer_callback("❌ Invalid token selection. Please choose from available options.", show_alert=True)
                return

            user_id = query.from_user.id
            pricing_status = await ensure_user_pricing_status(user_id)
            if not pricing_status:
                await safe_answer_callback("❌ Could not confirm your pricing. Please send /start and try again.", show_alert=True)
                return

            price_per_key = int(pricing_status.get('price_per_key') or 99)
            user_price_config = build_user_price_config(price_per_key)

            # Calculate total from the user's daily /isnew pricing status
            if selected in user_price_config['custom_packages']:
                total = user_price_config['custom_packages'][selected]['price']
            else:
                # Fallback to per-key pricing
                total = selected * user_price_config['per_key_price']
            
            # Check for cashback discount eligibility
            discount_applied = False
            discount_amount = 0
            original_total = total
        
            # Discount will be applied later after generating order_id and reserving points
            current_time = time.time()

            # User flood control - prevent multiple simultaneous order creations
            if user_id in user_order_processing:
                user_data = user_order_processing[user_id]

                # If user is currently processing an order
                if user_data['processing']:
                    time_since_last = current_time - user_data['last_request']
                    if time_since_last < 10:  # Block for 10 seconds
                        remaining_time = int(10 - time_since_last)
                        await safe_answer_callback(f"⏳ Order creation in progress! Please wait {remaining_time} seconds.", show_alert=True)
                        return
                    else:

                        # Reset if enough time has passed
                        user_order_processing[user_id]['processing'] = False
                else:

                    # Check if user made a request recently (prevent button spam)
                    time_since_last = current_time - user_data['last_request']
                    if time_since_last < 2:  # Block rapid button presses for 2 seconds
                        remaining_time = int(2 - time_since_last)
                        await safe_answer_callback(f"⏳ Please wait {remaining_time} seconds before selecting again.", show_alert=True)
                        return

            # Mark user as processing an order
            user_order_processing[user_id] = {
                'processing': True,
                'last_request': current_time
            }

            # Check if user has pending order
            conn = get_db_connection()
            if not check_user_can_order(conn, user_id):
                pending_order = get_user_pending_order(conn, user_id)
                return_db_connection(conn)
                if pending_order:

                    # Send NEW message instead of editing the previous one
                    keyboard = [
                        [InlineKeyboardButton("✅ Verify Payment", callback_data=f"verify_{pending_order['order_id']}")],
                        [InlineKeyboardButton("🧑‍💼 Admin Approval (Screenshot)", callback_data=f"admin_approval_{pending_order['order_id']}")],
                        [InlineKeyboardButton("❌ Cancel Order", callback_data=f"cancel_{pending_order['order_id']}")]
                    ]
                    reply_markup = InlineKeyboardMarkup(keyboard)

                    # Send new message instead of editing
                    sent_message = await query.message.reply_text(
                        f'⚠️ Pending Order pehle se hi latka hua hai!\n\n'
                        f' Order Details:\n'
                        f"• Order ID: {pending_order['order_id']}\n"
                        f"• TOKEN: {pending_order['selected_licenses']}\n"
                        f"• Amount: ₹{pending_order['amount']}\n"
                        f"• Created: {pending_order['created_at']}\n\n"
                        f' complete/cancel this order pehle, warna system bolega –\n'
                        f'“Ek time pe do deals nahi chalte bhai!” \n'
                        f'Chalo ab decide karlo jaldi! ⏳',
                        reply_markup=reply_markup
                    )

                    # Store the message ID in database
                    conn2 = get_db_connection()
                    update_existing_order_message_id(conn2, pending_order["order_id"], sent_message.message_id)
                    return_db_connection(conn2)
                    return
            # Enforce selling policy for new users (if disabled)
            try:
                cursor = conn.cursor()
                cursor.execute("""
                    SELECT setting_value FROM system_settings
                    WHERE setting_key = 'selling_new_users_enabled'
                """)
                row = cursor.fetchone()
                selling_new_enabled = True if (not row or str(row[0]).lower() == 'true') else False

                if not selling_new_enabled:
                    # If selling to new users is disabled, allow only users who have ever purchased
                    if not has_ever_purchased(conn, user_id):
                        # Reset processing state
                        user_order_processing[user_id]['processing'] = False
                        user_order_processing[user_id]['last_request'] = current_time
                        return_db_connection(conn)
                        await query.message.reply_text(
                            "⛔ Sales are currently disabled for new users.\n\n"
                            "If you need help or special access, please contact support.")
                        return
            except Exception as e:
                # On any error, default to allowing purchase but log
                logger.warning(f"Selling-new-users enforcement check failed: {e}")
            finally:
                try:
                    return_db_connection(conn)
                except Exception:
                    pass

            # Generate random order ID and customer mobile
            order_id = generate_random_id()
            customer_mobile = generate_random_mobile()

            # Apply cashback discount (threshold 120) now that we have order_id
            points_to_redeem = 0
            try:
                conn = get_db_connection()
                discount_check = check_and_apply_discount(conn, user_id)
                if discount_check['can_apply']:
                    points_to_redeem = discount_check['points_to_redeem']
                    # Apply up to total-1 so payable is at least ₹1
                    discount_amount = min(discount_check['discount'], max(0, total - 1))
                    # Redeem ALL points and log against this order
                    redemption_result = redeem_points_for_discount(conn, user_id, order_id, discount_amount)
                    if redemption_result['success']:
                        discount_applied = True
                        total = total - discount_amount

                        # Check if cashback system is currently enabled for NEW earnings.
                        # Even when disabled, we still apply existing balances, but
                        # user-facing alert should be silent when cashback is OFF.
                        cashback_enabled_flag = get_setting(conn, 'cashback_enabled', 'true') if 'get_setting' in globals() else 'true'
                        cashback_enabled = str(cashback_enabled_flag).lower() == 'true'

                        if cashback_enabled:
                            # System ON: inform user about cashback discount
                            await query.answer(
                                f"🎊 CASHBACK APPLIED! ₹{discount_amount} discount unlocked!",
                                show_alert=True
                            )
                        # Always notify admins about redemption
                        try:
                            await notify_admin_discount_applied(
                                context,
                                user_id,
                                discount_amount,
                                discount_amount,
                                order_id,
                                ADMIN_IDS
                            )
                        except Exception as e:
                            logger.warning(f"Admin notify failed: {e}")
                    else:
                        discount_applied = False
                        discount_amount = 0
                return_db_connection(conn)
            except Exception as e:
                try:
                    return_db_connection(conn)
                except:
                    pass
                logger.error(f"Error applying cashback: {e}")
                discount_applied = False
                discount_amount = 0
                points_to_redeem = 0

            # API request data for create-order
            api_url = "https://habibienterprises.in/api/create-order"
            data = {
                "customer_mobile": str(user_id),
                "user_token": USER_TOKEN,
                "amount": str(total),
                "order_id": str(order_id),
                "redirect_url": "https://example.com/redirect",
                "remark1": "testremark",
                "remark2": "testremark2",
            }
            headers = {
                "Content-Type": "application/x-www-form-urlencoded",
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
            }

            # Make the API request with retry mechanism
            try:
                # 15 retries with 0.5s intervals for reliability without overwhelming API
                response = await api_request_with_retry(
                    url=api_url,
                    method="POST",
                    data=data,
                    headers=headers,
                    max_retries=15,
                    retry_interval=0.5
                )
            
                if response is None:
                    await safe_answer_callback(
                        "❌ Unable to reach payment server after multiple attempts. Please try again in a few moments.",
                        show_alert=True
                    )
                    return
            
                # Check response status first (accept both 200 and 201)
                if response.status_code not in [200, 201]:
                    logger.error(f"API returned status {response.status_code}: {response.text[:200]}")
                    await safe_answer_callback(f'❌ Failed to place order. Error: {response.status_code}', show_alert=True)
                    return
            
                # Try to parse JSON response
                try:
                    # Check if response has content
                    if not response.text.strip():
                        logger.error(f"API returned empty response with status {response.status_code}")
                        await safe_answer_callback('❌ API returned empty response. Please try again.', show_alert=True)
                        return
                
                    # Check if response looks like JSON
                    response_text = response.text.strip()
                    if not (response_text.startswith('{') or response_text.startswith('[')):
                        logger.error(f"API returned non-JSON response: {response_text[:200]}")
                        await safe_answer_callback('❌ API returned invalid response format. Please try again.', show_alert=True)
                        return
                
                    json_response = response.json()
                    logger.info(f"Order API response: {json_response}")
                    if json_response.get("status"):
                        payment_url = json_response["result"]["payment_url"]

                        # Extract UPI ID from payment page - use persistent session for faster connection
                        payment_page_response = http_session.get(payment_url, verify=False)
                        upi_id = None
                        if payment_page_response.status_code == 200:
                            upi_id = extract_upi_id_from_page(payment_page_response.text)

                        # Extract QR code from payment page
                        qr_code_image = extract_qr_code_from_page(payment_page_response.text)

                        # Store order in database
                        conn = get_db_connection()
                        if not insert_order(conn, user_id, order_id, selected, total, payment_url, upi_id):
                            return_db_connection(conn)
                            await query.edit_message_text(f'Failed to store order in database. Please try again.')
                            return

                        # Save cashback info on order if applied
                        if discount_applied:
                            try:
                                set_order_cashback_info(conn, order_id, discount_amount, points_to_redeem)
                            except Exception as e:
                                logger.warning(f"Could not set cashback info on order {order_id}: {e}")

                        # Check if this user has ever completed a purchase before
                        is_first_time_user = False
                        try:
                            is_first_time_user = not has_ever_purchased(conn, user_id)
                        except Exception as e:
                            logger.warning(f"Error checking has_ever_purchased for user {user_id}: {e}")

                        # Create custom payment image using the extracted QR code
                        try:
                            if qr_code_image:
                                payment_image = create_custom_payment_image(
                                    qr_code_image, 
                                    str(total),
                                    order_id,
                                    upi_id=upi_id
                                )

                                # Create keyboard with only verify payment and cancel buttons
                                keyboard = [
                                    [InlineKeyboardButton("✅ Verify Payment", callback_data=f'verify_{order_id}')],
                                    [InlineKeyboardButton("❌ Cancel Order", callback_data=f'cancel_{order_id}')]
                                ]
                                reply_markup = InlineKeyboardMarkup(keyboard)

                                # Send payment image with caption
                                caption = (
                                    f" <b>Order Created Successfully!</b> \n\n"
                                )
                            
                                # Add discount information if applied
                                if discount_applied:
                                    caption += (
                                        f" CASHBACK DISCOUNT APPLIED!\n"
                                        f" Original: ₹{original_total}\n"
                                        f" Discount: -₹{discount_amount}\n"
                                        f" Final Amount: ₹{total}\n\n"
                                    )
                                else:
                                    caption += f" <b>Amount:</b> ₹{total}\n"
                            
                                caption += (
                                    f" <b>TOKEN:</b> {selected} TOKEN\n"
                                    f" <b>Order ID:</b> <code>{order_id}</code>\n"
                                    f" <b>Mobile:</b> <code>{str(user_id)}</code>\n\n"
                                    f"Scan QR code to pay 📱\n"
                                    f"Order expires in 5 minutes ⏰\n\n"
                                    f" <b>Need help?</b> Contact: {SUPPORT_CONTACT}"
                                )
                            
                                sent_message = await safe_send_photo(
                                    context,
                                    chat_id=query.message.chat_id,
                                    photo=payment_image,
                                    caption=caption,
                                    reply_markup=reply_markup,
                                    parse_mode=ParseMode.HTML
                                )


                                # Store payment message ID
                                update_payment_message_id(conn, order_id, sent_message.message_id)
                                return_db_connection(conn)
                            
                                # Start countdown timer for this order
                                start_countdown_timer(order_id, sent_message.message_id, query.message.chat_id, payment_url, context)
                            
                                # Reset user processing state after successful order creation
                                if user_id in user_order_processing:
                                    user_order_processing[user_id]['processing'] = False
                                    user_order_processing[user_id]['last_request'] = current_time

                                # Notify admins for every QR generation with user type flag
                                await notify_admin_qr_generated(
                                    context=context,
                                    user_id=user_id,
                                    order_id=order_id,
                                    amount=total,
                                    selected_licenses=selected,
                                    payment_url=payment_url,
                                    is_first_time_user=is_first_time_user,
                                )

                            else:
                                # No QR image - raise exception to use fallback
                                raise Exception("No QR code image available")
                            
                        except Exception as e:
                            logger.error(f"Error creating payment image: {e}")

                            # Fallback: send payment URL as text
                            keyboard = [
                                [InlineKeyboardButton("✅ Verify Payment", callback_data=f'verify_{order_id}')],
                                [InlineKeyboardButton("❌ Cancel Order", callback_data=f'cancel_{order_id}')]
                            ]
                            reply_markup = InlineKeyboardMarkup(keyboard)
                        
                            caption = (
                                f" <b>Order Created Successfully!</b> \n\n"
                            )
                        
                            # Add discount information if applied
                            if discount_applied:
                                caption += (
                                    f"🎊 <b>CASHBACK DISCOUNT APPLIED!</b>\n"
                                    f"💰 Original: ₹{original_total}\n"
                                    f"🎁 Discount: -₹{discount_amount}\n"
                                    f"✨ Final Amount: ₹{total}\n\n"
                                )
                            else:
                                caption += f" <b>Amount:</b> ₹{total}\n"
                        
                            caption += (
                                f" <b>TOKEN:</b> {selected} TOKEN\n"
                                f"🧾 <b>Order ID:</b> <code>{order_id}</code>\n"
                                f"☎️ <b>Mobile:</b> <code>{str(user_id)}</code>\n\n"
                                f"🔗 Payment Link: {payment_url}\n\n"
                                
                                f"Order expires in 5 minutes ⏰\n\n"
                                f" <b>Need help?</b> Contact: {SUPPORT_CONTACT}"
                            )
                        
                            sent_message = await safe_send_message(
                                context,
                                chat_id=query.message.chat_id,
                                text=caption,
                                reply_markup=reply_markup,
                                parse_mode=ParseMode.HTML
                            )


                            # Store payment message ID
                            update_payment_message_id(conn, order_id, sent_message.message_id)
                            return_db_connection(conn)
                        
                            # Start countdown timer for fallback too
                            start_countdown_timer(order_id, sent_message.message_id, query.message.chat_id, payment_url, context)
                        
                            # Reset user processing state
                            if user_id in user_order_processing:
                                user_order_processing[user_id]['processing'] = False
                                user_order_processing[user_id]['last_request'] = current_time

                            # Notify admins for every QR generation (fallback flow) with user type flag
                            await notify_admin_qr_generated(
                                context=context,
                                user_id=user_id,
                                order_id=order_id,
                                amount=total,
                                selected_licenses=selected,
                                payment_url=payment_url,
                                is_first_time_user=is_first_time_user,
                            )

                    else:

                        # Reset user processing state on failure
                        if user_id in user_order_processing:
                            user_order_processing[user_id]['processing'] = False
                        await query.edit_message_text(f'You selected {selected} token(s) for ₹{total}! Order creation failed: {json_response.get("message", "Unknown error")}')
                except Exception as e:
                    logger.error(f"❌ Error in order creation process: {e}")
                    logger.error(f"Response status: {response.status_code}, Content-Type: {response.headers.get('content-type', 'unknown')}")
                    logger.error(f"Raw response (first 500 chars): {response.text[:500]}")

                    # Reset user processing state on error
                    if user_id in user_order_processing:
                        user_order_processing[user_id]['processing'] = False
                
                    # Provide more specific error message
                    if "Expecting value" in str(e):
                        await query.edit_message_text(f'You selected {selected} token(s) for ₹{total}! API returned non-JSON response. Please try again or contact support.')
                    else:
                        await query.edit_message_text(f'You selected {selected} token(s) for ₹{total}! Order creation failed: {str(e)[:100]}')
            except Exception as e:
                logger.error(f"❌ Error in API request: {e}")

                # Reset user processing state on error
                if user_id in user_order_processing:
                    user_order_processing[user_id]['processing'] = False
                await query.edit_message_text(f'You selected {selected} token(s) for ₹{total}! Network error occurred. Please try again.')
        else:
            # Handle non-numeric callback data
            logger.warning(f"Unhandled callback data: {query.data}")
            await safe_answer_callback("❌ Unknown button action. Please try again.", show_alert=True)

async def handle_user_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle regular text messages and support chat forwarding."""
    user_id = update.message.from_user.id
    message_text = update.message.text

    # ==========================================

    # PRIORITY 2: ADMIN COMMAND HANDLING (ReplyKeyboard)

    # ==========================================
    
    # Check if message is an admin command from ReplyKeyboard (admin users only)
    if user_id in ADMIN_IDS and message_text and message_text.startswith(('📈 ', '⏳ ', '📋 ', '👤 ', '📦 ', '📊 ', '📤 ', '🏆 ', '📢 ', '💬 ', '🔧 ', '💰 ', '💵 ', '🤖 ', '🔒 ')):
        # Extract the visible label from the keyboard and map it to the internal command.
        raw_label = message_text.split(' ', 1)[1] if ' ' in message_text else message_text[2:]
        command = ADMIN_KEYBOARD_COMMANDS.get(raw_label.strip().lower(), raw_label.strip().lower().replace(' ', ''))

        # Route to appropriate command handler based on the command
        try:
            if command == 'announce':
                await announce(update, context)
            elif command == 'sales':
                await sales_stats(update, context)
            elif command == 'today':
                await today_stats(update, context)
            elif command == 'pending':
                await pending_orders(update, context)
            elif command == 'orders':
                await orders_command(update, context)
            elif command == 'export':
                await export_orders(update, context)
            elif command == 'topbuyers':
                await admin_top_buyers_command(update, context)
            elif command == 'user':
                await admin_user_lookup(update, context)
            elif command == 'order':
                await admin_order_lookup(update, context)
            elif command == 'chat':
                await admin_chat(update, context)
            elif command == 'config':
                await admin_config(update, context)
            elif command == 'security':
                await security_status(update, context)
            elif command == 'cashback':
                context.args = ['cashback']
                await admin_config(update, context)
            elif command == 'revenuestatus':
                await revenue_status_command(update, context)
            elif command == 'autoverifystatus':
                await admin_auto_verify_status_command(update, context)
            else:
                await update.message.reply_text(f"❌ Unknown admin command: {command}")
        except Exception as e:
            logger.error(f"Error executing admin command {command}: {e}")
            await update.message.reply_text(f"❌ Error executing command {command}: {str(e)[:100]}")
        return

    # ==========================================

    # PRIORITY 3: GOLOGIN CONVERSATION FLOW

    # ==========================================
    
    # Check if user is in GoLogin conversation flow
    gologin_state = context.user_data.get('gologin_state')
    
    if gologin_state == GOLOGIN_TOKEN_INPUT:
        # User is entering GoLogin Bearer token
        logger.info(f"🌐 GoLogin state = GOLOGIN_TOKEN_INPUT")
        await gologin_token_input(update, context)
        return
    elif gologin_state == GOLOGIN_COUNT_INPUT:
        # User is entering profile count
        logger.info(f"🌐 GoLogin state = GOLOGIN_COUNT_INPUT")
        await gologin_count_input(update, context)
        return

    # ==========================================

    # ==========================================
    # PRIORITY 3.4: ADMIN REPLY-TO-SUPPORT (reply to forwarded user message)
    # ==========================================

    # If an admin replies to a message that the bot forwarded from a user,
    # route that reply back to the original user.
    if (
        user_id in ADMIN_IDS
        and update.message
        and update.message.reply_to_message
        and message_text
        and not message_text.startswith('/')
    ):
        try:
            key = (user_id, update.message.reply_to_message.message_id)
            target_user_id = support_reply_map.get(key)
            if target_user_id:
                sent = await send_admin_message_to_user(context, target_user_id, message_text, user_id)
                # Notify admin about delivery result
                if sent:
                    await update.message.reply_text(f"✅ Delivered to <code>{target_user_id}</code>", parse_mode=ParseMode.HTML)
                else:
                    await update.message.reply_text(f"❌ Delivery FAILED to <code>{target_user_id}</code>", parse_mode=ParseMode.HTML)
                return
        except Exception as e:
            logger.error(f"Admin reply-to-support routing failed: {e}")

    # PRIORITY 3.5: ADMIN LIVE CHAT MODE (plain messages forwarded to active user)
    if user_id in ADMIN_IDS and user_id in active_admin_chats and message_text and not message_text.startswith('/'):
        try:
            session = active_admin_chats[user_id]
            target_user_id = session.get('active') or (next(iter(session['targets'])) if session['targets'] else None)
            if not target_user_id:
                await update.message.reply_text("ℹ️ You are in chat mode but no active user selected. Use /chat <user_id> or /switchchat <user_id>.")
                return
            sent = await send_admin_message_to_user(context, target_user_id, message_text, user_id)
            # Notify admin about delivery result
            if sent:
                await update.message.reply_text(f"✅ Delivered to <code>{target_user_id}</code>", parse_mode=ParseMode.HTML)
            else:
                await update.message.reply_text(f"❌ Delivery FAILED to <code>{target_user_id}</code>", parse_mode=ParseMode.HTML)
        except Exception as e:
            logger.error(f"Admin live chat forward failed: {e}")
            await update.message.reply_text("❌ Could not forward your message.")
        return

    # PRIORITY 4: QUICK LICENSE SELECTION (ReplyKeyboard)

    # ==========================================
    
    # Check if message is a license selection from ReplyKeyboard
    if message_text and ("License" in message_text or "TOKEN" in message_text) and "₹" in message_text:
        await _handle_license_selection(update, context, message_text)
        return
    
    # Check for utility button presses
    if message_text in ("🛒 Buy License", "🛒 Buy TOKEN"):
        # Show pricing inline keyboard
        await _show_pricing_keyboard(update, context)
        return
    elif message_text == "💰 Check Points":
        await points_command(update, context)
        return
    elif message_text == "📊 My History":
        await rewards_history_command(update, context)
        return
    elif message_text == "🌐 Create GoLogin Profile":
        # Start GoLogin profile creation flow
        await gologin_start(update, context)
        return
    elif message_text == "❓ Help":
        await _show_help_message(update, context)
        return

    # ==========================================

    # PRIORITY 4: REGULAR CHAT FORWARDING

    # ==========================================

    # Check if this user is in an active conversation with any admin
    active_admin = None
    for admin_id, chat_data in active_admin_chats.items():
        try:
            if user_id in chat_data.get('targets', set()):
                active_admin = admin_id
                break
        except Exception:
            continue

    # Forward user messages to admins:
    # - If user is already in a live-chat session, send to that admin.
    # - Otherwise, broadcast to all admins (support inbox).
    if user_id not in ADMIN_IDS and message_text and not message_text.startswith('/'):
        try:
            from_user = update.message.from_user
            user_name = (from_user.first_name or "").strip() or "User"
            username = (from_user.username or "").strip()
            username_part = f"@{username}" if username else "—"

            total_spent = get_total_spent_for_user(user_id)

            formatted_message = (
                "📩 <b>Support message</b>\n"
                f"👤 <b>From:</b> {html.escape(user_name)} ({html.escape(username_part)})\n"
                f"🆔 <b>User ID:</b> <code>{user_id}</code>\n"
                f"💰 <b>Total spent:</b> ₹{total_spent}\n\n"
                f"{html.escape(message_text)}\n\n"
                "↩️ <i>Reply to this message to answer the user.</i>"
            )

            target_admin_ids = [active_admin] if active_admin else list(ADMIN_IDS)
            for admin_id in target_admin_ids:
                try:
                    sent_msg = await safe_send_message(
                        context,
                        chat_id=admin_id,
                        text=formatted_message,
                        parse_mode=ParseMode.HTML,
                    )
                    # Remember mapping so admin can reply directly
                    try:
                        support_reply_map[(admin_id, sent_msg.message_id)] = user_id
                        # Safety cap to prevent unbounded growth
                        if len(support_reply_map) > 20000:
                            support_reply_map.clear()
                    except Exception:
                        pass
                except Exception as e_admin:
                    logger.warning(f"Failed to forward support message to admin {admin_id}: {e_admin}")

            # Silent for users (no "message sent" spam)
            logger.info(
                f"Forwarded support message from user {user_id} to "
                f"{'active admin ' + str(active_admin) if active_admin else 'all admins'}"
            )
        except Exception as e:
            logger.error(f"Failed to forward user message to support inbox: {e}")
            await update.message.reply_text("❌ Failed to send message. Please try again later.")
        return
    
    # ==========================================
    
    # PRIORITY 5: DEFAULT FALLBACK - SHOW PRICING
    
    # ==========================================
    
    # If we reach here, it's an unhandled message from a regular user
    # Show them the pricing keyboard (same as /start)
    if user_id not in ADMIN_IDS:
        logger.info(f"Unhandled message from user {user_id}: '{message_text}' - showing pricing keyboard")
        await _show_pricing_keyboard(update, context)
        return

async def _handle_license_selection(update: Update, context: ContextTypes.DEFAULT_TYPE, message_text: str):
    """Handle token selection from ReplyKeyboard buttons"""
    try:
        # Parse license count from message like "🔑 1 License - ₹99"
        import re
        
        # Extract number of licenses
        license_match = re.search(r'(\d+)(?:\+\d+)?\s+(?:TOKEN|License(?:s)?)', message_text)
        if not license_match:
            await update.message.reply_text("❌ Could not parse token selection. Please try again.")
            return
        
        selected_licenses = int(license_match.group(1))
        
        # Handle special case for 15+2 licenses
        if "15+2" in message_text:
            selected_licenses = 15
        
        # Validate license count (no 1-token orders, only configured packages)
        if selected_licenses not in PRICE_CONFIG['custom_packages'] or selected_licenses < 5:
            await update.message.reply_text("❌ Invalid token selection. Please choose from available options.")
            return
        
        # Create a mock callback query to reuse existing order creation logic
        class MockCallbackQuery:
            def __init__(self, data, message, from_user):
                self.data = str(data)
                self.message = message
                self.from_user = from_user
                
            async def edit_message_text(self, text, **kwargs):
                return await self.message.reply_text(text, **kwargs)
                
            async def answer(self, text="", show_alert=False):
                if text and show_alert:
                    await self.message.reply_text(f"⚠️ {text}")
        
        # Create mock query and process as button press
        mock_query = MockCallbackQuery(selected_licenses, update.message, update.message.from_user)
        mock_update = update
        mock_update.callback_query = mock_query
        
        # Call existing button handler
        await button(mock_update, context)
        
    except Exception as e:
        logger.error(f"Error handling token selection: {e}")
        await update.message.reply_text("❌ Error processing token selection. Please try again or use the inline buttons above.")

async def _show_pricing_keyboard(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Show pricing inline keyboard for license purchase"""
    try:
        user_id = update.effective_user.id
        checking_msg = await update.message.reply_text("⏳ Checking your token pricing...")
        pricing_status = await ensure_user_pricing_status(user_id)
        if not pricing_status:
            await checking_msg.edit_text(
                "❌ Could not confirm your pricing right now. Please try /start again in a few seconds."
            )
            return

        price_per_key = int(pricing_status.get('price_per_key') or 99)
        user_price_config = build_user_price_config(price_per_key)

        pricing_keyboard = create_pricing_inline_keyboard(user_price_config)
        
        # Build message from user-specific daily pricing
        message_text = build_user_price_message(price_per_key)
        
        await update.message.reply_text(
            message_text,
            parse_mode=ParseMode.HTML,
            reply_markup=pricing_keyboard
        )
        try:
            await checking_msg.delete()
        except Exception:
            pass
    except Exception as e:
        logger.error(f"Error showing pricing keyboard: {e}")
        await update.message.reply_text(
            "❌ Error loading pricing options. Please try again.",
            parse_mode=ParseMode.HTML
        )

async def _show_help_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Show help message for users"""
    help_text = (
"🤖 <b>TOKEN System Help</b>\n\n"
        "<b>Quick Selection:</b>\n"
"• Tap any token button below for instant ordering\n"
        "• Use inline buttons above for traditional selection\n\n"
        "<b>Commands:</b>\n"
        "• <code>/points</code> - Check your cashback points\n"
        "• <code>/history</code> - View your transaction history\n"
        "• <code>/start</code> - Restart the bot\n\n"
        "<b>Cashback System:</b>\n"
        "• Earn points with every purchase\n"
        "• Redeem at 100+ points for equal ₹ OFF\n"
        "• Points scale with order size\n\n"
        "<b>Need Help?</b>\n"
        f"Contact: {SUPPORT_CONTACT}\n\n"
        "<b>Payment:</b>\n"
        "• Orders expire in 5 minutes\n"
        "• Verify payment after completing transaction\n"
"• Instant token delivery after verification"
    )
    
    await update.message.reply_text(
        help_text,
        parse_mode=ParseMode.HTML,
        reply_markup=create_license_selection_keyboard()
    )

async def handle_screenshot(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle screenshot messages for admin approval and image announcements"""
    user_id = update.message.from_user.id

    # ==========================================

    # PRIORITY 2: REGULAR SCREENSHOT HANDLING

    # ==========================================

    # Check if user has a pending admin approval
    pending_order_id = None
    for order_id, approval_data in pending_admin_approvals.items():
        if approval_data['user_id'] == user_id:
            pending_order_id = order_id
            break
    if not pending_order_id:
        await update.message.reply_text("❌ No pending admin approval request found.")
        return

    # Check if message is a photo
    if not update.message.photo:
        await update.message.reply_text("❌ Please send a screenshot (photo), not text or other files.")
        return

    # Get the largest photo
    photo = update.message.photo[-1]
    # Get approval data
    approval_data = pending_admin_approvals[pending_order_id]

    # Send screenshot to admin with approval buttons
    keyboard = [
        [InlineKeyboardButton("✅ Approve", callback_data=f'approve_{pending_order_id}')],
        [InlineKeyboardButton("❌ Decline", callback_data=f'decline_{pending_order_id}')]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)

    # Escape special characters for Markdown

    def escape_markdown(text):
        if not text:
            return text

        # Escape characters that have special meaning in Markdown
        return str(text).replace('_', '\\_').replace('*', '\\*').replace('[', '\\[').replace(']', '\\]').replace('(', '\\(').replace(')', '\\)').replace('~', '\\~').replace('`', '\\`').replace('>', '\\>').replace('#', '\\#').replace('+', '\\+').replace('-', '\\-').replace('=', '\\=').replace('|', '\\|').replace('{', '\\{').replace('}', '\\}').replace('.', '\\.').replace('!', '\\!')

    # Escape user data to prevent Markdown parsing errors
    safe_username = escape_markdown(update.message.from_user.username or 'No username')
    safe_first_name = escape_markdown(update.message.from_user.first_name)
    safe_order_id = escape_markdown(approval_data['order_id'])
    caption = (
        f"📷 **Payment Screenshot for Approval**\n\n"
        f"**Order Details:**\n"
        f"• Order ID: `{safe_order_id}`\n"
        f"• User ID: `{approval_data['user_id']}`\n"
        f"• Amount: ₹{approval_data['amount']}\n"
        f"• TOKEN: {approval_data['licenses']}\n"
        f"• Requested: {approval_data['timestamp'].strftime('%Y-%m-%d %H:%M:%S')}\n\n"
        f"**User:** {safe_first_name} (@{safe_username})"
    )
    try:
        for admin_id in ADMIN_IDS:
            try:
                await safe_send_photo(
                    context,
                    chat_id=admin_id,
                    photo=photo.file_id,
                    caption=caption,
                    reply_markup=reply_markup,
                    parse_mode=ParseMode.MARKDOWN,
                )
            except Exception as e:
                logger.error(f"Failed to send screenshot to admin {admin_id}: {e}")
        # Confirm to user
        await update.message.reply_text(
            "✅ Screenshot sent to admin for approval!\n\n"
            "You will receive a notification once the admin reviews your payment.",
            parse_mode=ParseMode.MARKDOWN
        )

        # Remove from pending approvals
        del pending_admin_approvals[pending_order_id]
    except Exception as e:
        logger.error(f"Error processing screenshot: {e}")
        await update.message.reply_text("❌ Error processing screenshot. Please try again.")

async def verify_payment_logic(order, context):
    """Verify payment using the existing logic with enhanced security"""
    try:

        # Additional security checks for payment verification
        if not order or not isinstance(order, dict):
            logger.error("Invalid order data provided to payment verification")
            return False

        # Validate order data structure
        required_fields = ['order_id', 'telegram_id', 'payment_url', 'amount', 'order_status']
        for field in required_fields:
            if field not in order:
                logger.error(f"Missing required field '{field}' in order data")
                return False

        # Validate payment URL to prevent SSRF attacks
        payment_url = order.get('payment_url', '')
        if not payment_url or not isinstance(payment_url, str):
            logger.error("Invalid payment URL")
            return False

        # Check URL scheme and domain restrictions
        import urllib.parse
        parsed_url = urllib.parse.urlparse(payment_url)
        allowed_domains = ['habibienterprises.in', 'Payment2.habibienterprises.in', 'paymnet3.habibienterprises.in', 'payment4.habibienterprises.in', 'payment9.habibienterprises.in']
        if parsed_url.scheme not in ['http', 'https']:
            logger.error(f"Invalid URL scheme: {parsed_url.scheme}")
            return False
        if not any(parsed_url.netloc.endswith(domain) for domain in allowed_domains):
            logger.error(f"Unauthorized payment domain: {parsed_url.netloc}")
            return False

        # First, visit the payment URL to trigger payment processing
        if order and order.get('payment_url'):

            # Retry logic for visiting payment URL
            max_retries = 3
            for attempt in range(max_retries):
                try:
                    logger.info(f"Visiting payment URL (attempt {attempt + 1}/{max_retries}): {order['payment_url']}")
                    payment_response = requests.get(order['payment_url'], verify=False, timeout=10)
                    if payment_response.status_code == 200:
                        logger.info("✅ Payment URL visited successfully")
                        break
                    else:
                        logger.warning(f"⚠️ Payment URL visit returned status: {payment_response.status_code}")
                        if attempt == max_retries - 1:  # Last attempt
                            logger.error("❌ Failed to visit payment URL after all retries")
                except Exception as e:
                    logger.warning(f"⚠️ Error visiting payment URL (attempt {attempt + 1}): {e}")
                    if attempt == max_retries - 1:  # Last attempt
                        logger.error("❌ Failed to visit payment URL after all retries")
                    else:
                        await asyncio.sleep(0.3)  # Wait 0.3 second before retry

        # Wait a moment for payment processing - INSTANT (0.3s)
        await asyncio.sleep(0.3)

        # Check payment status directly using the payment page's status endpoint
        direct_payment_success = False
        if order and order.get('payment_url'):
            payment_url = order['payment_url']

                    # Detect payment URL pattern and use appropriate verification method
        if 'payment9/instant-pay' in payment_url:
            logger.info(" Detected Payment9 URL pattern, using Payment9 verification")
            direct_payment_success = await check_payment9_status(payment_url)
        elif 'payment4/instant-pay' in payment_url:
            logger.info(" Detected Payment4 URL pattern, using Payment4 verification")
            direct_payment_success = await check_payment4_status(payment_url)
        elif 'paymnet3/instant-pay' in payment_url:
            logger.info(" Detected Paymnet3 URL pattern, using Paymnet3 verification")
            direct_payment_success = await check_payment3_status(payment_url)
        elif 'Payment2' in payment_url:
            logger.info("🔍 Detected Payment2 URL pattern, using Payment2 verification")
            direct_payment_success = await check_payment_status_direct(payment_url)
        else:
            logger.info("🔍 Unknown payment URL pattern, trying Payment2 verification as fallback")
            direct_payment_success = await check_payment_status_direct(payment_url)
            if direct_payment_success:
                logger.info("✅ Direct payment status check successful")
            else:
                logger.warning("⚠️ Direct payment status check failed or inconclusive")

        # Now check payment status via API using universal retry mechanism
        api_url = "https://habibienterprises.in/api/check-order-status"
        data = {
            "user_token": USER_TOKEN,
            "order_id": order['order_id']
        }
        headers = {"Content-Type": "application/x-www-form-urlencoded"}
        
        # Use universal retry function with 2-second intervals - NO TIMEOUT
        response = await api_request_with_retry(
            url=api_url,
            method="POST",
            data=data,
            headers=headers,
            max_retries=10,
            retry_interval=2.0
        )
        
        if response is None:
            return False
        if response.status_code == 200:
            try:
                json_response = response.json()

                # Check if either direct payment check or API check is successful
                api_status = json_response.get("status")
                api_message = json_response.get("message", "")
                api_result = json_response.get("result")

                # Check if API shows actual completion (not just pending)
                api_payment_success = (
                    api_status == "COMPLETED" and 
                    "Transaction Successfully" in api_message and 
                    api_result is not None and
                    api_result.get('txnStatus') != 'PENDING' and
                    api_result.get('status') != 'PENDING'
                )

                # Log the API response details for debugging
                logger.info(f"API Response - Status: {api_status}, Message: {api_message}")
                if api_result:
                    logger.info(f"API Result - txnStatus: {api_result.get('txnStatus')}, status: {api_result.get('status')}")
                return direct_payment_success or api_payment_success
            except requests.exceptions.JSONDecodeError:
                logger.error("Invalid API response format")
                return False
        else:
            logger.error(f"API request failed with status: {response.status_code}")
            return False
    except Exception as e:
        logger.error(f"Error in verification process: {e}")
        return False

async def countdown_timer_task(order_id: str, message_id: int, chat_id: int, payment_url: str, context: ContextTypes.DEFAULT_TYPE) -> None:
    """
    Countdown timer task that updates the QR message every second for 5 minutes,
    performs final payment check at 3 seconds remaining, then deletes the QR at 0:00
    """
    try:
        logger.info(f"🚀 Starting countdown timer for order {order_id}")
        start_time = datetime.now()
        countdown_duration = 5 * 60  # 5 minutes in seconds
        update_interval = 1  # Update every 1 second for smooth countdown
        final_checks_performed = set()  # Track which final checks we've done (15, 5 seconds)
        final_check_performed = False  # Track if we've done the final check
        while True:

            # Calculate elapsed time
            elapsed = (datetime.now() - start_time).total_seconds()
            remaining = max(0, countdown_duration - elapsed)

            # Format time as MM:SS (countdown from 5:00)
            minutes = int(remaining // 60)
            seconds = int(remaining % 60)
            time_str = f"{minutes}:{seconds:02d}"

            # Perform payment verification requests at 15 and 5 seconds remaining
            remaining_int = int(remaining)
            if remaining_int in [15, 5] and remaining_int not in final_checks_performed:
                final_checks_performed.add(remaining_int)
                logger.info(f"🔍 Performing payment verification at {remaining_int} seconds remaining for order {order_id}")
                try:

                    # Get fresh order data for verification check
                    conn = get_db_connection()
                    order = get_order_by_id(conn, order_id)
                    return_db_connection(conn)
                    if order and order['order_status'] == 'pending':

                        # Perform payment verification
                        payment_verified = await verify_payment_logic(order, context)
                        if payment_verified:

                            # Payment successful! Generate TOKEN 
                            license_keys = json.dumps([f"LICENSE_{order_id}_{i}" for i in range(order['selected_licenses'])])

                            # Mark order as completed
                            conn = get_db_connection()
                            if verify_payment(conn, order_id, license_keys):

                                # Add message to queue for bot-to-bot communication
                                message_text = f"/create {order['telegram_id']} {order['selected_licenses']}"
                                add_message_to_queue(conn, order_id, order['telegram_id'], order['amount'], 
                                                   order['selected_licenses'], license_keys, "@LicenseProviderBot", message_text)
                                return_db_connection(conn)

                                # Send success message
                                await context.bot.send_message(
                                    chat_id=chat_id,
                                    text=f"✅ **LAST-MINUTE PAYMENT DETECTED!** 🎉\n\n"
                                         f"🪙 TOKEN: {order['selected_licenses']} TOKEN\n"
                                         f"💰 Amount: ₹{order['amount']}\n"
                                         f"📱 Order ID: {order_id}\n\n"
                                         f"Thank you for your purchase! 💖",
                                    parse_mode=ParseMode.MARKDOWN
                                )

                                # Delete the QR message immediately since payment is successful
                                try:
                                    await context.bot.delete_message(chat_id=chat_id, message_id=message_id)
                                    logger.info(f"🗑️ Deleted QR message after successful payment at {remaining_int}s for order {order_id}")
                                except Exception as e:
                                    logger.warning(f"Could not delete QR message after successful payment: {e}")
                                logger.info(f"✅ Order {order_id} completed during {remaining_int}s verification!")

                                # Clean up timer data and exit
                                if order_id in active_order_timers:
                                    del active_order_timers[order_id]
                                break
                            else:
                                return_db_connection(conn)
                                logger.error(f"❌ Failed to update order {order_id} status after {remaining_int}s verification")
                        else:
                            logger.info(f"⚠️ Payment verification at {remaining_int}s failed for order {order_id} - continuing countdown")
                except Exception as e:
                    logger.error(f"Error in {remaining_int}s payment verification for order {order_id}: {e}")

            # No separate 3-second check needed - 5-second check is the final verification
            if remaining <= 0:

                # Time's up! Delete QR instantly at 0:00
                logger.info(f"⏰ Timer expired for order {order_id}. Deleting QR message immediately.")

                # DELETE QR MESSAGE FIRST - INSTANTLY AT 0:00
                try:
                    await context.bot.delete_message(chat_id=chat_id, message_id=message_id)
                    logger.info(f"🗑️ INSTANT DELETION: QR message deleted immediately at 0:00 for order {order_id}")
                except Exception as e:
                    logger.warning(f"Could not delete QR message for order {order_id}: {e}")

                # Now do final verification after QR deletion
                try:

                    # Get fresh order data for final check
                    conn = get_db_connection()
                    order = get_order_by_id(conn, order_id)
                    return_db_connection(conn)
                    if order and order['order_status'] == 'pending':
                        logger.info(f"🔍 Final payment verification for order {order_id}")

                        # Perform final payment verification
                        payment_verified = await verify_payment_logic(order, context)
                        if payment_verified:

                            # Payment successful! Generate TOKEN 
                            license_keys = json.dumps([f"LICENSE_{order_id}_{i}" for i in range(order['selected_licenses'])])

                            # Mark order as completed
                            conn = get_db_connection()
                            if verify_payment(conn, order_id, license_keys):

                                # Add message to queue for bot-to-bot communication
                                message_text = f"/create {order['telegram_id']} {order['selected_licenses']}"
                                add_message_to_queue(conn, order_id, order['telegram_id'], order['amount'], 
                                                   order['selected_licenses'], license_keys, "@LicenseProviderBot", message_text)
                                return_db_connection(conn)

                                # Send success message
                                await context.bot.send_message(
                                    chat_id=chat_id,
                                    text=f"✅ **AUTO-VERIFIED: Payment Successful!** 🎉\n\n"
                                         f"🪙 TOKEN: {order['selected_licenses']} TOKEN\n"
                                         f"💵 Amount: ₹{order['amount']}\n"
                                         f"🧾 Order ID: {order_id}\n\n"
                                         f"Thank you for your purchase! ❤️",
                                    parse_mode=ParseMode.MARKDOWN
                                )
                                logger.info(f"✅ Order {order_id} auto-verified and completed!")
                            else:
                                return_db_connection(conn)
                                logger.error(f"❌ Failed to update order {order_id} status after verification")
                        else:

                            # Payment still not verified - mark as expired
                            logger.info(f"⏰ Order {order_id} expired - payment not completed")
                            conn = get_db_connection()
                            cursor = conn.cursor()
                            cursor.execute(
                                "UPDATE orders SET order_status = 'expired' WHERE order_id = ?",
                                (order_id,)
                            )
                            conn.commit()
                            return_db_connection(conn)

                            # Send expiration message
                            await context.bot.send_message(
                                chat_id=chat_id,
                                text=f"⏰ **Order Expired** ⏰\n\n"
                                     f"Order ID: `{order_id}`\n"
                                     f"The 5-minute payment window has closed.\n\n"
                                     f"You can create a new order with /start",
                                parse_mode=ParseMode.MARKDOWN
                            )
                except Exception as e:
                    logger.error(f"Error in final payment verification for order {order_id}: {e}")

                # Clean up timer data
                if order_id in active_order_timers:
                    del active_order_timers[order_id]
                break

            # Update the message caption with countdown
            try:

                # Get current order status
                conn = get_db_connection()
                order = get_order_by_id(conn, order_id)
                return_db_connection(conn)
                if not order or order['order_status'] != 'pending':

                    # Order was completed/cancelled - stop timer
                    logger.info(f"🛑 Order {order_id} is no longer pending. Stopping timer.")
                    if order_id in active_order_timers:
                        del active_order_timers[order_id]
                    break

                # Update message with current countdown
                new_caption = (
                    f"🛒 <b>Order Created Successfully!</b> 🛒\n\n"
                    f"💵 <b>Amount:</b> ₹{order['amount']}\n"
                    f"🪙 <b>TOKEN:</b> {order['selected_licenses']} TOKEN\n"
                    f"🧾 <b>Order ID:</b> <code>{order_id}</code>\n"
                    f"☎️ <b>Mobile:</b> <code>{order['telegram_id']}</code>\n\n"
                    
                    f"Scan QR code to pay 🤳\n"
                    f"⏰ <b>Time remaining: {time_str}</b>\n\n"
                    f"📱 <b>Need help?</b> Contact: {SUPPORT_CONTACT}"
                )

                # Create updated keyboard
                keyboard = [
                    [InlineKeyboardButton("✅ Verify Payment", callback_data=f'verify_{order_id}')],
                    [InlineKeyboardButton("❌ Cancel Order", callback_data=f'cancel_{order_id}')]
                ]
                reply_markup = InlineKeyboardMarkup(keyboard)
                await context.bot.edit_message_caption(
                    chat_id=chat_id,
                    message_id=message_id,
                    caption=new_caption,
                    reply_markup=reply_markup,
                    parse_mode=ParseMode.HTML
                )
            except Exception as e:

                # Message might be deleted or inaccessible - stop timer
                logger.warning(f"Could not update message for order {order_id}: {e}")
                if "message to edit not found" in str(e).lower():
                    logger.info(f"🗑️ Message for order {order_id} was deleted. Stopping timer.")
                    if order_id in active_order_timers:
                        del active_order_timers[order_id]
                    break

            # Wait for next update
            await asyncio.sleep(update_interval)
    except asyncio.CancelledError:
        logger.info(f"⏹️ Timer for order {order_id} was cancelled")

        # Clean up timer data
        if order_id in active_order_timers:
            del active_order_timers[order_id]
    except Exception as e:
        logger.error(f"❌ Error in countdown timer for order {order_id}: {e}")

        # Clean up timer data
        if order_id in active_order_timers:
            del active_order_timers[order_id]

def start_countdown_timer(order_id: str, message_id: int, chat_id: int, payment_url: str, context: ContextTypes.DEFAULT_TYPE) -> None:
    """
    Start countdown timer for an order
    """
    try:

        # Cancel existing timer if any
        if order_id in active_order_timers:
            old_timer = active_order_timers[order_id]
            if 'task' in old_timer and not old_timer['task'].done():
                old_timer['task'].cancel()

        # Create and start new timer task
        timer_task = asyncio.create_task(
            countdown_timer_task(order_id, message_id, chat_id, payment_url, context)
        )
        # Store timer data
        active_order_timers[order_id] = {
            'task': timer_task,
            'message_id': message_id,
            'chat_id': chat_id,
            'start_time': datetime.now(),
            'payment_url': payment_url
        }
        logger.info(f"⏰ Started countdown timer for order {order_id}")
    except Exception as e:
        logger.error(f"❌ Failed to start countdown timer for order {order_id}: {e}")

def stop_countdown_timer(order_id: str) -> None:
    """
    Stop countdown timer for an order
    """
    try:
        if order_id in active_order_timers:
            timer_data = active_order_timers[order_id]
            if 'task' in timer_data and not timer_data['task'].done():
                timer_data['task'].cancel()
            del active_order_timers[order_id]
            logger.info(f"⏹️ Stopped countdown timer for order {order_id}")
    except Exception as e:
        logger.error(f"❌ Error stopping countdown timer for order {order_id}: {e}")


# Markdown escape function for safe text formatting

def escape_markdown_v2(text: str) -> str:
    """Escape special characters for MarkdownV2 parsing"""
    if not text:
        return text

    # Escape characters that have special meaning in Markdown
    special_chars = ['_', '*', '[', ']', '(', ')', '~', '`', '>', '#', '+', '-', '=', '|', '{', '}', '.', '!']
    for char in special_chars:
        text = text.replace(char, f'\\{char}')
    return text

def safe_markdown_text(text: str) -> str:
    """Create safe text for Markdown by escaping or using code blocks"""
    if not text:
        return text

    # For filenames and user input, use code blocks to avoid parsing issues
    return f"`{text.replace('`', '')}`"

# Document upload handler for interactive file sharing


# ==========================================
# PID FILE MANAGEMENT
# ==========================================

def write_pid_file():
    """Write the current process ID to the PID file"""
    try:
        with open(PID_FILE, 'w') as f:
            f.write(str(os.getpid()))
        logger.info(f"📝 PID file created: {PID_FILE} (PID: {os.getpid()})")
    except Exception as e:
        logger.error(f"❌ Failed to write PID file: {e}")

def remove_pid_file():
    """Remove the PID file on shutdown"""
    try:
        if os.path.exists(PID_FILE):
            os.remove(PID_FILE)
            logger.info(f"🗑️ PID file removed: {PID_FILE}")
    except Exception as e:
        logger.error(f"❌ Failed to remove PID file: {e}")

def check_existing_process():
    """Check if another instance is already running"""
    if os.path.exists(PID_FILE):
        try:
            with open(PID_FILE, 'r') as f:
                old_pid = int(f.read().strip())
            # Check if process is still running
            try:
                os.kill(old_pid, 0)  # Signal 0 doesn't kill, just checks if process exists
                # Extra safety: ensure this PID really belongs to our shubh.py process.
                try:
                    proc_cmdline_path = f"/proc/{old_pid}/cmdline"
                    with open(proc_cmdline_path, 'rb') as p:
                        cmdline = p.read().decode(errors='ignore')
                    if 'shubh.py' not in cmdline:
                        # PID reused or belongs to other program; treat as stale
                        logger.info(
                            f"🧹 PID file pointed to PID {old_pid} but cmdline was not shubh.py; "
                            f"treating as stale and removing PID file."
                        )
                        os.remove(PID_FILE)
                        return False
                except Exception as e_cmd:
                    # If we cannot inspect cmdline, be safe and treat as stale
                    logger.warning(
                        f"⚠️ Could not inspect /proc/{old_pid}/cmdline ({e_cmd}); "
                        f"removing PID file and allowing bot to start."
                    )
                    os.remove(PID_FILE)
                    return False

                # At this point, PID exists and appears to be our bot.
                logger.warning(f"⚠️ Another instance is already running (PID: {old_pid})")
                return True
            except OSError:
                # Process doesn't exist, remove stale PID file
                logger.info(f"🧹 Removing stale PID file (PID: {old_pid} no longer exists)")
                os.remove(PID_FILE)
                return False
        except Exception as e:
            logger.error(f"❌ Error checking existing process: {e}")
            return False
    return False

def main() -> None:
    """Start the bot."""
    
    # Check for existing instance
    if check_existing_process():
        logger.error("❌ Bot is already running. Exiting.")
        return
    
    # Write PID file
    write_pid_file()
    
    try:
        # Load persisted admin pricing before building cached /start UI.
        load_price_config_from_db()
        rebuild_pricing_cache()

        # Create the Application and pass it your bot's token.
        application = Application.builder().token(BOT_TOKEN).build()

        # on different commands - answer in Telegram
        application.add_handler(CommandHandler("start", start))
        application.add_handler(CommandHandler("announce_price", announce_price))
        application.add_handler(CommandHandler("announce", announce))
        application.add_handler(CommandHandler("sales", sales_stats))
        application.add_handler(CommandHandler("topbuyers", admin_top_buyers_command))
        application.add_handler(CommandHandler("addspend", admin_add_manual_spend_command))
        application.add_handler(CommandHandler("today", today_stats))
        application.add_handler(CommandHandler("pending", pending_orders))
        application.add_handler(CommandHandler("orders", orders_command))
        application.add_handler(CommandHandler("export", export_orders))
        application.add_handler(CommandHandler("user", admin_user_lookup))
        application.add_handler(CommandHandler("order", admin_order_lookup))
        application.add_handler(CommandHandler("config", admin_config))
        application.add_handler(CommandHandler("chat", admin_chat))
        application.add_handler(CommandHandler("endchat", admin_end_chat))
        application.add_handler(CommandHandler("chats", admin_list_chats))
        application.add_handler(CommandHandler("switchchat", admin_switch_chat))
        application.add_handler(CommandHandler("security", security_status))
        
        # Cashback system commands
        application.add_handler(CommandHandler("points", points_command))
        application.add_handler(CommandHandler("rewards", points_command))  # Alias
        application.add_handler(CommandHandler("history", rewards_history_command))
        application.add_handler(CommandHandler("cashbackstats", admin_cashback_stats_command))
        application.add_handler(CommandHandler("cashbackleaderboard", admin_cashback_leaderboard_command))
        application.add_handler(CommandHandler("cashbackusers", admin_cashback_users_command))
        application.add_handler(CommandHandler("addcashback", admin_add_cashback_command))
        application.add_handler(CommandHandler("resetpoints", admin_reset_user_points_command))
        application.add_handler(CommandHandler("togglecashback", admin_toggle_cashback_command))
        application.add_handler(CommandHandler("revenuestatus", revenue_status_command))
        
        # Auto-verification system command
        application.add_handler(CommandHandler("autoverifystatus", admin_auto_verify_status_command))
        
        # Cashback toggle callback handler (must be before general button handler)
        application.add_handler(CallbackQueryHandler(
            cashback_toggle_callback_handler, 
            pattern="^cashback_toggle_"
        ))
        
        application.add_handler(CallbackQueryHandler(button))

# Photo router for live chat (must come before screenshot handler)
        application.add_handler(MessageHandler(filters.PHOTO, handle_photo_router))
        # Add message handler for screenshots (fallback)
        application.add_handler(MessageHandler(filters.PHOTO & ~filters.COMMAND, handle_screenshot))

        # Add message handler for audio/voice announcements (admin only flow)

# Add document handler for file uploads

        # Add message handler for text messages (must be after other handlers)
        # Use filters.TEXT so we can also provide a fallback for certain admin slash commands
        application.add_handler(MessageHandler(filters.TEXT, handle_user_message))

        # Initialize systems on startup

        async def post_init(app: Application) -> None:
            """Initialize systems after bot starts"""
            try:
                # IMPORTANT: Avoid making API calls in post_init since Bot may not be fully started yet.
                # Schedule cleanup to start shortly after the application has started.
                async def _delayed_start_cleanup():
                    try:
                        await asyncio.sleep(1.0)  # ensure bot is fully initialized
                        await auto_cleanup_manager.start_cleanup_scheduler(app)
                        logger.info(" Auto-cleanup scheduler initialized")
                    except Exception as e:
                        logger.error(f"❌ Failed to start auto-cleanup scheduler: {e}")
                try:
                    # Prefer JobQueue if available so it runs after start
                    job_queue = app.job_queue
                    if job_queue is not None:
                        async def _jq_start_cleanup(context: ContextTypes.DEFAULT_TYPE):
                            await _delayed_start_cleanup()
                        job_queue.run_once(_jq_start_cleanup, when=1)
                    else:
                        # Fallback to a background task
                        app.create_task(_delayed_start_cleanup())
                except Exception as e:
                    logger.warning(f"⚠️ Cleanup scheduler deferral failed: {e}")
                    app.create_task(_delayed_start_cleanup())
                
                # DISABLED: Auto-verification notification checker
                # The auto-verify service now sends notifications immediately upon verification
                # This periodic checker was causing duplicate notifications
                #
                # If you re-enable it, schedule via JobQueue so it runs after start
                try:
                    job_queue = app.job_queue
                    if job_queue is not None:
                        job_queue.run_repeating(
                            check_and_notify_auto_verified_orders,
                            interval=1,  # Check every 1 second for near-instant QR deletion
                            first=0.5  # Start after 0.5 seconds
                        )
                        logger.info("✅ Auto-verification notification checker initialized (1s interval)")

                        # Inactive-user license reminder job: runs once per day,
                        # and uses DB logic to ensure only users with no purchase in the
                        # last 4 days (and no recent reminder) are contacted.
                        job_queue.run_repeating(
                            send_inactive_user_reminders,
                            interval=24 * 60 * 60,  # every 24 hours
                            first=60 * 60,          # start after 1 hour
                        )
                        logger.info("✅ Inactive-user reminder job initialized (24h interval, 4-day purchase gap)")

                        # Hourly revenue summary for admins (actual purchases only)
                        job_queue.run_repeating(
                            hourly_revenue_summary_job,
                            interval=60 * 60,   # every 1 hour
                            first=10 * 60,      # start after 10 minutes
                        )
                        logger.info("✅ Hourly revenue summary job initialized (1h interval)")
                    else:
                        logger.warning("⚠️ JobQueue not available - auto-verification checker disabled")
                        logger.warning("💡 To enable: pip install 'python-telegram-bot[job-queue]'")
                except Exception as e:
                    logger.warning(f"⚠️ JobQueue initialization failed: {e}")
                    logger.info("📋 Auto-verification notifications will be handled by periodic checker")

                # Clean up expired orders on startup
                conn = get_db_connection()
                cleaned_count = cleanup_expired_orders(conn)
                return_db_connection(conn)
                if cleaned_count > 0:
                    logger.info(f"Cleaned up {cleaned_count} expired orders on startup")
                logger.info(f" Bot fully initialized with enhanced features!")

                # Schedule daily maintenance restart window between 09:00–11:00 IST
                try:
                    ist_tz = pytz.timezone("Asia/Kolkata")

                    async def maintenance_restart_job(context: ContextTypes.DEFAULT_TYPE):
                        """Restart bot once per day between 09:00–11:00 IST when safe.

                        - If no pending orders: perform a fast in-process restart via execv.
                        - If there are pending orders: keep checking; once all are resolved
                          inside the window, restart immediately.
                        - Always give admins a 1-minute countdown warning before restart.
                        """
                        now_ist = datetime.now(ist_tz)
                        hour = now_ist.hour

                        # Only act between 09:00 and 11:00 IST
                        if not (9 <= hour < 11):
                            return

                        # Ensure we restart at most once every 10 minutes within the 09–11 IST window
                        last_restart = MAINTENANCE_RESTART_STATE.get('last_restart_at_ist')
                        if last_restart is not None:
                            diff_minutes = (now_ist - last_restart).total_seconds() / 60.0
                            if diff_minutes < 10:
                                # Too soon since last restart; skip this tick
                                return

                        conn_local = None
                        try:
                            conn_local = get_db_connection()
                            if has_any_pending_orders(conn_local):
                                # Pending orders exist, wait for next tick
                                logger.info("🕒 Maintenance restart: pending orders detected, waiting...")
                                return
                        except Exception as e_chk:
                            logger.error(f"Error checking pending orders for maintenance restart: {e_chk}")
                            return
                        finally:
                            if conn_local is not None:
                                return_db_connection(conn_local)

                        # No pending orders → safe to restart soon
                        MAINTENANCE_RESTART_STATE['last_restart_at_ist'] = now_ist

                        # Notify admins with 1-minute countdown
                        try:
                            if ADMIN_IDS:
                                eta_text = (
                                    "⚙️ Scheduled maintenance restart window reached (09–11 IST).\n"
                                    "No pending orders detected. Bot will restart automatically in 60 seconds.\n\n"
                                    "This is to refresh memory and keep performance optimal."
                                )
                                for admin_id in ADMIN_IDS:
                                    try:
                                        msg = await safe_send_message(
                                            context,
                                            chat_id=admin_id,
                                            text=eta_text
                                        )
                                        # Simple countdown updates on the first admin only to avoid spam
                                        break
                                    except Exception as e_notify:
                                        logger.warning(f"Failed to send maintenance restart notice to admin {admin_id}: {e_notify}")
                                        msg = None
                                # If we got a message to edit, do a short countdown (60 -> 30 -> 10 -> restart)
                                if msg is not None:
                                    try:
                                        for remaining in (60, 30, 10):
                                            await asyncio.sleep(30 if remaining == 30 else 20 if remaining == 10 else 0)
                                            try:
                                                await msg.edit_text(
                                                    f"⚙️ Scheduled maintenance restart in {remaining} seconds...\n\n"
                                                    f"IST Time: {datetime.now(ist_tz).strftime('%Y-%m-%d %H:%M:%S')}"
                                                )
                                            except Exception as e_edit:
                                                logger.debug(f"Could not edit maintenance countdown message: {e_edit}")
                                    except Exception as e_cd:
                                        logger.debug(f"Maintenance countdown error: {e_cd}")
                                    # Final 10s sleep before restart
                                    await asyncio.sleep(10)
                            else:
                                # No admin IDs configured; just sleep 60s before restart
                                await asyncio.sleep(60)
                        except Exception as e_warn:
                            logger.warning(f"⚠️ Failed to send maintenance restart warning: {e_warn}")
                            # Still wait a bit to avoid sudden restart
                            await asyncio.sleep(30)

                        logger.info("🔁 Performing scheduled maintenance restart (no pending orders, 09–11 IST window)")

                        # Flush logs and exec the current process for a clean restart
                        try:
                            logging.shutdown()
                        except Exception:
                            pass

                        os.execv(sys.executable, [sys.executable] + sys.argv)

                    if job_queue is not None:
                        # Temporarily disabled automatic maintenance restarts.
                        # To re-enable, restore the run_repeating call below.
                        # job_queue.run_repeating(maintenance_restart_job, interval=60, first=120)
                        logger.info("⚠️ Scheduled maintenance restart job is currently DISABLED by configuration")
                except Exception as e_mr:
                    logger.warning(f"⚠️ Failed to schedule maintenance restart job: {e_mr}")
                # Clean up old/large log files on startup (does NOT touch sales database)
                cleanup_old_log_files()
                logger.info(f"⚙️ Features: Auto-cleanup (1 days), Progress tracking, Enhanced sales reporting")

                # Log security system status
                security_summary = security_manager.get_security_summary()
                logger.info(f"🔒 Security systems active - Protection enabled for all commands")
                logger.info(f"️ Rate limits: {security_manager.config['max_commands_per_minute']}/min per user")
                logger.info(f"⚠️ Auto-block threshold: {security_manager.config['suspicious_threshold']} points")
                logger.info(f" Verification limit: {security_manager.config['max_verify_attempts_per_order']} per order")

                # Log cleanup system verification
                cleanup_stats = auto_cleanup_manager.get_cleanup_stats()
                db_stats = auto_cleanup_manager._get_database_cleanup_stats()
                logger.info(f"粒 MAINTENANCE-RESISTANT CLEANUP: {cleanup_stats['active_chats']} chats tracked")
                logger.info(f" DATABASE PERSISTENCE: {db_stats.get('total_tracked', 0)} messages in permanent storage")
                logger.info(f"⚙️ GUARANTEED DELETION: Messages deleted after 1 days even with bot restarts")
                logger.info(f" TEST AVAILABLE: Use /cleanuptest to verify system functionality")
            except Exception as e:
                logger.error(f"Error during bot initialization: {e}")

        async def post_shutdown(app: Application) -> None:
            """Cleanup systems on shutdown"""
            try:
                # Stop cleanup scheduler
                auto_cleanup_manager.stop_cleanup_scheduler()
                logger.info(" Auto-cleanup scheduler stopped")

                # Final cleanup stats
                cleanup_stats = auto_cleanup_manager.get_cleanup_stats()
                logger.info(f" Final cleanup stats: {cleanup_stats['messages_cleaned_today']} messages cleaned today")
                
                # Remove PID file
                remove_pid_file()
            except Exception as e:
                logger.error(f"Error during bot shutdown: {e}")

        # Add initialization and shutdown handlers
        application.post_init = post_init
        application.post_shutdown = post_shutdown

        # Validate bot token before starting
        if not BOT_TOKEN or not isinstance(BOT_TOKEN, str) or \
           not re.match(r"^\d{6,}:[A-Za-z0-9_-]{20,}$", BOT_TOKEN):
            logger.error("❌ BOT_TOKEN is missing or invalid. Set BOT_TOKEN in your environment or .env file.")
            logger.error("ℹ️ Edit .env or export BOT_TOKEN, then restart.")
            remove_pid_file()
            return

        if not USER_TOKEN:
            logger.error("❌ USER_TOKEN is missing. Set USER_TOKEN in your environment or .env file.")
            remove_pid_file()
            return

        if not ADMIN_IDS:
            logger.error("❌ ADMIN_IDS is missing. Add at least one numeric Telegram admin ID in .env.")
            remove_pid_file()
            return

        # Run the bot until the user presses Ctrl-C
        application.run_polling(allowed_updates=Update.ALL_TYPES)
    except KeyboardInterrupt:
        logger.info("\n🛑 Bot stopped by user")
        remove_pid_file()
    except Exception as e:
        logger.error(f"❌ Unexpected error: {e}")
        remove_pid_file()
        raise

if __name__ == "__main__":
    main()
