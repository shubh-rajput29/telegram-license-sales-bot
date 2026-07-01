#!/usr/bin/env python3
"""
Cashback System Commands
User and Admin commands for cashback points management
"""

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes
from telegram.constants import ParseMode
from db.functions import get_db_connection, return_db_connection
from db.cashback_functions import (
    get_user_points, get_user_cashback_stats, get_cashback_history, initialize_user_points,
    get_redemption_threshold
)
import sqlite3
from datetime import datetime, timedelta
import sys
import os

# Import revenue protection
try:
    sys.path.append(os.path.dirname(os.path.abspath(__file__)))
    from revenue_protection import revenue_protector
    REVENUE_PROTECTION_AVAILABLE = True
except ImportError:
    REVENUE_PROTECTION_AVAILABLE = False


# User Commands

async def points_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    User command to check cashback points balance
    Usage: /points
    """
    user_id = update.effective_user.id
    
    try:
        conn = get_db_connection()
        
        # Check if cashback system is enabled
        cursor = conn.cursor()
        cursor.execute("""
            SELECT setting_value FROM system_settings 
            WHERE setting_key = 'cashback_enabled'
        """)
        result = cursor.fetchone()
        cashback_enabled = result[0].lower() == 'true' if result else True
        
        stats = get_user_cashback_stats(conn, user_id)
        return_db_connection(conn)
        
        # If cashback is disabled and user has NO history, show a simple unavailable message
        if not cashback_enabled and stats['lifetime_points'] == 0:
            await update.message.reply_text(
                "⚠️ <b>Cashback Temporarily Paused</b>\n\n"
                "The cashback rewards system is currently turned off for new purchases.\n\n"
                "🔄 Please try again later or contact support for more information.",
                parse_mode=ParseMode.HTML,
            )
            return

        # If user has 0 lifetime points (never received cashback), show how to earn
        if stats['lifetime_points'] == 0 and stats['total_points'] == 0:
            threshold = get_redemption_threshold(conn)
            await update.message.reply_text(
                "💰 <b>No Cashback Yet</b>\n\n"
                "You haven't earned any cashback points yet.\n\n"
                "🎁 <b>How to Earn:</b>\n"
                "• Purchase licenses to earn cashback points\n"
                f"• Collect {threshold} points to get ₹{threshold} OFF!\n\n"
                "🔄 If you recently made a purchase, please try again later.",
                parse_mode=ParseMode.HTML,
            )
            return

        # Build response message for users with cashback
        # Note: even if system is disabled, existing points can still be redeemed (logic is in redemption code).
        threshold = get_redemption_threshold(conn)
        header = "🎁 <b>Your Cashback Rewards</b>\n\n"

        message = (
            header
            + f"💰 <b>Current Points:</b> {stats['total_points']}/{threshold}\n"
        )
        
        if stats['total_points'] >= threshold:
            message += (
                f"🎊 <b>REWARD UNLOCKED!</b>\n"
                f"✨ You can use your points for ₹{stats['total_points']} OFF on your next order!\n\n"
            )
        else:
            points_needed = stats['points_to_next_reward']
            message += f"🎯 <b>Next Reward:</b> {points_needed} points away from ₹{threshold} OFF!\n\n"
        
        message += (
            f"📊 <b>Lifetime Stats:</b>\n"
            f"   • Total Earned: {stats['lifetime_points']} points\n"
            f"   • Redemptions: {stats['redemptions_count']} times\n"
            f"   • Total Saved: ₹{stats['total_saved']}\n\n"
        )

        await update.message.reply_text(message, parse_mode=ParseMode.HTML)

        return
    except Exception as e:
        await update.message.reply_text(
            "❌ Error fetching your cashback points. Please try again later."
        )
        print(f"Error in points_command: {e}")

async def rewards_history_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    User command to view recent cashback history
    
    Usage: /history
    """
    user_id = update.effective_user.id
    
    try:
        conn = get_db_connection()
        # Cashback history (last 10)
        history = get_cashback_history(conn, user_id, limit=10)

        # Successful orders (last 10, real purchases only)
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT order_id, amount, COALESCE(payment_verified_at, created_at) as ts, order_status
            FROM orders
            WHERE telegram_id = ?
              AND (
                    order_status IN ('completed','verified')
                 OR payment_verified_at IS NOT NULL
              )
            ORDER BY COALESCE(payment_verified_at, created_at) DESC
            LIMIT 10
            """,
            (user_id,)
        )
        orders = cursor.fetchall() or []

        # Total spent across ALL real purchases
        cursor.execute(
            """
            SELECT COALESCE(SUM(amount), 0) AS total_spent
            FROM orders
            WHERE telegram_id = ?
              AND (
                    order_status IN ('completed','verified')
                 OR payment_verified_at IS NOT NULL
              )
            """,
            (user_id,)
        )
        row = cursor.fetchone()
        total_spent = row[0] if row and row[0] is not None else 0

        return_db_connection(conn)
        
        # Build message
        message_parts = []
        
        if history:
            message = "📜 <b>Recent Cashback History</b>\n\n"
            for item in history:
                # Format timestamp
                try:
                    timestamp = datetime.fromisoformat(item['timestamp'])
                    date_str = timestamp.strftime("%b %d, %I:%M %p")
                except:
                    date_str = "N/A"
                
                # Format action
                if item['action_type'] == 'instant_discount':
                    icon = "🎁"
                elif item['action_type'] == 'points_earned':
                    icon = "🌟"
                elif item['action_type'] == 'redeemed':
                    icon = "✅"
                else:
                    icon = "📝"
                
                points_str = f"+{item['points_awarded']}" if item['points_awarded'] > 0 else str(item['points_awarded'])
                
                message += (
                    f"{icon} {date_str}\n"
                    f"   {item['description']}\n"
                    f"   Points: <b>{points_str}</b>\n\n"
                )
            message_parts.append(message)
        else:
            message_parts.append(
                "📭 <b>No Cashback History</b>\n\nYou haven't earned any cashback points yet.\nStart buying licenses to earn rewards!"
            )
        
        # Add successful transactions section (using newlines for readability)
        tx_msg = "🧾 <b>Recent Successful Transactions</b>\n\n"
        if orders:
            for row in orders:
                order_id, amount, ts, status = row
                # Format date robustly
                date_str = "N/A"
                if ts:
                    try:
                        # Try ISO with Z
                        date_str = datetime.fromisoformat(str(ts).replace('Z', '+00:00')).strftime("%b %d, %I:%M %p")
                    except Exception:
                        try:
                            # Try plain timestamp
                            date_str = datetime.strptime(str(ts)[:19], '%Y-%m-%d %H:%M:%S').strftime("%b %d, %I:%M %p")
                        except Exception:
                            date_str = str(ts)[:16]

                short_id = order_id[-8:] if order_id else "N/A"
                status_icon = "✅" if status in ("completed","verified") else "📦"
                status_label = "Paid" if status in ("completed", "verified") else status.capitalize()

                tx_msg += (
                    f"{status_icon} <b>{date_str}</b>\n"
                    f"   • Order ID: <code>{short_id}</code>\n"
                    f"   • Amount: <b>₹{amount}</b>\n"
                    f"   • Status: <b>{status_label}</b>\n\n"
                )

            # Append overall total spent on the bot using real purchases
            tx_msg += f"📌 <b>Total Spent on Bot:</b> ₹{total_spent}\n"
        else:
            tx_msg += "No successful orders yet.\n"
        message_parts.append(tx_msg)
        
        # Join sections with real newlines so Telegram shows proper line breaks
        await update.message.reply_text("\n".join(message_parts), parse_mode=ParseMode.HTML)
        
    except Exception as e:
        await update.message.reply_text(
            "❌ Error fetching history. Please try again later."
        )
        print(f"Error in rewards_history_command: {e}")


# Admin Commands

async def admin_cashback_stats_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    Admin command to view comprehensive cashback statistics
    Usage: /cashbackstats or /cashbackstats today
    """
    user_id = update.effective_user.id
    
    # Check if user is admin (you'll need to define ADMIN_IDS)
    # For now, assuming you have ADMIN_IDS defined in your main file
    
    try:
        args = context.args
        time_filter = args[0] if args else 'all'
        
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # Get overall statistics
        if time_filter == 'today':
            today = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
            time_condition = f"AND timestamp >= '{today.isoformat()}'"
            period_label = "Today"
        elif time_filter == 'week':
            week_ago = datetime.now() - timedelta(days=7)
            time_condition = f"AND timestamp >= '{week_ago.isoformat()}'"
            period_label = "This Week"
        else:
            time_condition = ""
            period_label = "All Time"
        
        # Total points awarded
        cursor.execute(f"""
            SELECT SUM(points_awarded) FROM cashback_history
            WHERE action_type IN ('points_earned', 'instant_discount') {time_condition}
        """)
        total_points_awarded = cursor.fetchone()[0] or 0
        
        # Total points redeemed
        cursor.execute(f"""
            SELECT SUM(ABS(points_awarded)) FROM cashback_history
            WHERE action_type = 'redeemed' {time_condition}
        """)
        total_points_redeemed = cursor.fetchone()[0] or 0
        
        # Total redemptions count
        cursor.execute(f"""
            SELECT COUNT(*) FROM cashback_history
            WHERE action_type = 'redeemed' {time_condition}
        """)
        redemptions_count = cursor.fetchone()[0] or 0
        
        # Total active users with points
        cursor.execute("""
            SELECT COUNT(*) FROM user_cashback_points
            WHERE total_points > 0
        """)
        active_users = cursor.fetchone()[0] or 0
        
        # Users with >= threshold points (eligible for discount)
        threshold = get_redemption_threshold(conn)
        cursor.execute("""
            SELECT COUNT(*) FROM user_cashback_points
            WHERE total_points >= ?
        """, (threshold,))
        eligible_users = cursor.fetchone()[0] or 0
        
        # Total cashback liability (points * rupee value)
        cursor.execute("""
            SELECT SUM(total_points) FROM user_cashback_points
        """)
        total_outstanding_points = cursor.fetchone()[0] or 0
        cashback_liability = (total_outstanding_points / 100) * 100  # Convert to rupees
        
        # Top 5 users by points
        cursor.execute("""
            SELECT user_id, total_points, lifetime_points, redemptions_count
            FROM user_cashback_points
            ORDER BY total_points DESC
            LIMIT 5
        """)
        top_users = cursor.fetchall()
        
        return_db_connection(conn)
        
        # Calculate cost per point (assuming ₹1 = 1 point for simplicity)
        total_cost = (total_points_redeemed / 100) * 100  # Cost in rupees
        
        # Build response message
        message = (
            f"💰 <b>Cashback Statistics</b> - {period_label}\n\n"
            f"📊 <b>Overview:</b>\n"
            f"   • Points Awarded: {total_points_awarded}\n"
            f"   • Points Redeemed: {total_points_redeemed}\n"
            f"   • Total Redemptions: {redemptions_count} times\n"
            f"   • Total Cost: ₹{total_cost:.2f}\n\n"
            f"👥 <b>Users:</b>\n"
            f"   • Active Users: {active_users}\n"
            f"   • Eligible for Discount: {eligible_users}\n\n"
            f"💸 <b>Liability:</b>\n"
            f"   • Outstanding Points: {total_outstanding_points}\n"
            f"   • Potential Cost: ₹{cashback_liability:.2f}\n\n"
        )
        
        if top_users:
            message += "🏆 <b>Top 5 Users:</b>\n"
            for i, user in enumerate(top_users, 1):
                message += (
                    f"{i}. User {user[0]}\n"
                    f"   Points: {user[1]} | Lifetime: {user[2]} | Redeemed: {user[3]}x\n"
                )
        
        await update.message.reply_text(message, parse_mode=ParseMode.HTML)
        
    except Exception as e:
        await update.message.reply_text(
            "❌ Error fetching cashback statistics. Please try again later."
        )
        print(f"Error in admin_cashback_stats_command: {e}")


