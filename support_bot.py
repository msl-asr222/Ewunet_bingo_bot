import logging
import os
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

from telegram import ReplyKeyboardMarkup, Update
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

logging.basicConfig(level=logging.INFO)

BOT_TOKEN = os.environ.get("SUPPORT_BOT_TOKEN", "")
ADMIN_ID = int(os.environ.get("ADMIN_ID", "5360789672"))

FAQ_KEYBOARD = ReplyKeyboardMarkup(
    [
        ["🎁 10 ብር ቦነስ", "💳 25% Deposit ቦነስ"],
        ["🧾 Deposit ማረጋገጫ", "💸 ማውጣት (Withdraw)"],
        ["✍️ ለአስተዳዳሪ መልዕክት ላክ"],
    ],
    resize_keyboard=True,
)


class HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"OK")

    def log_message(self, format, *args):
        pass


def start_health_server() -> None:
    port = int(os.environ.get("PORT", 10000))
    server = HTTPServer(("0.0.0.0", port), HealthHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    context.user_data["awaiting_support_msg"] = False
    await update.message.reply_text(
        "👋 እንኳን ወደ እውነት ቢንጎ ድጋፍ በደህና መጡ!\n"
        "ከታች ካሉት ቁልፎች አንዱን ይምረጡ ወይም ጥያቄዎን ይጻፉ።",
        reply_markup=FAQ_KEYBOARD,
    )


async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.message
    user = update.effective_user
    if not message or not message.text or not user:
        return

    text = message.text.strip()

    if "10 ብር" in text:
        await message.reply_text(
            "🎁 በ /start ላይ ስልክ ቁጥርዎን ሲያረጋግጡ 10.00 ብር የምዝገባ ቦነስ ወደ ሂሳብዎ ይገባል። "
            "አንድ ጊዜ ብቻ ነው የሚሰጠው።"
        )
        return
    if "25%" in text:
        await message.reply_text(
            "💳 በእያንዳንዱ deposit ላይ 25% የመጫወቻ ቦነስ ወደ ሂሳብዎ ይገባል "
            "(ለምሳሌ 100 ብር deposit → 25 ብር ቦነስ)።"
        )
        return
    if "ማረጋገጫ" in text:
        await message.reply_text(
            "🧾 ክፍያ ከፈጸሙ በኋላ የክፍያ ማጣቀሻ (tx_ref) እና User ID ይላኩ፤ "
            "አስተዳዳሪ ያረጋግጣል።"
        )
        return
    if "ማውጣት" in text:
        await message.reply_text(
            "💸 የማውጣት ጥያቄዎች በአስተዳዳሪ ማረጋገጫ ይከናወናሉ። "
            "እባክዎ ትንሽ ይታገሱ፤ አስተዳዳሪ ምላሽ እስኪሰጥ ድረስ በትዕግስት ይጠብቁ። "
            "የቦነስ ባላንስ ለመጫወቻ ብቻ ነው።"
        )
        return
    if "መልዕክት ላክ" in text:
        context.user_data["awaiting_support_msg"] = True
        await message.reply_text(
            "✍️ እባክዎ ለአስተዳዳሪ የሚደርሰውን መልዕክት አሁን ይጻፉ።"
        )
        return

    context.user_data["awaiting_support_msg"] = False
    forward_text = (
        "📩 አዲስ የድጋፍ መልዕክት\n"
        f"• User ID: {user.id}\n"
        f"• Username: @{user.username or 'N/A'}\n"
        f"• መልዕክት: {text}"
    )
    await context.bot.send_message(chat_id=ADMIN_ID, text=forward_text)
    await message.reply_text(
        "✅ መልዕክትዎ ለአስተዳዳሪ ተልኳል። በቅርቡ ምላሽ ይሰጣል።"
    )


def main() -> None:
    if not BOT_TOKEN:
        raise RuntimeError("Missing SUPPORT_BOT_TOKEN")
    start_health_server()
    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))
    app.run_polling()


if __name__ == "__main__":
    main()
