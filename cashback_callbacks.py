#!/usr/bin/env python3
"""
Cashback System Callback Handlers
Handles inline button callbacks for cashback management
"""

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes
from telegram.constants import ParseMode
from db.functions import get_db_connection, return_db_connection
from datetime import datetime


async def cashback_toggle_callback_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    Handle inline button callbacks for cashback toggle
    Callback data: cashback_toggle_on, cashback_toggle_off, cashback_toggle_status
    """
    query = update.callback_query
    await query.answer()
    
    user_id = update.effective_user.id
    callback_data = query.data
    
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # Get current status
        cursor.execute("""
            SELECT setting_value FROM system_settings 
            WHERE setting_key = 'cashback_enabled'
        """)
        result = cursor.fetchone()
        current_status = result[0] if result else 'true'
        
        # Handle different actions
        if callback_data == "cashback_toggle_on":
            # Enable cashback
            cursor.execute("""
                INSERT OR REPLACE INTO system_settings (setting_key, setting_value, updated_at, updated_by)
                VALUES ('cashback_enabled', 'true', ?, ?)
            """, (datetime.now(), user_id))
            conn.commit()
            
            # Update message
            keyboard = [
                [InlineKeyboardButton("⛔ Disable Cashback", callback_data="cashback_toggle_off")],
                [InlineKeyboardButton("🔄 Refresh Status", callback_data="cashback_toggle_status")]
            ]
            reply_markup = InlineKeyboardMarkup(keyboard)
            
            await query.edit_message_text(
                "💰 <b>Cashback System Status</b>\n\n"
                "✅ Currently: <b>ENABLED</b>\n\n"
                "🎉 Users will now receive cashback points on purchases!\n\n"
                "<b>Quick Actions:</b>\n"
                "Use the buttons below to toggle, or use commands:\n"
                "• <code>/togglecashback on</code> - Enable cashback\n"
                "• <code>/togglecashback off</code> - Disable cashback\n\n"
                "<i>When disabled, no cashback points will be awarded to users.</i>",
                parse_mode=ParseMode.HTML,
                reply_markup=reply_markup
            )
            
        elif callback_data == "cashback_toggle_off":
            # Disable cashback
            cursor.execute("""
                INSERT OR REPLACE INTO system_settings (setting_key, setting_value, updated_at, updated_by)
                VALUES ('cashback_enabled', 'false', ?, ?)
            """, (datetime.now(), user_id))
            conn.commit()
            
            # Update message
            keyboard = [
                [InlineKeyboardButton("✅ Enable Cashback", callback_data="cashback_toggle_on")],
                [InlineKeyboardButton("🔄 Refresh Status", callback_data="cashback_toggle_status")]
            ]
            reply_markup = InlineKeyboardMarkup(keyboard)
            
            await query.edit_message_text(
                "💰 <b>Cashback System Status</b>\n\n"
                "❌ Currently: <b>DISABLED</b>\n\n"
                "⚠️ Users will NOT receive cashback points on new purchases.\n"
                "Existing points can still be redeemed.\n\n"
                "<b>Quick Actions:</b>\n"
                "Use the buttons below to toggle, or use commands:\n"
                "• <code>/togglecashback on</code> - Enable cashback\n"
                "• <code>/togglecashback off</code> - Disable cashback\n\n"
                "<i>When disabled, no cashback points will be awarded to users.</i>",
                parse_mode=ParseMode.HTML,
                reply_markup=reply_markup
            )
            
        elif callback_data == "cashback_toggle_status":
            # Refresh status
            status_emoji = "✅" if current_status.lower() == 'true' else "❌"
            status_text = "ENABLED" if current_status.lower() == 'true' else "DISABLED"
            
            # Create appropriate keyboard
            keyboard = []
            if current_status.lower() == 'true':
                keyboard.append([
                    InlineKeyboardButton("⛔ Disable Cashback", callback_data="cashback_toggle_off")
                ])
            else:
                keyboard.append([
                    InlineKeyboardButton("✅ Enable Cashback", callback_data="cashback_toggle_on")
                ])
            
            keyboard.append([
                InlineKeyboardButton("🔄 Refresh Status", callback_data="cashback_toggle_status")
            ])
            
            reply_markup = InlineKeyboardMarkup(keyboard)
            
            await query.edit_message_text(
                f"💰 <b>Cashback System Status</b>\n\n"
                f"{status_emoji} Currently: <b>{status_text}</b>\n\n"
                f"<b>Quick Actions:</b>\n"
                f"Use the buttons below to toggle, or use commands:\n"
                f"• <code>/togglecashback on</code> - Enable cashback\n"
                f"• <code>/togglecashback off</code> - Disable cashback\n\n"
                f"<i>When disabled, no cashback points will be awarded to users.</i>",
                parse_mode=ParseMode.HTML,
                reply_markup=reply_markup
            )
        
        return_db_connection(conn)
        
    except Exception as e:
        await query.edit_message_text(
            "❌ Error processing request. Please try again later.",
            parse_mode=ParseMode.HTML
        )
        print(f"Error in cashback_toggle_callback_handler: {e}")
