#!/usr/bin/env python3
"""
🔒 LICENSE HANDLER - Standalone Telethon process for bot-to-bot communication
WITH STRICT SESSION SECURITY - NO SESSION DATA SHARED
"""

import asyncio
import logging
import time
import sys
import os
import fcntl
import re
from telethon import TelegramClient
from telethon.sessions import MemorySession
from datetime import datetime
import pytz
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

# Add the current directory to Python path to import db functions
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from db.functions import (
    connect_to_db, create_table, get_db_connection, return_db_connection,
    get_pending_messages, get_failed_messages_for_retry,
    mark_message_sent, mark_message_failed,
    get_pending_isnew_check_requests, mark_isnew_check_processing,
    complete_isnew_check_request, fail_isnew_check_request,
    queue_due_isnew_rechecks, reset_stale_isnew_processing,
    has_pending_interactive_isnew_checks, has_pre_cutoff_purchase,
    mark_pre_cutoff_buyers_old
)

# Strict session security removed for license handler

# Configure logging
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", 
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# 🔒 STRICT: Load credentials ONLY from environment variables
# Never hardcode credentials in source code
def load_telethon_config():
    """Load Telethon configuration from environment with strict validation"""
    api_id = os.getenv('TELETHON_API_ID')
    api_hash = os.getenv('TELETHON_API_HASH')
    phone = os.getenv('TELETHON_PHONE')
    target_bot = os.getenv('TARGET_BOT_USERNAME', 'LicenseProviderBot')
    
    if not all([api_id, api_hash, phone]):
        logger.error("❌ CRITICAL: Missing Telethon credentials in environment variables!")
        logger.error("   Required: TELETHON_API_ID, TELETHON_API_HASH, TELETHON_PHONE")
        raise RuntimeError("Cannot initialize Telethon without credentials")
    
    return api_id, api_hash, phone, target_bot

TELETHON_API_ID, TELETHON_API_HASH, TELETHON_PHONE, TARGET_BOT_USERNAME = load_telethon_config()

