import os
import re
import asyncio
from dotenv import load_dotenv
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application, CommandHandler, MessageHandler, filters, 
    ContextTypes, CallbackQueryHandler
)
from database import init_db, SessionLocal
from models import User, Transaction, Payment
from datetime import datetime, timedelta
from sqlalchemy import and_

# Load environment variables from .env file
load_dotenv()

# Bot Token - Replace with your actual token from @BotFather
BOT_TOKEN = "8516895269:AAFetwElLfa1XQ44pBFuG9HU2ZBBDnh9lAA"

# Exchange rate (1 USD = KHR)
EXCHANGE_RATE = 4000

# Subscription prices
PRICE_PER_MONTH_USD = 5.0
PRICE_PER_MONTH_KHR = 20000

# Store group chat ID for daily summary
GROUP_CHAT_ID = None

# Admin user IDs (who can approve payments)
ADMIN_IDS = [898755186]  # Replace with your Telegram user ID


def set_user_premium(user_id: int, months: int) -> datetime:
    """Set user premium status for specified months"""
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.id == user_id).first()
        if user:
            user.is_premium = True
            # Calculate expiry from now
            expiry = datetime.utcnow() + timedelta(days=months * 30)
            user.premium_expires = expiry
            db.commit()
            return expiry
        return None
    finally:
        db.close()


def get_user_by_username(username: str):
    """Get user by username"""
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.username == username).first()
        return user
    finally:
        db.close()


def get_or_create_user(telegram_id: str, username: str = None):
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.telegram_id == str(telegram_id)).first()
        if not user:
            user = User(telegram_id=str(telegram_id), username=username)
            db.add(user)
            db.commit()
            db.refresh(user)
        return user
    finally:
        db.close()


def check_premium_status(user_id: int) -> bool:
    """Check if user has active premium subscription"""
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.id == user_id).first()
        if not user:
            return False
        if user.is_premium and user.premium_expires:
            if user.premium_expires > datetime.utcnow():
                return True
            else:
                # Premium expired
                user.is_premium = False
                db.commit()
                return False
        return False
    finally:
        db.close()


def add_payment(user_id: int, amount: float, currency: str, months: int):
    """Add a payment request"""
    db = SessionLocal()
    try:
        payment = Payment(
            user_id=user_id,
            amount=amount,
            currency=currency,
            months=months,
            status="pending"
        )
        db.add(payment)
        db.commit()
        payment_id = payment.id  # Get ID before closing session
        return payment_id
    finally:
        db.close()


def approve_payment(payment_id: int, admin_id: int) -> bool:
    """Approve a payment and activate premium"""
    db = SessionLocal()
    try:
        payment = db.query(Payment).filter(Payment.id == payment_id).first()
        if not payment:
            return False
        
        payment.status = "approved"
        
        # Update user premium status
        user = db.query(User).filter(User.id == payment.user_id).first()
        if user:
            user.is_premium = True
            if user.premium_expires and user.premium_expires > datetime.utcnow():
                # Extend from current expiry
                user.premium_expires += timedelta(days=payment.months * 30)
            else:
                # Start from now
                user.premium_expires = datetime.utcnow() + timedelta(days=payment.months * 30)
        
        db.commit()
        return True
    finally:
        db.close()


def get_pending_payments() -> list:
    """Get all pending payment requests"""
    db = SessionLocal()
    try:
        payments = db.query(Payment).filter(Payment.status == "pending").all()
        return payments
    finally:
        db.close()


def add_transaction(user_id: int, amount: float, currency: str, description: str = None):
    db = SessionLocal()
    try:
        transaction = Transaction(
            user_id=user_id, 
            amount=amount, 
            currency=currency,
            description=description
        )
        db.add(transaction)
        db.commit()
        return transaction
    finally:
        db.close()


def get_user_totals_by_period(user_id: int, days: int = None) -> dict:
    """Get user totals separated by currency for a specific period"""
    db = SessionLocal()
    try:
        query = db.query(Transaction).filter(Transaction.user_id == user_id)
        
        if days is not None:
            start_date = datetime.utcnow() - timedelta(days=days)
            query = query.filter(Transaction.created_at >= start_date)
        
        transactions = query.all()
        
        usd_total = sum(t.amount for t in transactions if t.currency == "USD")
        khr_total = sum(t.amount for t in transactions if t.currency == "KHR")
        
        return {"USD": usd_total, "KHR": khr_total}
    finally:
        db.close()


