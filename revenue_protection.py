#!/usr/bin/env python3
"""
Revenue Protection System
Ensures daily revenue targets are met while managing cashback payouts
"""

from datetime import datetime, timedelta
from typing import Dict, Tuple
import sqlite3


class RevenueProtectionSystem:
    """
    Manages cashback budget to protect daily revenue targets
    
    Core Strategy:
    - Target: ₹1,00,000/day
    - Max Cashback Budget: 5-10% of revenue (₹5,000-10,000/day)
    - Dynamic adjustment based on actual vs target revenue
    """
    
    def __init__(self, daily_target=100000, max_cashback_percent=7.0):
        """
        Initialize revenue protection system
        
        Args:
            daily_target: Daily revenue target in rupees (default: ₹1,00,000)
            max_cashback_percent: Maximum cashback as % of revenue (default: 7%)
        """
        self.daily_target = daily_target
        self.max_cashback_percent = max_cashback_percent
        self.max_daily_cashback = int(daily_target * (max_cashback_percent / 100))
        
        # Safety thresholds
        self.warning_threshold = 0.75  # Warn at 75% budget used
        self.critical_threshold = 0.90  # Critical at 90% budget used
        self.emergency_threshold = 0.95  # Emergency at 95% budget used
    
    
    def get_today_stats(self, conn) -> Dict:
        """
        Get today's revenue and cashback statistics
        
        Returns:
            dict with revenue, cashback_cost, cashback_budget_used, etc.
        """
        today_start = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        today_start_str = today_start.isoformat()
        
        cursor = conn.cursor()
        
        # Get today's completed orders (revenue)
        cursor.execute("""
            SELECT SUM(amount) as total_revenue, COUNT(*) as order_count
            FROM orders
            WHERE order_status = 'completed'
            AND payment_verified_at >= ?
        """, (today_start_str,))
        
        revenue_row = cursor.fetchone()
        total_revenue = revenue_row[0] or 0
        order_count = revenue_row[1] or 0
        
        # Get today's cashback costs (instant discounts + redeemed points)
        cursor.execute("""
            SELECT 
                SUM(CASE WHEN action_type = 'instant_discount' THEN ABS(points_awarded) ELSE 0 END) as instant_discounts,
                SUM(CASE WHEN action_type = 'redeemed' THEN 50 ELSE 0 END) as redemption_cost,
                COUNT(CASE WHEN action_type = 'redeemed' THEN 1 END) as redemption_count
            FROM cashback_history
            WHERE timestamp >= ?
        """, (today_start_str,))
        
        cashback_row = cursor.fetchone()
        instant_discounts = cashback_row[0] or 0
        redemption_cost = cashback_row[1] or 0
        redemption_count = cashback_row[2] or 0
        
        total_cashback_cost = instant_discounts + redemption_cost
        
        # Calculate budget metrics
        budget_used_percent = (total_cashback_cost / self.max_daily_cashback * 100) if self.max_daily_cashback > 0 else 0
        budget_remaining = max(0, self.max_daily_cashback - total_cashback_cost)
        
        # Calculate revenue metrics
        revenue_vs_target = (total_revenue / self.daily_target * 100) if self.daily_target > 0 else 0
        net_revenue = total_revenue - total_cashback_cost
        
        # Determine status
        if budget_used_percent >= self.emergency_threshold * 100:
            status = 'EMERGENCY'
            status_emoji = '🚨'
        elif budget_used_percent >= self.critical_threshold * 100:
            status = 'CRITICAL'
            status_emoji = '⚠️'
        elif budget_used_percent >= self.warning_threshold * 100:
            status = 'WARNING'
            status_emoji = '⚡'
        else:
            status = 'HEALTHY'
            status_emoji = '✅'
        
        return {
            'total_revenue': total_revenue,
            'order_count': order_count,
            'total_cashback_cost': total_cashback_cost,
            'instant_discounts': instant_discounts,
            'redemption_cost': redemption_cost,
            'redemption_count': redemption_count,
            'budget_used_percent': budget_used_percent,
            'budget_remaining': budget_remaining,
            'max_daily_cashback': self.max_daily_cashback,
            'revenue_vs_target': revenue_vs_target,
            'net_revenue': net_revenue,
            'daily_target': self.daily_target,
            'status': status,
            'status_emoji': status_emoji
        }
    
    
    def should_limit_cashback(self, conn) -> Tuple[bool, str, float]:
        """
        Determine if cashback should be limited based on current budget
        
        Returns:
            (should_limit, reason, reduction_factor)
            - should_limit: True if cashback should be reduced
            - reason: Explanation message
            - reduction_factor: 0.0-1.0 multiplier for cashback amounts
        """
        stats = self.get_today_stats(conn)
        budget_used = stats['budget_used_percent']
        
        if budget_used >= self.emergency_threshold * 100:
            # EMERGENCY: Reduce cashback by 80%
            return True, "Emergency budget limit - cashback reduced by 80%", 0.2
        
        elif budget_used >= self.critical_threshold * 100:
            # CRITICAL: Reduce cashback by 50%
            return True, "Critical budget limit - cashback reduced by 50%", 0.5
        
        elif budget_used >= self.warning_threshold * 100:
            # WARNING: Reduce cashback by 25%
            return True, "Budget warning - cashback reduced by 25%", 0.75
        
        else:
            # HEALTHY: No limitation
            return False, "Budget healthy - normal cashback", 1.0
    
    
    def adjust_cashback_amount(self, conn, original_amount: int) -> Tuple[int, str]:
        """
        Adjust cashback amount based on budget status
        
        Args:
            conn: Database connection
            original_amount: Original cashback amount (points or rupees)
            
        Returns:
            (adjusted_amount, reason)
        """
        should_limit, reason, factor = self.should_limit_cashback(conn)
        
        if should_limit:
            adjusted = max(1, int(original_amount * factor))  # Minimum 1 point/rupee
            return adjusted, reason
        
        return original_amount, "Normal cashback rate"
    
    
    def can_redeem_discount(self, conn) -> Tuple[bool, str]:
        """
        Check if user can redeem cashback discount based on budget
        
        Returns:
            (can_redeem, reason)
        """
        stats = self.get_today_stats(conn)
        
        # Don't allow redemption if budget remaining < ₹50
        if stats['budget_remaining'] < 50:
            return False, f"Daily cashback budget exhausted (₹{stats['budget_remaining']:.0f} remaining)"
        
        # Allow redemption
        return True, "Budget available for redemption"
    
    
    def get_budget_status_message(self, conn) -> str:
        """
        Get formatted budget status message for admins
        
        Returns:
            Formatted HTML message with budget status
        """
        stats = self.get_today_stats(conn)
        
        message = (
            f"{stats['status_emoji']} <b>Revenue Protection Status</b> - {stats['status']}\n\n"
            f"💰 <b>Revenue Today:</b>\n"
            f"   • Total: ₹{stats['total_revenue']:,.0f} / ₹{stats['daily_target']:,.0f} ({stats['revenue_vs_target']:.1f}%)\n"
            f"   • Orders: {stats['order_count']}\n"
            f"   • Net Revenue: ₹{stats['net_revenue']:,.0f}\n\n"
            f"🎁 <b>Cashback Budget:</b>\n"
            f"   • Used: ₹{stats['total_cashback_cost']:,.0f} / ₹{stats['max_daily_cashback']:,.0f} ({stats['budget_used_percent']:.1f}%)\n"
            f"   • Remaining: ₹{stats['budget_remaining']:,.0f}\n"
            f"   • Instant Discounts: ₹{stats['instant_discounts']:,.0f}\n"
            f"   • Redemptions: ₹{stats['redemption_cost']:,.0f} ({stats['redemption_count']} times)\n\n"
        )
        
        # Add recommendation based on status
        if stats['status'] == 'EMERGENCY':
            message += (
                "🚨 <b>EMERGENCY ACTION REQUIRED!</b>\n"
                "Budget nearly exhausted. Cashback reduced by 80%.\n"
                "Consider increasing daily budget or reducing cashback rates."
            )
        elif stats['status'] == 'CRITICAL':
            message += (
                "⚠️ <b>CRITICAL WARNING!</b>\n"
                "Budget running low. Cashback reduced by 50%.\n"
                "Monitor closely and consider adjustments."
            )
        elif stats['status'] == 'WARNING':
            message += (
                "⚡ <b>WARNING:</b>\n"
                "Budget at 75%. Cashback reduced by 25%.\n"
                "Revenue protection active."
            )
        else:
            message += (
                "✅ <b>All Systems Normal</b>\n"
                "Budget healthy. Normal cashback rates applied."
            )
        
        return message
    
    
    def get_weekly_summary(self, conn) -> Dict:
        """
        Get weekly revenue and cashback summary
        
        Returns:
            dict with weekly statistics
        """
        week_ago = datetime.now() - timedelta(days=7)
        week_ago_str = week_ago.isoformat()
        
        cursor = conn.cursor()
        
        # Get weekly revenue
        cursor.execute("""
            SELECT 
                SUM(amount) as total_revenue,
                COUNT(*) as order_count,
                AVG(amount) as avg_order_value
            FROM orders
            WHERE order_status = 'completed'
            AND payment_verified_at >= ?
        """, (week_ago_str,))
        
        revenue_row = cursor.fetchone()
        total_revenue = revenue_row[0] or 0
        order_count = revenue_row[1] or 0
        avg_order = revenue_row[2] or 0
        
        # Get weekly cashback cost
        cursor.execute("""
            SELECT 
                SUM(CASE WHEN action_type = 'instant_discount' THEN ABS(points_awarded) ELSE 0 END) as instant_discounts,
                SUM(CASE WHEN action_type = 'redeemed' THEN 50 ELSE 0 END) as redemption_cost
            FROM cashback_history
            WHERE timestamp >= ?
        """, (week_ago_str,))
        
        cashback_row = cursor.fetchone()
        total_cashback = (cashback_row[0] or 0) + (cashback_row[1] or 0)
        
        # Calculate metrics
        cashback_percent = (total_cashback / total_revenue * 100) if total_revenue > 0 else 0
        net_revenue = total_revenue - total_cashback
        daily_avg_revenue = total_revenue / 7
        daily_avg_cashback = total_cashback / 7
        
        return {
            'total_revenue': total_revenue,
            'order_count': order_count,
            'avg_order_value': avg_order,
            'total_cashback': total_cashback,
            'cashback_percent': cashback_percent,
            'net_revenue': net_revenue,
            'daily_avg_revenue': daily_avg_revenue,
            'daily_avg_cashback': daily_avg_cashback
        }
    
    
    def optimize_cashback_rates(self, conn) -> Dict[str, Tuple[int, int]]:
        """
        Suggest optimal cashback rates based on current performance
        
        Returns:
            dict with suggested ranges for each license tier
        """
        stats = self.get_today_stats(conn)
        weekly = self.get_weekly_summary(conn)
        
        # Calculate current cashback burn rate
        if stats['total_revenue'] > 0:
            current_burn_rate = stats['total_cashback_cost'] / stats['total_revenue']
        else:
            current_burn_rate = 0
        
        # Target burn rate (% of max allowed)
        target_burn_rate = self.max_cashback_percent / 100
        
        # Calculate adjustment factor
        if current_burn_rate > target_burn_rate * 1.2:
            # Burning too fast - reduce by 30%
            factor = 0.7
        elif current_burn_rate > target_burn_rate:
            # Slightly over - reduce by 15%
            factor = 0.85
        elif current_burn_rate < target_burn_rate * 0.5:
            # Under-utilizing - can increase by 20%
            factor = 1.2
        else:
            # Just right
            factor = 1.0
        
        # Apply factor to current ranges
        suggestions = {
            '1_license': (max(1, int(1 * factor)), max(1, int(3 * factor))),
            '2_3_licenses': (max(3, int(4 * factor)), max(5, int(10 * factor))),
            '5_15_licenses': (max(8, int(10 * factor)), max(20, int(25 * factor)))
        }
        
        return suggestions


