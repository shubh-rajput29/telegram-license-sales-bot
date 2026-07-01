"""
Cashback Points System Functions
Handles user points, redemptions, and discounts
"""

from datetime import datetime
import random
import sys
import os

# Import revenue protection if available
try:
    sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from revenue_protection import get_protected_cashback_amount, can_process_redemption
    REVENUE_PROTECTION_ENABLED = True
except ImportError:
    REVENUE_PROTECTION_ENABLED = False
    print("Warning: Revenue protection system not available")

def get_user_points(conn, user_id):
    """
    Get user's current cashback points balance
    
    Args:
        conn: Database connection
        user_id: User's Telegram ID
        
    Returns:
        dict: User points data or None if user doesn't exist
    """
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT user_id, total_points, lifetime_points, redemptions_count,
                   last_award_time, last_redemption_time
            FROM user_cashback_points
            WHERE user_id = ?
        """, (user_id,))
        
        row = cursor.fetchone()
        if row:
            return {
                'user_id': row[0],
                'total_points': row[1],
                'lifetime_points': row[2],
                'redemptions_count': row[3],
                'last_award_time': row[4],
                'last_redemption_time': row[5]
            }
        return None
    except Exception as e:
        print(f"Error getting user points: {e}")
        return None




def initialize_user_points(conn, user_id):
    """
    Initialize points record for a new user
    
    Args:
        conn: Database connection
        user_id: User's Telegram ID
        
    Returns:
        bool: True if successful
    """
    try:
        cursor = conn.cursor()
        cursor.execute("""
            INSERT OR IGNORE INTO user_cashback_points (user_id, total_points, lifetime_points)
            VALUES (?, 0, 0)
        """, (user_id,))
        conn.commit()
        return True
    except Exception as e:
        print(f"Error initializing user points: {e}")
        return False


def award_cashback_points(conn, user_id, license_count, order_id):
    """
    Award cashback points based on license count
    
    UPDATED STRUCTURE:
    - 1 license: 4-5 points
    - 2 licenses: 9-10 points
    - 3 licenses: 14-15 points
    - 5 licenses: 24-25 points
    - 7 licenses: 34-35 points
    - 15 licenses: 75 points (fixed)
    - Other amounts: scaled proportionally
    
    100 points = ₹100 reward.
    
    Args:
        conn: Database connection
        user_id: User's Telegram ID
        license_count: Number of licenses purchased
        order_id: Order ID for tracking
        
    Returns:
        dict: {'points': int, 'instant_discount': int, 'message': str}
    """
    try:
        # Check if cashback system is enabled
        cursor = conn.cursor()
        cursor.execute("""
            SELECT setting_value FROM system_settings 
            WHERE setting_key = 'cashback_enabled'
        """)
        result = cursor.fetchone()
        
        if result and result[0].lower() == 'false':
            # Cashback is disabled - return 0 points
            print(f"⚠️ Cashback system is disabled - no points awarded for order {order_id}")
            return {
                'points': 0,
                'instant_discount': 0,
                'message': ''
            }
        # Initialize user if doesn't exist
        initialize_user_points(conn, user_id)
        
        points_awarded = 0
        instant_discount = 0  # No longer used, keeping for compatibility
        message = ""
        action_type = "points_earned"
        
        # UPDATED ALLOCATION - New cashback structure
        
        if license_count == 1:
            # 1 license: 4-5 points
            original_points = random.randint(4, 5)
            message = "🌟 Cashback Earned: +{} points!"
            
        elif license_count == 2:
            # 2 licenses: 9-10 points
            original_points = random.randint(9, 10)
            message = "⭐ Great Cashback: +{} points!"
            
        elif license_count == 3:
            # 3 licenses: 14-15 points
            original_points = random.randint(14, 15)
            message = "🎁 Awesome Cashback: +{} points!"
            
        elif license_count == 4:
            # 4 licenses: ~19-20 points (scaled)
            original_points = random.randint(19, 20)
            message = "🎊 Excellent Cashback: +{} points!"
            
        elif license_count == 5:
            # 5 licenses: 24-25 points
            original_points = random.randint(24, 25)
            message = "🎊 Excellent Cashback: +{} points!"
            
        elif license_count == 6:
            # 6 licenses: ~29-30 points (scaled)
            original_points = random.randint(29, 30)
            message = "🔥 Amazing Cashback: +{} points!"
            
        elif license_count == 7:
            # 7 licenses: 34-35 points
            original_points = random.randint(34, 35)
            message = "🔥 Amazing Cashback: +{} points!"
            
        elif 8 <= license_count <= 14:
            # 8-14 licenses: Scale between 35 and 75
            # Linear scaling: ~40-70 points range
            min_points = 35 + (license_count - 7) * 5
            max_points = min_points + 5
            original_points = random.randint(min_points, max_points)
            message = "🔥 MEGA Cashback: +{} points!"
            
        elif license_count == 15:
            # 15 licenses: 75 points (fixed as requested)
            original_points = 75
            message = "💎 LEGENDARY Cashback: +{} points!"
            
        elif license_count == 30:
            # 30 licenses: 160 points (fixed as requested)
            original_points = 160
            message = "💎 ULTIMATE Cashback: +{} points!"
            
        else:
            # 16+ licenses (except 30): Scale proportionally (5 points per key)
            original_points = license_count * 5
            message = "💎 LEGENDARY Cashback: +{} points!"
        
        # Apply revenue protection if enabled
        if REVENUE_PROTECTION_ENABLED:
            points_awarded, protection_msg = get_protected_cashback_amount(conn, original_points, 'points')
            if protection_msg:
                # If cashback was reduced, inform in message
                message = message.format(points_awarded) + f" (Budget protected)"
            else:
                message = message.format(points_awarded)
        else:
            points_awarded = original_points
            message = message.format(points_awarded)
        
        # Update user points if points awarded
        if points_awarded > 0:
            cursor = conn.cursor()
            cursor.execute("""
                UPDATE user_cashback_points
                SET total_points = total_points + ?,
                    lifetime_points = lifetime_points + ?,
                    last_award_time = ?,
                    updated_at = ?
                WHERE user_id = ?
            """, (points_awarded, points_awarded, datetime.now(), datetime.now(), user_id))
            
            # Log to history
            cursor.execute("""
                INSERT INTO cashback_history (user_id, order_id, points_awarded, action_type, description)
                VALUES (?, ?, ?, ?, ?)
            """, (user_id, order_id, points_awarded, action_type, message))
            
            conn.commit()
        
        # If instant discount, log it
        if instant_discount > 0:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO cashback_history (user_id, order_id, points_awarded, action_type, description)
                VALUES (?, ?, ?, ?, ?)
            """, (user_id, order_id, -instant_discount, action_type, message))
            conn.commit()
        
        return {
            'points': points_awarded,
            'instant_discount': instant_discount,
            'message': message
        }
        
    except Exception as e:
        print(f"Error awarding cashback points: {e}")
        return {'points': 0, 'instant_discount': 0, 'message': 'Error awarding cashback'}


