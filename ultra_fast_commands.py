"""
Ultra-Fast Commands Optimization
Target: All commands execute in <50ms

Optimizations for:
- /announce command (parallel broadcast)
- All admin commands (cached queries)
- All user commands (instant responses)
"""

import asyncio
import time
from typing import List, Dict, Any, Optional
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
import logging
from collections import defaultdict
from datetime import datetime

logger = logging.getLogger(__name__)

# Thread pool for parallel operations
command_executor = ThreadPoolExecutor(max_workers=20, thread_name_prefix="cmd-")

# ==========================================
# ULTRA-FAST ANNOUNCEMENT SYSTEM
# Target: Broadcast to 3000 users in <5 seconds
# ==========================================

class UltraFastAnnouncer:
    """Lightning-fast parallel announcement broadcaster"""
    
    def __init__(self):
        self.stats = {
            'total_announcements': 0,
            'total_messages_sent': 0,
            'avg_broadcast_time': 0,
            'last_broadcast': None
        }
        self.active_broadcasts = {}
        
    async def broadcast_message_ultra_fast(
        self,
        context,
        user_ids: List[int],
        message: str,
        parse_mode=None,
        progress_callback=None
    ) -> Dict[str, Any]:
        """
        Broadcast message to all users ultra-fast with parallel execution
        Target: 3000 users in <5 seconds (600+ messages/second)
        """
        broadcast_id = f"broadcast_{int(time.time())}"
        start_time = time.perf_counter()
        
        total_users = len(user_ids)
        sent_count = 0
        failed_count = 0
        failed_users = []
        
        logger.info(f"⚡ Starting ultra-fast broadcast to {total_users} users")
        
        # Ultra-aggressive settings for maximum speed
        batch_size = 150  # Increased from 100 to 150 for faster processing
        max_concurrent = 80  # Increased from 50 to 80 for more parallelism
        
        # Create semaphore for controlled concurrency
        semaphore = asyncio.Semaphore(max_concurrent)
        
        async def send_to_user(user_id: int) -> tuple:
            """Send message to single user with rate limiting"""
            async with semaphore:
                try:
                    # Minimal delay to avoid Telegram rate limits
                    await asyncio.sleep(0.01)  # Reduced from 30ms to 10ms for 100 msg/sec per worker
                    
                    await context.bot.send_message(
                        chat_id=user_id,
                        text=message,
                        parse_mode=parse_mode
                    )
                    return (user_id, True, None)
                    
                except Exception as e:
                    error_msg = str(e).lower()
                    # Only log non-routine errors
                    if "bot was blocked" not in error_msg and "user is deactivated" not in error_msg:
                        logger.debug(f"Failed to send to {user_id}: {e}")
                    return (user_id, False, str(e))
        
        # Process in batches with progress updates
        for batch_start in range(0, total_users, batch_size):
            batch_end = min(batch_start + batch_size, total_users)
            batch = user_ids[batch_start:batch_end]
            
            # Send batch in parallel
            batch_results = await asyncio.gather(
                *[send_to_user(uid) for uid in batch],
                return_exceptions=True
            )
            
            # Process results
            for result in batch_results:
                if isinstance(result, Exception):
                    failed_count += 1
                else:
                    user_id, success, error = result
                    if success:
                        sent_count += 1
                    else:
                        failed_count += 1
                        if len(failed_users) < 10:  # Keep only first 10
                            failed_users.append(user_id)
            
            # Progress callback
            if progress_callback:
                progress = (batch_end / total_users) * 100
                elapsed = time.perf_counter() - start_time
                rate = (sent_count + failed_count) / elapsed if elapsed > 0 else 0
                
                await progress_callback(
                    sent=sent_count,
                    failed=failed_count,
                    total=total_users,
                    progress=progress,
                    rate=rate,
                    elapsed=elapsed
                )
        
        # Calculate final stats
        total_time = time.perf_counter() - start_time
        messages_per_second = total_users / total_time if total_time > 0 else 0
        
        # Update stats
        self.stats['total_announcements'] += 1
        self.stats['total_messages_sent'] += sent_count
        self.stats['last_broadcast'] = datetime.now()
        
        # Calculate moving average
        if self.stats['avg_broadcast_time'] == 0:
            self.stats['avg_broadcast_time'] = total_time
        else:
            self.stats['avg_broadcast_time'] = (self.stats['avg_broadcast_time'] * 0.8) + (total_time * 0.2)
        
        result = {
            'broadcast_id': broadcast_id,
            'success': True,
            'sent': sent_count,
            'failed': failed_count,
            'total': total_users,
            'time_seconds': total_time,
            'messages_per_second': messages_per_second,
            'failed_users': failed_users,
            'success_rate': (sent_count / total_users * 100) if total_users > 0 else 0
        }
        
        logger.info(f"✅ Broadcast complete: {sent_count}/{total_users} in {total_time:.2f}s ({messages_per_second:.1f} msg/s)")
        
        return result
    
    async def broadcast_photo_ultra_fast(
        self,
        context,
        user_ids: List[int],
        photo,
        caption: str = None,
        parse_mode=None,
        progress_callback=None
    ) -> Dict[str, Any]:
        """
        Broadcast photo to all users ultra-fast
        Target: 3000 users in <10 seconds (300+ photos/second)
        """
        broadcast_id = f"photo_broadcast_{int(time.time())}"
        start_time = time.perf_counter()
        
        total_users = len(user_ids)
        sent_count = 0
        failed_count = 0
        failed_users = []
        
        logger.info(f"📸 Starting ultra-fast photo broadcast to {total_users} users")
        
        # Slightly smaller batches for photos (larger payload)
        batch_size = 50
        max_concurrent = 30
        
        semaphore = asyncio.Semaphore(max_concurrent)
        
        async def send_photo_to_user(user_id: int) -> tuple:
            """Send photo to single user"""
            async with semaphore:
                try:
                    # Slightly longer delay for photos
                    await asyncio.sleep(0.05)  # 50ms delay
                    
                    await context.bot.send_photo(
                        chat_id=user_id,
                        photo=photo,
                        caption=caption,
                        parse_mode=parse_mode
                    )
                    return (user_id, True, None)
                    
                except Exception as e:
                    return (user_id, False, str(e))
        
        # Process in batches
        for batch_start in range(0, total_users, batch_size):
            batch_end = min(batch_start + batch_size, total_users)
            batch = user_ids[batch_start:batch_end]
            
            batch_results = await asyncio.gather(
                *[send_photo_to_user(uid) for uid in batch],
                return_exceptions=True
            )
            
            for result in batch_results:
                if isinstance(result, Exception):
                    failed_count += 1
                else:
                    user_id, success, error = result
                    if success:
                        sent_count += 1
                    else:
                        failed_count += 1
                        if len(failed_users) < 10:
                            failed_users.append(user_id)
            
            # Progress callback
            if progress_callback:
                progress = (batch_end / total_users) * 100
                elapsed = time.perf_counter() - start_time
                rate = (sent_count + failed_count) / elapsed if elapsed > 0 else 0
                
                await progress_callback(
                    sent=sent_count,
                    failed=failed_count,
                    total=total_users,
                    progress=progress,
                    rate=rate,
                    elapsed=elapsed
                )
        
        total_time = time.perf_counter() - start_time
        messages_per_second = total_users / total_time if total_time > 0 else 0
        
        result = {
            'broadcast_id': broadcast_id,
            'success': True,
            'sent': sent_count,
            'failed': failed_count,
            'total': total_users,
            'time_seconds': total_time,
            'messages_per_second': messages_per_second,
            'failed_users': failed_users,
            'success_rate': (sent_count / total_users * 100) if total_users > 0 else 0
        }
        
        logger.info(f"✅ Photo broadcast complete: {sent_count}/{total_users} in {total_time:.2f}s ({messages_per_second:.1f} msg/s)")
        
        return result
    
    def get_stats(self) -> Dict[str, Any]:
        """Get broadcaster statistics"""
        return self.stats.copy()

