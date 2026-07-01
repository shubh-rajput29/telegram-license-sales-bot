#!/usr/bin/env python3
"""
Advanced Ultra-Fast Caching System for LicenseHub Bot
Provides Redis-like functionality with LRU eviction, TTL, and atomic operations
"""

import asyncio
import json
import pickle
import time
import threading
from collections import OrderedDict
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Union, Callable
import logging

logger = logging.getLogger(__name__)

class AdvancedCache:
    """
    Ultra-fast in-memory cache with Redis-like features:
    - LRU eviction policy
    - TTL (Time To Live) support
    - Atomic operations
    - Batch operations
    - Hit/miss statistics
    - Memory usage tracking
    - Thread-safe operations
    """
    
    def __init__(self, max_size: int = 10000, default_ttl: int = 3600):
        self.max_size = max_size
        self.default_ttl = default_ttl
        self._cache = OrderedDict()
        self._expiry = {}
        self._lock = threading.RLock()
        
        # Statistics
        self._stats = {
            'hits': 0,
            'misses': 0,
            'sets': 0,
            'deletes': 0,
            'evictions': 0,
            'memory_usage': 0,
            'start_time': time.time()
        }
        
        # Background cleanup task
        self._cleanup_task = None
        self._running = True
        self._start_cleanup_task()
    
    def _start_cleanup_task(self):
        """Start background cleanup task for expired entries"""
        def cleanup_expired():
            while self._running:
                try:
                    current_time = time.time()
                    expired_keys = []
                    
                    with self._lock:
                        for key, expiry_time in self._expiry.items():
                            if current_time >= expiry_time:
                                expired_keys.append(key)
                        
                        for key in expired_keys:
                            self._delete_internal(key)
                            self._stats['evictions'] += 1
                    
                    # Clean every 30 seconds
                    time.sleep(30)
                except Exception as e:
                    logger.error(f"Cache cleanup error: {e}")
                    time.sleep(60)  # Wait longer on error
        
        self._cleanup_task = threading.Thread(target=cleanup_expired, daemon=True)
        self._cleanup_task.start()
    
    def get(self, key: str, default: Any = None) -> Any:
        """Get value from cache with LRU update"""
        with self._lock:
            current_time = time.time()
            
            # Check if key exists and not expired
            if key in self._cache:
                if key in self._expiry and current_time >= self._expiry[key]:
                    # Expired, remove it
                    self._delete_internal(key)
                    self._stats['misses'] += 1
                    return default
                
                # Move to end (most recently used)
                self._cache.move_to_end(key)
                self._stats['hits'] += 1
                return self._cache[key]
            
            self._stats['misses'] += 1
            return default
    
    def set(self, key: str, value: Any, ttl: Optional[int] = None) -> bool:
        """Set value in cache with optional TTL"""
        with self._lock:
            current_time = time.time()
            ttl = ttl or self.default_ttl
            
            # Remove existing entry if present
            if key in self._cache:
                self._delete_internal(key)
            
            # Add new entry
            self._cache[key] = value
            self._expiry[key] = current_time + ttl
            
            # Move to end (most recently used)
            self._cache.move_to_end(key)
            
            # Evict oldest if over limit
            while len(self._cache) > self.max_size:
                oldest_key = next(iter(self._cache))
                self._delete_internal(oldest_key)
                self._stats['evictions'] += 1
            
            self._stats['sets'] += 1
            self._update_memory_usage()
            return True
    
    def delete(self, key: str) -> bool:
        """Delete key from cache"""
        with self._lock:
            if key in self._cache:
                self._delete_internal(key)
                self._stats['deletes'] += 1
                self._update_memory_usage()
                return True
            return False
    
    def _delete_internal(self, key: str):
        """Internal delete without lock (assumes lock held)"""
        self._cache.pop(key, None)
        self._expiry.pop(key, None)
    
    def exists(self, key: str) -> bool:
        """Check if key exists and is not expired"""
        with self._lock:
            if key not in self._cache:
                return False
            
            current_time = time.time()
            if key in self._expiry and current_time >= self._expiry[key]:
                self._delete_internal(key)
                return False
            
            return True
    
    def expire(self, key: str, ttl: int) -> bool:
        """Set expiry time for existing key"""
        with self._lock:
            if key in self._cache:
                self._expiry[key] = time.time() + ttl
                return True
            return False
    
    def ttl(self, key: str) -> int:
        """Get remaining TTL for key (-1 if no expiry, -2 if not exists)"""
        with self._lock:
            if key not in self._cache:
                return -2
            
            if key not in self._expiry:
                return -1
            
            remaining = self._expiry[key] - time.time()
            return max(0, int(remaining))
    
    def mget(self, keys: List[str]) -> Dict[str, Any]:
        """Get multiple keys at once"""
        result = {}
        with self._lock:
            for key in keys:
                result[key] = self.get(key)
        return result
    
    def mset(self, data: Dict[str, Any], ttl: Optional[int] = None) -> bool:
        """Set multiple keys at once"""
        with self._lock:
            for key, value in data.items():
                self.set(key, value, ttl)
        return True
    
    def incr(self, key: str, amount: int = 1) -> int:
        """Increment numeric value (atomic)"""
        with self._lock:
            current = self.get(key, 0)
            if not isinstance(current, (int, float)):
                current = 0
            new_value = current + amount
            self.set(key, new_value)
            return new_value
    
    def decr(self, key: str, amount: int = 1) -> int:
        """Decrement numeric value (atomic)"""
        return self.incr(key, -amount)
    
    def append(self, key: str, value: Any) -> bool:
        """Append to list (create if not exists)"""
        with self._lock:
            current = self.get(key, [])
            if not isinstance(current, list):
                current = [current] if current is not None else []
            current.append(value)
            self.set(key, current)
            return True
    
    def push(self, key: str, *values) -> int:
        """Push values to list and return new length"""
        with self._lock:
            current = self.get(key, [])
            if not isinstance(current, list):
                current = []
            current.extend(values)
            self.set(key, current)
            return len(current)
    
    def pop(self, key: str) -> Any:
        """Pop last item from list"""
        with self._lock:
            current = self.get(key, [])
            if isinstance(current, list) and current:
                item = current.pop()
                self.set(key, current)
                return item
            return None
    
    def keys(self, pattern: str = "*") -> List[str]:
        """Get all keys matching pattern"""
        with self._lock:
            if pattern == "*":
                return list(self._cache.keys())
            
            # Simple pattern matching (only * wildcard)
            import fnmatch
            return [key for key in self._cache.keys() if fnmatch.fnmatch(key, pattern)]
    
    def clear(self) -> bool:
        """Clear all cache entries"""
        with self._lock:
            self._cache.clear()
            self._expiry.clear()
            self._stats['evictions'] += len(self._cache)
            self._update_memory_usage()
            return True
    
    def size(self) -> int:
        """Get number of cached entries"""
        return len(self._cache)
    
    def _update_memory_usage(self):
        """Update memory usage statistics (approximate)"""
        try:
            import sys
            total_size = 0
            for key, value in self._cache.items():
                total_size += sys.getsizeof(key) + sys.getsizeof(value)
            self._stats['memory_usage'] = total_size
        except:
            pass
    
    def stats(self) -> Dict[str, Any]:
        """Get cache statistics"""
        with self._lock:
            total_requests = self._stats['hits'] + self._stats['misses']
            hit_rate = (self._stats['hits'] / total_requests * 100) if total_requests > 0 else 0
            
            runtime = time.time() - self._stats['start_time']
            
            return {
                'entries': len(self._cache),
                'max_size': self.max_size,
                'hits': self._stats['hits'],
                'misses': self._stats['misses'],
                'hit_rate': f"{hit_rate:.1f}%",
                'sets': self._stats['sets'],
                'deletes': self._stats['deletes'],
                'evictions': self._stats['evictions'],
                'memory_usage_bytes': self._stats['memory_usage'],
                'memory_usage_mb': self._stats['memory_usage'] / (1024 * 1024),
                'uptime_seconds': runtime,
                'requests_per_second': total_requests / runtime if runtime > 0 else 0
            }
    
    def info(self) -> str:
        """Get formatted cache info"""
        stats = self.stats()
        return f"""Advanced Cache Status:
• Entries: {stats['entries']}/{stats['max_size']}
• Hit Rate: {stats['hit_rate']}
• Memory: {stats['memory_usage_mb']:.1f}MB
• Hits: {stats['hits']}, Misses: {stats['misses']}
• Sets: {stats['sets']}, Deletes: {stats['deletes']}
• Evictions: {stats['evictions']}
• Uptime: {stats['uptime_seconds']:.0f}s
• RPS: {stats['requests_per_second']:.1f}"""
    
    def shutdown(self):
        """Shutdown cache and cleanup"""
        self._running = False
        if self._cleanup_task and self._cleanup_task.is_alive():
            self._cleanup_task.join(timeout=5)
        self.clear()

