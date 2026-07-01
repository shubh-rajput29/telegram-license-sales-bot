"""
🔗 Auto-Verification Bot Integration
=====================================
Helper module for main bot to integrate with auto-verification service.

This module provides functions for the main bot to:
- Check for auto-verified orders that need notification
- Send success notifications to customers
- Handle notification delivery
- Track notification status

The bot polls this module periodically to check if any orders
have been auto-verified and need customer notification.
"""

import sqlite3
import logging
import asyncio
from datetime import datetime
from typing import List, Dict, Optional
from telegram import Update
from telegram.ext import ContextTypes
from telegram.constants import ParseMode

logger = logging.getLogger(__name__)

DB_PATH = "db/database.db"


def get_orders_needing_notification() -> List[Dict]:
    """
    Get orders that have been auto-verified and need customer notification
    
    Returns:
        List of order dictionaries that need notification
    """
    max_retries = 3
    for attempt in range(max_retries):
        try:
            conn = sqlite3.connect(DB_PATH, timeout=60.0, check_same_thread=False, isolation_level='DEFERRED')
            conn.execute('PRAGMA journal_mode=WAL')
            conn.execute('PRAGMA busy_timeout=60000')
            conn.execute('PRAGMA cache_size=10000')
            cursor = conn.cursor()
            
            cursor.execute("""
                SELECT 
                    order_id, telegram_id, selected_licenses, amount,
                    license_keys, payment_verified_at, auto_verified,
                    payment_message_id, existing_order_message_id,
                    COALESCE(is_gift, 0) as is_gift,
                    recipient_user_id,
                    recipient_username,
                    gifter_user_id
                FROM orders
                WHERE order_status = 'verified'
                    AND needs_notification = 1
                    AND auto_verified = 1
                ORDER BY payment_verified_at ASC
            """)
            
            orders = []
            for row in cursor.fetchall():
                orders.append({
                    'order_id': row[0],
                    'telegram_id': row[1],
                    'selected_licenses': row[2],
                    'amount': row[3],
                    'license_keys': row[4],
                    'payment_verified_at': row[5],
                    'auto_verified': row[6],
                    'payment_message_id': row[7],
                    'existing_order_message_id': row[8],
                    'is_gift': row[9],
                    'recipient_user_id': row[10],
                    'recipient_username': row[11],
                    'gifter_user_id': row[12]
                })
            
            conn.close()
            return orders
            
        except sqlite3.OperationalError as e:
            if "database is locked" in str(e) and attempt < max_retries - 1:
                import time
                wait_time = (attempt + 1) * 0.5
                logger.warning(f"Database locked in get_orders_needing_notification, retrying in {wait_time}s (attempt {attempt + 1}/{max_retries})")
                time.sleep(wait_time)
                continue
            else:
                logger.error(f"Error getting orders needing notification: {e}")
                return []
        except Exception as e:
            logger.error(f"Error getting orders needing notification: {e}")
            return []


def mark_notification_sent(order_id: str, success: bool = True):
    """
    Mark that notification has been sent for an order
    
    Args:
        order_id: Order ID
        success: Whether notification was sent successfully
    """
    max_retries = 3
    for attempt in range(max_retries):
        try:
            conn = sqlite3.connect(DB_PATH, timeout=60.0, check_same_thread=False, isolation_level='DEFERRED')
            conn.execute('PRAGMA journal_mode=WAL')
            conn.execute('PRAGMA busy_timeout=60000')
            conn.execute('PRAGMA cache_size=10000')
            cursor = conn.cursor()
            
            cursor.execute("""
                UPDATE orders
                SET needs_notification = 0,
                    notification_sent_at = ?
                WHERE order_id = ?
            """, (datetime.now().isoformat(), order_id))
            
            conn.commit()
            conn.close()
            
            logger.info(f"✅ Marked notification {'sent' if success else 'failed'} for order {order_id}")
            return
            
        except sqlite3.OperationalError as e:
            if "database is locked" in str(e) and attempt < max_retries - 1:
                import time
                time.sleep((attempt + 1) * 0.5)
                continue
            else:
                logger.error(f"Error marking notification sent for {order_id}: {e}")
                return
        except Exception as e:
            logger.error(f"Error marking notification sent for {order_id}: {e}")
            return


