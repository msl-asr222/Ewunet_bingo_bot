import logging
import os
import sqlite3
import threading
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, HTTPServer
from uuid import uuid4

from telegram import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
    Update,
)
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

logging.basicConfig(level=logging.INFO)

ADMIN_ID = 5360789672
SUPPORT_USERNAME = "ewunet_bi_support"
SUPPORT_URL = f"https://t.me/{SUPPORT_USERNAME}"
BOT_TOKEN = os.environ.get("BOT_TOKEN", "")
DB_PATH = os.environ.get("DB_PATH", "ewunet_bingo.db")
REGISTRATION_BONUS = Decimal("10.00")
DEPOSIT_BONUS_RATE = Decimal("0.25")


class HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"OK")

    def log_message(self, format, *args):
        pass


def start_health_server():
    port = int(os.environ.get("PORT", 10000))
    server = HTTPServer(("0.0.0.0", port), HealthHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db() -> None:
    if not os.path.exists("schema.sql"):
        raise RuntimeError("schema.sql not found in repository root.")
    with get_conn() as conn:
        with open("schema.sql", "r", encoding="utf-8") as f:
            conn.executescript(f.read())


def main_menu_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        [
            ["🎮 ቢንጎ ይጫወቱ", "💰 ሂሳብ (/balance)"],
            ["📜 ህጎች እና መረጃ", "📞 ድጋፍ"],
        ],
        resize_keyboard=True,
    )


def support_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [[InlineKeyboardButton("💬 ድጋፍ ያነጋግሩ (@ewunet_bi_support)", url=SUPPORT_URL)]]
    )


def approve_deposit_tx(
    user_id: int, amount_birr: Decimal, tx_ref: str
) -> tuple[Decimal, Decimal]:
    bonus_amount = (amount_birr * DEPOSIT_BONUS_RATE).quantize(Decimal("0.01"))
    bonus_tx_ref = f"DEPBONUS-{tx_ref}"

    with get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE;")
        exists = conn.execute(
            "SELECT 1 FROM transactions WHERE tx_ref = ?", (tx_ref,)
        ).fetchone()
        if exists:
            conn.rollback()
            raise ValueError("Duplicate transaction reference.")

        conn.execute(
            """
            UPDATE wallets
            SET real_balance = real_balance + ?,
                bonus_balance = bonus_balance + ?,
                total_deposited = total_deposited + ?,
                updated_at = CURRENT_TIMESTAMP
            WHERE user_id = ?
            """,
            (str(amount_birr), str(bonus_amount), str(amount_birr), user_id),
        )
        conn.execute(
            """
            INSERT INTO transactions (tx_ref, user_id, tx_type, amount, status, reference_note)
            VALUES (?, ?, 'deposit', ?, 'completed', 'Admin approved deposit')
            """,
            (tx_ref, user_id, str(amount_birr)),
        )
        conn.execute(
            """
            INSERT INTO transactions (tx_ref, user_id, tx_type, amount, status, reference_note)
            VALUES (?, ?, 'bonus_grant', ?, 'completed', '25% deposit play bonus')
            """,
            (bonus_tx_ref, user_id, str(bonus_amount)),
        )
        conn.commit()

    return amount_birr, bonus_amount


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    message = update.message
    if not user or not message:
        return

    with get_conn() as conn:
        conn.execute(
            """
            INSERT OR IGNORE INTO users (user_id, telegram_username, full_name)
            VALUES (?, ?, ?)
            """,
            (user.id, user.username, user.full_name),
        )
        conn.execute(
            """
            INSERT OR IGNORE INTO wallets (user_id)
            VALUES (?)
            """,
            (user.id,),
        )
        row = conn.execute(
            "SELECT phone_verified FROM users WHERE user_id = ?", (user.id,)
        ).fetchone()
        conn.commit()

    welcome_text = (
        "🎲 እንኳን ወደ እውነት ቢንጎ በደህና መጡ!\n"
        "ለአዲስ ተመዝጋቢዎች 10.00 ብር ቦነስ እና ለንቁ ተጫዋቾች በየጊዜው ቦነስ ይሰጣል።"
    )

    if row and row["phone_verified"]:
        await message.reply_text(
            welcome_text,
            reply_markup=main_menu_keyboard(),
        )
        return

    kb = ReplyKeyboardMarkup(
        [[KeyboardButton("📱 ስልክ ቁጥር ያረጋግጡ", request_contact=True)]],
        resize_keyboard=True,
        one_time_keyboard=True,
    )
    await message.reply_text(
        welcome_text + "\n\nለመመዝገብ እባክዎ ከታች ያለውን ቁልፍ ተጭነው ስልክ ቁጥርዎን ያረጋግጡ።",
        reply_markup=kb,
    )


