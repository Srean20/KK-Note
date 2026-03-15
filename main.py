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
from models import User, Transaction
from datetime import datetime, timedelta
from sqlalchemy import and_

# Load environment variables from .env file
load_dotenv()

# Bot Token - Replace with your actual token from @BotFather
BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")

# Exchange rate (1 USD = KHR)
EXCHANGE_RATE = 4000

# Store group chat ID for daily summary
GROUP_CHAT_ID = None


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
                    "KHR": khr_total,
                    "total_usd": usd_total + (khr_total / EXCHANGE_RATE)
                })
        
        return sorted(results, key=lambda x: x["total_usd"], reverse=True)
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
    
    await update.message.reply_text(
        f"👋 សួស្តី {db_user.username or 'មិត្តភក្តិ'}!\n\n"
        "🤖 ខ្ញុំជាប៊តសម្រាប់បូកលុយដែលផ្ញើក្នុងក្រុម។\n\n"
        "💱 រូបិយប័ណ្ណ: ដុល្លារ (USD) និង រៀល (KHR)\n\n"
        "📝 វិធីប្រើប្រាស់:\n"
        "• ផ្ញើចំនួនលុយ + រូបិយប័ណ្ណ\n"
        "  ឧទាហរណ៍: 100 USD, 50000 រៀល, $50, 10000៛\n"
        "• ប្រើ /sum ដើម្បីមើលតាមរយៈពេល\n"
        "• ប្រើ /total ដើម្បីមើលលុយសរុបរបស់អ្នក\n"
        "• ប្រើ /grouptotal ដើម្បីមើលលុយសរុបទាំងអស់\n"
        "• ប្រើ /leaderboard ដើម្បីមើលចំណាត់ថ្នាក់"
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
    total_usd = usd + (khr / EXCHANGE_RATE)
    
    await query.edit_message_text(
        f"📊 លុយសរុបរបស់អ្នក ({label}):\n\n"
        f"💵 ដុល្លារ (USD): ${usd:,.2f}\n"
        f"៛ រៀល (KHR): {khr:,.0f} រៀល\n\n"
        f"💰 សរុបជាដុល្លារ: ${total_usd:,.2f}\n"
        f"(អត្រាប្តូរ: 1 USD = {EXCHANGE_RATE:,} KHR)"
    )


async def total_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle /total command - Show user's total"""
    user = update.effective_user
    db_user = get_or_create_user(user.id, user.username)
    totals = get_user_totals_by_period(db_user.id)
    
    usd = totals["USD"]
    khr = totals["KHR"]
    total_usd = usd + (khr / EXCHANGE_RATE)
    
    await update.message.reply_text(
        f"💰 លុយសរុបរបស់អ្នក (ទាំងអស់):\n\n"
        f"💵 ដុល្លារ (USD): ${usd:,.2f}\n"
        f"៛ រៀល (KHR): {khr:,.0f} រៀល\n\n"
        f"💰 សរុបជាដុល្លារ: ${total_usd:,.2f}\n"
        f"(អត្រាប្តូរ: 1 USD = {EXCHANGE_RATE:,} KHR)\n\n"
        f"👤 ឈ្មោះ: {db_user.username or user.first_name}\n"
        f"ប្រើ /sum ដើម្បីមើលតាមរយៈពេល"
    )


async def group_total_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle /grouptotal command - Show group total"""
    totals = get_group_totals_by_period()
    
    usd = totals["USD"]
    khr = totals["KHR"]
    total_usd = usd + (khr / EXCHANGE_RATE)
    
    await update.message.reply_text(
        f"💵 លុយសរុបទាំងអស់ក្នុងក្រុម:\n\n"
        f"💵 ដុល្លារ (USD): ${usd:,.2f}\n"
        f"៛ រៀល (KHR): {khr:,.0f} រៀល\n\n"
        f"💰 សរុបជាដុល្លារ: ${total_usd:,.2f}\n"
        f"(អត្រាប្តូរ: 1 USD = {EXCHANGE_RATE:,} KHR)"
    )


async def leaderboard_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle /leaderboard command - Show top contributors"""
    totals = get_all_users_totals_by_period()
    
    if not totals:
        await update.message.reply_text("📊 មិនទាន់មានទិន្នន័យទេ។")
        return
    
    message = "🏆 ចំណាត់ថ្នាក់អ្នកផ្ញើលុយ (ទាំងអស់):\n\n"
    for i, data in enumerate(totals[:10], 1):
        medals = {1: "🥇", 2: "🥈", 3: "🥉"}
        medal = medals.get(i, f"{i}.")
        
        usd = data["USD"]
        khr = data["KHR"]
        
        if khr > 0:
            message += (
                f"{medal} {data['username']}\n"
                f"   💵 ${usd:,.2f} | ៛ {khr:,.0f} រៀល\n"
            )
        else:
            message += f"{medal} {data['username']}: ${usd:,.2f}\n"
    
    await update.message.reply_text(message)


async def clear_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle /clear command - Clear user's transactions"""
    user = update.effective_user
    db_user = get_or_create_user(user.id, user.username)
    
    clear_user_transactions(db_user.id)
    await update.message.reply_text("✅ បានលុបទិន្នន័យលុយរបស់អ្នករួចរាល់។")


async def handle_money_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle text messages containing money amounts"""
    global GROUP_CHAT_ID
    
    # Store group chat ID for daily summary
    if update.effective_chat and update.effective_chat.type != "private":
        GROUP_CHAT_ID = update.effective_chat.id
    
    text = update.message.text.strip()
    user = update.effective_user
    db_user = get_or_create_user(user.id, user.username)
    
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
    
    # Get new total
    totals = get_user_totals_by_period(db_user.id)
    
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
        "📊 ពាក្យបញ្ជា:\n"
        "  • /start - ចាប់ផ្តើមប្រើប្រាស់\n"
        "  • /sum - បូកលុយតាមរយៈពេល (1,3,7,15 ថ្ងៃ, 1ខែ)\n"
        "  • /total - មើលលុយសរុបរបស់អ្នក\n"
        "  • /grouptotal - មើលលុយសរុបក្នុងក្រុម\n"
        "  • /leaderboard - មើលចំណាត់ថ្នាក់\n"
        "  • /clear - លុបទិន្នន័យលុយរបស់អ្នក\n"
        "  • /help - បង្ហាញជំនួយ\n\n"
        "💱 រូបិយប័ណ្ណ: USD (ដុល្លារ) និង KHR (រៀល)\n"
        "អត្រាប្តូរ: 1 USD = 4,000 KHR"
    )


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
        total_usd = usd_total + (khr_total / EXCHANGE_RATE)
        
        # Build message
        message = (
            f"📊 របាយការណ៍ប្រចាំថ្ងៃ\n"
            f"📅 {today_start.strftime('%d/%m/%Y')}\n\n"
            f"💰 លុយសរុប:\n"
            f"     💵 - {usd_total:,.1f} $ \\ USD\n"
            f"     💵 - {khr_total:,.0f} ៛ \\ KHR\n\n"
            f"🥇 សរុប: ${total_usd:,.1f}\n"
            f"(អត្រាប្តូរ: 1 USD = {EXCHANGE_RATE:,} KHR)"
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
    app.add_handler(CommandHandler("sum", sum_command))
    app.add_handler(CommandHandler("total", total_command))
    app.add_handler(CommandHandler("grouptotal", group_total_command))
    app.add_handler(CommandHandler("leaderboard", leaderboard_command))
    app.add_handler(CommandHandler("clear", clear_command))
    app.add_handler(CommandHandler("help", help_command))
    
    # Add callback handler for sum period selection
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
