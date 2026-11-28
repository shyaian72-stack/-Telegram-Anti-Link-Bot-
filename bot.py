import os
import re
import time
import sqlite3
import threading
import logging
from flask import Flask
import telebot
from telebot.apihelper import ApiTelegramException

# Required Render environment variable: BOT_TOKEN
BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
if not BOT_TOKEN:
    raise RuntimeError("BOT_TOKEN is missing. Add it in Render → Environment.")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)
logger = logging.getLogger(__name__)

bot = telebot.TeleBot(BOT_TOKEN, threaded=True)
app = Flask(__name__)
DB_PATH = os.getenv("DB_PATH", "warnings.db")

# Finds common links even when Telegram entities are not provided.
LINK_RE = re.compile(
    r"(?i)(?:https?://|www\.|t\.me/|telegram\.me/|telegram\.dog/|"
    r"discord\.gg/|bit\.ly/|tinyurl\.com/|wa\.me/)"
)

def init_db():
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS warnings (
                chat_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                count INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (chat_id, user_id)
            )
        """)
        conn.commit()

def has_link(message):
    # Telegram entities also catch hidden text links (text_link).
    entities = message.entities or []
    caption_entities = message.caption_entities or []
    if any(getattr(entity, "type", "") in ("url", "text_link")
           for entity in list(entities) + list(caption_entities)):
        return True
    text = message.text or message.caption or ""
    return bool(LINK_RE.search(text))

def is_admin(chat_id, user_id):
    try:
        member = bot.get_chat_member(chat_id, user_id)
        return member.status in ("creator", "administrator")
    except ApiTelegramException as exc:
        logger.warning("Could not verify admin status: %s", exc)
        # Fail closed: if status cannot be checked, do not allow the link.
        return False

def add_warning(chat_id, user_id):
    with sqlite3.connect(DB_PATH, timeout=10) as conn:
        conn.execute("""
            INSERT INTO warnings(chat_id, user_id, count)
            VALUES (?, ?, 1)
            ON CONFLICT(chat_id, user_id)
            DO UPDATE SET count = count + 1
        """, (chat_id, user_id))
        row = conn.execute(
            "SELECT count FROM warnings WHERE chat_id=? AND user_id=?",
            (chat_id, user_id),
        ).fetchone()
        conn.commit()
        return int(row[0])

def clear_warnings(chat_id, user_id):
    with sqlite3.connect(DB_PATH, timeout=10) as conn:
        conn.execute(
            "DELETE FROM warnings WHERE chat_id=? AND user_id=?",
            (chat_id, user_id),
        )
        conn.commit()

def display_name(user):
    name = " ".join(part for part in [user.first_name, user.last_name] if part)
    return name or "Member"

@bot.message_handler(
    content_types=[
        "text", "photo", "video", "document", "animation",
        "audio", "voice", "video_note"
    ],
    func=lambda message: message.chat.type in ("group", "supergroup"),
)
def moderate_links(message):
    try:
        if not message.from_user or message.from_user.is_bot:
            return
        if not has_link(message):
            return

        # Group owners and admins are allowed to post links.
        if is_admin(message.chat.id, message.from_user.id):
            return

        count = add_warning(message.chat.id, message.from_user.id)

        try:
            bot.delete_message(message.chat.id, message.message_id)
        except ApiTelegramException as exc:
            logger.warning("Could not delete link message: %s", exc)

        name = display_name(message.from_user)
        if count < 3:
            remaining = 3 - count
            bot.send_message(
                message.chat.id,
                f"⚠️ {name}, গ্রুপে লিংক দেওয়া নিষিদ্ধ।\n"
                f"সতর্কতা: {count}/3। আরও {remaining} বার হলে আপনাকে Kick করা হবে।",
            )
            return

        # Kick means ban briefly, then unban so the user can rejoin.
        try:
            bot.ban_chat_member(message.chat.id, message.from_user.id)
            bot.unban_chat_member(message.chat.id, message.from_user.id)
            clear_warnings(message.chat.id, message.from_user.id)
            bot.send_message(
                message.chat.id,
                f"🚫 {name}-কে ৩ বার লিংক দেওয়ার কারণে গ্রুপ থেকে Kick করা হয়েছে।",
            )
        except ApiTelegramException as exc:
            logger.error("Could not kick user; check bot admin permissions: %s", exc)
            bot.send_message(
                message.chat.id,
                f"⚠️ {name}, ৩ বার লিংক দিয়েছেন, কিন্তু Kick করা যায়নি। "
                "বটের Ban Users অনুমতি পরীক্ষা করুন।",
            )
    except Exception:
        logger.exception("Error while moderating a message")

@bot.message_handler(commands=["linkstatus"], func=lambda m: m.chat.type in ("group", "supergroup"))
def link_status(message):
    if not message.from_user or not is_admin(message.chat.id, message.from_user.id):
        bot.reply_to(message, "এই কমান্ডটি শুধু গ্রুপ অ্যাডমিন ব্যবহার করতে পারবেন।")
        return
    bot.reply_to(
        message,
        "🛡️ Anti-Link চালু আছে।\n"
        "• অ্যাডমিনদের লিংক অনুমোদিত\n"
        "• সদস্যদের লিংক ডিলিট হবে\n"
        "• ৩ বার লঙ্ঘন করলে Kick হবে",
    )

@app.get("/")
def health():
    return "Telegram Anti-Link Bot is running.", 200

@app.get("/health")
def health_check():
    return {"status": "ok"}, 200

def run_bot():
    # Avoid starting duplicate polling sessions after a transient error.
    while True:
        try:
            bot.remove_webhook()
            bot.infinity_polling(
                timeout=20,
                long_polling_timeout=20,
                skip_pending=True,
                allowed_updates=["message", "channel_post"],
            )
        except Exception:
            logger.exception("Telegram polling stopped; retrying in 5 seconds")
            time.sleep(5)

if __name__ == "__main__":
    init_db()
    polling_thread = threading.Thread(target=run_bot, daemon=True)
    polling_thread.start()

    port = int(os.getenv("PORT", "10000"))
    app.run(host="0.0.0.0", port=port)