# Global instance
# Updated for actual business constraints:
# - Daily revenue: ~₹1 lakh
# - Max cashback budget: ₹500/day (0.5%)
# - ~341 customers/day = avg ₹1.47 per customer
revenue_protector = RevenueProtectionSystem(
    daily_target=100000,  # ₹1 lakh
    max_cashback_percent=0.5  # 0.5% = ₹500 max cashback/day
)


def get_protected_cashback_amount(conn, original_amount: int, cashback_type: str) -> Tuple[int, str]:
    """
    Get cashback amount with revenue protection applied
    
    Args:
        conn: Database connection
        original_amount: Original calculated cashback
        cashback_type: Type of cashback ('instant_discount', 'points')
        
    Returns:
        (protected_amount, explanation)
    """
    adjusted, reason = revenue_protector.adjust_cashback_amount(conn, original_amount)
    
    if adjusted < original_amount:
        explanation = f"⚠️ Revenue protection active: {reason}"
    else:
        explanation = ""
    
    return adjusted, explanation


def can_process_redemption(conn) -> Tuple[bool, str]:
    """
    Check if cashback redemption can be processed based on budget
    
    Returns:
        (can_process, reason)
    """
    return revenue_protector.can_redeem_discount(conn)


if __name__ == "__main__":
    # Test the revenue protection system
    from db.functions import connect_to_db, create_table
    
    conn = connect_to_db()
    create_table(conn)
    
    print("="*60)
    print("  REVENUE PROTECTION SYSTEM TEST")
    print("="*60)
    print()
    
    stats = revenue_protector.get_today_stats(conn)
    print("Today's Statistics:")
    print(f"  Revenue: ₹{stats['total_revenue']:,.0f} / ₹{stats['daily_target']:,.0f}")
    print(f"  Cashback Cost: ₹{stats['total_cashback_cost']:,.0f} / ₹{stats['max_daily_cashback']:,.0f}")
    print(f"  Budget Used: {stats['budget_used_percent']:.1f}%")
    print(f"  Status: {stats['status_emoji']} {stats['status']}")
    print()
    
    should_limit, reason, factor = revenue_protector.should_limit_cashback(conn)
    print(f"Cashback Limitation: {should_limit}")
    print(f"Reason: {reason}")
    print(f"Reduction Factor: {factor:.0%}")
    print()
    
    # Test cashback adjustment
    test_amounts = [5, 10, 20]
    print("Cashback Adjustments:")
    for amount in test_amounts:
        adjusted, reason = revenue_protector.adjust_cashback_amount(conn, amount)
        print(f"  Original: {amount} → Adjusted: {adjusted} ({reason})")
    print()
    
    # Test redemption eligibility
    can_redeem, redeem_reason = revenue_protector.can_redeem_discount(conn)
    print(f"Can Redeem: {can_redeem}")
    print(f"Reason: {redeem_reason}")
    
    conn.close()