async def admin_reset_user_points_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    Admin command to reset a user's cashback points
    Usage: /resetpoints <user_id>
    """
    user_id = update.effective_user.id
    
    # Check admin status
    
    try:
        args = context.args
        if not args:
            await update.message.reply_text(
                "❌ <b>Usage:</b> /resetpoints <user_id>",
                parse_mode=ParseMode.HTML
            )
            return
        
        target_user_id = int(args[0])
        
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # Get current points before reset
        cursor.execute("""
            SELECT total_points FROM user_cashback_points
            WHERE user_id = ?
        """, (target_user_id,))
        
        result = cursor.fetchone()
        if not result:
            await update.message.reply_text(
                f"❌ User {target_user_id} has no cashback points record."
            )
            return_db_connection(conn)
            return
        
        old_points = result[0]
        
        # Reset points
        cursor.execute("""
            UPDATE user_cashback_points
            SET total_points = 0, updated_at = ?
            WHERE user_id = ?
        """, (datetime.now(), target_user_id))
        
        # Log the reset
        cursor.execute("""
            INSERT INTO cashback_history (user_id, order_id, points_awarded, action_type, description)
            VALUES (?, ?, ?, ?, ?)
        """, (target_user_id, 'admin_reset', -old_points, 'admin_reset', f'Points reset by admin {user_id}'))
        
        conn.commit()
        return_db_connection(conn)
        
        await update.message.reply_text(
            f"✅ <b>Points Reset</b>\n\n"
            f"User: {target_user_id}\n"
            f"Old Points: {old_points}\n"
            f"New Points: 0\n\n"
            f"Reset by admin: {user_id}",
            parse_mode=ParseMode.HTML
        )
        
    except ValueError:
        await update.message.reply_text(
            "❌ Invalid user ID. Please provide a numeric user ID."
        )
    except Exception as e:
        await update.message.reply_text(
            "❌ Error resetting points. Please try again later."
        )
        print(f"Error in admin_reset_user_points_command: {e}")


async def admin_cashback_leaderboard_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    Admin command to view users near or at the redemption threshold (ready to redeem)
    Usage: /cashbackleaderboard or /cashbackleaderboard all
    """
    user_id = update.effective_user.id
    
    # Check if user is admin (implement your admin check)
    # For now assuming it's already checked via decorator
    
    try:
        args = context.args
        show_all = args and args[0].lower() == 'all'
        
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # Get users at or near threshold
        threshold = get_redemption_threshold(conn)
        near_threshold = max(1, int(threshold * 0.7))
        if show_all:
            # Show all users with points
            cursor.execute("""
                SELECT user_id, total_points, lifetime_points, redemptions_count, 
                       last_award_time, last_redemption_time
                FROM user_cashback_points
                WHERE total_points > 0
                ORDER BY total_points DESC
                LIMIT 50
            """)
            header = "📊 <b>All Users with Points</b> (Top 50)\n\n"
        else:
            # Show users near redemption (near_threshold+ points)
            cursor.execute("""
                SELECT user_id, total_points, lifetime_points, redemptions_count,
                       last_award_time, last_redemption_time
                FROM user_cashback_points
                WHERE total_points >= ?
                ORDER BY total_points DESC
                LIMIT 30
            """, (near_threshold,))
            header = f"🎯 <b>Users Near/At Redemption</b> ({near_threshold}+ points)\n\n"
        
        users = cursor.fetchall()
        
        # Get summary stats
        cursor.execute("""
            SELECT 
                COUNT(CASE WHEN total_points >= ? THEN 1 END) as users_ready,
                COUNT(CASE WHEN total_points >= ? AND total_points < ? THEN 1 END) as near_redemption
            FROM user_cashback_points
            WHERE total_points >= ?
        """, (threshold, near_threshold, threshold, near_threshold))
        stats = cursor.fetchone()
        users_ready = stats[0] if stats else 0
        users_near = stats[1] if stats else 0
        
        return_db_connection(conn)
        
        if not users:
            await update.message.reply_text(
                "📭 <b>No Users Found</b>\n\n"
                f"No users have {near_threshold}+ points yet.\n\n"
                "Use <code>/cashbackleaderboard all</code> to see all users with points.",
                parse_mode=ParseMode.HTML
            )
            return
        
        # Build message
        message = header
        message += f"📈 <b>Summary:</b>\n"
        message += f"   • Ready to Redeem ({threshold}+ pts): <b>{users_ready}</b>\n"
        message += f"   • Near Redemption ({near_threshold}-{threshold-1} pts): <b>{users_near}</b>\n\n"
        
        message += "👥 <b>Users:</b>\n"
        
        for i, user in enumerate(users, 1):
            user_id_val, points, lifetime, redemptions, last_award, last_redeem = user
            
            # Status indicator
            if points >= threshold:
                status = "✅ READY"
            elif points >= max(1, threshold - 5):
                status = "🔥 VERY CLOSE"
            elif points >= max(1, threshold - 10):
                status = "⚡ CLOSE"
            else:
                status = "📍 Near"
            
            # Calculate points needed
            points_needed = max(0, threshold - points)
            
            message += f"\n{i}. <b>User {user_id_val}</b> {status}\n"
            message += f"   • Points: <b>{points}/{threshold}</b>"
            
            if points < threshold:
                message += f" (need {points_needed} more)"
            elif points > threshold:
                message += f" (can redeem {points // threshold}x)"
            
            message += f"\n   • Lifetime: {lifetime} pts"
            message += f" | Redeemed: {redemptions}x\n"
        
        # Add helpful footer
        message += "\n\n💡 <b>Tips:</b>\n"
        message += "• Use <code>/user &lt;user_id&gt;</code> for detailed info\n"
        if not show_all:
            message += "• Use <code>/cashbackleaderboard all</code> to see all users\n"
        message += f"• Users can redeem all points ({threshold}+ pts) for equal ₹ OFF on next order\n"
        
        await update.message.reply_text(message, parse_mode=ParseMode.HTML)
        
    except Exception as e:
        await update.message.reply_text(
            "❌ Error fetching cashback leaderboard. Please try again later."
        )
        print(f"Error in admin_cashback_leaderboard_command: {e}")