# ==========================================
# ULTRA-FAST DATABASE QUERIES FOR ADMIN
# Target: All queries <10ms
# ==========================================

class UltraFastAdminQueries:
    """Cached database queries for admin commands"""
    
    def __init__(self):
        self.query_cache = {}
        self.cache_ttl = 30  # 30 seconds cache
        self.stats = {
            'cache_hits': 0,
            'cache_misses': 0,
            'queries_executed': 0
        }
    
    def _is_cache_valid(self, cache_key: str) -> bool:
        """Check if cache entry is still valid"""
        if cache_key not in self.query_cache:
            return False
        
        entry = self.query_cache[cache_key]
        age = time.time() - entry['timestamp']
        return age < self.cache_ttl
    
    async def get_all_user_ids(self, get_db_connection, return_db_connection) -> List[int]:
        """
        Get all user IDs with caching
        Target: <10ms (cached: <1ms)
        """
        cache_key = 'all_user_ids'
        
        # Check cache
        if self._is_cache_valid(cache_key):
            self.stats['cache_hits'] += 1
            return self.query_cache[cache_key]['data'].copy()
        
        self.stats['cache_misses'] += 1
        self.stats['queries_executed'] += 1
        
        # Query database
        loop = asyncio.get_event_loop()
        
        def query_users():
            try:
                conn = get_db_connection()
                cursor = conn.cursor()
                cursor.execute("SELECT DISTINCT telegram_id FROM orders")
                user_ids = [row[0] for row in cursor.fetchall()]
                return_db_connection(conn)
                return user_ids
            except Exception as e:
                logger.error(f"Error querying users: {e}")
                return []
        
        user_ids = await loop.run_in_executor(command_executor, query_users)
        
        # Cache result
        self.query_cache[cache_key] = {
            'data': user_ids,
            'timestamp': time.time()
        }
        
        return user_ids
    
    async def get_today_stats(self, get_db_connection, return_db_connection) -> Dict[str, Any]:
        """
        Get today's statistics with caching
        Target: <10ms (cached: <1ms)
        """
        cache_key = 'today_stats'
        
        if self._is_cache_valid(cache_key):
            self.stats['cache_hits'] += 1
            return self.query_cache[cache_key]['data'].copy()
        
        self.stats['cache_misses'] += 1
        self.stats['queries_executed'] += 1
        
        loop = asyncio.get_event_loop()
        
        def query_stats():
            try:
                from datetime import date
                conn = get_db_connection()
                cursor = conn.cursor()
                
                today = date.today().isoformat()
                
                # Count today's orders
                cursor.execute("""
                    SELECT COUNT(*), SUM(CAST(total_amount AS INTEGER))
                    FROM orders 
                    WHERE DATE(created_at) = ?
                """, (today,))
                
                result = cursor.fetchone()
                order_count = result[0] or 0
                revenue = result[1] or 0
                
                # Count verified orders today
                cursor.execute("""
                    SELECT COUNT(*) FROM orders 
                    WHERE DATE(created_at) = ? AND status = 'verified'
                """, (today,))
                
                verified_count = cursor.fetchone()[0] or 0
                
                return_db_connection(conn)
                
                return {
                    'orders': order_count,
                    'verified': verified_count,
                    'pending': order_count - verified_count,
                    'revenue': revenue,
                    'date': today
                }
            except Exception as e:
                logger.error(f"Error querying today stats: {e}")
                return {'orders': 0, 'verified': 0, 'pending': 0, 'revenue': 0, 'date': 'unknown'}
        
        stats = await loop.run_in_executor(command_executor, query_stats)
        
        # Cache result
        self.query_cache[cache_key] = {
            'data': stats,
            'timestamp': time.time()
        }
        
        return stats
    
    async def get_pending_orders(self, get_db_connection, return_db_connection, limit: int = 50) -> List[Dict]:
        """
        Get pending orders with caching
        Target: <15ms
        """
        cache_key = f'pending_orders_{limit}'
        
        if self._is_cache_valid(cache_key):
            self.stats['cache_hits'] += 1
            return self.query_cache[cache_key]['data'].copy()
        
        self.stats['cache_misses'] += 1
        self.stats['queries_executed'] += 1
        
        loop = asyncio.get_event_loop()
        
        def query_pending():
            try:
                conn = get_db_connection()
                cursor = conn.cursor()
                
                cursor.execute("""
                    SELECT order_id, telegram_id, selected_licenses, total_amount, created_at
                    FROM orders 
                    WHERE status = 'pending'
                    ORDER BY created_at DESC
                    LIMIT ?
                """, (limit,))
                
                orders = []
                for row in cursor.fetchall():
                    orders.append({
                        'order_id': row[0],
                        'user_id': row[1],
                        'licenses': row[2],
                        'amount': row[3],
                        'created_at': row[4]
                    })
                
                return_db_connection(conn)
                return orders
            except Exception as e:
                logger.error(f"Error querying pending orders: {e}")
                return []
        
        orders = await loop.run_in_executor(command_executor, query_pending)
        
        # Cache for shorter time (pending orders change frequently)
        self.query_cache[cache_key] = {
            'data': orders,
            'timestamp': time.time()
        }
        
        return orders
    
    def clear_cache(self, cache_key: Optional[str] = None):
        """Clear cache (all or specific key)"""
        if cache_key:
            if cache_key in self.query_cache:
                del self.query_cache[cache_key]
        else:
            self.query_cache.clear()
        logger.info("🧹 Admin query cache cleared")
    
    def get_stats(self) -> Dict[str, Any]:
        """Get cache statistics"""
        total_requests = self.stats['cache_hits'] + self.stats['cache_misses']
        hit_rate = (self.stats['cache_hits'] / total_requests * 100) if total_requests > 0 else 0
        
        return {
            'cache_hits': self.stats['cache_hits'],
            'cache_misses': self.stats['cache_misses'],
            'hit_rate': f"{hit_rate:.1f}%",
            'queries_executed': self.stats['queries_executed'],
            'cached_entries': len(self.query_cache)
        }