def get_group_totals_by_period(days: int = None) -> dict:
    """Get group totals separated by currency for a specific period"""
    db = SessionLocal()
    try:
        query = db.query(Transaction)
        
        if days is not None:
            start_date = datetime.utcnow() - timedelta(days=days)
            query = query.filter(Transaction.created_at >= start_date)
        
        transactions = query.all()
        
        usd_total = sum(t.amount for t in transactions if t.currency == "USD")
        khr_total = sum(t.amount for t in transactions if t.currency == "KHR")
        
        return {"USD": usd_total, "KHR": khr_total}
    finally:
        db.close()


def get_all_users_totals_by_period(days: int = None) -> list:
    """Get all users' totals separated by currency for a specific period"""
    db = SessionLocal()
    try:
        users = db.query(User).all()
        results = []
        
        for user in users:
            query = db.query(Transaction).filter(Transaction.user_id == user.id)
            
            if days is not None:
                start_date = datetime.utcnow() - timedelta(days=days)
                query = query.filter(Transaction.created_at >= start_date)
            
            transactions = query.all()
            
            usd_total = sum(t.amount for t in transactions if t.currency == "USD")
            khr_total = sum(t.amount for t in transactions if t.currency == "KHR")
            
            if usd_total != 0 or khr_total != 0:
                results.append({
                    "username": user.username or user.telegram_id,
                    "USD": usd_total,
                    "KHR": khr_total
                })
        
        # Sort by total USD value (for ranking)
        results.sort(key=lambda x: x["USD"] + (x["KHR"] / EXCHANGE_RATE), reverse=True)
        return results
    finally:
        db.close()


def clear_user_transactions(user_id: int):
    db = SessionLocal()
    try:
        db.query(Transaction).filter(Transaction.user_id == user_id).delete()
        db.commit()
    finally:
        db.close()


def detect_currency(text: str) -> str:
    """Detect currency from text"""
    text_lower = text.lower()
    
    # KHR/Riel indicators
    khr_indicators = ["៛", "riel", "រៀល", "khr", "khmer"]
    for indicator in khr_indicators:
        if indicator in text_lower:
            return "KHR"
    
    # USD indicators
    usd_indicators = ["$", "usd", "dollar", "ដុល្លារ", "dolar"]
    for indicator in usd_indicators:
        if indicator in text_lower:
            return "USD"
    
    # Default to USD
    return "USD"


async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle /start command"""
    user = update.effective_user
    db_user = get_or_create_user(user.id, user.username)

    # Check premium status
    is_premium = check_premium_status(db_user.id)
    status_text = "✅ Premium" if is_premium else "⚠️ Free"

    await update.message.reply_text(
        f"👋 សួស្តី {db_user.username or 'មិត្តភក្តិ'}!\n\n"
        f"🤖 ខ្ញុំជាប៊តសម្រាប់បូកលុយដែលផ្ញើក្នុងក្រុម។\n\n"
        f"📊 ស្ថានភាពគណនី: {status_text}\n\n"
        "💱 រូបិយប័ណ្ណ: ដុល្លារ (USD) និង រៀល (KHR)\n\n"
        "📝 វិធីប្រើប្រាស់:\n"
        "• ផ្ញើចំនួនលុយ + រូបិយប័ណ្ណ\n"
        "  ឧទាហរណ៍: 100 USD, 50000 រៀល, $50, 10000៛\n"
        "• ប្រើ /sum ដើម្បីមើលតាមរយៈពេល\n"
        "• ប្រើ /total ដើម្បីមើលលុយសរុបរបស់អ្នក\n"
        "• ប្រើ /grouptotal ដើម្បីមើលលុយសរុបទាំងអស់\n\n"
        f"💳 តម្លៃសេវា: ${PRICE_PER_MONTH_USD}/ខែ ឬ {PRICE_PER_MONTH_KHR:,}៛/ខែ\n"
        "ប្រើ /pay ដើម្បីបង់ប្រាក់"
    )


async def sum_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle /sum command with period selection"""
    user = update.effective_user
    get_or_create_user(user.id, user.username)
    
    keyboard = [
        [
            InlineKeyboardButton("1 ថ្ងៃ", callback_data="sum_1"),
            InlineKeyboardButton("3 ថ្ងៃ", callback_data="sum_3"),
        ],
        [
            InlineKeyboardButton("7 ថ្ងៃ", callback_data="sum_7"),
            InlineKeyboardButton("15 ថ្ងៃ", callback_data="sum_15"),
        ],
        [
            InlineKeyboardButton("1 ខែ", callback_data="sum_30"),
        ],
        [
            InlineKeyboardButton("7 ថ្ងៃចុងក្រោយ", callback_data="sum_last_7"),
            InlineKeyboardButton("15 ថ្ងៃចុងក្រោយ", callback_data="sum_last_15"),
        ],
        [
            InlineKeyboardButton("ខែមុន", callback_data="sum_last_month"),
            InlineKeyboardButton("3 ខែមុន", callback_data="sum_last_3months"),
        ],
    ]
    
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await update.message.reply_text(
        "📊 ជ្រើសរើសរយៈពេលសម្រាប់បូកលុយ:\n\n"
        "រយៈពេលខ្លី:\n"
        "• 1, 3, 7, 15 ថ្ងៃ\n"
        "• 1 ខែ (30 ថ្ងៃ)\n\n"
        "រយៈពេលកំណត់:\n"
        "• 7, 15 ថ្ងៃចុងក្រោយ\n"
        "• ខែមុន, 3 ខែមុន",
        reply_markup=reply_markup
    )


