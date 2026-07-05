import telebot
import sqlite3
import requests
import threading
import time
import os
import json
from telebot import types
from flask import Flask

# ================= CONFIGURATION =================
TOKEN = "8753000209:AAH8mnXo6ToVeN-f2Z3jv9HGpQvD7LhWOPg"
OWNER_ID = 8368189873
bot = telebot.TeleBot(TOKEN)

# ================= RENDER HEALTH CHECK SERVER =================
app = Flask('')
@app.route('/')
def home():
    return "Code Craft Bot is Running!"

def run_web_server():
    # Render এর Port Error ফিক্স করার জন্য
    port = int(os.environ.get('PORT', 8080))
    app.run(host='0.0.0.0', port=port)

# ================= DATABASE SYSTEM =================
def init_db():
    conn = sqlite3.connect('code_craft.db', check_same_thread=False)
    cursor = conn.cursor()
    cursor.execute('CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY, username TEXT, name TEXT)')
    cursor.execute('CREATE TABLE IF NOT EXISTS admins (id INTEGER PRIMARY KEY)')
    cursor.execute('CREATE TABLE IF NOT EXISTS groups (id INTEGER PRIMARY KEY, link TEXT)')
    cursor.execute('CREATE TABLE IF NOT EXISTS channels (id INTEGER PRIMARY KEY, link TEXT)')
    cursor.execute('CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT)')
    cursor.execute('CREATE TABLE IF NOT EXISTS stats (key TEXT PRIMARY KEY, count INTEGER)')
    
    # Default Settings
    cursor.execute('INSERT OR IGNORE INTO settings VALUES ("bot_status", "ON")')
    cursor.execute('INSERT OR IGNORE INTO admins VALUES (?)', (OWNER_ID,))
    cursor.execute('INSERT OR IGNORE INTO stats VALUES ("total_searches", 0)')
    conn.commit()
    return conn, cursor

conn, cursor = init_db()

# ================= HELPERS =================
def is_admin(user_id):
    cursor.execute('SELECT id FROM admins WHERE id=?', (user_id,))
    return cursor.fetchone() is not None

def is_group_approved(chat_id):
    if chat_id > 0: return True # Private Chat allowed
    cursor.execute('SELECT id FROM groups WHERE id=?', (chat_id,))
    return cursor.fetchone() is not None

def get_status():
    cursor.execute('SELECT value FROM settings WHERE key="bot_status"')
    return cursor.fetchone()[0]

def check_joined(user_id):
    cursor.execute('SELECT id FROM channels')
    channels = cursor.fetchall()
    if not channels: return True
    for (cid,) in channels:
        try:
            status = bot.get_chat_member(cid, user_id).status
            if status in ['left', 'kicked']: return False
        except: continue
    return True

def clean_json_format(data):
    """API থেকে আসা JSON ডাটাকে সুন্দরভাবে সাজানো"""
    if not data: return "❌ No data found."
    if not isinstance(data, dict): return str(data)
    
    formatted_text = ""
    for key, value in data.items():
        key_name = key.replace('_', ' ').title()
        if isinstance(value, dict):
            formatted_text += f"\n📂 **{key_name}**:\n"
            for k, v in value.items():
                formatted_text += f"   ┣ {k}: `{v}`\n"
        else:
            formatted_text += f"🔹 {key_name}: `{value}`\n"
    return formatted_text

# ================= KEYBOARDS =================
def main_menu():
    markup = types.InlineKeyboardMarkup(row_width=2)
    markup.add(
        types.InlineKeyboardButton("📱 Number Info", callback_data="m_number"),
        types.InlineKeyboardButton("🆔 Aadhar Info", callback_data="m_aadhar"),
        types.InlineKeyboardButton("🚗 Car Info", callback_data="m_car"),
        types.InlineKeyboardButton("📧 Gmail Info", callback_data="m_gmail"),
        types.InlineKeyboardButton("🌍 IP Info", callback_data="m_ip"),
        types.InlineKeyboardButton("🐙 Github Info", callback_data="m_github"),
        types.InlineKeyboardButton("👨‍💻 Developer", url="https://t.me/username_506"),
        types.InlineKeyboardButton("📢 Official Channel", url="https://t.me/jcodeslab"),
        types.InlineKeyboardButton("❌ Close Bot", callback_data="m_close")
    )
    return markup

