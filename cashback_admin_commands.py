#!/usr/bin/env python3
"""
Admin commands for cashback monitoring
"""

from telegram import Update
from telegram.ext import ContextTypes
from telegram.constants import ParseMode
from db.functions import get_db_connection, return_db_connection
import logging

logger = logging.getLogger(__name__)

async def cashback_leaderboard_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    Show users close to the redemption threshold and redemption history
    Admin command: /cashback_leaderboard or /cbleaderboard
    """
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # Load dynamic threshold
        try:
            cursor.execute("SELECT setting_value FROM system_settings WHERE setting_key = 'cashback_redemption_threshold'")
            row = cursor.fetchone()
            threshold = max(1, int(row[0])) if row else 50
        except Exception:
            threshold = 50
        near_threshold = max(1, int(threshold * 0.8))
        
        # Get users close to threshold
        cursor.execute("""
            SELECT user_id, total_points, lifetime_points, redemptions_count
            FROM user_cashback_points
            WHERE total_points >= ?
            ORDER BY total_points DESC
            LIMIT 20
        """, (near_threshold,))
        near_100 = cursor.fetchall()
        
        # Get recent redemptions
        cursor.execute("""
            SELECT h.user_id, h.points_awarded, h.description, h.timestamp, p.total_points
            FROM cashback_history h
            LEFT JOIN user_cashback_points p ON h.user_id = p.user_id
            WHERE h.action_type = 'redeemed'
            ORDER BY h.timestamp DESC
            LIMIT 10
        """)
        recent_redemptions = cursor.fetchall()
        
        # Get top lifetime earners
        cursor.execute("""
            SELECT user_id, total_points, lifetime_points, redemptions_count
            FROM user_cashback_points
            ORDER BY lifetime_points DESC
            LIMIT 10
        """)
        top_earners = cursor.fetchall()
        
        return_db_connection(conn)
        
        # Build message
        message = "💰 **CASHBACK LEADERBOARD** 💰\n\n"
        
        # Users near threshold
        message += f"🎯 **Users Close to Redemption (≥{near_threshold} points):**\n"
        if near_100:
            for idx, (user_id, points, lifetime, redemptions) in enumerate(near_100, 1):
                emoji = "🔥" if points >= threshold else "⚡"
                message += f"{emoji} `{user_id}`: **{points}** pts (Lifetime: {lifetime}, Redeemed: {redemptions}x)\n"
        else:
            message += f"No users close to {threshold} points yet\n"
        
        message += "\n📜 **Recent Redemptions:**\n"
        if recent_redemptions:
            for user_id, points, desc, timestamp, current_points in recent_redemptions:
                message += f"• `{user_id}`: {desc}\n  ⏰ {timestamp[:16]} | Current: {current_points or 0} pts\n"
        else:
            message += "No redemptions yet\n"
        
        message += "\n🏆 **Top Lifetime Earners:**\n"
        if top_earners:
            for idx, (user_id, points, lifetime, redemptions) in enumerate(top_earners[:5], 1):
                medal = ["🥇", "🥈", "🥉", "🏅", "🏅"][idx-1] if idx <= 5 else "🏅"
                message += f"{medal} `{user_id}`: **{lifetime}** lifetime pts (Current: {points}, Redeemed: {redemptions}x)\n"
        
        message += f"\n💡 **Note:** Users with ≥{threshold} points get ₹ OFF = ALL their points!"
        
        await update.message.reply_text(message, parse_mode=ParseMode.MARKDOWN)
        
    except Exception as e:
        logger.error(f"Error in cashback leaderboard: {e}")
        await update.message.reply_text(f"❌ Error fetching cashback data: {str(e)[:100]}")


async def notify_admin_discount_applied(context: ContextTypes.DEFAULT_TYPE, user_id: int, points_redeemed: int, discount_amount: int, order_id: str, admin_ids: list):
    """
    Notify admins when a user redeems points for discount
    """
    try:
        notification = (
            f"🎊 **CASHBACK DISCOUNT APPLIED** 🎊\n\n"
            f"👤 User: `{user_id}`\n"
            f"💰 Points Redeemed: **{points_redeemed}** points\n"
            f"💵 Discount Applied: **₹{discount_amount}** OFF\n"
            f"🧾 Order ID: `{order_id}`\n\n"
            f"✅ User successfully unlocked cashback reward!"
        )
        
        for admin_id in admin_ids:
            try:
                await context.bot.send_message(
                    chat_id=admin_id,
                    text=notification,
                    parse_mode=ParseMode.MARKDOWN
                )
            except Exception as e:
                logger.warning(f"Could not notify admin {admin_id}: {e}")
                
    except Exception as e:
        logger.error(f"Error sending admin notification: {e}")