async def sum_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle sum period selection callback"""
    query = update.callback_query
    await query.answer()
    
    user = update.effective_user
    db_user = get_or_create_user(user.id, user.username)
    
    data = query.data
    period_type = data.split("_")[1]
    
    # Map period types to days
    period_map = {
        "1": 1,
        "3": 3,
        "7": 7,
        "15": 15,
        "30": 30,
        "last_7": 7,
        "last_15": 15,
        "last_month": 30,
        "last_3months": 90,
    }
    
    # Period labels
    period_labels = {
        "1": "1 ថ្ងៃ",
        "3": "3 ថ្ងៃ",
        "7": "7 ថ្ងៃ",
        "15": "15 ថ្ងៃ",
        "30": "1 ខែ",
        "last_7": "7 ថ្ងៃចុងក្រោយ",
        "last_15": "15 ថ្ងៃចុងក្រោយ",
        "last_month": "ខែមុន",
        "last_3months": "3 ខែមុន",
    }
    
    days = period_map.get(period_type, 30)
    label = period_labels.get(period_type, "កំណត់ដោយខ្លួនឯង")
    
    totals = get_user_totals_by_period(db_user.id, days)
    usd = totals["USD"]
    khr = totals["KHR"]
    
    await query.edit_message_text(
        f"📊 លុយសរុបរបស់អ្នក ({label}):\n\n"
        f"$ ដុល្លារ (USD): {usd:,.2f}\n"
        f"៛ រៀល (KHR): {khr:,.0f} រៀល"
    )


async def total_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle /total command - Show user's total"""
    user = update.effective_user
    db_user = get_or_create_user(user.id, user.username)
    totals = get_user_totals_by_period(db_user.id)
    
    usd = totals["USD"]
    khr = totals["KHR"]
    
    await update.message.reply_text(
        f"💰 លុយសរុបរបស់អ្នក (ទាំងអស់):\n\n"
        f"$ ដុល្លារ (USD): {usd:,.2f}\n"
        f"៛ រៀល (KHR): {khr:,.0f} រៀល\n\n"
        f"👤 ឈ្មោះ: {db_user.username or user.first_name}\n"
        f"ប្រើ /sum ដើម្បីមើលតាមរយៈពេល"
    )


async def group_total_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle /grouptotal command - Show group total"""
    totals = get_group_totals_by_period()
    
    usd = totals["USD"]
    khr = totals["KHR"]
    
    await update.message.reply_text(
        f"💵 លុយសរុបទាំងអស់ក្នុងក្រុម:\n\n"
        f"$ ដុល្លារ (USD): {usd:.1f}\n"
        f"៛ រៀល (KHR): {khr:.0f}"
    )


async def clear_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle /clear command - Clear all user's transactions"""
    user = update.effective_user
    db_user = get_or_create_user(user.id, user.username)
    
    clear_user_transactions(db_user.id)
    await update.message.reply_text("✅ បានលុបទិន្នន័យលុយទាំងអស់របស់អ្នករួចរាល់។")


