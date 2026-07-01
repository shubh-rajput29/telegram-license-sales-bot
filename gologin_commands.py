#!/usr/bin/env python3
"""
GoLogin Profile Creator - Command Handlers
Allows users to create GoLogin browser profiles via Telegram bot
"""

import logging
import random
import string
import asyncio
import requests
import os
import html
from datetime import datetime, timedelta
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes, ConversationHandler
from telegram.constants import ParseMode

# Import the new parallel GoLogin creator
from parallel_gologin_creator import create_profiles_with_progress
from db.functions import (
    get_db_connection,
    return_db_connection,
    has_purchased_in_last_n_days,
)

# Conversation states
GOLOGIN_TOKEN_INPUT = "gologin_token_input"
GOLOGIN_COUNT_INPUT = "gologin_count_input"

# Configuration
GOLOGIN_API_URL = "https://api.gologin.com/browser"
MAX_PROFILES_PER_REQUEST = 100  # Maximum allowed profiles in one request
GOLOGIN_ACCESS_DAYS = 30

logger = logging.getLogger(__name__)


def _get_admin_ids():
    """Fetch admin IDs from environment (same format as in main bot)."""
    admin_ids_str = os.getenv("ADMIN_IDS", "")
    admin_ids = []
    for part in admin_ids_str.split(","):
        part = part.strip()
        if not part:
            continue
        try:
            admin_ids.append(int(part))
        except ValueError:
            continue
    return admin_ids


def _has_gologin_access(user_id: int) -> bool:
    """Admins always have access; users need a purchase in the last 30 days."""
    if int(user_id) in _get_admin_ids():
        return True

    conn = None
    try:
        conn = get_db_connection()
        return has_purchased_in_last_n_days(
            conn,
            int(user_id),
            days=GOLOGIN_ACCESS_DAYS,
        )
    except Exception as e:
        logger.error(f"Could not check GoLogin access for user {user_id}: {e}")
        return False
    finally:
        if conn is not None:
            return_db_connection(conn)


def generate_random_profile_name():
    """Generate random profile name like 'LicenseHub XXX'"""
    rand_num = random.randint(0, 999)
    return f"LicenseHub {rand_num}"


def generate_random_platform():
    """Generate random Linux platform string"""
    chars = string.ascii_letters + string.digits
    linux_part = ''.join(random.choices(chars, k=4))
    rand_digits = random.randint(0, 99)
    return f"Linux kf{linux_part}{rand_digits}"


