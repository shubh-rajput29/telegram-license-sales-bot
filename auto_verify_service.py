#!/usr/bin/env python3
"""
🤖 Auto-Verification Service
=============================
Independent service that monitors database for new orders and automatically
verifies payments without blocking the main bot.

Architecture:
- Runs independently from main bot
- Monitors database for pending orders
- Attempts automatic payment verification
- Updates database with results
- Main bot reads status and notifies customers

Database Communication:
- Reads: orders table (pending orders)
- Writes: verification status, notification flags
- No direct bot interaction - fully decoupled
"""

import asyncio
import logging
import sqlite3
import time
import requests
from datetime import datetime, timedelta
from typing import Optional, Dict, Any
import sys
import os
from dotenv import load_dotenv

load_dotenv(override=True)

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('auto_verify_service.log'),
        logging.StreamHandler(sys.stdout)
    ]
)
logger = logging.getLogger(__name__)

# Configuration - INSTANT: Ultra-fast verification with rate limit protection
DB_PATH = "db/database.db"
USER_TOKEN = os.getenv("USER_TOKEN", "").strip()  # Payment API token loaded from .env
POLLING_INTERVAL = 0.8  # Check every 0.8 seconds (ultra-fast)
VERIFY_DELAY = 0.8  # Start checking 0.8s after QR code sent (as per requirement)
MAX_VERIFY_WINDOW = 5  # Check for payment for 5 minutes after creation
MAX_VERIFY_ATTEMPTS = 375  # 375 attempts in 5 minutes with 0.8s interval
RETRY_DELAY = 0.8  # 0.8 second between retry attempts (ultra-fast)
MAX_CONCURRENT_VERIFICATIONS = 10  # Process up to 10 orders in parallel (rate limit safe)