async def handle_money_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle text messages containing money amounts"""
    global GROUP_CHAT_ID
    
    # Store group chat ID for daily summary
    if update.effective_chat and update.effective_chat.type != "private":
        GROUP_CHAT_ID = update.effective_chat.id
    
    user = update.effective_user
    db_user = get_or_create_user(user.id, user.username)
    
    # Check premium status
    if not check_premium_status(db_user.id):
        keyboard = [[InlineKeyboardButton("💳 បង់ប្រាក់ឥឡូវ", callback_data="pay_now")]]
        reply_markup = InlineKeyboardMarkup(keyboard)
        await update.message.reply_text(
            "⚠️ គណនីរបស់អ្នកមិនមានសិទ្ធិប្រើប្រាស់ទេ។\n\n"
            "សូមបង់ប្រាក់ដើម្បីប្រើប្រាស់ Bot:\n"
            f"💰 តម្លៃ: ${PRICE_PER_MONTH_USD}/ខែ ឬ {PRICE_PER_MONTH_KHR:,}៛/ខែ\n\n"
            "ប្រើ /pay ដើម្បីបង់ប្រាក់",
            reply_markup=reply_markup
        )
        return
    
    text = update.message.text.strip()
    
    # Detect currency
    currency = detect_currency(text)
    
    # Pattern to match numbers (with optional decimal)
    pattern = r'(\d+(?:[.,]\d+)?)'
    matches = re.findall(pattern, text)
    
    if not matches:
        return  # No numbers found
    
    # Convert to float (handle comma as decimal separator)
    amounts = []
    for match in matches:
        try:
            amount = float(match.replace(',', '.'))
            if amount > 0:
                amounts.append(amount)
        except ValueError:
            continue
    
    if not amounts:
        return
    
    total = sum(amounts)
    description = text if len(text) > 20 else None
    
    # Add transaction
    add_transaction(db_user.id, total, currency, description)
    
    currency_symbol = "$" if currency == "USD" else "៛"
    currency_name = "USD" if currency == "USD" else "KHR"
    
    await update.message.reply_text(
        f"✅ បានកត់ត្រា: {currency_symbol}{total:,.2f} {currency_name}"
    )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle /help command"""
    await update.message.reply_text(
        "📖 ជំនួយ:\n\n"
        "💸 ផ្ញើចំនួនលុយដើម្បីកត់ត្រា:\n"
        "ឧទាហរណ៍:\n"
        "  • 100 USD\n"
        "  • 50000 រៀល\n"
        "  • $50 ថ្លៃបាយ\n"
        "  • 10000៛ ប្រាក់ខែ\n\n"
        "📊 ពាក្យបញ្ជាសម្រាប់អ្នកប្រើ:\n"
        "  • /start - ចាប់ផ្តើមប្រើប្រាស់\n"
        "  • /pay - បង់ប្រាក់ប្រចាំខែ\n"
        "  • /status - ពិនិត្យសិទ្ធិប្រើប្រាស់\n"
        "  • /sum - បូកលុយតាមរយៈពេល\n"
        "  • /total - មើលលុយសរុបរបស់អ្នក\n"
        "  • /grouptotal - មើលលុយសរុបក្នុងក្រុម\n"
        "  • /clear - លុបទិន្នន័យលុយទាំងអស់\n"
        "  • /help - បង្ហាញជំនួយ\n\n"
        "🔧 ពាក្យបញ្ជាសម្រាប់ Admin:\n"
        "  • /setpremium <username> <months> - កំណត់សិទ្ធិ Premium\n"
        "  • /payments - មើលការទូទាត់រង់ចាំ\n"
        "  • /approve <id> - អនុម័តការទូទាត់\n\n"
        "💱 រូបិយប័ណ្ណ: USD (ដុល្លារ) និង KHR (រៀល)\n\n"
        f"💳 តម្លៃសេវា: ${PRICE_PER_MONTH_USD}/ខែ ឬ {PRICE_PER_MONTH_KHR:,}៛/ខែ"
    )