# Specialized cache instances for different data types
class BotCache:
    """Specialized cache manager for bot operations"""
    
    def __init__(self):
        # Different cache instances for different data types
        self.user_cache = AdvancedCache(max_size=5000, default_ttl=3600)      # User data
        self.order_cache = AdvancedCache(max_size=2000, default_ttl=1800)     # Order data  
        self.price_cache = AdvancedCache(max_size=100, default_ttl=7200)      # Price data
        self.stats_cache = AdvancedCache(max_size=500, default_ttl=300)       # Statistics
        self.file_cache = AdvancedCache(max_size=1000, default_ttl=3600)      # File metadata
        self.session_cache = AdvancedCache(max_size=3000, default_ttl=1800)   # Session data
    
    # User operations
    def get_user(self, user_id: int) -> Optional[Dict]:
        return self.user_cache.get(f"user:{user_id}")
    
    def set_user(self, user_id: int, data: Dict, ttl: int = 3600):
        return self.user_cache.set(f"user:{user_id}", data, ttl)
    
    def get_user_orders(self, user_id: int) -> List:
        return self.user_cache.get(f"user_orders:{user_id}", [])
    
    def add_user_order(self, user_id: int, order_id: str):
        orders = self.get_user_orders(user_id)
        orders.append(order_id)
        return self.user_cache.set(f"user_orders:{user_id}", orders[-10:])  # Keep last 10
    
    # Order operations
    def get_order(self, order_id: str) -> Optional[Dict]:
        return self.order_cache.get(f"order:{order_id}")
    
    def set_order(self, order_id: str, data: Dict, ttl: int = 1800):
        return self.order_cache.set(f"order:{order_id}", data, ttl)
    
    def delete_order(self, order_id: str):
        return self.order_cache.delete(f"order:{order_id}")
    
    # Price operations
    def get_price_config(self) -> Optional[Dict]:
        return self.price_cache.get("price_config")
    
    def set_price_config(self, config: Dict):
        return self.price_cache.set("price_config", config, ttl=7200)
    
    # Statistics operations
    def get_stats(self, stats_type: str) -> Optional[Dict]:
        return self.stats_cache.get(f"stats:{stats_type}")
    
    def set_stats(self, stats_type: str, data: Dict, ttl: int = 300):
        return self.stats_cache.set(f"stats:{stats_type}", data, ttl)
    
    def incr_counter(self, counter_name: str, amount: int = 1) -> int:
        return self.stats_cache.incr(f"counter:{counter_name}", amount)
    
    # File operations
    def get_file_info(self, file_id: str) -> Optional[Dict]:
        return self.file_cache.get(f"file:{file_id}")
    
    def set_file_info(self, file_id: str, data: Dict):
        return self.file_cache.set(f"file:{file_id}", data)
    
    def get_file_list(self) -> Dict:
        return self.file_cache.get("file_list", {})
    
    def set_file_list(self, file_list: Dict):
        return self.file_cache.set("file_list", file_list)
    
    # Session operations
    def get_session(self, user_id: int, session_type: str) -> Optional[Dict]:
        return self.session_cache.get(f"session:{user_id}:{session_type}")
    
    def set_session(self, user_id: int, session_type: str, data: Dict, ttl: int = 1800):
        return self.session_cache.set(f"session:{user_id}:{session_type}", data, ttl)
    
    def delete_session(self, user_id: int, session_type: str):
        return self.session_cache.delete(f"session:{user_id}:{session_type}")
    
    # Batch operations
    def warm_up_cache(self, initial_data: Dict[str, Any]):
        """Warm up cache with initial data"""
        logger.info("🔥 Warming up bot cache...")
        
        # Warm up price config
        if 'price_config' in initial_data:
            self.set_price_config(initial_data['price_config'])
        
        # Warm up file list
        if 'file_list' in initial_data:
            self.set_file_list(initial_data['file_list'])
        
        logger.info("✅ Cache warmed up successfully")
    
    def get_all_stats(self) -> Dict[str, Any]:
        """Get comprehensive cache statistics"""
        return {
            'user_cache': self.user_cache.stats(),
            'order_cache': self.order_cache.stats(),
            'price_cache': self.price_cache.stats(),
            'stats_cache': self.stats_cache.stats(),
            'file_cache': self.file_cache.stats(),
            'session_cache': self.session_cache.stats()
        }
    
    def get_cache_info(self) -> str:
        """Get formatted cache information"""
        stats = self.get_all_stats()
        
        info = "🚀 Bot Cache Status:\n\n"
        
        cache_names = {
            'user_cache': '👥 User Cache',
            'order_cache': '📦 Order Cache', 
            'price_cache': '💰 Price Cache',
            'stats_cache': '📊 Stats Cache',
            'file_cache': '📁 File Cache',
            'session_cache': '🔐 Session Cache'
        }
        
        for cache_key, cache_stats in stats.items():
            cache_name = cache_names.get(cache_key, cache_key)
            info += f"{cache_name}:\n"
            info += f"  • Entries: {cache_stats['entries']}/{cache_stats['max_size']}\n"
            info += f"  • Hit Rate: {cache_stats['hit_rate']}\n"
            info += f"  • Memory: {cache_stats['memory_usage_mb']:.1f}MB\n\n"
        
        return info
    
    def shutdown(self):
        """Shutdown all cache instances"""
        self.user_cache.shutdown()
        self.order_cache.shutdown()
        self.price_cache.shutdown()
        self.stats_cache.shutdown()
        self.file_cache.shutdown()
        self.session_cache.shutdown()