# ================= HANDLERS =================
@bot.message_handler(commands=['start'])
def welcome(message):
    if not is_group_approved(message.chat.id):
        bot.reply_to(message, "❌ This group is not authorized to use this bot.")
        return

    # User Save
    cursor.execute('INSERT OR IGNORE INTO users VALUES (?, ?, ?)', 
                   (message.from_user.id, message.from_user.username, message.from_user.first_name))
    conn.commit()

    if not check_joined(message.from_user.id):
        markup = types.InlineKeyboardMarkup()
        cursor.execute('SELECT link FROM channels')
        for (link,) in cursor.fetchall():
            markup.add(types.InlineKeyboardButton("Join Channel", url=link))
        markup.add(types.InlineKeyboardButton("✅ Verify", callback_data="verify_join"))
        bot.send_message(message.chat.id, "👋 **Please join our channels first!**", reply_markup=markup, parse_mode="Markdown")
        return

    bot.send_message(message.chat.id, "🔥 **Code Craft All Info Bot**\n\nChoose an option below:", reply_markup=main_menu(), parse_mode="Markdown")

@bot.callback_query_handler(func=lambda call: True)
def handle_all_callbacks(call):
    # Status Check
    if get_status() == "OFF" and not is_admin(call.from_user.id):
        bot.answer_callback_query(call.id, "⚠️ Bot is currently disabled by admin.", show_alert=True)
        return

    # Verify Join
    if call.data == "verify_join":
        if check_joined(call.from_user.id):
            bot.edit_message_text("✅ Verified! Welcome.", call.message.chat.id, call.message.message_id)
            bot.send_message(call.message.chat.id, "Main Menu:", reply_markup=main_menu())
        else:
            bot.answer_callback_query(call.id, "❌ Join all channels first!", show_alert=True)

    # Info Buttons
    elif call.data.startswith("m_"):
        action = call.data.split("_")[1]
        if action == "close":
            bot.delete_message(call.message.chat.id, call.message.message_id)
            return
            
        prompts = {
            "number": "📱 Send Mobile Number with Country Code (+91...):",
            "aadhar": "🆔 Send Aadhaar Number:",
            "car": "🚗 Send Vehicle Number (RJ18CF3690):",
            "gmail": "📧 Send Gmail Address:",
            "ip": "🌍 Send IP Address:",
            "github": "🐙 Send Github Username:"
        }
        msg = bot.send_message(call.message.chat.id, prompts[action])
        bot.register_next_step_handler(msg, process_search, action)

    # Admin Panel Buttons
    elif call.data.startswith("adm_"):
        handle_admin_callbacks(call)

# ================= ADMIN CALLBACK LOGIC =================
def handle_admin_callbacks(call):
    if not is_admin(call.from_user.id): return

    if call.data == "adm_stat":
        new_stat = "OFF" if get_status() == "ON" else "ON"
        cursor.execute('UPDATE settings SET value=? WHERE key="bot_status"', (new_stat,))
        conn.commit()
        bot.answer_callback_query(call.id, f"Bot is now {new_stat}")
        show_admin_panel(call.message, edit=True)

    elif call.data == "adm_grp":
        msg = bot.send_message(call.message.chat.id, "➕ Send Group ID and Link (Space separated):\nExample: `-100123 🖇️https://t.me/link`")
        bot.register_next_step_handler(msg, add_group_db)

    elif call.data == "adm_chn":
        msg = bot.send_message(call.message.chat.id, "📢 Send Channel ID and Link (Space separated):\nExample: `-100456 🖇️https://t.me/link`")
        bot.register_next_step_handler(msg, add_channel_db)

    elif call.data == "adm_usr":
        cursor.execute("SELECT COUNT(*) FROM users")
        total = cursor.fetchone()[0]
        bot.answer_callback_query(call.id, f"Total Users: {total}", show_alert=True)

    elif call.data == "adm_bc":
        msg = bot.send_message(call.message.chat.id, "📤 Send your message to broadcast:")
        bot.register_next_step_handler(msg, broadcast_msg)