async def check_and_send_cashback_message(context: ContextTypes.DEFAULT_TYPE, order: Dict) -> bool:
    """
    Check if user received cashback for the order and send separate cashback message with GIF
    
    Args:
        context: Telegram context
        order: Order dictionary with details
        
    Returns:
        bool: True if cashback message sent successfully (or no cashback to send)
    """
    try:
        telegram_id = order['telegram_id']
        order_id = order['order_id']
        
        # Check if cashback notification already sent for this order to prevent duplicates
        conn = sqlite3.connect(DB_PATH, timeout=60.0, check_same_thread=False, isolation_level='DEFERRED')
        conn.execute('PRAGMA journal_mode=WAL')
        conn.execute('PRAGMA busy_timeout=60000')
        conn.execute('PRAGMA cache_size=10000')
        cursor = conn.cursor()
        
        cursor.execute("""
            SELECT cashback_notification_sent FROM orders
            WHERE order_id = ?
        """, (order_id,))
        
        result = cursor.fetchone()
        if result and result[0] == 1:
            # Cashback notification already sent for this order
            logger.info(f"⏭️ Cashback notification already sent for order {order_id}, skipping")
            conn.close()
            return True
        
        # Check if user received cashback for this order
        cursor.execute("""
            SELECT points_awarded, description
            FROM cashback_history 
            WHERE order_id = ? AND user_id = ? AND action_type = 'points_earned'
            ORDER BY timestamp DESC
            LIMIT 1
        """, (order_id, telegram_id))
        
        cashback_result = cursor.fetchone()
        
        if not cashback_result or cashback_result[0] <= 0:
            # No cashback for this order, mark as sent and return
            logger.info(f"⚠️ No cashback found for order {order_id}")
            cursor.execute("""
                UPDATE orders
                SET cashback_notification_sent = 1
                WHERE order_id = ?
            """, (order_id,))
            conn.commit()
            conn.close()
            return True
        
        points_awarded = cashback_result[0]
        description = cashback_result[1] or "Cashback on your purchase"
        
        # Get user's total points
        cursor.execute("""
            SELECT COALESCE(SUM(CASE 
                WHEN action_type = 'points_earned' THEN points_awarded 
                WHEN action_type = 'points_redeemed' THEN -points_awarded 
                ELSE 0 
            END), 0) as total_points
            FROM cashback_history
            WHERE user_id = ?
        """, (telegram_id,))
        total_points = cursor.fetchone()[0]
        
        # Format cashback message
        cashback_message = (
            f"🎉 <b>Congratulations! You've Earned Cashback!</b> 🎁\n\n"
            f"💰 <b>Cashback Earned:</b> {points_awarded} points\n"
            f"💎 <b>Total Balance:</b> {total_points} points\n\n"
            f"📝 <i>{description}</i>\n\n"
            f"✨ Use /points to check your rewards balance anytime!\n"
            f"🎯 Redeem points for amazing rewards!"
        )
        
        # Send the cashback GIF
        gif_path = "uploads/cashback_gif.gif"
        try:
            with open(gif_path, 'rb') as gif_file:
                await context.bot.send_animation(
                    chat_id=telegram_id,
                    animation=gif_file,
                    caption=cashback_message,
                    parse_mode=ParseMode.HTML
                )
            logger.info(f"🎉 Sent cashback message with GIF for order {order_id} to user {telegram_id} ({points_awarded} points)")
            
            # Mark cashback notification as sent
            cursor.execute("""
                UPDATE orders
                SET cashback_notification_sent = 1
                WHERE order_id = ?
            """, (order_id,))
            conn.commit()
            conn.close()
            return True
        except FileNotFoundError:
            # If GIF not found, send text message only
            logger.warning(f"⚠️ Cashback GIF not found at {gif_path}, sending text only")
            try:
                await context.bot.send_message(
                    chat_id=telegram_id,
                    text=cashback_message,
                    parse_mode=ParseMode.HTML
                )
                
                # Mark cashback notification as sent
                cursor.execute("""
                    UPDATE orders
                    SET cashback_notification_sent = 1
                    WHERE order_id = ?
                """, (order_id,))
                conn.commit()
                conn.close()
                return True
            except Exception as send_error:
                conn.close()
                # Handle flood control or other send errors
                if "Flood control exceeded" in str(send_error) or "Too Many Requests" in str(send_error):
                    logger.warning(f"⚠️ Flood control hit for order {order_id}. Cashback was awarded but message couldn't be sent immediately. User can check /points")
                    return True  # Return True because cashback was awarded, just message failed
                else:
                    raise  # Re-raise other errors
        
    except Exception as e:
        try:
            # Try to close connection if still open
            if 'conn' in locals():
                conn.close()
        except:
            pass
        
        # Handle flood control errors gracefully
        if "Flood control exceeded" in str(e) or "Too Many Requests" in str(e):
            logger.warning(f"⚠️ Flood control exceeded for order {order_id}. Cashback points were awarded successfully. User can check balance with /points")
            return True  # Return True because the cashback was already awarded to database
        else:
            logger.error(f"Error sending cashback message for order {order_id}: {e}")
            return False