# Global cache instance
bot_cache = BotCache()

# Cache decorators for easy use
def cache_result(cache_key: str, ttl: int = 3600, cache_instance: str = 'stats_cache'):
    """Decorator to cache function results"""
    def decorator(func):
        def wrapper(*args, **kwargs):
            cache = getattr(bot_cache, cache_instance)
            
            # Generate cache key with function name and args
            key = f"{cache_key}:{func.__name__}:{hash(str(args) + str(kwargs))}"
            
            # Try to get from cache
            result = cache.get(key)
            if result is not None:
                return result
            
            # Execute function and cache result
            result = func(*args, **kwargs)
            cache.set(key, result, ttl)
            return result
        return wrapper
    return decorator

async def cache_async_result(cache_key: str, ttl: int = 3600, cache_instance: str = 'stats_cache'):
    """Decorator to cache async function results"""
    def decorator(func):
        async def wrapper(*args, **kwargs):
            cache = getattr(bot_cache, cache_instance)
            
            # Generate cache key with function name and args
            key = f"{cache_key}:{func.__name__}:{hash(str(args) + str(kwargs))}"
            
            # Try to get from cache
            result = cache.get(key)
            if result is not None:
                return result
            
            # Execute function and cache result
            result = await func(*args, **kwargs)
            cache.set(key, result, ttl)
            return result
        return wrapper
    return decorator