def generate_profile_json(profile_name):
    """
    Generate GoLogin profile JSON payload
    This mirrors the exact structure from GoLoginMacOS.sh
    """
    return {
        "name": profile_name,
        "notes": "",
        "browserType": "chrome",
        "canBeRunning": True,
        "os": "android",
        "osSpec": "",
        "startUrl": "chrome://extensions",
        "autoLang": False,
        "bookmarks": {
            "bookmark_bar": {
                "children": [],
                "date_added": "13398159217470826",
                "date_last_used": "0",
                "date_modified": "13398159217470827",
                "guid": "0bc5d13f-2cba-5d74-951f-3f233fe6c908",
                "id": "1",
                "name": "\u092c\u0941\u0915\u092e\u093e\u0930\u094d\u0915 \u092c\u093e\u0930",
                "type": "folder"
            },
            "other": {
                "children": [],
                "date_added": "13398159217470829",
                "date_last_used": "0",
                "date_modified": "13398159217470829",
                "guid": "82b081ec-3dd3-529c-8475-ab6c344590dd",
                "id": "2",
                "name": "\u0905\u0928\u094d\u092f \u092c\u0941\u0915\u092e\u093e\u0930\u094d\u0915",
                "type": "folder"
            },
            "synced": {
                "children": [],
                "date_added": "13398159217470830",
                "date_last_used": "0",
                "date_modified": "13398159217470830",
                "guid": "4cf2e351-0e85-532b-bb37-df045d8f8d0f",
                "id": "3",
                "name": "\u092e\u094b\u092c\u093e\u0907\u0932 \u092c\u0941\u0915\u092e\u093e\u0930\u094d\u0915",
                "type": "folder"
            }
        },
        "googleServicesEnabled": False,
        "isBookmarksSynced": True,
        "launchArguments": "",
        "lockEnabled": False,
        "debugMode": None,
        "navigator": {
            "userAgent": "Mozilla/5.0 (Linux; Android 13; ZTAB10 Build/TP1A.220624.014; wv) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/138.0.7049.41 Safari/537.36",
            "resolution": "1280x800",
            "language": "en-US,en;q=0.9",
            "platform": "aarch64",
            "hardwareConcurrency": 8,
            "doNotTrack": False,
            "deviceMemory": 8,
            "maxTouchPoints": 5
        },
        "storage": {
            "local": False,
            "extensions": False,
            "bookmarks": False,
            "history": False,
            "passwords": False,
            "session": False,
            "indexedDb": False,
            "enableExternalExtensions": False
        },
        "proxyEnabled": False,
        "autoProxyServer": "",
        "autoProxyUsername": "",
        "autoProxyPassword": "",
        "proxy": {
            "mode": "none",
            "host": "",
            "port": 80,
            "username": "",
            "password": "",
            "autoProxyRegion": "us",
            "torProxyRegion": "us"
        },
        "dns": "",
        "plugins": {
            "enableVulnerable": False,
            "enableFlash": True
        },
        "timezone": {
            "enabled": True,
            "fillBasedOnIp": True,
            "timezone": ""
        },
        "geolocation": {
            "mode": "block",
            "enabled": True,
            "customize": True,
            "fillBasedOnIp": True,
            "latitude": 0,
            "longitude": 0,
            "accuracy": 10,
            "isCustomCoordinates": False
        },
        "audioContext": {
            "mode": "off",
            "noise": 7.747914104647e-08
        },
        "canvas": {
            "mode": "off",
            "noise": 0.97967407
        },
        "fonts": {
            "enableMasking": True,
            "enableDomRect": True,
            "families": [
                "Arial",
                "Courier",
                "Courier New",
                "Georgia",
                "Helvetica",
                "Monaco",
                "Palatino",
                "Tahoma",
                "Times",
                "Times New Roman",
                "Verdana",
                "Baskerville"
            ]
        },
        "mediaDevices": {
            "enableMasking": False,
            "uid": "0bff2c32e4f248988b34cf308940a257d9a806b5e48644539fba446f53",
            "videoInputs": 0,
            "audioInputs": 0,
            "audioOutputs": 0
        },
        "webRTC": {
            "enable": False,
            "isEmptyIceList": True,
            "mode": "disabled",
            "enabled": True,
            "customize": True,
            "localIpMasking": False,
            "fillBasedOnIp": True,
            "publicIp": "",
            "localIps": []
        },
        "webGL": {
            "mode": "off",
            "getClientRectsNoise": 2.73985,
            "noise": 15.789
        },
        "clientRects": {
            "mode": "off",
            "noise": 2.73985
        },
        "webGLMetadata": {
            "mode": "mask",
            "vendor": "Imagination Technologies",
            "renderer": "PowerVR SGX Clark"
        },
        "webglParams": {
            "glCanvas": "webgl2",
            "glParamValues": [],
            "extensions": [],
            "supportedFunctions": [
                {"name": "beginQuery", "supported": True},
                {"name": "beginTransformFeedback", "supported": True},
                {"name": "bindBufferBase", "supported": True},
                {"name": "bindBufferRange", "supported": True},
                {"name": "bindSampler", "supported": True},
                {"name": "bindTransformFeedback", "supported": True},
                {"name": "bindVertexArray", "supported": True},
                {"name": "blitFramebuffer", "supported": True},
                {"name": "clearBufferfi", "supported": True},
                {"name": "clearBufferfv", "supported": True},
                {"name": "clearBufferiv", "supported": True},
                {"name": "clearBufferuiv", "supported": True},
                {"name": "clientWaitSync", "supported": True},
                {"name": "compressedTexImage3D", "supported": True},
                {"name": "compressedTexSubImage3D", "supported": True},
                {"name": "copyBufferSubData", "supported": True},
                {"name": "copyTexSubImage3D", "supported": True},
                {"name": "createQuery", "supported": True},
                {"name": "createSampler", "supported": True},
                {"name": "createTransformFeedback", "supported": True},
                {"name": "createVertexArray", "supported": True},
                {"name": "deleteQuery", "supported": True},
                {"name": "deleteSampler", "supported": True},
                {"name": "deleteSync", "supported": True},
                {"name": "deleteTransformFeedback", "supported": True},
                {"name": "deleteVertexArray", "supported": True},
                {"name": "drawArraysInstanced", "supported": True},
                {"name": "drawBuffers", "supported": True},
                {"name": "drawElementsInstanced", "supported": True},
                {"name": "drawRangeElements", "supported": True},
                {"name": "endQuery", "supported": True},
                {"name": "endTransformFeedback", "supported": True},
                {"name": "fenceSync", "supported": True},
                {"name": "framebufferTextureLayer", "supported": True},
                {"name": "getActiveUniformBlockName", "supported": True},
                {"name": "getActiveUniformBlockParameter", "supported": True},
                {"name": "getActiveUniforms", "supported": True},
                {"name": "getBufferSubData", "supported": True},
                {"name": "getFragDataLocation", "supported": True},
                {"name": "getIndexedParameter", "supported": True},
                {"name": "getInternalformatParameter", "supported": True},
                {"name": "getQuery", "supported": True},
                {"name": "getQueryParameter", "supported": True},
                {"name": "getSamplerParameter", "supported": True},
                {"name": "getSyncParameter", "supported": True},
                {"name": "getTransformFeedbackVarying", "supported": True},
                {"name": "getUniformBlockIndex", "supported": True},
                {"name": "getUniformIndices", "supported": True},
                {"name": "invalidateFramebuffer", "supported": True},
                {"name": "invalidateSubFramebuffer", "supported": True},
                {"name": "isQuery", "supported": True},
                {"name": "isSampler", "supported": True},
                {"name": "isSync", "supported": True},
                {"name": "isTransformFeedback", "supported": True},
                {"name": "isVertexArray", "supported": True},
                {"name": "pauseTransformFeedback", "supported": True},
                {"name": "readBuffer", "supported": True},
                {"name": "renderbufferStorageMultisample", "supported": True},
                {"name": "resumeTransformFeedback", "supported": True},
                {"name": "samplerParameterf", "supported": True},
                {"name": "samplerParameteri", "supported": True},
                {"name": "texImage3D", "supported": True},
                {"name": "texStorage2D", "supported": True},
                {"name": "texStorage3D", "supported": True},
                {"name": "texSubImage3D", "supported": True},
                {"name": "transformFeedbackVaryings", "supported": True},
                {"name": "uniform1ui", "supported": True},
                {"name": "uniform1uiv", "supported": True},
                {"name": "uniform2ui", "supported": True},
                {"name": "uniform2uiv", "supported": True},
                {"name": "uniform3ui", "supported": True},
                {"name": "uniform3uiv", "supported": True},
                {"name": "uniform4ui", "supported": True},
                {"name": "uniform4uiv", "supported": True},
                {"name": "uniformBlockBinding", "supported": True},
                {"name": "uniformMatrix2x3fv", "supported": True},
                {"name": "uniformMatrix2x4fv", "supported": True},
                {"name": "uniformMatrix3x2fv", "supported": True},
                {"name": "uniformMatrix3x4fv", "supported": True},
                {"name": "uniformMatrix4x2fv", "supported": True},
                {"name": "uniformMatrix4x3fv", "supported": True},
                {"name": "vertexAttribDivisor", "supported": True},
                {"name": "vertexAttribI4i", "supported": True},
                {"name": "vertexAttribI4iv", "supported": True},
                {"name": "vertexAttribI4ui", "supported": True},
                {"name": "vertexAttribI4uiv", "supported": True},
                {"name": "vertexAttribIPointer", "supported": True},
                {"name": "waitSync", "supported": True}
            ]
        },
        "permissions": {
            "createProfile": True,
            "deleteProfile": True,
            "updateProfile": True,
            "runProfile": True,
            "runProfileWeb": True,
            "viewProfile": True,
            "addProfileTag": True,
            "removeProfileTag": True,
            "viewShareLinks": True,
            "createShareLinks": True,
            "updateShareLinks": True,
            "deleteShareLinks": True,
            "viewCustomExtensions": True
        }
    }


