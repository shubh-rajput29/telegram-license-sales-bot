#!/usr/bin/env python3
"""
User Chamber System - Parallel Processing & Load Distribution
Separate users into chambers for parallel processing without interference
"""

import asyncio
import time
import logging
from typing import Dict, Any, List, Callable, Optional
from collections import defaultdict, deque
from dataclasses import dataclass, field
from enum import Enum
import threading
import random

logger = logging.getLogger(__name__)


class ChamberStatus(Enum):
    """Chamber operational status"""
    ACTIVE = "active"
    BUSY = "busy"
    MAINTENANCE = "maintenance"
    OVERLOADED = "overloaded"


@dataclass
class ChamberMetrics:
    """Metrics for a single chamber"""
    chamber_id: int
    active_users: int = 0
    queued_tasks: int = 0
    completed_tasks: int = 0
    failed_tasks: int = 0
    avg_response_time: float = 0.0
    last_task_time: float = 0.0
    status: ChamberStatus = ChamberStatus.ACTIVE
    created_at: float = field(default_factory=time.time)
    response_times: deque = field(default_factory=lambda: deque(maxlen=100))


class UserChamber:
    """Individual processing chamber for user requests"""
    
    def __init__(self, chamber_id: int, max_concurrent_users: int = 50):
        self.chamber_id = chamber_id
        self.max_concurrent_users = max_concurrent_users
        self.metrics = ChamberMetrics(chamber_id=chamber_id)
        
        # User tracking
        self.active_users = set()
        self.user_tasks = {}  # user_id -> task
        
        # Task queue for this chamber
        self.task_queue = asyncio.Queue()
        self.processing_lock = asyncio.Lock()
        
        # Chamber-specific executor
        self.is_running = False
        self.worker_tasks = []
        
        logger.info(f"🏛️ Chamber {chamber_id} initialized (capacity: {max_concurrent_users} users)")
    
    async def start_workers(self, num_workers: int = 10):
        """Start worker tasks for this chamber"""
        if self.is_running:
            return
        
        self.is_running = True
        for i in range(num_workers):
            worker = asyncio.create_task(self._worker(worker_id=i))
            self.worker_tasks.append(worker)
        
        logger.info(f"🏛️ Chamber {self.chamber_id}: Started {num_workers} workers")
    
    async def _worker(self, worker_id: int):
        """Worker task to process chamber queue"""
        while self.is_running:
            try:
                # Get task from queue (with timeout to allow shutdown)
                try:
                    task_data = await asyncio.wait_for(
                        self.task_queue.get(),
                        timeout=1.0
                    )
                except asyncio.TimeoutError:
                    continue
                
                user_id, func, args, kwargs, result_future = task_data
                start_time = time.time()
                
                try:
                    # Execute the task
                    result = await func(*args, **kwargs)
                    result_future.set_result(result)
                    
                    # Update metrics
                    response_time = time.time() - start_time
                    self.metrics.response_times.append(response_time)
                    self.metrics.completed_tasks += 1
                    
                except Exception as e:
                    self.metrics.failed_tasks += 1
                    result_future.set_exception(e)
                    logger.error(f"Chamber {self.chamber_id} worker {worker_id} error: {e}")
                
                finally:
                    self.metrics.last_task_time = time.time()
                    self.task_queue.task_done()
                    
            except Exception as e:
                logger.error(f"Chamber {self.chamber_id} worker {worker_id} critical error: {e}")
                await asyncio.sleep(0.1)
    
    async def add_task(self, user_id: int, func: Callable, *args, **kwargs):
        """Add a task to this chamber's queue"""
        # Check chamber capacity
        if len(self.active_users) >= self.max_concurrent_users:
            self.metrics.status = ChamberStatus.OVERLOADED
            raise RuntimeError(f"Chamber {self.chamber_id} is at capacity")
        
        # Add user to active set
        self.active_users.add(user_id)
        self.metrics.active_users = len(self.active_users)
        
        # Create future for result
        result_future = asyncio.Future()
        
        # Queue the task
        task_data = (user_id, func, args, kwargs, result_future)
        await self.task_queue.put(task_data)
        self.metrics.queued_tasks = self.task_queue.qsize()
        
        # Wait for result
        try:
            result = await result_future
            return result
        finally:
            # Remove user from active set
            self.active_users.discard(user_id)
            self.metrics.active_users = len(self.active_users)
    
    def get_load(self) -> float:
        """Calculate current load (0.0 to 1.0)"""
        user_load = len(self.active_users) / self.max_concurrent_users
        queue_load = min(1.0, self.task_queue.qsize() / 100)
        return (user_load * 0.7) + (queue_load * 0.3)
    
    def get_metrics(self) -> Dict[str, Any]:
        """Get chamber metrics"""
        avg_response = 0.0
        if self.metrics.response_times:
            avg_response = sum(self.metrics.response_times) / len(self.metrics.response_times)
        
        return {
            'chamber_id': self.chamber_id,
            'status': self.metrics.status.value,
            'active_users': self.metrics.active_users,
            'queued_tasks': self.metrics.queued_tasks,
            'completed_tasks': self.metrics.completed_tasks,
            'failed_tasks': self.metrics.failed_tasks,
            'avg_response_time_ms': round(avg_response * 1000, 2),
            'current_load': round(self.get_load(), 2),
            'uptime_hours': round((time.time() - self.metrics.created_at) / 3600, 2)
        }
    
    async def stop(self):
        """Stop chamber workers"""
        self.is_running = False
        for worker in self.worker_tasks:
            worker.cancel()
        await asyncio.gather(*self.worker_tasks, return_exceptions=True)
        logger.info(f"🏛️ Chamber {self.chamber_id} stopped")