async def send_auto_verify_notification(context: ContextTypes.DEFAULT_TYPE, order: Dict) -> bool:
    """
    Send notification to customer about auto-verified order
    Then send separate cashback message if applicable
    For gift orders, sends notifications to both gifter and recipient
    
    Args:
        context: Telegram context
        order: Order dictionary with details
        
    Returns:
        bool: True if notification sent successfully
    """
    try:
        telegram_id = order['telegram_id']
        order_id = order['order_id']
        license_keys = order['license_keys']
        licenses_count = order['selected_licenses']
        amount = order['amount']
        is_gift = order.get('is_gift', 0)
        recipient_user_id = order.get('recipient_user_id')
        recipient_username = order.get('recipient_username')
        
        # CRITICAL: Set database flag to stop countdown timer AND delete QR message immediately
        # This prevents flood control errors by stopping the timer that updates messages every second
        try:
            conn = sqlite3.connect(DB_PATH)
            cursor = conn.cursor()
            cursor.execute("""
                UPDATE orders 
                SET countdown_stopped = 1 
                WHERE order_id = ?
            """, (order_id,))
            conn.commit()
            conn.close()
            logger.info(f"⏹️ Set countdown_stopped flag for order {order_id}")
        except Exception as db_error:
            logger.warning(f"Could not set countdown_stopped flag for order {order_id}: {db_error}")
        
        # IMMEDIATELY DELETE QR MESSAGE before sending success notification
        payment_message_id = order.get('payment_message_id')
        existing_order_message_id = order.get('existing_order_message_id')
        
        if payment_message_id:
            try:
                await context.bot.delete_message(
                    chat_id=telegram_id,
                    message_id=payment_message_id
                )
                logger.info(f"🗑️ INSTANT DELETE: Removed payment QR {payment_message_id} for order {order_id}")
            except Exception as e:
                logger.warning(f"Could not delete payment message {payment_message_id}: {e}")
        
        if existing_order_message_id:
            try:
                await context.bot.delete_message(
                    chat_id=telegram_id,
                    message_id=existing_order_message_id
                )
                logger.info(f"🗑️ INSTANT DELETE: Removed existing order message {existing_order_message_id} for order {order_id}")
            except Exception as e:
                logger.warning(f"Could not delete existing order message {existing_order_message_id}: {e}")
        
        # Check if this is a gift order
        if is_gift and recipient_user_id:
            # GIFT ORDER - Send notifications to both gifter and recipient
            
            # 1. Notification to GIFTER (payer)
            recipient_display = f"@{recipient_username}" if recipient_username and not recipient_username.startswith('User') else f"User ID: {recipient_user_id}"
            # Use real newlines so Telegram renders line breaks correctly
            gifter_message = (
                f"✅ <b>Gift Delivered Successfully! 🎁</b>\n\n"
                f"Your gift of <b>{licenses_count} TOKEN</b> has been delivered to {recipient_display}\n\n"
                f"📦 <b>Order Details:</b>\n"
                f"• TOKEN: {licenses_count}\n"
                f"• Amount Paid: ₹{amount}\n"
                f"• Order ID: <code>{order_id}</code>\n\n"
                f"Thank you for spreading the joy! 🎉"
            )
            
            await context.bot.send_message(
                chat_id=telegram_id,
                text=gifter_message,
                parse_mode=ParseMode.HTML
            )
            logger.info(f"✅ Sent gift delivery notification to gifter {telegram_id} for order {order_id}")
            
            # 2. Notification to RECIPIENT (with license keys)
            import json
            try:
                keys_list = json.loads(license_keys)
                keys_formatted = "\n".join([f"{i+1}. <code>{key}</code>" for i, key in enumerate(keys_list)])
            except:
                keys_formatted = f"<code>{license_keys}</code>"
            
            # Use real newlines so Telegram renders line breaks correctly
            recipient_message = (
                f"🎁 <b>You've Received a Gift!</b>\n\n"
                f"Someone has gifted you <b>{licenses_count} TOKEN</b>! 🎉\n\n"
                f"🪙 <b>Your TOKEN:</b>\n"
                f"{keys_formatted}\n\n"
                f"📦 <b>Order ID:</b> <code>{order_id}</code>\n\n"
                f"Enjoy! 🎊"
            )
            
            await context.bot.send_message(
                chat_id=recipient_user_id,
                text=recipient_message,
                parse_mode=ParseMode.HTML
            )
            logger.info(f"✅ Sent gift license keys to recipient {recipient_user_id} for order {order_id}")
            
        else:
            # REGULAR ORDER - Send notification to buyer
            # Use real newlines so Telegram renders line breaks correctly
            message = (
                f"✅ <b>Payment Successful ho gaya! 🎉</b>\n\n"
                f"📦 <b>Order Details:</b>\n"
                f"• TOKEN: {licenses_count} TOKEN\n"
                f"• Amount: ₹{amount}\n"
                f"• Order ID: <code>{order_id}</code>\n\n"
                f"Thank you for your purchase! 🙏"
            )
            
            # Send the success notification
            await context.bot.send_message(
                chat_id=telegram_id,
                text=message,
                parse_mode=ParseMode.HTML
            )
            
            logger.info(f"✅ Sent auto-verify notification for order {order_id} to user {telegram_id}")
        
        # QR message already deleted at the beginning for instant response
        # Just send cashback message with minimal delay
        import asyncio
        await asyncio.sleep(1.0)  # Reduced from 2.5s to 1.0s
        
        # Send separate cashback message if applicable
        await check_and_send_cashback_message(context, order)
        
        return True
        
    except Exception as e:
        logger.error(f"Error sending auto-verify notification: {e}")
        return False


