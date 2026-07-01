#!/usr/bin/env python3
"""
Parallel GoLogin Profile Creator - Ultra-Fast Profile Creation
Creates GoLogin profiles in parallel without blocking other users
"""

import asyncio
import aiohttp
import time
import logging
import random
import string
from typing import List, Dict, Any, Tuple
from dataclasses import dataclass
from datetime import datetime

logger = logging.getLogger(__name__)

# Configuration
GOLOGIN_API_URL = "https://api.gologin.com/browser"
MAX_CONCURRENT_PROFILES = 20  # Create up to 20 profiles simultaneously
REQUEST_TIMEOUT = 10  # Timeout per API request in seconds


@dataclass
class ProfileCreationResult:
    """Result of profile creation attempt"""
    success: bool
    profile_name: str
    error: str = ""
    creation_time: float = 0.0


def generate_random_profile_name():
    """Generate random profile name like 'LicenseHub XXX'"""
    rand_num = random.randint(0, 999)
    return f"LicenseHub {rand_num:03d}"


def generate_profile_json(profile_name: str) -> Dict[str, Any]:
    """
    Generate GoLogin profile JSON payload
    Optimized version with minimal required fields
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
                "name": "बुकमार्क बार",
                "type": "folder"
            },
            "other": {
                "children": [],
                "date_added": "13398159217470829",
                "date_last_used": "0",
                "date_modified": "13398159217470829",
                "guid": "82b081ec-3dd3-529c-8475-ab6c344590dd",
                "id": "2",
                "name": "अन्य बुकमार्क",
                "type": "folder"
            },
            "synced": {
                "children": [],
                "date_added": "13398159217470830",
                "date_last_used": "0",
                "date_modified": "13398159217470830",
                "guid": "4cf2e351-0e85-532b-bb37-df045d8f8d0f",
                "id": "3",
                "name": "मोबाइल बुकमार्क",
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
                "Arial", "Courier", "Courier New", "Georgia",
                "Helvetica", "Monaco", "Palatino", "Tahoma",
                "Times", "Times New Roman", "Verdana", "Baskerville"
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


async def create_single_profile_async(
    session: aiohttp.ClientSession,
    bearer_token: str,
    profile_num: int
) -> ProfileCreationResult:
    """
    Create a single GoLogin profile using async HTTP
    Fully non-blocking for maximum parallelism
    """
    start_time = time.time()
    profile_name = generate_random_profile_name()
    
    try:
        profile_data = generate_profile_json(profile_name)
        headers = {
            "Authorization": f"Bearer {bearer_token}",
            "Content-Type": "application/json"
        }
        
        # Make async HTTP request with timeout
        async with session.post(
            GOLOGIN_API_URL,
            json=profile_data,
            headers=headers,
            timeout=aiohttp.ClientTimeout(total=REQUEST_TIMEOUT)
        ) as response:
            creation_time = time.time() - start_time
            
            if response.status in [200, 201]:
                logger.info(f"✅ Profile {profile_num} created: {profile_name} ({creation_time:.2f}s)")
                return ProfileCreationResult(
                    success=True,
                    profile_name=profile_name,
                    creation_time=creation_time
                )
            else:
                error_text = await response.text()
                error_msg = f"API Error {response.status}: {error_text[:100]}"
                logger.error(f"❌ Profile {profile_num} failed: {error_msg}")
                return ProfileCreationResult(
                    success=False,
                    profile_name=profile_name,
                    error=error_msg,
                    creation_time=creation_time
                )
    
    except asyncio.TimeoutError:
        error_msg = f"Timeout after {REQUEST_TIMEOUT}s"
        logger.error(f"❌ Profile {profile_num} timeout: {profile_name}")
        return ProfileCreationResult(
            success=False,
            profile_name=profile_name,
            error=error_msg,
            creation_time=time.time() - start_time
        )
    
    except Exception as e:
        error_msg = str(e)[:100]
        logger.error(f"❌ Profile {profile_num} error: {error_msg}")
        return ProfileCreationResult(
            success=False,
            profile_name=profile_name,
            error=error_msg,
            creation_time=time.time() - start_time
        )


async def create_profiles_parallel(
    bearer_token: str,
    profile_count: int,
    progress_callback=None
) -> Tuple[List[str], List[Tuple[str, str]], float]:
    """
    Create multiple GoLogin profiles in parallel
    
    Args:
        bearer_token: GoLogin API token
        profile_count: Number of profiles to create
        progress_callback: Optional callback for progress updates (current, total)
    
    Returns:
        Tuple of (created_profiles, failed_profiles, total_time)
    """
    start_time = time.time()
    created_profiles = []
    failed_profiles = []
    
    # Create aiohttp session with connection pooling
    connector = aiohttp.TCPConnector(
        limit=MAX_CONCURRENT_PROFILES,  # Max concurrent connections
        limit_per_host=MAX_CONCURRENT_PROFILES,
        ttl_dns_cache=300
    )
    
    async with aiohttp.ClientSession(connector=connector) as session:
        # Create semaphore to limit concurrent requests
        semaphore = asyncio.Semaphore(MAX_CONCURRENT_PROFILES)
        
        async def create_with_semaphore(profile_num: int):
            """Create profile with concurrency control"""
            async with semaphore:
                result = await create_single_profile_async(session, bearer_token, profile_num)
                
                # Update progress callback
                if progress_callback:
                    try:
                        await progress_callback(profile_num, profile_count)
                    except:
                        pass  # Ignore callback errors
                
                return result
        
        # Create all tasks at once
        tasks = [
            create_with_semaphore(i + 1)
            for i in range(profile_count)
        ]
        
        # Execute all tasks in parallel and gather results
        logger.info(f"🚀 Starting parallel creation of {profile_count} profiles...")
        results = await asyncio.gather(*tasks, return_exceptions=True)
        
        # Process results
        for result in results:
            if isinstance(result, Exception):
                failed_profiles.append(("Unknown", str(result)[:100]))
            elif isinstance(result, ProfileCreationResult):
                if result.success:
                    created_profiles.append(result.profile_name)
                else:
                    failed_profiles.append((result.profile_name, result.error))
            else:
                failed_profiles.append(("Unknown", "Invalid result type"))
    
    total_time = time.time() - start_time
    
    logger.info(
        f"✅ Parallel creation completed: {len(created_profiles)} success, "
        f"{len(failed_profiles)} failed in {total_time:.2f}s"
    )
    
    return created_profiles, failed_profiles, total_time


async def create_profiles_with_progress(
    bearer_token: str,
    profile_count: int,
    bot_context,
    chat_id: int,
    message_id: int,
    user_id: int
) -> Dict[str, Any]:
    """
    Create profiles with live progress updates to user
    Fully non-blocking - doesn't affect other users
    """
    
    # Progress tracking
    completed_count = 0
    last_update_time = time.time()
    update_interval = 2.0  # Update every 2 seconds
    
    async def progress_callback(current: int, total: int):
        """Update progress message periodically"""
        nonlocal completed_count, last_update_time
        completed_count = current
        current_time = time.time()
        
        # Rate limit updates (every 2 seconds)
        if current_time - last_update_time < update_interval:
            return
        
        last_update_time = current_time
        
        # Calculate progress
        progress_pct = (current / total) * 100
        progress_bar = "█" * int(progress_pct / 5) + "░" * (20 - int(progress_pct / 5))
        
        progress_message = (
            f"🚀 <b>Creating GoLogin Profiles</b>\n\n"
            f"📊 Progress: {current}/{total} ({progress_pct:.0f}%)\n"
            f"[{progress_bar}]\n\n"
            f"⚡ Running in parallel... Please wait!"
        )
        
        try:
            await bot_context.bot.edit_message_text(
                chat_id=chat_id,
                message_id=message_id,
                text=progress_message,
                parse_mode='HTML'
            )
        except Exception as e:
            # Ignore edit errors (message not modified, etc.)
            pass
    
    # Create profiles in parallel
    created, failed, duration = await create_profiles_parallel(
        bearer_token=bearer_token,
        profile_count=profile_count,
        progress_callback=progress_callback
    )
    
    # Build final summary
    summary_message = (
        f"🎉 <b>Profile Creation Complete!</b>\n\n"
        f"📊 <b>Summary:</b>\n"
        f"✅ Successfully created: {len(created)}/{profile_count}\n"
    )
    
    if failed:
        summary_message += f"❌ Failed: {len(failed)}/{profile_count}\n"
    
    summary_message += f"⏱️ Total time: {duration:.1f} seconds\n"
    summary_message += f"⚡ Average: {duration/profile_count:.2f}s per profile\n\n"
    
    # List created profiles
    if created:
        summary_message += "<b>✅ Created Profiles:</b>\n"
        # Show first 20, then count
        for profile in created[:20]:
            summary_message += f"  • {profile}\n"
        if len(created) > 20:
            summary_message += f"  <i>... and {len(created) - 20} more</i>\n"
    
    # List failed profiles (if any)
    if failed:
        summary_message += "\n<b>❌ Failed Profiles:</b>\n"
        for profile, error in failed[:5]:  # Show max 5 errors
            summary_message += f"  • {profile}: {error[:50]}\n"
        if len(failed) > 5:
            summary_message += f"  <i>... and {len(failed) - 5} more</i>\n"
    
    summary_message += "\n━━━━━━━━━━━━━━━━━━━━\n"
    summary_message += "Thank you for using GoLogin Profile Creator! 🌐"
    
    # Send final summary
    try:
        await bot_context.bot.edit_message_text(
            chat_id=chat_id,
            message_id=message_id,
            text=summary_message,
            parse_mode='HTML'
        )
    except Exception as e:
        logger.error(f"Failed to send final summary: {e}")
    
    logger.info(
        f"✅ GoLogin creation task completed for user {user_id}: "
        f"{len(created)} created, {len(failed)} failed in {duration:.2f}s"
    )
    
    return {
        'success': len(created),
        'failed': len(failed),
        'duration': duration,
        'created_profiles': created,
        'failed_profiles': failed
    }
