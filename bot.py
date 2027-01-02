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
BOT_TOKEN = os.environ.get("BOT_TOKEN", "")
DB_PATH = os.environ.get("DB_PATH", "ewunet_bingo.db")
SUPPORT_USERNAME = os.environ.get("SUPPORT_USERNAME", "Ewunetbingo_support_BOT")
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


async def approve_deposit_cmd(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    user = update.effective_user
    message = update.message
    if not user or not message:
        return
    if user.id != ADMIN_ID:
        await message.reply_text("Admin only.")
        return

    args = context.args or []
    if len(args) != 3:
        await message.reply_text(
            "አጠቃቀም: /approve <user_id> <amount> <tx_ref>\n"
            "ምሳሌ: /approve 123456789 100 DEP001"
        )
        return

    try:
        target_user_id = int(args[0])
        amount_birr = Decimal(args[1])
        tx_ref = args[2].strip()
        if amount_birr <= 0:
            raise ValueError("Amount must be positive.")
    except Exception:
        await message.reply_text("የተሳሳተ ግብዓት። <user_id> <amount> <tx_ref> ያስገቡ።")
        return

    try:
        real_added, bonus_added = approve_deposit_tx(target_user_id, amount_birr, tx_ref)
    except ValueError:
        await message.reply_text("ይህ tx_ref ቀድሞ ተመዝግቧል።")
        return
    except sqlite3.Error as exc:
        await message.reply_text(f"የዳታቤዝ ስህተት: {exc}")
        return

    await message.reply_text(
        f"✅ Deposit ተጸድቋል!\n"
        f"• ተጠቃሚ: {target_user_id}\n"
        f"• Real: +{real_added} ብር\n"
        f"• 25% ቦነስ: +{bonus_added} ብር\n"
        f"• Ref: {tx_ref}"
    )


async def menu_text_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.message
    if not message or not message.text:
        return
    text = message.text.strip()

    if "ሂሳብ" in text:
        await balance(update, context)
    elif "ህጎች" in text:
        await message.reply_text(
            "📜 የእውነት ቢንጎ ህጎች:\n"
            "• ካርድ ቁጥር ከ 1–200 ይመረጣል።\n"
            "• በእያንዳንዱ deposit ላይ 25% የመጫወቻ ቦነስ እና ለንቁ ተጫዋቾች በየጊዜው ቦነስ ይሰጣል።\n"
            "• ክፍያ እና ማውጣት በአስተዳዳሪ ማረጋገጫ ይከናወናሉ።"
        )
    elif "ቢንጎ" in text:
        await message.reply_text(
            "🎮 የቢንጎ ዙር ክፍል በዝግጅት ላይ ነው። ለአሁን /balance በማለት ሂሳብዎን ያረጋግጡ።"
        )
    elif "ድጋፍ" in text:
        support_handle = SUPPORT_USERNAME.lstrip("@").strip() or "Ewunetbingo_support_BOT"
        kb = InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton(
                        "💬 ድጋፍ ቦትን ያነጋግሩ",
                        url=f"https://t.me/{support_handle}",
                    )
                ]
            ]
        )
        await message.reply_text(
            "📞 ለእርዳታ ከታች ያለውን ቁልፍ ተጭነው የድጋፍ ቦቱን ያነጋግሩ።",
            reply_markup=kb,
        )


async def admin_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    message = update.message
    if not user or not message:
        return
    if user.id != ADMIN_ID:
        await message.reply_text("Admin only.")
        return
    await message.reply_text(
        "Admin verified. (Ewunet Bingo Bot online)\n"
        "Deposit ለማጽደቅ: /approve <user_id> <amount> <tx_ref>"
    )


def main() -> None:
    if not BOT_TOKEN:
        raise RuntimeError("Missing BOT_TOKEN environment variable.")
    init_db()
    start_health_server()
    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("balance", balance))
    app.add_handler(CommandHandler("admin", admin_cmd))
    app.add_handler(CommandHandler("approve", approve_deposit_cmd))
    app.add_handler(MessageHandler(filters.CONTACT, handle_contact))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, menu_text_handler))
    app.run_polling()


if __name__ == "__main__":
    main()