class AutoVerifyService:
    """Independent auto-verification service"""
    
    def __init__(self, db_path: str, user_token: str):
        self.db_path = db_path
        self.user_token = user_token
        self.running = False
        self.verified_count = 0
        self.failed_count = 0
        
    def get_db_connection(self, timeout=60.0):
        """Get database connection with timeout and WAL mode for concurrent access"""
        conn = sqlite3.connect(self.db_path, timeout=timeout, check_same_thread=False, isolation_level='DEFERRED')
        # Enable WAL mode for better concurrent access
        conn.execute('PRAGMA journal_mode=WAL')
        # Set busy timeout
        conn.execute(f'PRAGMA busy_timeout={int(timeout * 1000)}')
        conn.execute('PRAGMA cache_size=10000')
        return conn
    
    def get_pending_orders_for_auto_verify(self) -> list:
        """Get pending orders that need auto-verification with retry logic"""
        max_retries = 3
        for attempt in range(max_retries):
            try:
                conn = self.get_db_connection(timeout=30.0)
                cursor = conn.cursor()
                
                # Get orders that are:
                # 1. Status = 'pending'
                # 2. Not cancelled
                # 3. Created more than VERIFY_DELAY seconds ago
                # 4. Auto-verify attempts < MAX_VERIFY_ATTEMPTS
                # 5. Created within last 5 minutes (not expired)
                
                verify_after = (datetime.utcnow() - timedelta(seconds=VERIFY_DELAY)).strftime('%Y-%m-%d %H:%M:%S')
                expire_cutoff = (datetime.utcnow() - timedelta(minutes=MAX_VERIFY_WINDOW)).strftime('%Y-%m-%d %H:%M:%S')
                
                # First, find orders older than 5 minutes that should expire
                cursor.execute(
                    """
                    SELECT order_id, telegram_id, cashback_points_redeemed, cashback_restored, payment_verified_at
                    FROM orders
                    WHERE order_status = 'pending'
                        AND cancelled_at IS NULL
                        AND created_at < ?
                    """,
                    (expire_cutoff,)
                )
                to_expire = cursor.fetchall() or []
                # Restore points for those orders (if needed)
                for order_id, user_id, points_redeemed, restored_flag, verified_at in to_expire:
                    if (points_redeemed or 0) > 0 and not verified_at and (restored_flag or 0) == 0:
                        cursor.execute(
                            "UPDATE user_cashback_points SET total_points = total_points + ?, updated_at = CURRENT_TIMESTAMP WHERE user_id = ?",
                            (points_redeemed, user_id)
                        )
                        cursor.execute(
                            "INSERT INTO cashback_history (user_id, order_id, points_awarded, action_type, description) VALUES (?, ?, ?, 'restored', ?)",
                            (user_id, order_id, points_redeemed, 'Restored points from expired order')
                        )
                        cursor.execute("UPDATE orders SET cashback_restored = 1 WHERE order_id = ?", (order_id,))
                # Now expire them and mark auto-verify flags
                if to_expire:
                    order_ids = [r[0] for r in to_expire]
                    placeholders = ','.join(['?'] * len(order_ids))
                    cursor.execute(
                        f"UPDATE orders SET order_status = 'expired', auto_verify_failed = 1, auto_verify_failure_reason = 'Order expired after 5 minutes' WHERE order_id IN ({placeholders})",
                        order_ids
                    )
                    expired_count = cursor.rowcount
                else:
                    expired_count = 0
                if expired_count > 0:
                    logger.info(f"⏰ Expired {expired_count} orders older than 5 minutes")
                
                # Commit the expiration updates
                conn.commit()
                
                # Debug logging
                logger.info(f"🔍 Debug: verify_after={verify_after}, expire_cutoff={expire_cutoff}, MAX_VERIFY_ATTEMPTS={MAX_VERIFY_ATTEMPTS}")
                
                # Now get orders within the 5-minute verification window
                # Exclude orders that are already verified, completed, cancelled, or expired
                # ONLY verify orders where QR code was successfully sent (payment_message_id exists)
                # This ensures we only auto-verify orders where user received QR code
                cursor.execute("""
                    SELECT 
                        order_id, telegram_id, selected_licenses, amount, 
                        payment_url, upi_id, created_at, expires_at,
                        COALESCE(auto_verify_attempts, 0) as attempts,
                        COALESCE(last_auto_verify_attempt, '') as last_attempt
                    FROM orders
                    WHERE order_status = 'pending'
                        AND cancelled_at IS NULL
                        AND payment_verified_at IS NULL
                        AND auto_verified != 1
                        AND created_at <= ?
                        AND created_at >= ?
                        AND COALESCE(auto_verify_attempts, 0) < ?
                        AND payment_message_id IS NOT NULL
                    ORDER BY created_at ASC
                """, (verify_after, expire_cutoff, MAX_VERIFY_ATTEMPTS))
                
                rows = cursor.fetchall()
                logger.info(f"🔍 Debug: Found {len(rows)} orders matching criteria")
                
                orders = []
                for row in rows:
                    orders.append({
                        'order_id': row[0],
                        'telegram_id': row[1],
                        'selected_licenses': row[2],
                        'amount': row[3],
                        'payment_url': row[4],
                        'upi_id': row[5],
                        'created_at': row[6],
                        'expires_at': row[7],
                        'auto_verify_attempts': row[8],
                        'last_auto_verify_attempt': row[9]
                    })
                
                conn.close()
                return orders
            
            except sqlite3.OperationalError as e:
                if "database is locked" in str(e) and attempt < max_retries - 1:
                    wait_time = (attempt + 1) * 0.5  # 0.5s, 1.0s, 1.5s
                    logger.warning(f"Database locked, retrying in {wait_time}s (attempt {attempt + 1}/{max_retries})")
                    time.sleep(wait_time)
                    continue
                else:
                    logger.error(f"Error getting pending orders: {e}")
                    return []
            except Exception as e:
                logger.error(f"Error getting pending orders: {e}")
                return []
    
    def should_retry_verification(self, order: Dict) -> bool:
        """Check if enough time has passed since last verification attempt"""
        if not order.get('last_auto_verify_attempt'):
            return True
        
        try:
            last_attempt = datetime.fromisoformat(order['last_auto_verify_attempt'])
            time_since_last = datetime.utcnow() - last_attempt
            return time_since_last.total_seconds() >= RETRY_DELAY
        except:
            return True
    
    def increment_verify_attempts(self, order_id: str):
        """Increment the auto-verify attempt counter with retry"""
        max_retries = 3
        for attempt in range(max_retries):
            try:
                conn = self.get_db_connection(timeout=30.0)
                cursor = conn.cursor()
                
                cursor.execute("""
                    UPDATE orders
                    SET auto_verify_attempts = COALESCE(auto_verify_attempts, 0) + 1,
                        last_auto_verify_attempt = ?
                    WHERE order_id = ?
                """, (datetime.utcnow().isoformat(), order_id))
                
                conn.commit()
                conn.close()
                return  # Success
            except sqlite3.OperationalError as e:
                if "database is locked" in str(e) and attempt < max_retries - 1:
                    time.sleep((attempt + 1) * 0.5)
                    continue
                else:
                    logger.error(f"Error incrementing verify attempts for {order_id}: {e}")
                    return
            except Exception as e:
                logger.error(f"Error incrementing verify attempts for {order_id}: {e}")
                return
    
    def mark_order_verified(self, order_id: str, telegram_id: int, license_keys: str, order: Dict):
        """Mark order as verified with retry logic"""
        max_retries = 3
        for attempt in range(max_retries):
            try:
                conn = self.get_db_connection(timeout=30.0)
                cursor = conn.cursor()
                
                # Update order status
                cursor.execute("""
                    UPDATE orders
                    SET order_status = 'verified',
                        payment_verified_at = ?,
                        license_keys = ?,
                        auto_verified = 1,
                        needs_notification = 1
                    WHERE order_id = ?
                """, (datetime.utcnow().isoformat(), license_keys, order_id))
                
                conn.commit()
                
                # Award cashback points after successful payment verification.
                try:
                    from db.cashback_functions import award_cashback_points
                    cashback_result = award_cashback_points(conn, telegram_id, order.get('selected_licenses', 1), order_id)
                    logger.info(f"✅ Cashback awarded for order {order_id}: {cashback_result['points']} points")
                except Exception as e:
                    logger.error(f"Error awarding cashback for order {order_id}: {e}")
                
                # Add message to queue for bot-to-bot communication (like shubh.py does)
                try:
                    from db.functions import add_message_to_queue
                    message_text = f"/create {telegram_id} {order.get('selected_licenses', 1)}"
                    add_message_to_queue(conn, order_id, telegram_id, order.get('amount', 0), 
                                       order.get('selected_licenses', 1), license_keys, "@LicenseProviderBot", message_text)
                    logger.info(f"Added message to queue for order {order_id}")
                except Exception as e:
                    logger.error(f"Error adding message to queue: {e}")
                
                # Send notification with shorter format as requested
                try:
                    self.send_auto_verification_notification(order_id, telegram_id, order, license_keys)
                except Exception as e:
                    logger.error(f"Error sending notification: {e}")
                
                conn.close()
                
                logger.info(f"✅ Order {order_id} marked as verified")
                self.verified_count += 1
                return True
                
            except sqlite3.OperationalError as e:
                if "database is locked" in str(e) and attempt < max_retries - 1:
                    wait_time = (attempt + 1) * 0.5
                    logger.warning(f"Database locked in mark_order_verified, retrying in {wait_time}s (attempt {attempt + 1}/{max_retries})")
                    time.sleep(wait_time)
                    continue
                else:
                    logger.error(f"Error marking order {order_id} as verified: {e}")
                    return False
            except Exception as e:
                logger.error(f"Error marking order {order_id} as verified: {e}")
                return False
    
    def mark_verification_failed(self, order_id: str, reason: str = ""):
        """Mark that auto-verification failed with retry"""
        max_retries = 3
        for attempt in range(max_retries):
            try:
                conn = self.get_db_connection(timeout=30.0)
                cursor = conn.cursor()
                
                cursor.execute("""
                    UPDATE orders
                    SET auto_verify_failed = 1,
                        auto_verify_failure_reason = ?
                    WHERE order_id = ?
                """, (reason[:500], order_id))
                
                conn.commit()
                conn.close()
                
                logger.warning(f"⚠️ Order {order_id} auto-verification failed: {reason}")
                self.failed_count += 1
                return
                
            except sqlite3.OperationalError as e:
                if "database is locked" in str(e) and attempt < max_retries - 1:
                    time.sleep((attempt + 1) * 0.5)
                    continue
                else:
                    logger.error(f"Error marking verification failed for {order_id}: {e}")
                    return
            except Exception as e:
                logger.error(f"Error marking verification failed for {order_id}: {e}")
                return
    
    async def check_payment_status_api(self, order_id: str) -> Dict[str, Any]:
        """Check payment status using API"""
        try:
            api_url = "https://habibienterprises.in/api/check-order-status"
            data = {
                "user_token": self.user_token,
                "order_id": order_id
            }
            headers = {"Content-Type": "application/x-www-form-urlencoded"}
            
            response = requests.post(api_url, data=data, headers=headers, verify=False, timeout=10)
            
            if response.status_code == 200:
                result = response.json()
                return result
            else:
                logger.warning(f"API returned status {response.status_code} for order {order_id}")
                return None
        except Exception as e:
            logger.error(f"Error in payment4 status check: {e}")
            return False

    async def check_payment3_status(self, payment_url: str) -> bool:
        """Check payment3 status directly using the order3/payment-status endpoint"""
        try:
            # First, get the payment page HTML
            response = requests.get(payment_url, verify=False, timeout=10)
            if response.status_code != 200:
                logger.error(f"Failed to get payment3 page: {response.status_code}")
                return False

            # Extract payment3 details from HTML
            payment3_details = self.extract_payment3_details(response.text)
            if not payment3_details:
                logger.warning("Could not extract payment3 data, skipping direct check")
                return False

            # Always use the fixed URL for Payment3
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



    def extract_payment4_details(self, html_content: str) -> dict:
        """Extract payment4 status check details from payment page HTML"""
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

    def extract_payment3_details(self, html_content: str) -> dict:
        """Extract payment3 status check details from payment page HTML"""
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

    def extract_payment_status_details(self, html_content: str) -> dict:
        """Extract payment status check data from payment page HTML (Payment2)"""
        try:
            import re

            # Look for the byte_order_status in the data parameter
            pattern = r"data:\s*['\"]([^'\"]+)['\"]"
            match = re.search(pattern, html_content, re.DOTALL | re.IGNORECASE)
            if match:
                data = match.group(1)
                logger.info(f"Extracted payment2 data: {data}")
                return {
                    'data': data
                }

            # Alternative pattern for different format
            pattern2 = r"byte_order_status=([A-Z0-9]+)"
            match2 = re.search(pattern2, html_content, re.IGNORECASE)
            if match2:
                byte_order_status = match2.group(1)
                data = f"byte_order_status={byte_order_status}"
                logger.info(f"Extracted payment2 byte_order_status: {byte_order_status}")
                return {
                    'data': data
                }
            logger.warning("Could not extract payment2 data from HTML")
            return None
        except Exception as e:
            logger.error(f"Error extracting payment2 details: {e}")
            return None

    def extract_payment5_details(self, html_content: str) -> dict:
        """Extract payment5 status check details from payment page HTML"""
        try:
            import re

            # Look for the byte_order_status in the data parameter
            pattern = r"data:\s*['\"]([^'\"]+)['\"]"
            match = re.search(pattern, html_content, re.DOTALL | re.IGNORECASE)
            if match:
                data = match.group(1)
                logger.info(f"Extracted payment5 data: {data}")
                return {
                    'data': data
                }

            # Alternative pattern for different format
            pattern2 = r"byte_order_status=([A-Z0-9]+)"
            match2 = re.search(pattern2, html_content, re.IGNORECASE)
            if match2:
                byte_order_status = match2.group(1)
                data = f"byte_order_status={byte_order_status}"
                logger.info(f"Extracted payment5 byte_order_status: {byte_order_status}")
                return {
                    'data': data
                }
            logger.warning("Could not extract payment5 data from HTML")
            return None
        except Exception as e:
            logger.error(f"Error extracting payment5 details: {e}")
            return None

    async def check_payment2_status(self, payment_url: str) -> bool:
        """Check payment status directly using the payment page's status endpoint (Payment2)"""
        try:
            # First, get the payment page HTML
            response = requests.get(payment_url, verify=False, timeout=10)
            if response.status_code != 200:
                logger.error(f"Failed to get payment page: {response.status_code}")
                return False

            # Extract payment status details from HTML
            status_details = self.extract_payment_status_details(response.text)
            if not status_details:
                logger.warning("Could not extract payment2 data, skipping direct check")
                return False

            # Always use the fixed URL for Payment2
            fixed_url = "https://habibienterprises.in/order2/payment-status"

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
                    logger.warning(f"⚠️ Unknown payment2 status: {status_result}")
                    return False
            else:
                logger.error(f"Payment2 status check failed: {status_response.status_code}")
                return False
        except Exception as e:
            logger.error(f"Error in payment2 status check: {e}")
            return False

    def extract_payment9_details(self, html_content: str) -> dict:
        """Extract payment9 status check details from payment page HTML.
        Payment9 uses a JS object with 'order_id' and 'user_token' fields
        (not byte_order_status like payment3)."""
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

    async def check_payment9_status(self, payment_url: str) -> bool:
        """Check payment9 status directly using the order9/payment-status endpoint.
        Payment9 POSTs order_id + user_token (not byte_order_status)."""
        try:
            # First, get the payment page HTML
            response = requests.get(payment_url, verify=False, timeout=10)
            if response.status_code != 200:
                logger.error(f"Failed to get payment9 page: {response.status_code}")
                return False

            # Extract payment9 details from HTML
            payment9_details = self.extract_payment9_details(response.text)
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

    async def check_payment5_status(self, payment_url: str) -> bool:
        """Check payment5 status directly using the payment page's status endpoint"""
        try:
            # First, get the payment page HTML
            response = requests.get(payment_url, verify=False, timeout=10)
            if response.status_code != 200:
                logger.error(f"Failed to get payment5 page: {response.status_code}")
                return False

            # Extract payment5 details from HTML
            status_details = self.extract_payment5_details(response.text)
            if not status_details:
                logger.warning("Could not extract payment5 data, skipping direct check")
                return False

            # Always use the fixed URL for Payment5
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
                logger.info(f"Payment5 status check result: {status_result}")
                if status_result == 'success':
                    logger.info("✅ Payment5 status check: SUCCESS")
                    return True
                elif status_result == 'FAILURE':
                    logger.warning("❌ Payment5 status check: FAILURE")
                    return False
                else:
                    logger.warning(f"⚠️ Unknown payment5 status: {status_result}")
                    return False
            else:
                logger.error(f"Payment5 status check failed: {status_response.status_code}")
                return False
        except Exception as e:
            logger.error(f"Error in payment5 status check: {e}")
            return False

    async def check_payment_direct(self, payment_url: str) -> bool:
        """Enhanced direct payment status check with pattern-based routing"""
        try:
            # Detect payment URL pattern and use appropriate verification method
            if 'payment9/instant-pay' in payment_url:
                logger.info("🔍 Detected Payment9 URL pattern, using Payment9 verification")
                return await self.check_payment9_status(payment_url)
            elif 'payment5/instant-pay' in payment_url:
                logger.info("🔍 Detected Payment5 URL pattern, using Payment5 verification")
                return await self.check_payment5_status(payment_url)
            elif 'payment4/instant-pay' in payment_url:
                logger.info("🔍 Detected Payment4 URL pattern, using Payment4 verification")
                return await self.check_payment4_status(payment_url)
            elif 'payment3/instant-pay' in payment_url:
                logger.info("🔍 Detected Payment3 URL pattern, using Payment3 verification")
                return await self.check_payment3_status(payment_url)
            elif 'payment2' in payment_url:
                logger.info("🔍 Detected Payment2 URL pattern, using Payment2 verification")
                return await self.check_payment2_status(payment_url)
            else:
                logger.info("🔍 Unknown payment URL pattern, trying Payment2 verification as fallback")
                return await self.check_payment2_status(payment_url)
        except Exception as e:
            logger.error(f"Error in enhanced direct payment check: {e}")
            return False
    
    async def visit_payment_url_with_retries(self, payment_url: str) -> bool:
        """Visit payment URL to trigger payment processing with retry logic"""
        max_retries = 3
        for attempt in range(max_retries):
            try:
                logger.info(f"Visiting payment URL (attempt {attempt + 1}/{max_retries}): {payment_url}")
                response = requests.get(payment_url, verify=False, timeout=10)
                if response.status_code == 200:
                    logger.info("✅ Payment URL visited successfully")
                    return True
                else:
                    logger.warning(f"⚠️ Payment URL visit returned status: {response.status_code}")
                    if attempt == max_retries - 1:  # Last attempt
                        logger.error("❌ Failed to visit payment URL after all retries")
            except Exception as e:
                logger.warning(f"⚠️ Error visiting payment URL (attempt {attempt + 1}): {e}")
                if attempt == max_retries - 1:  # Last attempt
                    logger.error("❌ Failed to visit payment URL after all retries")
                else:
                    await asyncio.sleep(1)  # Wait 1 second before retry
        return False

    async def check_payment_status_api_with_retries(self, order_id: str) -> Dict[str, Any]:
        """Check payment status via API with retry logic"""
        api_url = "https://habibienterprises.in/api/check-order-status"
        data = {
            "user_token": self.user_token,
            "order_id": order_id
        }
        headers = {"Content-Type": "application/x-www-form-urlencoded"}
        max_retries = 3
        
        for attempt in range(max_retries):
            try:
                logger.info(f"Making API verification request (attempt {attempt + 1}/{max_retries})")
                response = requests.post(api_url, data=data, headers=headers, verify=False, timeout=10)
                if response.status_code == 200:
                    result = response.json()
                    logger.info(f"API response: {result}")
                    return result
                else:
                    logger.warning(f"API returned status {response.status_code} for order {order_id} (attempt {attempt + 1})")
                    if attempt == max_retries - 1:
                        logger.error(f"API verification failed after all retries for order {order_id}")
            except Exception as e:
                logger.error(f"Error in API verification (attempt {attempt + 1}): {e}")
                if attempt < max_retries - 1:
                    await asyncio.sleep(1)  # Wait before retry
        return None

    async def verify_order_payment(self, order: Dict) -> tuple[bool, Optional[str]]:
        """
        Enhanced order payment verification using manual verification logic
        
        Returns:
            tuple: (success: bool, license_keys: Optional[str])
        """
        order_id = order['order_id']
        payment_url = order.get('payment_url', '')
        
        logger.info(f"🔍 Attempting enhanced auto-verification for order {order_id}")
        
        # Increment attempt counter
        self.increment_verify_attempts(order_id)
        
        # Step 1: Visit payment URL to trigger payment processing (with retries)
        if payment_url:
            logger.info(f"  → Step 1: Visiting payment URL to trigger processing...")
            await self.visit_payment_url_with_retries(payment_url)
            
            # Wait for payment processing - INSTANT (0.3s)
            logger.info(f"  → Waiting 0.3 seconds for payment processing...")
            await asyncio.sleep(0.3)
        
        # Step 2: Check payment status directly using pattern-based verification
        direct_payment_success = False
        if payment_url:
            logger.info(f"  → Step 2: Checking payment status directly...")
            direct_payment_success = await self.check_payment_direct(payment_url)
            if direct_payment_success:
                logger.info("✅ Direct payment status check successful")
            else:
                logger.warning("⚠️ Direct payment status check failed or inconclusive")
        
        # Step 3: Check payment status via API with retries
        logger.info(f"  → Step 3: Checking payment status via API...")
        api_result = await self.check_payment_status_api_with_retries(order_id)
        
        # Determine if payment was successful from either direct check or API
        payment_successful = direct_payment_success
        
        if api_result and api_result.get('status') == 'success':
            result_data = api_result.get('result', {})
            
            # Check if order is already verified
            if result_data.get('order_status') == 'verified':
                license_keys = result_data.get('license_keys', '')
                logger.info(f"  ✅ Payment verified via API!")
                return True, license_keys
            
            # Check if payment is successful via API
            txn_status = result_data.get('txnStatus', '').upper()
            payment_status = result_data.get('status', '').upper()
            
            if (txn_status in ['SUCCESS', 'COMPLETED'] or 
                payment_status in ['SUCCESS', 'COMPLETED'] or
                result_data.get('payment_status') == 'success'):
                payment_successful = True
                logger.info(f"  ✅ Payment confirmed successful via API (txnStatus: {txn_status}, status: {payment_status})")
        
        # If payment is successful (either direct or API), try to get license keys INSTANTLY
        if payment_successful:
            logger.info(f"  → Payment successful, INSTANT license key generation...")
            await asyncio.sleep(0.3)  # INSTANT license key generation (0.3s)
            
            # Try API one more time to get license keys
            final_api_result = await self.check_payment_status_api_with_retries(order_id)
            if final_api_result and final_api_result.get('status') == 'success':
                final_result_data = final_api_result.get('result', {})
                if final_result_data.get('order_status') == 'verified':
                    license_keys = final_result_data.get('license_keys', '')
                    logger.info(f"  ✅ Payment verified with license keys!")
                    return True, license_keys
            
            # Payment successful - generate default keys INSTANTLY (whether API call succeeded or not)
            logger.info(f"  ✅ Payment successful, generating default license keys INSTANTLY...")
            default_license_keys = self.generate_license_keys(order)
            return True, default_license_keys
        
        logger.info(f"  ❌ Payment not verified yet for order {order_id}")
        return False, None
    
    def generate_license_keys(self, order: Dict) -> str:
        """Generate license keys the same way as shubh.py does"""
        try:
            import json
            order_id = order.get('order_id', 'UNKNOWN')
            selected_licenses = order.get('selected_licenses', 1)
            
            # Generate license keys in the same format as shubh.py
            license_keys = json.dumps([f"LICENSE_{order_id}_{i}" for i in range(selected_licenses)])
            
            logger.info(f"Generated {selected_licenses} license keys for order {order_id}")
            return license_keys
            
        except Exception as e:
            logger.error(f"Error generating license keys: {e}")
            return json.dumps([f"LICENSE_{order.get('order_id', 'UNKNOWN')}_0"])
    
    def send_auto_verification_notification(self, order_id: str, telegram_id: int, order: Dict, license_keys: str):
        """Send auto-verification notification with shorter format as requested"""
        try:
            # This function would integrate with the Telegram bot to send notifications
            # For now, we'll log the notification that would be sent
            
            selected_licenses = order.get('selected_licenses', 1)
            amount = order.get('amount', 0)
            
            # Check if user received cashback for this order
            cashback_info = self.check_order_cashback(order_id, telegram_id)
            has_cashback = cashback_info['points'] > 0
            
            # Base notification text
            notification_text = (
                f"✅ Payment Verified Automatically!\n\n"
                f"🎉 Great news! Your payment has been automatically verified!\n\n"
                f"📦 Order Details:\n"
                f"• Order ID: {order_id}\n"
                f"• TOKEN: {selected_licenses}\n"
                f"• Amount: ₹{amount}"
            )
            
            # Add cashback info if applicable
            if has_cashback:
                notification_text += f"\n\n🎁 Cashback Earned: +{cashback_info['points']} points!"
            
            logger.info(f"Auto-verification notification for order {order_id}:")
            logger.info(f"To: {telegram_id}")
            logger.info(f"Message: {notification_text}")
            
            # Log cashback GIF info if applicable
            if has_cashback:
                gif_path = "uploads/cashback_gif.gif"
                logger.info(f"Cashback detected! Would send GIF: {gif_path}")
                logger.info(f"Cashback details: {cashback_info}")
            
            # Notifications are sent by the main bot process after it reads the
            # verification flags from the shared database.
            
        except Exception as e:
            logger.error(f"Error preparing notification for order {order_id}: {e}")
    
    def check_order_cashback(self, order_id: str, telegram_id: int) -> Dict:
        """Check if user received cashback points for this order"""
        try:
            conn = self.get_db_connection()
            cursor = conn.cursor()
            
            # Check cashback_history for this order
            cursor.execute("""
                SELECT points_awarded, action_type, description
                FROM cashback_history 
                WHERE order_id = ? AND user_id = ? AND action_type = 'points_earned'
                ORDER BY timestamp DESC
                LIMIT 1
            """, (order_id, telegram_id))
            
            result = cursor.fetchone()
            conn.close()
            
            if result:
                points_awarded, action_type, description = result
                return {
                    'points': points_awarded,
                    'action_type': action_type,
                    'description': description
                }
            else:
                return {'points': 0, 'action_type': None, 'description': None}
                
        except Exception as e:
            logger.error(f"Error checking cashback for order {order_id}: {e}")
            return {'points': 0, 'action_type': None, 'description': None}
            return "LICENSE-PENDING-CONTACT-SUPPORT"
    
    async def process_order(self, order: Dict):
        """Process a single order for auto-verification"""
        order_id = order['order_id']
        
        # Double-check order status before processing to prevent duplicate processing
        conn = self.get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT order_status FROM orders WHERE order_id = ?", (order_id,))
        current_status = cursor.fetchone()
        conn.close()
        
        if not current_status or current_status[0] != 'pending':
            logger.info(f"🔄 Skipping order {order_id} - status is {current_status[0] if current_status else 'not found'}")
            return
        
        # Check if we should retry (enough time passed since last attempt)
        if not self.should_retry_verification(order):
            return
        
        try:
            # Attempt verification
            success, license_keys = await self.verify_order_payment(order)
            
            if success and license_keys:
                # Double-check status again before marking as verified to prevent race conditions
                conn = self.get_db_connection()
                cursor = conn.cursor()
                cursor.execute("SELECT order_status FROM orders WHERE order_id = ?", (order_id,))
                final_status = cursor.fetchone()
                
                if final_status and final_status[0] == 'pending':
                    conn.close()
                    # Mark as verified in database
                    verification_success = self.mark_order_verified(order_id, order['telegram_id'], license_keys, order)
                    if verification_success:
                        logger.info(f"✅ Successfully auto-verified order {order_id}")
                    else:
                        logger.error(f"❌ Failed to mark order {order_id} as verified in database")
                else:
                    conn.close()
                    logger.info(f"🔄 Order {order_id} already processed (status: {final_status[0] if final_status else 'not found'})")
            else:
                # Check if max attempts reached
                if order['auto_verify_attempts'] + 1 >= MAX_VERIFY_ATTEMPTS:
                    self.mark_verification_failed(
                        order_id, 
                        f"Max attempts ({MAX_VERIFY_ATTEMPTS}) reached without success"
                    )
                    logger.warning(f"⚠️ Max attempts reached for order {order_id}")
                
        except Exception as e:
            logger.error(f"Error processing order {order_id}: {e}")
            if order['auto_verify_attempts'] + 1 >= MAX_VERIFY_ATTEMPTS:
                self.mark_verification_failed(order_id, f"Error: {str(e)[:200]}")
    
    async def run_cycle(self):
        """Run one verification cycle with parallel processing for speed"""
        try:
            # Get orders that need verification
            orders = self.get_pending_orders_for_auto_verify()
            
            if orders:
                logger.info(f"📋 Found {len(orders)} order(s) to process in parallel")
                
                # Process orders in parallel with semaphore to control concurrency
                semaphore = asyncio.Semaphore(MAX_CONCURRENT_VERIFICATIONS)
                
                async def process_with_limit(order):
                    async with semaphore:
                        await self.process_order(order)
                
                # Process all orders concurrently
                await asyncio.gather(
                    *[process_with_limit(order) for order in orders],
                    return_exceptions=True
                )
                logger.info(f"✅ Completed parallel processing of {len(orders)} orders")
            
        except Exception as e:
            logger.error(f"Error in verification cycle: {e}")
    
    async def run(self):
        """Main service loop"""
        self.running = True
        logger.info("🚀 Auto-Verification Service Started")
        logger.info(f"   Polling interval: {POLLING_INTERVAL}s")
        logger.info(f"   Verify delay: {VERIFY_DELAY}s")
        logger.info(f"   Max attempts: {MAX_VERIFY_ATTEMPTS}")
        logger.info(f"   Database: {self.db_path}")
        
        cycle_count = 0
        
        while self.running:
            try:
                cycle_count += 1
                logger.info(f"\n{'='*60}")
                logger.info(f"🔄 Cycle #{cycle_count} - {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S')}")
                logger.info(f"📊 Stats: {self.verified_count} verified | {self.failed_count} failed")
                logger.info(f"{'='*60}")
                
                await self.run_cycle()
                
                # Wait before next cycle
                await asyncio.sleep(POLLING_INTERVAL)
                
            except KeyboardInterrupt:
                logger.info("\n⚠️ Received interrupt signal")
                self.running = False
                break
            except Exception as e:
                logger.error(f"Error in main loop: {e}")
                await asyncio.sleep(POLLING_INTERVAL)
        
        logger.info("🛑 Auto-Verification Service Stopped")
        logger.info(f"📊 Final Stats: {self.verified_count} verified | {self.failed_count} failed")
    
    def stop(self):
        """Stop the service"""
        self.running = False


async def main():
    """Entry point"""
    # Check if database exists
    if not os.path.exists(DB_PATH):
        logger.error(f"❌ Database not found: {DB_PATH}")
        logger.error("   Make sure the bot database exists before starting this service")
        return
    
    if not USER_TOKEN:
        logger.error("❌ USER_TOKEN is missing. Set USER_TOKEN in your environment or .env file.")
        return

    # Create and run service
    service = AutoVerifyService(DB_PATH, USER_TOKEN)
    
    try:
        await service.run()
    except KeyboardInterrupt:
        logger.info("\n⚠️ Shutting down gracefully...")
        service.stop()


if __name__ == "__main__":
    print("""
    ╔══════════════════════════════════════════════════════════╗
    ║                                                          ║
    ║        🤖 LicenseHub Auto-Verification Service 🤖          ║
    ║                                                          ║
    ║  Monitors database for new orders and automatically     ║
    ║  verifies payments without blocking the main bot        ║
    ║                                                          ║
    ╚══════════════════════════════════════════════════════════╝
    """)
    
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\n👋 Service terminated by user")
    except Exception as e:
        print(f"\n❌ Service crashed: {e}")
        logger.exception("Service crashed with exception:")