async def admin_toggle_cashback_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    Admin command to enable/disable the cashback system globally
    Usage: /togglecashback [on|off]
    """
    user_id = update.effective_user.id
    
    # Check admin status (you may want to add your admin check here)
    # For now, assuming admin check is done elsewhere
    
    try:
        args = context.args
        
        # If no argument, show current status
        conn = get_db_connection()
        cursor = conn.cursor()
        
        cursor.execute("""
            SELECT setting_value FROM system_settings 
            WHERE setting_key = 'cashback_enabled'
        """)
        result = cursor.fetchone()
        current_status = result[0] if result else 'true'
        
        if not args:
            status_emoji = "✅" if current_status.lower() == 'true' else "❌"
            status_text = "ENABLED" if current_status.lower() == 'true' else "DISABLED"
            
            # Create inline keyboard with toggle buttons
            keyboard = []
            if current_status.lower() == 'true':
                # Currently enabled, show disable button
                keyboard.append([
                    InlineKeyboardButton("⛔ Disable Cashback", callback_data="cashback_toggle_off")
                ])
            else:
                # Currently disabled, show enable button
                keyboard.append([
                    InlineKeyboardButton("✅ Enable Cashback", callback_data="cashback_toggle_on")
                ])
            
            # Add refresh button
            keyboard.append([
                InlineKeyboardButton("🔄 Refresh Status", callback_data="cashback_toggle_status")
            ])
            
            reply_markup = InlineKeyboardMarkup(keyboard)
            
            await update.message.reply_text(
                f"💰 <b>Cashback System Status</b>\\n\\n"\
                f"{status_emoji} Currently: <b>{status_text}</b>\\n\\n"\
                f"<b>Quick Actions:</b>\\n"\
                f"Use the buttons below to toggle, or use commands:\n"\
                f"• <code>/togglecashback on</code> - Enable cashback\\n"\
                f"• <code>/togglecashback off</code> - Disable cashback\\n\\n"\
                f"<i>When disabled, no new cashback points will be awarded. Existing points can still be redeemed.</i>",\
                parse_mode=ParseMode.HTML,\
                reply_markup=reply_markup
            )
            return_db_connection(conn)
            return
        
        # Parse argument
        action = args[0].lower()
        
        if action not in ['on', 'off', 'enable', 'disable']:
            await update.message.reply_text(
                "❌ <b>Invalid argument</b>\\n\\n"\
                "Usage: <code>/togglecashback [on|off]</code>",\
                parse_mode=ParseMode.HTML
            )
            return_db_connection(conn)
            return
        
        # Determine new status
        new_status = 'true' if action in ['on', 'enable'] else 'false'
        
        # Update the setting
        cursor.execute("""
            INSERT OR REPLACE INTO system_settings (setting_key, setting_value, updated_at, updated_by)
            VALUES ('cashback_enabled', ?, ?, ?)
        """, (new_status, datetime.now(), user_id))
        
        conn.commit()
        return_db_connection(conn)
        
        # Send confirmation
        if new_status == 'true':
            await update.message.reply_text(
                "✅ <b>Cashback System ENABLED</b>\\n\\n"\
                "🎉 Users will now receive cashback points on purchases and can redeem their existing points!\\n\\n"\
                f"Changed by admin: {user_id}",\
                parse_mode=ParseMode.HTML
            )
        else:
            await update.message.reply_text(
                "⛔ <b>Cashback System DISABLED</b>\\n\\n"\
                "⚠️ Users will NOT receive cashback points on new purchases.\\n"\
                "ℹ️ Existing cashback points can still be redeemed by users.\\n\\n"\
                f"Changed by admin: {user_id}",\
                parse_mode=ParseMode.HTML
            )
        
    except Exception as e:
        await update.message.reply_text(
            "❌ Error toggling cashback system. Please try again later."
        )
        print(f"Error in admin_toggle_cashback_command: {e}")



async def admin_award_10keys_bonus_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    Admin command: add 50 points to every user who has purchased at least 10 keys.
    Idempotent: never adds twice to the same user.
    Usage: /bonus10keys
    """
    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        # Find users with total purchased keys >= 10 (paid/verified orders)
        cursor.execute(
            """
            SELECT telegram_id AS user_id, SUM(selected_licenses) AS total_keys
            FROM orders
            WHERE (
                order_status IN ('completed','verified')
                OR payment_verified_at IS NOT NULL
            )
              AND telegram_id IS NOT NULL
            GROUP BY telegram_id
            HAVING total_keys >= 10
            """
        )
        rows = cursor.fetchall() or []
        eligible_users = [(r[0], r[1]) for r in rows if r and r[0] is not None]

        awarded = 0
        already = 0
        errors = 0
        for uid, total_keys in eligible_users:
            try:
                # Ensure points record exists
                initialize_user_points(conn, uid)
                # Idempotent award: only if flag not set yet
                cursor.execute(
                    """
                    UPDATE user_cashback_points
                    SET total_points = total_points + 50,
                        lifetime_points = lifetime_points + 50,
                        last_award_time = CURRENT_TIMESTAMP,
                        updated_at = CURRENT_TIMESTAMP,
                        ten_keys_bonus_awarded = 1
                    WHERE user_id = ? AND (ten_keys_bonus_awarded IS NULL OR ten_keys_bonus_awarded = 0)
                    """,
                    (uid,)
                )
                if cursor.rowcount > 0:
                    # Log history entry for traceability
                    cursor.execute(
                        """
                        INSERT INTO cashback_history (user_id, order_id, points_awarded, action_type, description)
                        VALUES (?, 'bonus_10_keys', 50, 'bonus_10_keys', 'Promotional bonus: 50 points for 10+ keys')
                        """,
                        (uid,)
                    )
                    awarded += 1
                else:
                    already += 1
            except Exception as ie:
                errors += 1
                print(f"Error awarding 10-keys bonus to {uid}: {ie}")
        conn.commit()
        return_db_connection(conn)

        await update.message.reply_text(
            "🎯 10+ Keys Bonus Summary\n\n"
            f"Eligible users found: {len(eligible_users)}\n"
            f"Awarded now: {awarded}\n"
            f"Already had bonus: {already}\n"
            f"Errors: {errors}"
        )
    except Exception as e:
        await update.message.reply_text("❌ Error running 10-keys bonus.")
        print(f"Error in admin_award_10keys_bonus_command: {e}")