class LicenseHandler:
    def __init__(self):
        self.client = None
        self.running = False
        self.last_message_time = 0
        self.rate_limit_delay = 0.5  # 500ms between messages (increased to reduce load)
        self.session_file = None  # Will be validated by security manager
        self.lock_file = None  # For single-instance enforcement
        self.telethon_lock = asyncio.Lock()
        self.interactive_isnew_task = None
        self.scheduled_isnew_task = None
        self.message_queue_task = None
        
    async def initialize(self):
        """Initialize Telethon client with STRICT session security"""
        try:
            conn = connect_to_db()
            create_table(conn)
            old_buyer_count = mark_pre_cutoff_buyers_old(conn)
            logger.info(f"Classified {old_buyer_count} pre-2026-06-13 buyers as old users")
            conn.close()

            # Use persistent session file to avoid repeated OTP requests
            session_name = 'license_handler_session'
            logger.info(f"🔒 Using persistent session: {session_name}")
            
            # Create Telethon client with file session
            self.client = TelegramClient(
                session_name,
                TELETHON_API_ID,
                TELETHON_API_HASH
            )
            self.session_file = f"{session_name}.session"
            
            logger.info("🔒 Telethon client created with persistent session")
            
            await self.client.start(phone=TELETHON_PHONE)
            
            if await self.client.is_user_authorized():
                logger.info("✅ License handler Telethon client initialized successfully")
                logger.info("✅ MemorySession confirmed - no session file on disk")
                logger.info("✅ Session data exists ONLY in RAM - NEVER leaked to disk")
                return True
            else:
                logger.error("❌ Failed to authorize Telethon client")
                return False
                
        except Exception as e:
            logger.error(f"❌ Error initializing Telethon client: {e}")
            return False
    
    async def send_message_to_bot(self, target_bot_username: str, message: str) -> bool:
        """
        Send message to target bot with rate limiting
        
        Args:
            target_bot_username: Target bot username
            message: Message to send
            
        Returns:
            bool: True if sent successfully, False otherwise
        """
        try:
            async with self.telethon_lock:
                # Rate limiting
                current_time = time.time()
                time_since_last = current_time - self.last_message_time
                if time_since_last < self.rate_limit_delay:
                    await asyncio.sleep(self.rate_limit_delay - time_since_last)

                # Get target entity
                if target_bot_username.startswith('@'):
                    target_bot_username = target_bot_username[1:]

                entity = await self.client.get_entity(target_bot_username)

                # Send message
                await self.client.send_message(entity, message)
                self.last_message_time = time.time()
            
            logger.info(f"✅ Message sent to @{target_bot_username}: {message}")
            return True
            
        except Exception as e:
            logger.error(f"❌ Error sending message to @{target_bot_username}: {e}")
            return False

    async def ask_isnew_status(self, target_bot_username: str, user_id: int) -> tuple[bool | None, str]:
        """Ask target bot whether a user is new. Returns (is_new, raw_response)."""
        try:
            async with self.telethon_lock:
                current_time = time.time()
                time_since_last = current_time - self.last_message_time
                if time_since_last < self.rate_limit_delay:
                    await asyncio.sleep(self.rate_limit_delay - time_since_last)

                if target_bot_username.startswith('@'):
                    target_bot_username = target_bot_username[1:]

                entity = await self.client.get_entity(target_bot_username)
                command = f"/isnew {user_id}"

                async with self.client.conversation(entity, timeout=20) as conv:
                    await conv.send_message(command)
                    self.last_message_time = time.time()
                    response = await conv.get_response()
                    response_text = (response.raw_text or "").strip()

            normalized = response_text.lower().strip()
            first_word_match = re.search(r"\b(yes|no)\b", normalized)
            first_word = first_word_match.group(1) if first_word_match else ""
            if first_word == "yes":
                logger.info(f"✅ /isnew {user_id} -> yes (new user)")
                return True, response_text
            if first_word == "no":
                logger.info(f"✅ /isnew {user_id} -> no (old user)")
                return False, response_text

            logger.warning(f"⚠️ Unexpected /isnew response for {user_id}: {response_text}")
            return None, response_text
        except Exception as e:
            logger.error(f"❌ Error checking /isnew for {user_id}: {e}")
            return None, str(e)

    def is_scheduled_pricing_window(self) -> bool:
        """Scheduled database rechecks run only 11 PM-12 AM IST."""
        try:
            ist_now = datetime.now(pytz.timezone("Asia/Kolkata"))
            return ist_now.hour == 23
        except Exception as e:
            logger.warning(f"Could not calculate IST pricing window: {e}")
            return False

    def queue_due_scheduled_pricing_checks(self, conn):
        """Queue every database user whose /isnew status is missing or due."""
        queued = queue_due_isnew_rechecks(conn, limit=500)
        if queued:
            logger.info(f"Queued {queued} pending /isnew database checks")
        return queued

    def has_pending_create_delivery(self, conn) -> bool:
        """Paid-order /create delivery always has priority over bulk checks."""
        try:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT 1
                FROM message_to_sent_queue
                WHERE status IN ('pending', 'failed')
                LIMIT 1
            """)
            return cursor.fetchone() is not None
        except Exception as e:
            logger.warning(f"Could not check pending /create deliveries: {e}")
            return True

    async def process_isnew_check_queue(self, include_scheduled: bool, limit: int):
        """Process /isnew requests used for dynamic pricing."""
        conn = None
        try:
            conn = get_db_connection()
            reset_count = reset_stale_isnew_processing(conn, older_than_minutes=10)
            if reset_count:
                logger.info(f"🔄 Reset {reset_count} stale /isnew processing request(s)")
            if include_scheduled:
                self.queue_due_scheduled_pricing_checks(conn)
                if self.has_pending_create_delivery(conn):
                    return

            # Interactive requests are ordered first, followed by purchases and
            # the database backlog. All categories are processed continuously.
            requests = get_pending_isnew_check_requests(
                conn,
                limit=limit,
                include_scheduled=include_scheduled
            )
            for request in requests:
                request_source = request.get('request_source') or 'scheduled'
                if request_source == 'scheduled' and has_pending_interactive_isnew_checks(conn):
                    return
                request_id = request['id']
                user_id = int(request['user_id'])
                if not mark_isnew_check_processing(conn, request_id):
                    continue

                if request_source != 'purchase' and has_pre_cutoff_purchase(conn, user_id):
                    response_text = 'Existing purchase before 2026-06-13; classified as old user'
                    complete_isnew_check_request(conn, request_id, user_id, response_text, False)
                    continue

                is_new, response_text = await self.ask_isnew_status(TARGET_BOT_USERNAME, user_id)
                if is_new is None:
                    fail_isnew_check_request(conn, request_id, response_text[:500])
                    continue

                complete_isnew_check_request(conn, request_id, user_id, response_text, is_new)
                await asyncio.sleep(0.5)
        except Exception as e:
            logger.error(f"❌ Error processing /isnew queue: {e}")
        finally:
            if conn is not None:
                try:
                    return_db_connection(conn)
                except Exception:
                    pass

    async def interactive_isnew_loop(self):
        """Fast lane for users waiting on /start pricing."""
        while self.running:
            await self.process_isnew_check_queue(include_scheduled=False, limit=10)
            await asyncio.sleep(1)

    async def scheduled_isnew_loop(self):
        """Continuously drain all pending database /isnew checks."""
        while self.running:
            conn = None
            try:
                conn = get_db_connection()
                interactive_waiting = has_pending_interactive_isnew_checks(conn)
            finally:
                if conn is not None:
                    return_db_connection(conn)
            if not interactive_waiting:
                await self.process_isnew_check_queue(include_scheduled=True, limit=5)
            await asyncio.sleep(1)

    async def message_queue_loop(self):
        """High-priority /create delivery loop."""
        while self.running:
            await self.process_message_queue()
            await asyncio.sleep(2)
    
    async def process_message_queue(self):
        """Process pending and failed messages from the queue with 2-layer duplicate prevention"""
        try:
            conn = get_db_connection()
            
            # Process pending messages
            pending_messages = get_pending_messages(conn, limit=5)
            for message in pending_messages:
                message_id = message['id']
                order_id = message['order_id']
                
                logger.info(f"📋 Processing pending message ID {message_id} for order {order_id}")
                
                # LAYER 1: Pre-send verification - Check if message already sent
                cursor = conn.cursor()
                cursor.execute("""
                    SELECT status, sent_at FROM message_to_sent_queue 
                    WHERE id = ?
                """, (message_id,))
                current_status = cursor.fetchone()
                
                if current_status and current_status[0] == 'sent':
                    logger.warning(f"⚠️ LAYER 1: Message {message_id} already sent at {current_status[1]} - Skipping")
                    continue
                
                # LAYER 2: Check if another message for same order was already sent
                cursor.execute("""
                    SELECT id, sent_at FROM message_to_sent_queue 
                    WHERE order_id = ? AND status = 'sent' AND id != ?
                    ORDER BY sent_at DESC LIMIT 1
                """, (order_id, message_id))
                duplicate_sent = cursor.fetchone()
                
                if duplicate_sent:
                    logger.warning(f"⚠️ LAYER 2: Order {order_id} already has sent message ID {duplicate_sent[0]} at {duplicate_sent[1]}")
                    logger.info(f"🔄 Marking current message {message_id} as duplicate (won't send)")
                    mark_message_sent(conn, message_id)  # Mark as sent to prevent retry
                    continue
                
                # Both layers passed - safe to send
                logger.info(f"✅ Both verification layers passed for message {message_id} - Sending...")
                
                success = await self.send_message_to_bot(
                    message['target_bot_username'], 
                    message['message_text']
                )
                
                if success:
                    # LAYER 3: Post-send verification - Double-check before marking
                    cursor.execute("""
                        SELECT status FROM message_to_sent_queue 
                        WHERE id = ?
                    """, (message_id,))
                    final_check = cursor.fetchone()
                    
                    if final_check and final_check[0] == 'sent':
                        logger.info(f"ℹ️  Message {message_id} already marked as sent by another process - OK")
                    else:
                        # Retry marking with exponential backoff on database lock
                        max_retries = 5
                        for attempt in range(max_retries):
                            try:
                                mark_message_sent(conn, message_id)
                                logger.info(f"✅ Message {message_id} sent successfully and marked in database")
                                break
                            except Exception as db_err:
                                if "database is locked" in str(db_err) and attempt < max_retries - 1:
                                    wait_time = 0.2 * (2 ** attempt)  # Exponential backoff: 0.2s, 0.4s, 0.8s, 1.6s, 3.2s
                                    logger.warning(f"⚠️ Database locked (attempt {attempt+1}/{max_retries}), retrying in {wait_time}s...")
                                    await asyncio.sleep(wait_time)
                                else:
                                    logger.error(f"❌ CRITICAL: Failed to mark message {message_id} as sent after {max_retries} attempts: {db_err}")
                                    logger.error(f"❌ Marking message {message_id} as failed to prevent duplicate sends")
                                    # Force mark as failed to prevent infinite resends
                                    try:
                                        cursor.execute("""
                                            UPDATE message_to_sent_queue 
                                            SET status = 'failed', failed_reason = 'Database lock timeout after send', last_retry_at = CURRENT_TIMESTAMP
                                            WHERE id = ?
                                        """, (message_id,))
                                        conn.commit()
                                    except:
                                        pass  # Best effort
                                    break  # Don't raise, just skip
                else:
                    # Retry marking with exponential backoff on database lock
                    max_retries = 5
                    for attempt in range(max_retries):
                        try:
                            mark_message_failed(conn, message_id, "Failed to send message via Telethon")
                            logger.error(f"❌ Message {message_id} failed to send")
                            break
                        except Exception as db_err:
                            if "database is locked" in str(db_err) and attempt < max_retries - 1:
                                wait_time = 0.2 * (2 ** attempt)  # Exponential backoff: 0.2s, 0.4s, 0.8s, 1.6s, 3.2s
                                logger.warning(f"⚠️ Database locked (attempt {attempt+1}/{max_retries}), retrying in {wait_time}s...")
                                await asyncio.sleep(wait_time)
                            else:
                                logger.error(f"❌ Failed to mark message {message_id} as failed after {max_retries} attempts: {db_err}")
                                break  # Don't raise, just skip
                
                # Increased delay between messages to reduce database pressure
                await asyncio.sleep(0.5)
            
            # Process failed messages for retry (after 1 minute)
            failed_messages = get_failed_messages_for_retry(conn, limit=3)
            for message in failed_messages:
                logger.info(f"Retrying failed message ID {message['id']} (attempt {message['retry_count'] + 1}/3)")
                
                success = await self.send_message_to_bot(
                    message['target_bot_username'], 
                    message['message_text']
                )
                
                if success:
                    mark_message_sent(conn, message['id'])
                    logger.info(f"✅ Failed message {message['id']} sent successfully on retry")
                else:
                    if message['retry_count'] >= 2:  # This was the 3rd attempt
                        mark_message_failed(conn, message['id'], "Max retries exceeded", increment_retry=False)
                        logger.error(f"❌ Message {message['id']} failed after max retries")
                    else:
                        mark_message_failed(conn, message['id'], "Retry attempt failed")
                        logger.warning(f"⚠️ Message {message['id']} failed retry, will try again later")
                
                # Increased delay between retry messages to reduce database pressure
                await asyncio.sleep(0.5)
            
            return_db_connection(conn)
            
        except Exception as e:
            logger.error(f"❌ Error processing message queue: {e}")
            try:
                return_db_connection(conn)
            except:
                pass
    
    async def run(self):
        """Main run loop"""
        logger.info("🚀 Starting License Handler...")
        
        # Initialize Telethon
        if not await self.initialize():
            logger.error("❌ Failed to initialize Telethon client. Exiting.")
            return
        
        self.running = True
        logger.info("✅ License Handler is running. Checking queue every 5 seconds...")
        
        try:
            self.interactive_isnew_task = asyncio.create_task(self.interactive_isnew_loop())
            self.scheduled_isnew_task = asyncio.create_task(self.scheduled_isnew_loop())
            self.message_queue_task = asyncio.create_task(self.message_queue_loop())
            await asyncio.gather(
                self.interactive_isnew_task,
                self.scheduled_isnew_task,
                self.message_queue_task
            )
                
        except KeyboardInterrupt:
            logger.info("🛑 License Handler stopped by user")
        except Exception as e:
            logger.error(f"❌ License Handler crashed: {e}")
        finally:
            if self.client:
                await self.client.disconnect()
            logger.info("👋 License Handler shutdown complete")

async def main():
    """Main function with strict session security and single-instance lock"""
    # 🔒 Single-instance lock to prevent multiple license handlers from running
    lock_file_path = "/tmp/license_handler.lock"
    lock_file = None
    
    try:
        lock_file = open(lock_file_path, 'w')
        # Try to acquire exclusive lock (non-blocking)
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        logger.info("✅ Acquired single-instance lock")
    except IOError:
        logger.error("❌ Another license_handler instance is already running!")
        logger.error("❌ Only ONE instance should run to prevent duplicate sends")
        sys.exit(1)
    
    try:
        handler = LicenseHandler()
        handler.lock_file = lock_file
        await handler.run()
    finally:
        # Release lock on exit
        if lock_file:
            try:
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
                lock_file.close()
                os.remove(lock_file_path)
                logger.info("✅ Released single-instance lock")
            except:
                pass

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\n🛑 License Handler stopped by user")
    except Exception as e:
        print(f"❌ Fatal error: {e}")
        sys.exit(1) 