async def handle_contact(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.message
    user = update.effective_user
    if not message or not message.contact or not user:
        return

    contact = message.contact
    if contact.user_id != user.id:
        await message.reply_text("እባክዎ የራስዎን ስልክ ቁጥር ብቻ ያጋሩ።")
        return

    phone = contact.phone_number
    tx_ref = f"BONUS-{user.id}-{uuid4().hex[:8]}"

    try:
        with get_conn() as conn:
            conn.execute("BEGIN IMMEDIATE;")
            conn.execute(
                """
                INSERT OR IGNORE INTO users (user_id, telegram_username, full_name)
                VALUES (?, ?, ?)
                """,
                (user.id, user.username, user.full_name),
            )
            conn.execute(
                """
                INSERT OR IGNORE INTO wallets (user_id)
                VALUES (?)
                """,
                (user.id,),
            )

            user_row = conn.execute(
                "SELECT bonus_claimed FROM users WHERE user_id = ?",
                (user.id,),
            ).fetchone()

            if user_row and user_row["bonus_claimed"]:
                conn.rollback()
                await message.reply_text(
                    "ቀድሞ ተመዝግበዋል፤ የ 10.00 ብር ቦነስ አንድ ጊዜ ብቻ ነው።",
                    reply_markup=main_menu_keyboard(),
                )
                return

            conn.execute(
                """
                UPDATE users
                SET phone_number = ?, phone_verified = 1, bonus_claimed = 1
                WHERE user_id = ?
                """,
                (phone, user.id),
            )
            conn.execute(
                """
                UPDATE wallets
                SET bonus_balance = bonus_balance + ?, updated_at = CURRENT_TIMESTAMP
                WHERE user_id = ?
                """,
                (str(REGISTRATION_BONUS), user.id),
            )
            conn.execute(
                """
                INSERT INTO transactions (tx_ref, user_id, tx_type, amount, status, reference_note)
                VALUES (?, ?, 'bonus_grant', ?, 'completed', 'Registration 10 ETB bonus')
                """,
                (tx_ref, user.id, str(REGISTRATION_BONUS)),
            )
            conn.commit()
    except sqlite3.IntegrityError:
        await message.reply_text("ይህ ስልክ ቁጥር በሌላ አካውንት ተመዝግቧል።")
        return

    await message.reply_text(
        "✅ ምዝገባ ተሳክቷል!\n"
        "🎁 10.00 ብር ቦነስ ወደ ሂሳብዎ ገብቷል።\n"
        "በእያንዳንዱ deposit ላይ 25% የመጫወቻ ቦነስ እና ለንቁ ተጫዋቾች በየጊዜው ቦነስ ይሰጣል።\n"
        "ሂሳብዎን ለማየት /balance ይጠቀሙ።",
        reply_markup=main_menu_keyboard(),
    )


async def balance(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    message = update.message
    if not user or not message:
        return

    with get_conn() as conn:
        row = conn.execute(
            """
            SELECT real_balance, bonus_balance, total_deposited
            FROM wallets WHERE user_id = ?
            """,
            (user.id,),
        ).fetchone()

    if not row:
        await message.reply_text("መጀመሪያ /start ብለው ይመዝገቡ።")
        return

    await message.reply_text(
        f"💰 እውነተኛ ባላንስ (Real): {row['real_balance']} ብር\n"
        f"🎁 ቦነስ ባላንስ (Bonus): {row['bonus_balance']} ብር\n"
        f"📥 ጠቅላላ የተቀመጠ (Deposit): {row['total_deposited']} ብር"
    )


async def support_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.message
    if not message:
        return
    await message.reply_text(
        f"📞 የእውነት ቢንጎ ቀጥታ ድጋፍ:\n"
        f"• Username: @{SUPPORT_USERNAME}\n"
        f"• ሊንክ: {SUPPORT_URL}\n"
        "ለ deposit ማረጋገጫ፣ withdraw ወይም ማንኛውም ጥያቄ ከታች ያለውን ቁልፍ ይጫኑ።",
        reply_markup=support_keyboard(),
    )


async def handle_menu_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.message
    if not message or not message.text:
        return

    text = message.text.strip()
    if "ድጋፍ" in text:
        await support_cmd(update, context)
    elif "ህጎች" in text:
        await message.reply_text(
            "📜 የእውነት ቢንጎ ህጎች:\n"
            "• የምዝገባ 10.00 ብር ቦነስ አንድ ጊዜ ብቻ ነው።\n"
            "• በ deposit ላይ 25% ቦነስ ይሰጣል።\n"
            f"• ለክፍያ እና ድጋፍ @{SUPPORT_USERNAME} ያነጋግሩ።",
            reply_markup=support_keyboard(),
        )
    elif "ቢንጎ" in text:
        await message.reply_text(
            "🎮 ጨዋታው በቅርቡ ይጀምራል። ሂሳብዎን ለማየት /balance ይጠቀሙ።"
        )


async def approve_deposit_cmd(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    user = update.effective_user
    message = update.message
    if not user or not message or user.id != ADMIN_ID:
        return

    args = context.args or []
    if len(args) != 3:
        await message.reply_text(
            "አጠቃቀም: /approve_deposit <user_id> <amount> <tx_ref>"
        )
        return

    try:
        target_user_id = int(args[0])
        amount_birr = Decimal(args[1]).quantize(Decimal("0.01"))
        tx_ref = args[2].strip()
        if amount_birr <= 0:
            raise ValueError("Amount must be positive.")
        real_added, bonus_added = approve_deposit_tx(
            target_user_id, amount_birr, tx_ref
        )
    except Exception as exc:
        await message.reply_text(f"❌ ስህተት: {exc}")
        return

    await message.reply_text(
        f"✅ Deposit ተረጋግጧል!\n"
        f"• User: {target_user_id}\n"
        f"• Real: +{real_added} ብር\n"
        f"• Bonus (25%): +{bonus_added} ብር\n"
        f"• Ref: {tx_ref}"
    )
    try:
        await context.bot.send_message(
            chat_id=target_user_id,
            text=(
                f"✅ የ {real_added} ብር deposit ተረጋግጧል!\n"
                f"🎁 {bonus_added} ብር (25%) የመጫወቻ ቦነስ ተጨምሯል።"
            ),
        )
    except Exception:
        pass


def main() -> None:
    if not BOT_TOKEN:
        raise RuntimeError("Missing BOT_TOKEN")
    init_db()
    start_health_server()
    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("balance", balance))
    app.add_handler(CommandHandler("support", support_cmd))
    app.add_handler(CommandHandler("approve_deposit", approve_deposit_cmd))
    app.add_handler(MessageHandler(filters.CONTACT, handle_contact))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_menu_text))
    app.run_polling()


if __name__ == "__main__":
    main()