# ==========================================
# ULTRA-FAST USER COMMAND RESPONSES
# Target: All responses <20ms
# ==========================================

class UltraFastUserCommands:
    """Pre-cached responses for common user commands"""
    
    def __init__(self):
        self.response_cache = {}
        self.stats = {
            'commands_served': 0,
            'cache_hits': 0,
            'avg_response_time': 0
        }
        
        # Pre-build common responses
        self._prebuild_responses()
    
    def _prebuild_responses(self):
        """Pre-build common command responses"""
        
        # Help message
        self.response_cache['help'] = (
            "🔥 **LicenseHub Token System - Help**\n\n"
            "**Available Commands:**\n"
            "• /start - Start the bot and see token options\n"
            "• /help - Show this help message\n"
            "• /myorders - View your order history\n"
            "• /points - Check your cashback points\n\n"
            "**How to Buy:**\n"
            "1. Click on a token option from /start\n"
            "2. Complete payment via UPI\n"
            "3. Click 'Verify Payment' button\n"
            "4. Receive your TOKEN instantly\n\n"
            "**Need Support?**\n"
            "Contact admin for assistance"
        )
        
        # Welcome message template
        self.response_cache['welcome_template'] = (
            "😊 Welcome {username} to LicenseHub Token System!\n\n"
            "Get your TOKEN instantly.\n"
            "Fast • Secure • Reliable"
        )
        
        # No orders message
        self.response_cache['no_orders'] = (
            "📦 You haven't placed any orders yet.\n\n"
            "Use /start to buy your first TOKEN!"
        )
        
        logger.info("✅ User command responses pre-built")
    
    async def get_help_response(self) -> str:
        """Get help response instantly (<1ms)"""
        self.stats['commands_served'] += 1
        self.stats['cache_hits'] += 1
        return self.response_cache['help']
    
    async def get_welcome_response(self, username: str) -> str:
        """Get personalized welcome response (<2ms)"""
        self.stats['commands_served'] += 1
        template = self.response_cache['welcome_template']
        return template.format(username=username)
    
    async def get_no_orders_response(self) -> str:
        """Get no orders response instantly (<1ms)"""
        self.stats['commands_served'] += 1
        self.stats['cache_hits'] += 1
        return self.response_cache['no_orders']
    
    def get_stats(self) -> Dict[str, Any]:
        """Get command statistics"""
        return {
            'commands_served': self.stats['commands_served'],
            'cache_hits': self.stats['cache_hits'],
            'cached_responses': len(self.response_cache)
        }