async def admin_cashback_users_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    Admin command to list users and their cashback points (leaderboard style)
    Usage: /cashbackusers [limit]
    """
    try:
        limit = 20
        if context.args and context.args[0].isdigit():
            limit = max(1, min(100, int(context.args[0])))
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT user_id, total_points, lifetime_points, redemptions_count
            FROM user_cashback_points
            ORDER BY total_points DESC
            LIMIT ?
            """,
            (limit,)
        )
        rows = cursor.fetchall()
        return_db_connection(conn)
        if not rows:
            await update.message.reply_text("📭 No users with cashback points yet.")
            return
        msg = [f"🏆 <b>Cashback Users (Top {limit})</b>\n"]
        for i, r in enumerate(rows, 1):
            msg.append(
                f"{i}. <code>{r[0]}</code> — <b>{r[1]} pts</b> (Lifetime: {r[2]}, Redeemed: {r[3]}x)"
            )
        await update.message.reply_text("\n".join(msg), parse_mode=ParseMode.HTML)
    except Exception as e:
        await update.message.reply_text("❌ Error fetching users list.")
        print(f"Error in admin_cashback_users_command: {e}")


async def admin_add_cashback_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    Admin command to manually add cashback points to a user
    Usage: /addcashback <user_id|@username> <points> [reason...]
    """
    try:
        if not context.args or len(context.args) < 2:
            await update.message.reply_text(
                "❌ Usage: /addcashback <user_id|@username> <points> [reason]"
            )
            return

        target_identifier = context.args[0].strip()
        if target_identifier.lstrip("@").isdigit():
            target_user_id = int(target_identifier.lstrip("@"))
        else:
            username = target_identifier.lstrip("@")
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
            if not row:
                await update.message.reply_text(
                    f"❌ Username `@{username}` not found in users table.\n"
                    f"Use `/user @username` first to confirm the account exists.",
                    parse_mode=ParseMode.MARKDOWN,
                )
                return
            target_user_id = int(row[0])

        add_points = int(context.args[1])
        if add_points == 0:
            await update.message.reply_text("❌ Points must be non-zero.")
            return
        reason = " ".join(context.args[2:]).strip() or "Admin manual award"
        conn = get_db_connection()
        # Ensure record exists
        initialize_user_points(conn, target_user_id)
        cursor = conn.cursor()
        cursor.execute(
            """
            UPDATE user_cashback_points
            SET total_points = total_points + ?,
                lifetime_points = lifetime_points + ?,
                last_award_time = CURRENT_TIMESTAMP,
                updated_at = CURRENT_TIMESTAMP
            WHERE user_id = ?
            """,
            (add_points, add_points, target_user_id)
        )
        cursor.execute(
            """
            INSERT INTO cashback_history (user_id, order_id, points_awarded, action_type, description)
            VALUES (?, 'admin_award', ?, 'admin_award', ?)
            """,
            (target_user_id, add_points, f"Admin {update.effective_user.id}: {reason}")
        )
        conn.commit()
        return_db_connection(conn)
        sign = "+" if add_points > 0 else ""
        await update.message.reply_text(
            f"✅ Added {sign}{add_points} points to <code>{target_user_id}</code>.",
            parse_mode=ParseMode.HTML
        )
    except ValueError:
        await update.message.reply_text("❌ Invalid arguments. user_id and points must be integers.")
    except Exception as e:
        await update.message.reply_text("❌ Error adding cashback points.")
        print(f"Error in admin_add_cashback_command: {e}")


async def admin_set_redemption_threshold_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    Admin command to set cashback redemption threshold dynamically.
    Usage: /setredemption <points>
    Examples:
      • /setredemption 50
      • /setredemption 100
    """
    try:
        if not context.args or not context.args[0].isdigit():
            await update.message.reply_text(
                "❌ Usage: /setredemption <points> (e.g., 50 or 100)"
            )
            return
        new_threshold = int(context.args[0])
        if new_threshold < 1 or new_threshold > 10000:
            await update.message.reply_text("❌ Threshold must be between 1 and 10000.")
            return
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT OR REPLACE INTO system_settings (setting_key, setting_value, updated_at, updated_by)
            VALUES ('cashback_redemption_threshold', ?, ?, ?)
            """,
            (str(new_threshold), datetime.now(), update.effective_user.id)
        )
        conn.commit()
        return_db_connection(conn)
        await update.message.reply_text(
            f"✅ Redemption threshold set to <b>{new_threshold}</b> points.",
            parse_mode=ParseMode.HTML
        )
    except Exception as e:
        await update.message.reply_text("❌ Error updating redemption threshold.")
        print(f"Error in admin_set_redemption_threshold_command: {e}")