async def check_and_notify_auto_verified_orders(context: ContextTypes.DEFAULT_TYPE):
    """
    Check for auto-verified orders and send notifications IN PARALLEL
    Runs every 4 seconds without blocking other bot operations
    Uses semaphore to prevent rate limits and reduce log spam
    
    Args:
        context: Telegram context
    """
    try:
        # Get orders that need notification
        orders = get_orders_needing_notification()
        
        if not orders:
            # No orders to process - don't log anything to reduce spam
            return
        
        logger.info(f"📬 Found {len(orders)} auto-verified order(s) - processing in parallel")
        
        # Use semaphore to limit concurrent notifications (prevent rate limit)
        # Telegram allows ~30 messages/second, so 3 concurrent with delays is safe
        semaphore = asyncio.Semaphore(3)  # Max 3 notifications at once (rate limit protection)
        
        async def process_notification_with_limit(order, delay_seconds=0):
            """Process single notification with rate limit protection"""
            # Stagger notifications to avoid rate limits
            if delay_seconds > 0:
                await asyncio.sleep(delay_seconds)
            
            async with semaphore:
                try:
                    success = await send_auto_verify_notification(context, order)
                    mark_notification_sent(order['order_id'], success)
                except Exception as e:
                    logger.error(f"Error processing notification for {order['order_id']}: {e}")
                    mark_notification_sent(order['order_id'], False)
        
        # Process all orders in parallel with semaphore control and staggered delays
        # Add 0.3s delay between each notification to avoid rate limits
        tasks = [
            process_notification_with_limit(order, idx * 0.3) 
            for idx, order in enumerate(orders)
        ]
        await asyncio.gather(*tasks, return_exceptions=True)
        
        logger.info(f"✅ Completed parallel processing of {len(orders)} notifications")
        
    except Exception as e:
        logger.error(f"Error in check_and_notify_auto_verified_orders: {e}")