async def pay_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle /pay command - Show payment options"""
    user = update.effective_user
    db_user = get_or_create_user(user.id, user.username)
    
    # Check if already premium
    if check_premium_status(db_user.id):
        db = SessionLocal()
        try:
            user_data = db.query(User).filter(User.id == db_user.id).first()
            expires = user_data.premium_expires.strftime("%d/%m/%Y %H:%M") if user_data.premium_expires else "N/A"
            await update.message.reply_text(
                f"✅ គណនីរបស់អ្នកមានសិទ្ធិប្រើប្រាស់រួចហើយ!\n\n"
                f"📅 ផុតកំណត់: {expires}"
            )
        finally:
            db.close()
        return
    
    keyboard = [
        [
            InlineKeyboardButton("1 ខែ ($5)", callback_data="pay_1_usd"),
            InlineKeyboardButton("1 ខែ (20,000៛)", callback_data="pay_1_khr"),
        ],
        [
            InlineKeyboardButton("3 ខែ ($15)", callback_data="pay_3_usd"),
            InlineKeyboardButton("3 ខែ (60,000៛)", callback_data="pay_3_khr"),
        ],
        [
            InlineKeyboardButton("6 ខែ ($25)", callback_data="pay_6_usd"),
            InlineKeyboardButton("6 ខែ (100,000៛)", callback_data="pay_6_khr"),
        ],
        [
            InlineKeyboardButton("12 ខែ ($40)", callback_data="pay_12_usd"),
            InlineKeyboardButton("12 ខែ (160,000៛)", callback_data="pay_12_khr"),
        ],
    ]
    
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await update.message.reply_text(
        "💳 ជ្រើសរើសកញ្ចប់បង់ប្រាក់:\n\n"
        f"💰 តម្លៃ: ${PRICE_PER_MONTH_USD}/ខែ ឬ {PRICE_PER_MONTH_KHR:,}៛/ខែ\n\n"
        "បន្ទាប់ពីបង់ប្រាក់រួច សូមផ្ញើរូបស្លីប ឬលេខប្រតិបត្តិការមក Admin ដើម្បីអនុម័ត។",
        reply_markup=reply_markup
    )


async def pay_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle payment selection callback"""
    query = update.callback_query
    await query.answer()

    user = update.effective_user
    db_user = get_or_create_user(user.id, user.username)

    data = query.data  # e.g., "pay_3_usd"
    parts = data.split("_")
    months = int(parts[1])
    currency = parts[2].upper()

    # Calculate price
    if currency == "USD":
        amount = months * PRICE_PER_MONTH_USD
        currency_symbol = "$"
    else:
        amount = months * PRICE_PER_MONTH_KHR
        currency_symbol = "៛"

    # Create payment record
    try:
        payment_id = add_payment(db_user.id, amount, currency, months)
    except Exception as e:
        await query.edit_message_text(f"❌ មានកំហុស: {str(e)}")
        return

    await query.edit_message_text(
        f"💳 ការទូទាត់របស់អ្នក\n\n"
        f"📦 កញ្ចប់: {months} ខែ\n"
        f"💰 ចំនួនទឹកប្រាក់: {currency_symbol}{amount:,.2f}\n"
        f"🆔 ID: #{payment_id}\n\n"
        f"សូមផ្ញើរូបបង់ប្រាក់មក Admin ដើម្បីអនុម័ត t.me/kimsrean20\n\n"
        f"លីងសម្រាប់បង់ប្រាក់៖ \nhttps://link.payway.com.kh/ABAPAYJk424734y"
    )


