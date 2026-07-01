#!/usr/bin/env python3
"""
Chamber System Integration Module
Admin commands and initialization for user chamber system
"""

import logging
from telegram import Update
from telegram.ext import ContextTypes
from telegram.constants import ParseMode
from user_chamber_system import get_chamber_manager, init_chamber_system

logger = logging.getLogger(__name__)


async def chamber_status_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    Admin command to view chamber system status
    Usage: /chamberstatus
    """
    user_id = update.effective_user.id
    
    try:
        manager = get_chamber_manager()
        metrics = manager.get_system_metrics()
        
        # Build status message
        message = (
            f"🏛️ <b>Chamber System Status</b>\n\n"
            f"📊 <b>Overall Metrics:</b>\n"
            f"• Total Chambers: {metrics['total_chambers']}\n"
            f"• Active Users: {metrics['total_active_users']}\n"
            f"• Avg Chamber Load: {metrics['avg_chamber_load']*100:.0f}%\n"
            f"• Max Chamber Load: {metrics['max_chamber_load']*100:.0f}%\n"
            f"• Completed Tasks: {metrics['total_completed_tasks']}\n"
            f"• Failed Tasks: {metrics['total_failed_tasks']}\n"
            f"• Total Requests: {metrics['total_requests']}\n"
            f"• Chamber Switches: {metrics['total_chamber_switches']}\n\n"
            f"🏛️ <b>Chamber Details:</b>\n"
        )
        
        # Show top 10 chambers
        chambers = metrics['chambers'][:10]
        for chamber in chambers:
            status_emoji = "✅" if chamber['status'] == 'active' else "⚠️"
            load_bar = "█" * int(chamber['current_load'] * 10) + "░" * (10 - int(chamber['current_load'] * 10))
            message += (
                f"{status_emoji} Chamber {chamber['chamber_id']}: "
                f"[{load_bar}] {chamber['current_load']*100:.0f}% "
                f"({chamber['active_users']} users, {chamber['completed_tasks']} tasks)\n"
            )
        
        if len(metrics['chambers']) > 10:
            message += f"\n<i>... and {len(metrics['chambers']) - 10} more chambers</i>"
        
        await update.message.reply_text(message, parse_mode=ParseMode.HTML)
        logger.info(f"Admin {user_id} viewed chamber status")
        
    except Exception as e:
        logger.error(f"Error in chamber_status_command: {e}")
        await update.message.reply_text(
            "❌ Error fetching chamber status",
            parse_mode=ParseMode.HTML
        )


async def my_chamber_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    User command to see which chamber they're in
    Usage: /mychamber
    """
    user_id = update.effective_user.id
    
    try:
        manager = get_chamber_manager()
        chamber_info = manager.get_user_chamber_info(user_id)
        
        if not chamber_info['assigned']:
            message = (
                "🏛️ <b>Your Chamber</b>\n\n"
                "You haven't been assigned to a chamber yet.\n"
                "Use any bot command to be assigned!"
            )
        else:
            chamber_id = chamber_info['chamber_id']
            load = chamber_info['chamber_load'] * 100
            status = chamber_info['chamber_status']
            active_users = chamber_info['active_users_in_chamber']
            
            status_emoji = "✅" if status == 'active' else "⚠️"
            load_bar = "█" * int(load / 10) + "░" * (10 - int(load / 10))
            
            message = (
                f"🏛️ <b>Your Chamber: #{chamber_id}</b>\n\n"
                f"Status: {status_emoji} {status.upper()}\n"
                f"Load: [{load_bar}] {load:.0f}%\n"
                f"Active Users: {active_users}\n\n"
                f"💡 You're in a dedicated processing chamber for optimal performance!"
            )
        
        await update.message.reply_text(message, parse_mode=ParseMode.HTML)
        
    except Exception as e:
        logger.error(f"Error in my_chamber_command: {e}")
        await update.message.reply_text(
            "❌ Error fetching your chamber info",
            parse_mode=ParseMode.HTML
        )


# Export commands for easy integration
__all__ = [
    'chamber_status_command',
    'my_chamber_command',
    'init_chamber_system'
]