def get_redemption_threshold(conn) -> int:
    """Fetch the current cashback redemption threshold from system_settings (default 50)."""
    try:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT setting_value FROM system_settings
            WHERE setting_key = 'cashback_redemption_threshold'
            """
        )
        row = cursor.fetchone()
        if row:
            try:
                return max(1, int(str(row[0]).strip()))
            except Exception:
                return 50
        return 50
    except Exception:
        return 50


def check_and_apply_discount(conn, user_id):
    """
    Check if user has >= threshold points and can get discount
    
    UPDATED: User gets discount = ALL points (full rupee value)
    For example: 132 points = ₹132 discount
    
    Args:
        conn: Database connection
        user_id: User's Telegram ID
        
    Returns:
        dict: {'can_apply': bool, 'discount': int, 'points_remaining': int, 'points_to_redeem': int}
    """
    try:
        user_points = get_user_points(conn, user_id)
        
        if not user_points:
            initialize_user_points(conn, user_id)
            return {'can_apply': False, 'discount': 0, 'points_remaining': 0, 'points_to_redeem': 0}
        
        total_points = user_points['total_points']
        
        threshold = get_redemption_threshold(conn)
        
        if total_points >= threshold:
            # Use ALL points as discount
            return {
                'can_apply': True,
                'discount': total_points,  # ALL points = discount amount
                'points_remaining': total_points,
                'points_to_redeem': total_points  # Will redeem ALL points
            }
        
        return {
            'can_apply': False,
            'discount': 0,
            'points_remaining': total_points,
            'points_to_redeem': 0
        }
        
    except Exception as e:
        print(f"Error checking discount eligibility: {e}")
        return {'can_apply': False, 'discount': 0, 'points_remaining': 0, 'points_to_redeem': 0}


def redeem_points_for_discount(conn, user_id, order_id, discount_amount):
    """Redeem all eligible cashback points for a discount.

    The caller is expected to have already calculated an appropriate
    ``discount_amount`` (typically equal to the user's current points,
    clamped so the payable amount stays >= ₹1).

    This function:
    - Verifies the user meets the redemption threshold
    - Redeems ALL of the user's current points in one shot
    - Records the redemption in ``cashback_history``

    Args:
        conn: Database connection
        user_id: User's Telegram ID
        order_id: Order ID for tracking
        discount_amount: Rupee discount applied to the order

    Returns:
        dict: {'success': bool, 'new_balance': int, 'message': str, 'points_redeemed': int}
    """
    try:
        user_points = get_user_points(conn, user_id)

        # ``cashback_enabled`` only gates EARNING new points. Existing balances
        # can always be redeemed as long as the user meets the threshold.
        threshold = get_redemption_threshold(conn)
        current_balance = user_points['total_points'] if user_points else 0

        if not user_points or current_balance < threshold:
            return {
                'success': False,
                'new_balance': current_balance,
                'message': 'Insufficient points for redemption',
                'points_redeemed': 0,
            }

        # Sanity‑clamp the discount to the balance (never redeem more than user has)
        points_to_redeem = current_balance
        applied_discount = max(0, min(int(discount_amount), points_to_redeem))

        cursor = conn.cursor()

        # Deduct ALL points from the user balance
        cursor.execute(
            """
            UPDATE user_cashback_points
            SET total_points = 0,
                redemptions_count = redemptions_count + 1,
                last_redemption_time = ?,
                updated_at = ?
            WHERE user_id = ?
            """,
            (datetime.now(), datetime.now(), user_id),
        )

        # Log redemption with actual points redeemed and discount applied
        cursor.execute(
            """
            INSERT INTO cashback_history (user_id, order_id, points_awarded, action_type, description)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                user_id,
                order_id,
                -points_to_redeem,
                'redeemed',
                f'Redeemed {points_to_redeem} points for ₹{applied_discount} discount',
            ),
        )

        conn.commit()

        return {
            'success': True,
            'new_balance': 0,  # All points redeemed
            'message': f'✅ Discount Applied! Redeemed {points_to_redeem} points',
            'points_redeemed': points_to_redeem,
        }

    except Exception as e:
        print(f"Error redeeming points: {e}")
        return {
            'success': False,
            'new_balance': 0,
            'message': f'Error redeeming points: {e}',
            'points_redeemed': 0,
        }

