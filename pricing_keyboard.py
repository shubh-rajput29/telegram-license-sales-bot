"""
Pricing Inline Keyboard Module
Creates inline keyboards for license pricing
"""

from telegram import InlineKeyboardButton, InlineKeyboardMarkup


def create_pricing_inline_keyboard(price_config):
    """Create inline keyboard with pricing options.

    Layout:
        - Dynamically generated from price_config['custom_packages']
        - 2 buttons per row
    """
    packages = price_config.get("custom_packages", {}) or {}
    currency = price_config.get("currency_symbol", "₹")

    # Fallback: if no packages configured, show a single 5-token pack
    if not packages:
        keyboard_rows = [
            [InlineKeyboardButton(f"5 TOKEN - {currency}495", callback_data="5")]
        ]
        return InlineKeyboardMarkup(keyboard_rows)

    # Build buttons from configured packages (sorted by token count)
    buttons = []
    for count in sorted(packages.keys()):
        pkg = packages[count]
        display_name = pkg.get("display_name") or f"{count} TOKEN"
        price = pkg.get("price", 0)
        label = f"{display_name} - {currency}{price}"
        buttons.append(InlineKeyboardButton(label, callback_data=str(count)))

    # 2 buttons per row
    keyboard_rows = [buttons[i : i + 2] for i in range(0, len(buttons), 2)]

    return InlineKeyboardMarkup(keyboard_rows)