# ================= SEARCH PROCESSOR =================
def process_search(message, type):
    query = message.text.strip()
    wait = bot.send_message(message.chat.id, "🔍 Searching...")
    
    urls = {
        "number": f"https://number-aadvance-info-noobster.com-dashbord63hh7qe4.workers.dev/?key=demo&mobile={query}",
        "aadhar": f"https://adhaar2info-noobster.com-dashbord63hh7qe4.workers.dev/?key=@noob11001&id={query}",
        "car": f"https://vehicleto-adavanceinfo-noobster.com-dashbord63hh7qe4.workers.dev/?rc={query}",
        "gmail": f"https://gmail-advance-info-noobster.com-dashbord63hh7qe4.workers.dev/?key=demo&email={query}",
        "ip": f"https://ipwho.is/{query}",
        "github": f"https://github2info-noobster.com-dashbord63hh7qe4.workers.dev/?username={query}"
    }

    try:
        response = requests.get(urls[type], timeout=15).json()
        formatted_data = clean_json_format(response)
        
        bot.edit_message_text(f"✅ **Results Found:**\n{formatted_data}", 
                              message.chat.id, wait.message_id, parse_mode="Markdown")
        # Update search count
        cursor.execute('UPDATE stats SET count = count + 1 WHERE key="total_searches"')
        conn.commit()
    except Exception as e:
        bot.edit_message_text(f"❌ Error: Could not fetch data. ({str(e)})", message.chat.id, wait.message_id)

# ================= ADMIN ACTIONS =================
@bot.message_handler(commands=['admin'])
def show_admin_panel(message, edit=False):
    if not is_admin(message.from_user.id): return

    cursor.execute('SELECT count FROM stats WHERE key="total_searches"')
    searches = cursor.fetchone()[0]
    
    status = get_status()
    btn_stat = "🟢 ON" if status == "ON" else "🔴 OFF"
    
    markup = types.InlineKeyboardMarkup()
    markup.row(types.InlineKeyboardButton(f"🤖 Bot Status: {btn_stat}", callback_data="adm_stat"))
    markup.row(types.InlineKeyboardButton("👥 Groups", callback_data="adm_grp"), types.InlineKeyboardButton("📢 Channels", callback_data="adm_chn"))
    markup.row(types.InlineKeyboardButton("👤 Total Users", callback_data="adm_usr"), types.InlineKeyboardButton("📤 Broadcast", callback_data="adm_bc"))
    
    text = f"🛠 **Admin Control Panel**\n\n📊 Total Searches: {searches}\n🤖 Bot is {status}"
    
    if edit:
        bot.edit_message_text(text, message.chat.id, message.message_id, reply_markup=markup, parse_mode="Markdown")
    else:
        bot.send_message(message.chat.id, text, reply_markup=markup, parse_mode="Markdown")

def add_group_db(message):
    try:
        data = message.text.split()
        gid, link = data[0], data[1]
        cursor.execute("INSERT OR IGNORE INTO groups VALUES (?,?)", (int(gid), link))
        conn.commit()
        bot.send_message(message.chat.id, "✅ Group Authorized successfully!")
    except:
        bot.send_message(message.chat.id, "❌ Invalid format. Use: `-100xxxx link`")

def add_channel_db(message):
    try:
        data = message.text.split()
        cid, link = data[0], data[1]
        cursor.execute("INSERT OR IGNORE INTO channels VALUES (?,?)", (int(cid), link))
        conn.commit()
        bot.send_message(message.chat.id, "✅ Channel added to Force Join!")
    except:
        bot.send_message(message.chat.id, "❌ Invalid format. Use: `-100xxxx link`")

def broadcast_msg(message):
    cursor.execute("SELECT id FROM users")
    users = cursor.fetchall()
    count = 0
    for (uid,) in users:
        try:
            bot.send_message(uid, message.text)
            count += 1
        except: continue
    bot.send_message(message.chat.id, f"✅ Broadcast sent to {count} users.")

# ================= RUN BOT =================
if __name__ == '__main__':
    # Start Health Check Server for Render
    threading.Thread(target=run_web_server).start()
    
    print("Bot is started...")
    while True:
        try:
            bot.polling(none_stop=True, interval=0, timeout=60)
        except Exception as e:
            time.sleep(5)