async def gologin_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    Entry point for GoLogin profile creation
    User clicks "🌐 Create GoLogin Profile" button
    """
    user = update.effective_user
    user_id = user.id
    
    try:
        # Check the live orders database on every attempt. A newly verified
        # purchase therefore unlocks the creator immediately without restart
        # or cached access state.
        if not _has_gologin_access(user_id):
            await update.message.reply_text(
                "🔒 <b>GoLogin Creator Locked</b>\n\n"
                "Purchase any TOKEN to unlock GoLogin Profile Creator for 30 days.\n\n"
                "After payment is completed, tap <b>🌐 Create GoLogin Profile</b> again. "
                "Access activates instantly.",
                parse_mode=ParseMode.HTML,
            )
            return ConversationHandler.END

        # Clear any previous GoLogin data
        context.user_data.pop('gologin_token', None)
        context.user_data.pop('gologin_count', None)
        
        # Set conversation state
        context.user_data['gologin_state'] = GOLOGIN_TOKEN_INPUT
        
        logger.info(f"🌐 User {user_id} started GoLogin profile creation")

        # Notify admins as soon as user starts GoLogin flow via the bot
        try:
            admin_ids = _get_admin_ids()
            if admin_ids and user:
                username = f"@{user.username}" if getattr(user, "username", None) else "—"
                first_name = html.escape(getattr(user, "first_name", "") or "User")
                admin_message = (
                    "🌐 <b>GoLogin Profile Flow Started</b>\n\n"
                    f"👤 <b>User:</b> {first_name} ({html.escape(username)})\n"
                    f"🆔 <b>User ID:</b> <code>{user.id}</code>\n"
                    f"⏰ <b>Time:</b> {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n"
                    "ℹ️ User just pressed the 'Create GoLogin Profile' button in the bot."
                )
                for admin_id in admin_ids:
                    try:
                        await context.bot.send_message(
                            chat_id=admin_id,
                            text=admin_message,
                            parse_mode=ParseMode.HTML,
                        )
                    except Exception as notify_err:
                        logger.warning(f"Failed to notify admin {admin_id} about GoLogin start: {notify_err}")
        except Exception as e_notify:
            logger.error(f"Error during GoLogin start admin notification: {e_notify}")
        
        # Ask for Bearer token
        message = (
            "🌐 <b>GoLogin Profile Creator</b>\n\n"
            "This feature allows you to create GoLogin browser profiles automatically.\n\n"
            "🔑 <b>Step 1: Enter Bearer TOKEN</b>\n\n"
            "Please enter your GoLogin Bearer TOKEN:\n"
            "<i>(This will be used only for this session and not stored)</i>\n\n"
            "💡 <b>Where to find your token:</b>\n"
            "1. Log in to GoLogin dashboard\n"
            "2. Go to Settings → API\n"
            "3. Copy your Bearer TOKEN"
        )
        
        # Create inline cancel button
        cancel_keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("❌ Cancel", callback_data="gologin_cancel")]
        ])
        
        await update.message.reply_text(
            message,
            parse_mode=ParseMode.HTML,
            reply_markup=cancel_keyboard
        )
        
        return GOLOGIN_TOKEN_INPUT
        
    except Exception as e:
        logger.error(f"Error in gologin_start: {e}")
        await update.message.reply_text(
            "❌ An error occurred. Please try again later.",
            parse_mode=ParseMode.HTML
        )
        return ConversationHandler.END


async def gologin_token_input(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    Handle Bearer token input
    Validate and proceed to count input
    """
    user_input = update.message.text.strip()
    user_id = update.effective_user.id
    
    try:
        # Basic validation (Bearer tokens are typically long alphanumeric strings)
        if len(user_input) < 20:
            cancel_keyboard = InlineKeyboardMarkup([
                [InlineKeyboardButton("❌ Cancel", callback_data="gologin_cancel")]
            ])
            await update.message.reply_text(
                "❌ <b>Invalid TOKEN</b>\n\n"
                "The Bearer token seems too short. Please enter a valid GoLogin Bearer TOKEN.\n\n"
                "💡 TOKEN are usually long alphanumeric strings (40+ characters).",
                parse_mode=ParseMode.HTML,
                reply_markup=cancel_keyboard,
            )
            return GOLOGIN_TOKEN_INPUT
        
        # Store token in context (memory only, not database)
        context.user_data['gologin_token'] = user_input
        
        # Update state to count input
        context.user_data['gologin_state'] = GOLOGIN_COUNT_INPUT
        
        logger.info(f"🔑 User {user_id} provided GoLogin token (length: {len(user_input)})")
        
        # Ask for profile count
        message = (
            "✅ <b>TOKEN Received!</b>\n\n"
            "🔢 <b>Step 2: Number of Profiles</b>\n\n"
            "How many GoLogin profiles would you like to create?\n\n"
            f"Enter a number (1-{MAX_PROFILES_PER_REQUEST}):"
        )
        
        cancel_keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("❌ Cancel", callback_data="gologin_cancel")]
        ])
        
        await update.message.reply_text(
            message,
            parse_mode=ParseMode.HTML,
            reply_markup=cancel_keyboard
        )
        
        return GOLOGIN_COUNT_INPUT
        
    except Exception as e:
        logger.error(f"Error in gologin_token_input: {e}")
        await update.message.reply_text(
            "❌ An error occurred. Please try again.",
            parse_mode=ParseMode.HTML
        )
        return ConversationHandler.END


