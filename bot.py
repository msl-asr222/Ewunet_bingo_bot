import logging
import os
import sqlite3
import threading
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, HTTPServer
from uuid import uuid4

from telegram import KeyboardButton, ReplyKeyboardMarkup, Update
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

logging.basicConfig(level=logging.INFO)

ADMIN_ID = 5360789672
BOT_TOKEN = os.environ.get("BOT_TOKEN", "")
DB_PATH = os.environ.get("DB_PATH", "ewunet_bingo.db")
REGISTRATION_BONUS = Decimal("10.00")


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

    if row and row["phone_verified"]:
        await message.reply_text(
            "እንኳን ወደ Ewunet Bingo Bot በደህና መጡ!\n"
            "ሂሳብዎን ለማየት /balance ይጠቀሙ።"
        )
        return

    kb = ReplyKeyboardMarkup(
        [[KeyboardButton("📱 ስልክ ቁጥር ያረጋግጡ", request_contact=True)]],
        resize_keyboard=True,
        one_time_keyboard=True,
    )
    await message.reply_text(
        "ለመመዝገብ እና የ 10.00 ብር የመጀመሪያ ቦነስ ለማግኘት እባክዎ ስልክ ቁጥርዎን ያረጋግጡ።\n"
        "ማሳሰቢያ፡ ቦነሱ ለመጫወት ብቻ ነው፤ በቦነስ የተገኘን ገንዘብ ለማውጣት ቅድሚያ 100.00 ብር deposit ያስፈልጋል።",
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
                await message.reply_text("ቀድሞ ተመዝግበዋል፤ የ 10.00 ብር ቦነስ አንድ ጊዜ ብቻ ነው።")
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
        "🎁 10.00 ብር ቦነስ (ለመጫወት ብቻ) ወደ ሂሳብዎ ገብቷል።\n"
        "ሂሳብዎን ለማየት /balance ይጠቀሙ።"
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


async def admin_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    message = update.message
    if not user or not message:
        return
    if user.id != ADMIN_ID:
        await message.reply_text("Admin only.")
        return
    await message.reply_text("Admin verified. (Ewunet Bingo Bot online)")


def main() -> None:
    if not BOT_TOKEN:
        raise RuntimeError("Missing BOT_TOKEN environment variable.")
    init_db()
    start_health_server()
    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("balance", balance))
    app.add_handler(CommandHandler("admin", admin_cmd))
    app.add_handler(MessageHandler(filters.CONTACT, handle_contact))
    app.run_polling()


if __name__ == "__main__":
    main()