# ==========================================
# INITIALIZE GLOBAL INSTANCES
# ==========================================

ultra_fast_announcer = UltraFastAnnouncer()
ultra_fast_admin_queries = UltraFastAdminQueries()
ultra_fast_user_commands = UltraFastUserCommands()

# ==========================================
# CONVENIENCE FUNCTIONS
# ==========================================

async def announce_message_ultra_fast(
    context,
    get_db_connection,
    return_db_connection,
    message: str,
    parse_mode=None,
    progress_callback=None
) -> Dict[str, Any]:
    """
    Send announcement to all users ultra-fast
    
    Example usage:
        result = await announce_message_ultra_fast(
            context=context,
            get_db_connection=get_db_connection,
            return_db_connection=return_db_connection,
            message="New update available!",
            parse_mode=ParseMode.MARKDOWN
        )
    """
    # Get all user IDs (cached)
    user_ids = await ultra_fast_admin_queries.get_all_user_ids(
        get_db_connection,
        return_db_connection
    )
    
    if not user_ids:
        return {
            'success': False,
            'error': 'No users found',
            'sent': 0,
            'failed': 0,
            'total': 0
        }
    
    # Broadcast message
    return await ultra_fast_announcer.broadcast_message_ultra_fast(
        context=context,
        user_ids=user_ids,
        message=message,
        parse_mode=parse_mode,
        progress_callback=progress_callback
    )

async def announce_photo_ultra_fast(
    context,
    get_db_connection,
    return_db_connection,
    photo,
    caption: str = None,
    parse_mode=None,
    progress_callback=None
) -> Dict[str, Any]:
    """Send photo announcement to all users ultra-fast"""
    
    user_ids = await ultra_fast_admin_queries.get_all_user_ids(
        get_db_connection,
        return_db_connection
    )
    
    if not user_ids:
        return {
            'success': False,
            'error': 'No users found',
            'sent': 0,
            'failed': 0,
            'total': 0
        }
    
    return await ultra_fast_announcer.broadcast_photo_ultra_fast(
        context=context,
        user_ids=user_ids,
        photo=photo,
        caption=caption,
        parse_mode=parse_mode,
        progress_callback=progress_callback
    )

async def get_all_performance_stats() -> Dict[str, Any]:
    """Get all command performance statistics"""
    return {
        'announcer': ultra_fast_announcer.get_stats(),
        'admin_queries': ultra_fast_admin_queries.get_stats(),
        'user_commands': ultra_fast_user_commands.get_stats()
    }

logger.info("⚡ Ultra-fast commands module loaded")