def get_auto_verify_stats() -> Dict:
    """
    Get statistics about auto-verification
    
    Returns:
        Dictionary with stats
    """
    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        
        # Total auto-verified orders
        cursor.execute("SELECT COUNT(*) FROM orders WHERE auto_verified = 1")
        total_auto_verified = cursor.fetchone()[0]
        
        # Auto-verified today
        cursor.execute("""
            SELECT COUNT(*) FROM orders 
            WHERE auto_verified = 1 
                AND DATE(payment_verified_at) = DATE('now')
        """)
        auto_verified_today = cursor.fetchone()[0]
        
        # Failed auto-verifications
        cursor.execute("SELECT COUNT(*) FROM orders WHERE auto_verify_failed = 1")
        failed_attempts = cursor.fetchone()[0]
        
        # Pending notifications
        cursor.execute("SELECT COUNT(*) FROM orders WHERE needs_notification = 1")
        pending_notifications = cursor.fetchone()[0]
        
        conn.close()
        
        return {
            'total_auto_verified': total_auto_verified,
            'auto_verified_today': auto_verified_today,
            'failed_attempts': failed_attempts,
            'pending_notifications': pending_notifications
        }
        
    except Exception as e:
        logger.error(f"Error getting auto-verify stats: {e}")
        return {
            'total_auto_verified': 0,
            'auto_verified_today': 0,
            'failed_attempts': 0,
            'pending_notifications': 0
        }


async def admin_auto_verify_status_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    Admin command to check auto-verification status
    Usage: /autoverifystatus
    """
    try:
        stats = get_auto_verify_stats()
        
        message = (
            f"🤖 <b>Auto-Verification Status</b>\n\n"
            f"📊 <b>Statistics:</b>\n"
            f"• Total Auto-Verified: {stats['total_auto_verified']}\n"
            f"• Auto-Verified Today: {stats['auto_verified_today']}\n"
            f"• Failed Attempts: {stats['failed_attempts']}\n"
            f"• Pending Notifications: {stats['pending_notifications']}\n\n"
            f"ℹ️ Auto-verification service monitors new orders\n"
            f"and automatically verifies payments in the background."
        )
        
        await update.message.reply_text(message, parse_mode=ParseMode.HTML)
        
    except Exception as e:
        logger.error(f"Error in auto-verify status command: {e}")
        await update.message.reply_text(
            "❌ Error getting auto-verification status",
            parse_mode=ParseMode.HTML
        )