class UserChamberManager:
    """Manages multiple user chambers for parallel processing"""
    
    def __init__(self, num_chambers: int = 10, users_per_chamber: int = 100, workers_per_chamber: int = 20):
        self.num_chambers = num_chambers
        self.users_per_chamber = users_per_chamber
        self.workers_per_chamber = workers_per_chamber
        
        # Create chambers
        self.chambers: List[UserChamber] = []
        for i in range(num_chambers):
            chamber = UserChamber(
                chamber_id=i,
                max_concurrent_users=users_per_chamber
            )
            self.chambers.append(chamber)
        
        # User to chamber mapping
        self.user_chamber_map = {}  # user_id -> chamber_id
        
        # Load balancing
        self.round_robin_index = 0
        self.lock = asyncio.Lock()
        
        # Statistics
        self.total_requests = 0
        self.total_chamber_switches = 0
        
        logger.info(f"🏛️ User Chamber Manager initialized: {num_chambers} chambers, {users_per_chamber} users/chamber")
    
    async def start(self):
        """Start all chambers"""
        tasks = []
        for chamber in self.chambers:
            task = chamber.start_workers(num_workers=self.workers_per_chamber)
            tasks.append(task)
        
        await asyncio.gather(*tasks)
        logger.info(f"🏛️ All {self.num_chambers} chambers started with {self.workers_per_chamber} workers each")
    
    def _select_chamber_for_user(self, user_id: int) -> UserChamber:
        """Select the best chamber for a user using load balancing"""
        
        # Check if user already assigned to a chamber
        if user_id in self.user_chamber_map:
            chamber_id = self.user_chamber_map[user_id]
            chamber = self.chambers[chamber_id]
            
            # If chamber is overloaded, reassign
            if chamber.get_load() < 0.9:
                return chamber
            else:
                logger.warning(f"Chamber {chamber_id} overloaded, reassigning user {user_id}")
        
        # Find least loaded chamber
        best_chamber = min(self.chambers, key=lambda c: c.get_load())
        
        # Update mapping
        old_chamber = self.user_chamber_map.get(user_id)
        if old_chamber != best_chamber.chamber_id:
            self.total_chamber_switches += 1
        
        self.user_chamber_map[user_id] = best_chamber.chamber_id
        
        return best_chamber
    
    async def execute_task(self, user_id: int, func: Callable, *args, **kwargs):
        """Execute a task in the appropriate chamber for the user"""
        async with self.lock:
            chamber = self._select_chamber_for_user(user_id)
            self.total_requests += 1
        
        # Execute in chamber (outside lock for parallel execution)
        return await chamber.add_task(user_id, func, *args, **kwargs)
    
    def get_system_metrics(self) -> Dict[str, Any]:
        """Get overall system metrics"""
        total_active_users = sum(c.metrics.active_users for c in self.chambers)
        total_completed = sum(c.metrics.completed_tasks for c in self.chambers)
        total_failed = sum(c.metrics.failed_tasks for c in self.chambers)
        
        chamber_loads = [c.get_load() for c in self.chambers]
        avg_load = sum(chamber_loads) / len(chamber_loads) if chamber_loads else 0
        max_load = max(chamber_loads) if chamber_loads else 0
        
        return {
            'total_chambers': self.num_chambers,
            'total_active_users': total_active_users,
            'total_completed_tasks': total_completed,
            'total_failed_tasks': total_failed,
            'total_requests': self.total_requests,
            'avg_chamber_load': round(avg_load, 2),
            'max_chamber_load': round(max_load, 2),
            'total_chamber_switches': self.total_chamber_switches,
            'chambers': [c.get_metrics() for c in self.chambers]
        }
    
    def get_user_chamber_info(self, user_id: int) -> Dict[str, Any]:
        """Get chamber information for a specific user"""
        chamber_id = self.user_chamber_map.get(user_id, -1)
        if chamber_id == -1:
            return {'assigned': False, 'message': 'User not yet assigned to a chamber'}
        
        chamber = self.chambers[chamber_id]
        return {
            'assigned': True,
            'chamber_id': chamber_id,
            'chamber_load': round(chamber.get_load(), 2),
            'chamber_status': chamber.metrics.status.value,
            'active_users_in_chamber': chamber.metrics.active_users
        }
    
    async def stop(self):
        """Stop all chambers"""
        tasks = []
        for chamber in self.chambers:
            tasks.append(chamber.stop())
        
        await asyncio.gather(*tasks, return_exceptions=True)
        logger.info(f"🏛️ All chambers stopped")


# Global chamber manager instance
_chamber_manager: Optional[UserChamberManager] = None


def get_chamber_manager() -> UserChamberManager:
    """Get or create the global chamber manager"""
    global _chamber_manager
    if _chamber_manager is None:
        # Create with optimized settings for high load
        # 20 chambers x 100 users = 2000 concurrent users capacity
        _chamber_manager = UserChamberManager(
            num_chambers=20,
            users_per_chamber=100,
            workers_per_chamber=25
        )
    return _chamber_manager


async def init_chamber_system():
    """Initialize the chamber system"""
    manager = get_chamber_manager()
    await manager.start()
    logger.info("🏛️ Chamber system initialized and started")