def restore_points(conn, user_id, order_id, points, reason='Order failed/expired'):
    """Restore points back to a user and log history"""
    try:
        cursor = conn.cursor()
        cursor.execute(
            """
            UPDATE user_cashback_points
            SET total_points = total_points + ?, updated_at = ?
            WHERE user_id = ?
            """,
            (points, datetime.now(), user_id)
        )
        cursor.execute(
            """
            INSERT INTO cashback_history (user_id, order_id, points_awarded, action_type, description)
            VALUES (?, ?, ?, 'restored', ?)
            """,
            (user_id, order_id, points, f'Restored {points} points: {reason}')
        )
        conn.commit()
        return True
    except Exception as e:
        print(f"Error restoring points: {e}")
        return False


def get_user_cashback_stats(conn, user_id):
    """
    Get comprehensive cashback statistics for a user
    
    Args:
        conn: Database connection
        user_id: User's Telegram ID
        
    Returns:
        dict: User cashback statistics
    """
    try:
        user_points = get_user_points(conn, user_id)
        
        if not user_points:
            return {
                'total_points': 0,
                'lifetime_points': 0,
                'redemptions_count': 0,
                'total_saved': 0,
'points_to_next_reward': get_redemption_threshold(conn)
            }
        
        # Calculate total saved from completed orders (more accurate)
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT COALESCE(SUM(cashback_discount_amount), 0)
            FROM orders
            WHERE telegram_id = ? AND cashback_discount_amount > 0 AND payment_verified_at IS NOT NULL
            """,
            (user_id,)
        )
        total_saved = cursor.fetchone()[0] or 0
        threshold = get_redemption_threshold(conn)
        points_to_next = threshold - user_points['total_points'] if user_points['total_points'] < threshold else 0
        
        return {
            'total_points': user_points['total_points'],
            'lifetime_points': user_points['lifetime_points'],
            'redemptions_count': user_points['redemptions_count'],
            'total_saved': total_saved,
            'points_to_next_reward': points_to_next
        }
        
    except Exception as e:
        print(f"Error getting cashback stats: {e}")
        return {
                'total_points': 0,
                'lifetime_points': 0,
                'redemptions_count': 0,
                'total_saved': 0,
                'points_to_next_reward': get_redemption_threshold(conn)
            }


def get_cashback_history(conn, user_id, limit=10):
    """
    Get recent cashback history for a user
    
    Args:
        conn: Database connection
        user_id: User's Telegram ID
        limit: Number of recent records to fetch
        
    Returns:
        list: List of cashback history records
    """
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT order_id, points_awarded, action_type, description, timestamp
            FROM cashback_history
            WHERE user_id = ?
            ORDER BY timestamp DESC
            LIMIT ?
        """, (user_id, limit))
        
        rows = cursor.fetchall()
        history = []
        
        for row in rows:
            history.append({
                'order_id': row[0],
                'points_awarded': row[1],
                'action_type': row[2],
                'description': row[3],
                'timestamp': row[4]
            })
        
        return history
        
    except Exception as e:
        print(f"Error getting cashback history: {e}")
        return []