async def gologin_count_input(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    Handle profile count input
    Validate and start profile creation
    """
    user_input = update.message.text.strip()
    user_id = update.effective_user.id
    
    try:
        # Validate input is a number
        try:
            profile_count = int(user_input)
        except ValueError:
            await update.message.reply_text(
                "❌ <b>Invalid Input</b>\n\n"
                "Please enter a valid number.\n\n"
                f"Example: 5",
                parse_mode=ParseMode.HTML
            )
            return GOLOGIN_COUNT_INPUT
        
        # Validate range
        if profile_count < 1 or profile_count > MAX_PROFILES_PER_REQUEST:
            await update.message.reply_text(
                "❌ <b>Invalid Number</b>\n\n"
                f"Please enter a number between 1 and {MAX_PROFILES_PER_REQUEST}.",
                parse_mode=ParseMode.HTML
            )
            return GOLOGIN_COUNT_INPUT
        
        # Store count
        context.user_data['gologin_count'] = profile_count
        
        # Get token from context
        bearer_token = context.user_data.get('gologin_token')
        if not bearer_token:
            await update.message.reply_text(
                "❌ Session expired. Please start again with /start",
                parse_mode=ParseMode.HTML
            )
            return ConversationHandler.END
        
        logger.info(f"🚀 User {user_id} starting creation of {profile_count} GoLogin profiles")
        
        # Show starting message
        start_message = await update.message.reply_text(
            f"🚀 <b>Starting Profile Creation...</b>\n\n"
            f"Creating {profile_count} GoLogin profile(s)...\n"
            f"Please wait, this may take a few moments.\n\n"
            f"⏳ Initializing...",
            parse_mode=ParseMode.HTML
        )
        
        # Start profile creation in background task - NON-BLOCKING for other users
        chat_id = update.effective_chat.id
        message_id = start_message.message_id
        
        # Launch as background task using NEW PARALLEL SYSTEM - ultra-fast, non-blocking
        asyncio.create_task(
            create_profiles_with_progress(
                bearer_token=bearer_token,
                profile_count=profile_count,
                bot_context=context,
                chat_id=chat_id,
                message_id=message_id,
                user_id=user_id
            )
        )
        
        logger.info(f"🚀 GoLogin creation task launched in background for user {user_id} - not blocking other users")
        
        # Clear sensitive data and state from context
        context.user_data.pop('gologin_token', None)
        context.user_data.pop('gologin_count', None)
        context.user_data.pop('gologin_state', None)
        
        return ConversationHandler.END
        
    except Exception as e:
        logger.error(f"Error in gologin_count_input: {e}")
        await update.message.reply_text(
            "❌ An error occurred. Please try again.",
            parse_mode=ParseMode.HTML
        )
        return ConversationHandler.END


async def create_gologin_profiles(context, chat_id, message_id, bearer_token, profile_count, user_id):
    """
    Create GoLogin profiles in parallel batches for maximum speed without blocking other users
    Uses parallel processing with controlled concurrency for optimal performance
    """
    created_profiles = []
    failed_profiles = []
    start_time = datetime.now()
    
    # Batch size for parallel processing - create multiple profiles simultaneously
    BATCH_SIZE = 5  # Create 5 profiles in parallel
    semaphore = asyncio.Semaphore(BATCH_SIZE)
    
    async def create_single_profile(profile_num):
        """Create a single profile with concurrency control"""
        async with semaphore:
            try:
                profile_name = generate_random_profile_name()
                profile_data = generate_profile_json(profile_name)
                
                headers = {
                    "Authorization": f"Bearer {bearer_token}",
                    "Content-Type": "application/json"
                }
                
                # ⚡ FAST: Run blocking request in executor with 5s timeout
                loop = asyncio.get_event_loop()
                response = await loop.run_in_executor(
                    None,
                    lambda: requests.post(
                        GOLOGIN_API_URL,
                        headers=headers,
                        json=profile_data,
                        timeout=5  # Reduced from 30s to 5s for speed
                    )
                )
                
                if response.status_code in [200, 201]:
                    logger.info(f"✅ Created profile: {profile_name} for user {user_id}")
                    return (True, profile_name, None)
                else:
                    error_msg = f"API Error {response.status_code}"
                    logger.error(f"❌ Failed to create profile {profile_name}: {response.status_code}")
                    return (False, profile_name, error_msg)
                    
            except Exception as e:
                logger.error(f"❌ Error creating profile: {e}")
                return (False, profile_name if 'profile_name' in locals() else f"Profile_{profile_num}", str(e)[:50])
    
    try:
        # Process in batches for progress updates
        for batch_start in range(0, profile_count, BATCH_SIZE):
            batch_end = min(batch_start + BATCH_SIZE, profile_count)
            batch_tasks = [
                create_single_profile(i + 1)
                for i in range(batch_start, batch_end)
            ]
            
            # Update progress before batch
            progress_message = (
                f"🚀 <b>Creating GoLogin Profiles</b>\n\n"
                f"📊 Progress: {batch_start}/{profile_count}\n\n"
                f"⏳ Creating batch of {len(batch_tasks)} profiles in parallel..."
            )
            
            try:
                await context.bot.edit_message_text(
                    chat_id=chat_id,
                    message_id=message_id,
                    text=progress_message,
                    parse_mode=ParseMode.HTML
                )
            except:
                pass  # Ignore edit errors
            
            # Execute batch in parallel
            batch_results = await asyncio.gather(*batch_tasks, return_exceptions=True)
            
            # Process results
            for result in batch_results:
                if isinstance(result, Exception):
                    failed_profiles.append(("Unknown", str(result)[:50]))
                else:
                    success, profile_name, error = result
                    if success:
                        created_profiles.append(profile_name)
                    else:
                        failed_profiles.append((profile_name, error))
            
            # Brief delay between batches only
            if batch_end < profile_count:
                await asyncio.sleep(0.5)
                
        
        # Calculate duration
        end_time = datetime.now()
        duration = (end_time - start_time).total_seconds()
        
        # Build final summary message
        summary_message = (
            f"🎉 <b>Profile Creation Complete!</b>\n\n"
            f"📊 <b>Summary:</b>\n"
            f"✅ Successfully created: {len(created_profiles)}/{profile_count}\n"
        )
        
        if failed_profiles:
            summary_message += f"❌ Failed: {len(failed_profiles)}/{profile_count}\n"
        
        summary_message += f"⏱️ Total time: {duration:.1f} seconds\n\n"
        
        # List created profiles
        if created_profiles:
            summary_message += "<b>✅ Created Profiles:</b>\n"
            for profile in created_profiles:
                summary_message += f"  • {profile}\n"
        
        # List failed profiles (if any)
        if failed_profiles:
            summary_message += "\n<b>❌ Failed Profiles:</b>\n"
            for profile, error in failed_profiles[:5]:  # Show max 5 errors
                summary_message += f"  • {profile}: {error}\n"
            if len(failed_profiles) > 5:
                summary_message += f"  <i>... and {len(failed_profiles) - 5} more</i>\n"
        
        summary_message += "\n━━━━━━━━━━━━━━━━━━━━\n"
        summary_message += "Thank you for using GoLogin Profile Creator! 🌐"
        
        # Send final summary
        await context.bot.edit_message_text(
            chat_id=chat_id,
            message_id=message_id,
            text=summary_message,
            parse_mode=ParseMode.HTML
        )
        
        logger.info(f"✅ GoLogin creation completed for user {user_id}: {len(created_profiles)} created, {len(failed_profiles)} failed")
        
    except Exception as e:
        logger.error(f"Error in create_gologin_profiles: {e}")
        try:
            await context.bot.edit_message_text(
                chat_id=chat_id,
                message_id=message_id,
                text=(
                    "❌ <b>Profile Creation Failed</b>\n\n"
                    "An unexpected error occurred during profile creation.\n"
                    "Please check your Bearer token and try again.\n\n"
                    f"Error: {str(e)[:100]}"
                ),
                parse_mode=ParseMode.HTML
            )
        except:
            pass


async def cancel_gologin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Cancel the GoLogin profile creation flow"""
    query = update.callback_query
    await query.answer()
    
    # Clear context data and state
    context.user_data.pop('gologin_token', None)
    context.user_data.pop('gologin_count', None)
    context.user_data.pop('gologin_state', None)
    
    await query.edit_message_text(
        "❌ <b>GoLogin Profile Creation Cancelled</b>\n\n"
        "You can start again anytime by clicking the button.",
        parse_mode=ParseMode.HTML
    )
    
    logger.info(f"User {update.effective_user.id} cancelled GoLogin profile creation")
    
    return ConversationHandler.END
