#!/usr/bin/env python3
"""
Admin Revenue Protection Command
Check revenue protection status and budget health
"""

from telegram import Update
from telegram.ext import ContextTypes
from telegram.constants import ParseMode
from db.functions import get_db_connection, return_db_connection

try:
    from revenue_protection import revenue_protector
    REVENUE_PROTECTION_AVAILABLE = True
except ImportError:
    REVENUE_PROTECTION_AVAILABLE = False


async def revenue_status_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Admin command to view revenue, cashback budget, and recent purchase health."""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        def revenue_row(where_sql="", params=()):
            cursor.execute(
                f"""
                SELECT
                    COALESCE(SUM(amount), 0) AS revenue,
                    COUNT(*) AS orders,
                    COUNT(DISTINCT telegram_id) AS buyers,
                    COALESCE(SUM(selected_licenses), 0) AS tokens,
                    COALESCE(AVG(amount), 0) AS avg_order
                FROM orders
                WHERE (order_status IN ('completed','verified') OR payment_verified_at IS NOT NULL)
                {where_sql}
                """,
                params,
            )
            row = cursor.fetchone() or (0, 0, 0, 0, 0)
            return {
                'revenue': int(row[0] or 0),
                'orders': int(row[1] or 0),
                'buyers': int(row[2] or 0),
                'tokens': int(row[3] or 0),
                'avg_order': float(row[4] or 0),
            }

        today = revenue_row("AND DATE(COALESCE(payment_verified_at, created_at)) = DATE('now', 'localtime')")
        hour = revenue_row("AND datetime(COALESCE(payment_verified_at, created_at)) >= datetime('now', '-1 hour')")
        week = revenue_row("AND datetime(COALESCE(payment_verified_at, created_at)) >= datetime('now', '-7 days')")
        all_time = revenue_row("")

        cursor.execute(
            """
            SELECT
                COALESCE(SUM(CASE WHEN action_type IN ('instant_discount','redeemed') THEN ABS(points_awarded) ELSE 0 END), 0),
                COUNT(CASE WHEN action_type = 'redeemed' THEN 1 END),
                COUNT(DISTINCT user_id)
            FROM cashback_history
            WHERE DATE(timestamp) = DATE('now', 'localtime')
            """
        )
        cb_today = cursor.fetchone() or (0, 0, 0)
        cashback_today = int(cb_today[0] or 0)
        redemptions_today = int(cb_today[1] or 0)
        cashback_users_today = int(cb_today[2] or 0)

        helper_text = ""
        if REVENUE_PROTECTION_AVAILABLE:
            try:
                helper_text = revenue_protector.get_budget_status_message(conn)
            except Exception as helper_err:
                helper_text = f"⚠️ <b>Protection helper warning:</b> <code>{str(helper_err)[:120]}</code>\n\n"
        else:
            helper_text = "⚠️ <b>Revenue protection helper not available.</b>\n\n"

        return_db_connection(conn)

        today_net = today['revenue'] - cashback_today
        cashback_percent = (cashback_today / today['revenue'] * 100) if today['revenue'] else 0
        status = "✅ Healthy" if cashback_percent <= 5 else "⚠️ Watch" if cashback_percent <= 10 else "🚨 High Cashback"

        message = (
            "💵 <b>Revenue Status</b>\n\n"
            f"<b>Status:</b> {status}\n"
            f"<b>Today Net:</b> ₹{today_net:,}\n\n"
            "📅 <b>Today</b>\n"
            f"• Revenue: <b>₹{today['revenue']:,}</b>\n"
            f"• Orders: <b>{today['orders']}</b> | Buyers: <b>{today['buyers']}</b> | Tokens: <b>{today['tokens']}</b>\n"
            f"• Avg order: <b>₹{today['avg_order']:,.0f}</b>\n"
            f"• Cashback cost: <b>₹{cashback_today:,}</b> ({cashback_percent:.1f}%)\n"
            f"• Redemptions: <b>{redemptions_today}</b> | Cashback users: <b>{cashback_users_today}</b>\n\n"
            "🕐 <b>Last 1 Hour</b>\n"
            f"• Revenue: <b>₹{hour['revenue']:,}</b> | Orders: <b>{hour['orders']}</b> | Buyers: <b>{hour['buyers']}</b>\n\n"
            "📊 <b>Last 7 Days</b>\n"
            f"• Revenue: <b>₹{week['revenue']:,}</b> | Orders: <b>{week['orders']}</b> | Buyers: <b>{week['buyers']}</b>\n"
            f"• Daily avg: <b>₹{(week['revenue'] / 7):,.0f}</b>\n\n"
            "🏦 <b>All Time</b>\n"
            f"• Revenue: <b>₹{all_time['revenue']:,}</b> | Orders: <b>{all_time['orders']}</b> | Buyers: <b>{all_time['buyers']}</b>\n\n"
            f"{helper_text}"
            "ℹ️ Counts only completed/verified orders or rows with payment_verified_at."
        )

        await update.message.reply_text(message, parse_mode=ParseMode.HTML)

    except Exception as e:
        try:
            if 'conn' in locals() and conn is not None:
                return_db_connection(conn)
        except Exception:
            pass
        await update.message.reply_text(
            f"❌ <b>Error fetching revenue status</b>\n\n<code>{str(e)[:200]}</code>",
            parse_mode=ParseMode.HTML,
        )
        print(f"Error in revenue_status_command: {e}")