async def status_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle /status command - Check premium status"""
    user = update.effective_user
    db_user = get_or_create_user(user.id, user.username)
    
    if check_premium_status(db_user.id):
        db = SessionLocal()
        try:
            user_data = db.query(User).filter(User.id == db_user.id).first()
            expires = user_data.premium_expires.strftime("%d/%m/%Y %H:%M") if user_data.premium_expires else "N/A"
            await update.message.reply_text(
                f"✅ គណនីរបស់អ្នកមានសិទ្ធិប្រើប្រាស់!\n\n"
                f"📅 ផុតកំណត់: {expires}\n\n"
                f"ប្រើ /pay ដើម្បីបន្តសិទ្ធិ"
            )
        finally:
            db.close()
    else:
        keyboard = [[InlineKeyboardButton("💳 បង់ប្រាក់ឥឡូវ", callback_data="pay_now")]]
        reply_markup = InlineKeyboardMarkup(keyboard)
        await update.message.reply_text(
            "⚠️ គណនីរបស់អ្នកអស់សិទ្ធិប្រើប្រាស់។\n\n"
            f"💰 តម្លៃ: ${PRICE_PER_MONTH_USD}/ខែ ឬ {PRICE_PER_MONTH_KHR:,}៛/ខែ\n\n"
            "ប្រើ /pay ដើម្បីបង់ប្រាក់",
            reply_markup=reply_markup
        )


async def payments_list_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle /payments command - List pending payments (Admin only)"""
    user = update.effective_user
    
    # Check if admin
    if user.id not in ADMIN_IDS:
        await update.message.reply_text("⛔ អ្នកមិនមានសិទ្ធិប្រើពាក្យបញ្ជានេះទេ។")
        return
    
    payments = get_pending_payments()
    
    if not payments:
        await update.message.reply_text("✅ មិនមានការទូទាត់រង់ចាំអនុម័តទេ។")
        return
    
    message = "📋 ការទូទាត់រង់ចាំអនុម័ត:\n\n"
    for p in payments[:10]:
        user_db = get_or_create_user(str(p.user_id))
        currency_symbol = "$" if p.currency == "USD" else "៛"
        message += (
            f"🆔 #{p.id}\n"
            f"👤 {user_db.username or p.user_id}\n"
            f"💰 {currency_symbol}{p.amount:,.2f} - {p.months} ខែ\n"
            f"📅 {p.created_at.strftime('%d/%m %H:%M')}\n\n"
        )
    
    message += "\nប្រើ /approve <ID> ដើម្បីអនុម័ត"
    await update.message.reply_text(message)


async def approve_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle /approve command - Approve payment (Admin only)"""
    user = update.effective_user

    # Check if admin
    if user.id not in ADMIN_IDS:
        await update.message.reply_text("⛔ អ្នកមិនមានសិទ្ធិប្រើពាក្យបញ្ជានេះទេ។")
        return

    if not context.args or not context.args[0].isdigit():
        await update.message.reply_text("ប្រើ: /approve <payment_id>\nឧទាហរណ៍: /approve 123")
        return

    payment_id = int(context.args[0])

    if approve_payment(payment_id, user.id):
        await update.message.reply_text(f"✅ បានអនុម័តការទូទាត់ #{payment_id} រួចរាល់។")

        # Notify user
        db = SessionLocal()
        try:
            payment = db.query(Payment).filter(Payment.id == payment_id).first()
            if payment:
                user_db = db.query(User).filter(User.id == payment.user_id).first()
                if user_db:
                    try:
                        await context.bot.send_message(
                            chat_id=user_db.telegram_id,
                            text=f"✅ ការទូទាត់ #{payment_id} ត្រូវបានអនុម័ត!\n\n"
                                 f"🎉 គណនីរបស់អ្នកមានសិទ្ធិប្រើប្រាស់ហើយ។\n"
                                 f"ប្រើ /status ដើម្បីពិនិត្យសិទ្ធិ។"
                        )
                    except:
                        pass
        finally:
            db.close()
    else:
        await update.message.reply_text(f"❌ មិនមានការទូទាត់ #{payment_id} ទេ។")


async def setpremium_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle /setpremium command - Set premium for user (Admin only)"""
    user = update.effective_user

    # Check if admin
    if user.id not in ADMIN_IDS:
        await update.message.reply_text("⛔ អ្នកមិនមានសិទ្ធិប្រើពាក្យបញ្ជានេះទេ។")
        return

    if not context.args or len(context.args) < 2:
        await update.message.reply_text(
            "ប្រើ: /setpremium <username> <months>\n"
            "ឧទាហរណ៍: /setpremium kim123 3"
        )
        return

    username = context.args[0].lstrip('@')
    try:
        months = int(context.args[1])
    except ValueError:
        await update.message.reply_text("ចំនួនខែត្រូវតែជាលេខ។")
        return

    # Find user
    target_user = get_user_by_username(username)

    if not target_user:
        # Try by telegram_id if not found by username
        try:
            target_user = get_or_create_user(context.args[0], username)
        except:
            await update.message.reply_text(f"❌ មិនមានអ្នកប្រើឈ្មោះ @{username} ទេ។")
            return

    # Set premium
    expiry = set_user_premium(target_user.id, months)

    if expiry:
        await update.message.reply_text(
            f"✅ បានកំណត់សិទ្ធិ Premium ជូន @{username} រួចរាល់!\n\n"
            f"📦 រយៈពេល: {months} ខែ\n"
            f"📅 ផុតកំណត់: {expiry.strftime('%d/%m/%Y %H:%M')}"
        )

        # Notify user
        try:
            await context.bot.send_message(
                chat_id=target_user.telegram_id,
                text=f"🎉 អ្នកត្រូវបានផ្តល់សិទ្ធិ Premium!\n\n"
                     f"📦 រយៈពេល: {months} ខែ\n"
                     f"📅 ផុតកំណត់: {expiry.strftime('%d/%m/%Y %H:%M')}\n\n"
                     f"ប្រើ /status ដើម្បីពិនិត្យសិទ្ធិ។"
            )
        except:
            pass
    else:
        await update.message.reply_text("❌ មិនអាចកំណត់សិទ្ធិបានទេ។")


