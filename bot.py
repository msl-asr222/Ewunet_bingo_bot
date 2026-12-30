import os
from telegram import Update
from telegram.ext import ApplicationBuilder, CommandHandler, ContextTypes

   ADMIN_ID = 5360789672
   BOT_TOKEN = os.environ.get("BOT_TOKEN", "")

   async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
       await update.message.reply_text("Ewunet Bingo Bot is online!")

   async def admin_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
       if update.effective_user.id != ADMIN_ID:
           await update.message.reply_text("Admin only.")
           return
       await update.message.reply_text("Admin verified.")

   def main():
       if not BOT_TOKEN:
           raise RuntimeError("Missing BOT_TOKEN environment variable.")
       app = ApplicationBuilder().token(BOT_TOKEN).build()
       app.add_handler(CommandHandler("start", start))
       app.add_handler(CommandHandler("admin", admin_cmd))
       app.run_polling()

   if __name__ == "__main__":
       main()