async def daily_summary(context: ContextTypes.DEFAULT_TYPE):
    """Send daily summary automatically"""
    chat_id = GROUP_CHAT_ID
    
    if not chat_id:
        return
    
    # Get today's transactions (from midnight)
    now = datetime.utcnow()
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    
    db = SessionLocal()
    try:
        transactions = db.query(Transaction).filter(
            Transaction.created_at >= today_start
        ).all()
        
        if not transactions:
            await context.bot.send_message(
                chat_id=chat_id,
                text="📊 របាយការណ៍ប្រចាំថ្ងៃ\n\n"
                     "មិនមានប្រតិបត្តិការថ្ងៃនេះទេ។"
            )
            return
        
        # Calculate totals by currency
        usd_total = sum(t.amount for t in transactions if t.currency == "USD")
        khr_total = sum(t.amount for t in transactions if t.currency == "KHR")
        
        # Build message
        message = (
            f"📊 របាយការណ៍ប្រចាំថ្ងៃ\n"
            f"📅 {today_start.strftime('%d/%m/%Y')}\n\n"
            f"💰 លុយសរុប:\n"
            f"     💵 - {usd_total:,.1f} $ \\ USD\n"
            f"     💵 - {khr_total:,.0f} ៛ \\ KHR\n"
        )
        
        await context.bot.send_message(chat_id=chat_id, text=message)
    finally:
        db.close()


async def async_main():
    # Initialize database
    init_db()
    
    # Create application
    app = Application.builder().token(BOT_TOKEN).build()
    
    # Add handlers
    app.add_handler(CommandHandler("start", start_command))
    app.add_handler(CommandHandler("pay", pay_command))
    app.add_handler(CommandHandler("status", status_command))
    app.add_handler(CommandHandler("payments", payments_list_command))
    app.add_handler(CommandHandler("approve", approve_command))
    app.add_handler(CommandHandler("setpremium", setpremium_command))
    app.add_handler(CommandHandler("sum", sum_command))
    app.add_handler(CommandHandler("total", total_command))
    app.add_handler(CommandHandler("grouptotal", group_total_command))
    app.add_handler(CommandHandler("clear", clear_command))
    app.add_handler(CommandHandler("help", help_command))
    
    # Add callback handler for payment and sum period selection
    app.add_handler(CallbackQueryHandler(pay_callback, pattern="^pay_"))
    app.add_handler(CallbackQueryHandler(sum_callback, pattern="^sum_"))
    
    # Handle money messages (text messages with numbers)
    app.add_handler(MessageHandler(
        filters.TEXT & ~filters.COMMAND,
        handle_money_message
    ))
    
    print("🤖 Bot is running... Press Ctrl+C to stop.")
    await app.initialize()
    await app.start()
    updater = app.updater
    await updater.start_polling(allowed_updates=Update.ALL_TYPES)
    
    # Schedule daily summary at 11:59 PM every day
    job_queue = app.job_queue
    job_queue.run_daily(daily_summary, time=datetime.strptime("23:59", "%H:%M").time())
    print("📅 Daily summary scheduled at 11:59 PM")
    
    # Keep running
    loop = __import__("asyncio").get_event_loop()
    stop_event = __import__("asyncio").Event()
    
    def signal_handler():
        stop_event.set()
    
    for sig in (__import__("signal").SIGINT, __import__("signal").SIGTERM):
        loop.add_signal_handler(sig, signal_handler)
    
    await stop_event.wait()
    
    # Cleanup
    await updater.stop()
    await app.stop()
    await app.shutdown()


if __name__ == "__main__":
    import asyncio
    asyncio.run(async_main())
