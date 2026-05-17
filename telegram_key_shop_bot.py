"""Telegram digital-goods key shop bot.

What it does:

Customer menu with 4 products

Stock-based plan visibility

Payment screen with QR/UPI

User sends payment screenshot

Owner approves/rejects payment

On approval, bot delivers 1 key + template text + APK/link

Purchase history

Owner panel to edit products, plans, templates, stock, QR/UPI


Run: pip install python-telegram-bot==21.6 export BOT_TOKEN="123:ABC" export ADMIN_ID="123456789" export UPI_ID="yourupi@bank" export QR_PHOTO="<telegram_file_id_or_https_image_url>"   # optional python telegram_key_shop_bot.py

SQLite DB is created automatically as bot_shop.db """

from future import annotations

import asyncio import json import logging import os import sqlite3 import time from dataclasses import dataclass from pathlib import Path from typing import Any, Dict, List, Optional, Tuple

from telegram import ( InlineKeyboardButton, InlineKeyboardMarkup, InputMediaPhoto, Update, ) from telegram.ext import ( Application, ApplicationBuilder, CallbackQueryHandler, CommandHandler, ContextTypes, MessageHandler, filters, )

----------------------------- CONFIG ---------------------------------

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip() ADMIN_ID = int(os.getenv("ADMIN_ID", "0")) UPI_ID = os.getenv("UPI_ID", "").strip() QR_PHOTO = os.getenv("QR_PHOTO", "").strip()  # file_id, URL, or empty DB_PATH = os.getenv("DB_PATH", "bot_shop.db") BOT_USERNAME = os.getenv("BOT_USERNAME", "").lstrip("@").strip()  # optional

if not BOT_TOKEN: raise RuntimeError("BOT_TOKEN is required") if not ADMIN_ID: raise RuntimeError("ADMIN_ID is required") if not UPI_ID: raise RuntimeError("UPI_ID is required")

logging.basicConfig( level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s", ) log = logging.getLogger("key_shop_bot")

IMPORTANT: Use this only for lawful software/licenses/keys you are allowed to sell.

PRODUCTS_DEFAULT = { "NOVAESP": { "label": "NOVA LOADER", "plans": { "5hr": 30, "1Day": 50, "3Days": 120, "Week": 250, "Month": 500, "60Days": 700, }, "template": "", "apk_link": "", }, "G-B_DDOS_LODER": { "label": "DDOS", "plans": { "1Day": 130, "3Days": 300, "Week": 500, "Month": 1500, "60Days": 2200, }, "template": "", "apk_link": "", }, "ARUIX_DOS_KEY": { "label": "ARUIX DOS Key", "plans": { "6hr": 25, "12hr": 80, "1Day": 130, "3Days": 240, "Week": 500, "Month": 1500, }, "template": "", "apk_link": "", }, "WINIOS": { "label": "WINIOS", "plans": { "1Day": 200, "Week": 700, "Month": 1200, }, "template": "", "apk_link": "", }, }

----------------------------- DB -------------------------------------

SCHEMA = """ PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS products ( id TEXT PRIMARY KEY, label TEXT NOT NULL, template TEXT NOT NULL DEFAULT '', apk_link TEXT NOT NULL DEFAULT '' );

CREATE TABLE IF NOT EXISTS plans ( product_id TEXT NOT NULL, plan_name TEXT NOT NULL, price INTEGER NOT NULL, PRIMARY KEY (product_id, plan_name), FOREIGN KEY (product_id) REFERENCES products(id) ON DELETE CASCADE );

CREATE TABLE IF NOT EXISTS stock ( id INTEGER PRIMARY KEY AUTOINCREMENT, product_id TEXT NOT NULL, plan_name TEXT NOT NULL, key_value TEXT NOT NULL, created_at INTEGER NOT NULL, FOREIGN KEY (product_id) REFERENCES products(id) ON DELETE CASCADE );

CREATE TABLE IF NOT EXISTS orders ( id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, username TEXT, product_id TEXT NOT NULL, plan_name TEXT NOT NULL, price INTEGER NOT NULL, status TEXT NOT NULL, screenshot_file_id TEXT, key_value TEXT, created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL, FOREIGN KEY (product_id) REFERENCES products(id) ON DELETE CASCADE );

CREATE TABLE IF NOT EXISTS settings ( k TEXT PRIMARY KEY, v TEXT NOT NULL ); """

def now_ts() -> int: return int(time.time())

class DB: def init(self, path: str): self.path = path self.conn = sqlite3.connect(self.path, check_same_thread=False) self.conn.row_factory = sqlite3.Row self.conn.executescript(SCHEMA) self.conn.commit() self._seed()

def _seed(self) -> None:
    for pid, p in PRODUCTS_DEFAULT.items():
        self.conn.execute(
            "INSERT OR IGNORE INTO products(id, label, template, apk_link) VALUES(?,?,?,?)",
            (pid, p["label"], p["template"], p["apk_link"]),
        )
        for plan, price in p["plans"].items():
            self.conn.execute(
                "INSERT OR IGNORE INTO plans(product_id, plan_name, price) VALUES(?,?,?)",
                (pid, plan, price),
            )
    self.conn.commit()

def get_products(self) -> List[sqlite3.Row]:
    return self.conn.execute("SELECT * FROM products ORDER BY rowid").fetchall()

def get_product(self, product_id: str) -> Optional[sqlite3.Row]:
    return self.conn.execute("SELECT * FROM products WHERE id=?", (product_id,)).fetchone()

def get_plans(self, product_id: str) -> List[sqlite3.Row]:
    return self.conn.execute(
        "SELECT * FROM plans WHERE product_id=? ORDER BY price ASC",
        (product_id,),
    ).fetchall()

def set_plan_price(self, product_id: str, plan_name: str, price: int) -> None:
    self.conn.execute(
        "INSERT INTO plans(product_id, plan_name, price) VALUES(?,?,?) "
        "ON CONFLICT(product_id, plan_name) DO UPDATE SET price=excluded.price",
        (product_id, plan_name, price),
    )
    self.conn.commit()

def set_template(self, product_id: str, template: str) -> None:
    self.conn.execute("UPDATE products SET template=? WHERE id=?", (template, product_id))
    self.conn.commit()

def set_apk_link(self, product_id: str, apk_link: str) -> None:
    self.conn.execute("UPDATE products SET apk_link=? WHERE id=?", (apk_link, product_id))
    self.conn.commit()

def add_keys(self, product_id: str, plan_name: str, keys: List[str]) -> int:
    count = 0
    for k in keys:
        key_value = k.strip()
        if not key_value:
            continue
        self.conn.execute(
            "INSERT INTO stock(product_id, plan_name, key_value, created_at) VALUES(?,?,?,?)",
            (product_id, plan_name, key_value, now_ts()),
        )
        count += 1
    self.conn.commit()
    return count

def stock_count(self, product_id: str, plan_name: str) -> int:
    row = self.conn.execute(
        "SELECT COUNT(*) AS c FROM stock WHERE product_id=? AND plan_name=?",
        (product_id, plan_name),
    ).fetchone()
    return int(row["c"] if row else 0)

def total_stock(self, product_id: str) -> int:
    row = self.conn.execute(
        "SELECT COUNT(*) AS c FROM stock WHERE product_id=?",
        (product_id,),
    ).fetchone()
    return int(row["c"] if row else 0)

def take_key(self, product_id: str, plan_name: str) -> Optional[str]:
    cur = self.conn.execute(
        "SELECT id, key_value FROM stock WHERE product_id=? AND plan_name=? ORDER BY id ASC LIMIT 1",
        (product_id, plan_name),
    )
    row = cur.fetchone()
    if not row:
        return None
    self.conn.execute("DELETE FROM stock WHERE id=?", (row["id"],))
    self.conn.commit()
    return row["key_value"]

def create_order(self, user_id: int, username: str, product_id: str, plan_name: str, price: int, screenshot_file_id: Optional[str]) -> int:
    ts = now_ts()
    cur = self.conn.execute(
        "INSERT INTO orders(user_id, username, product_id, plan_name, price, status, screenshot_file_id, created_at, updated_at) VALUES(?,?,?,?,?,?,?,?,?)",
        (user_id, username, product_id, plan_name, price, "WAITING", screenshot_file_id, ts, ts),
    )
    self.conn.commit()
    return int(cur.lastrowid)

def set_order_status(self, order_id: int, status: str, key_value: Optional[str] = None) -> None:
    self.conn.execute(
        "UPDATE orders SET status=?, key_value=?, updated_at=? WHERE id=?",
        (status, key_value, now_ts(), order_id),
    )
    self.conn.commit()

def get_order(self, order_id: int) -> Optional[sqlite3.Row]:
    return self.conn.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone()

def get_orders_by_user(self, user_id: int) -> List[sqlite3.Row]:
    return self.conn.execute(
        "SELECT * FROM orders WHERE user_id=? ORDER BY id DESC",
        (user_id,),
    ).fetchall()

def get_pending_orders(self) -> List[sqlite3.Row]:
    return self.conn.execute(
        "SELECT * FROM orders WHERE status='WAITING' ORDER BY id DESC",
    ).fetchall()

def get_setting(self, k: str, default: str = "") -> str:
    row = self.conn.execute("SELECT v FROM settings WHERE k=?", (k,)).fetchone()
    return row["v"] if row else default

def set_setting(self, k: str, v: str) -> None:
    self.conn.execute(
        "INSERT INTO settings(k, v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v",
        (k, v),
    )
    self.conn.commit()

db = DB(DB_PATH)

----------------------------- STATE ----------------------------------

In-memory state for small admin workflows.

user_state: Dict[int, Dict[str, Any]] = {}

def is_admin(user_id: int) -> bool: return user_id == ADMIN_ID

def get_state(user_id: int) -> Dict[str, Any]: return user_state.setdefault(user_id, {})

def clear_state(user_id: int) -> None: user_state.pop(user_id, None)

----------------------------- UI HELPERS -----------------------------

def money(n: int) -> str: return f"₹{n}"

def product_keyboard() -> InlineKeyboardMarkup: rows = [] for p in db.get_products(): rows.append([InlineKeyboardButton(p["label"], callback_data=f"prod:{p['id']}")]) rows.append([InlineKeyboardButton("🧾 Purchase History", callback_data="history")]) rows.append([InlineKeyboardButton("👨‍💼 Owner Panel", callback_data="admin")]) return InlineKeyboardMarkup(rows)

def plans_keyboard(product_id: str) -> InlineKeyboardMarkup: rows = [] plans = db.get_plans(product_id) for pl in plans: stock = db.stock_count(product_id, pl["plan_name"]) if stock <= 0: continue label = f"{pl['plan_name']} — {money(pl['price'])} | Stock: {stock}" rows.append([InlineKeyboardButton(label, callback_data=f"buy:{product_id}:{pl['plan_name']}")]) rows.append([InlineKeyboardButton("⬅️ Back", callback_data="home")]) return InlineKeyboardMarkup(rows)

def admin_keyboard() -> InlineKeyboardMarkup: rows = [ [InlineKeyboardButton("📦 Stocks", callback_data="adm:stocks")], [InlineKeyboardButton("💸 Set Prices", callback_data="adm:prices")], [InlineKeyboardButton("📝 Set Template", callback_data="adm:template")], [InlineKeyboardButton("🔗 Set APK Link", callback_data="adm:apk")], [InlineKeyboardButton("➕ Add Single Key", callback_data="adm:addkey")], [InlineKeyboardButton("📥 Add Bulk Keys", callback_data="adm:bulkkeys")], [InlineKeyboardButton("🖼 Set QR Photo", callback_data="adm:qr")], [InlineKeyboardButton("🏦 Set UPI ID", callback_data="adm:upi")], [InlineKeyboardButton("📋 Pending Orders", callback_data="adm:pending")], [InlineKeyboardButton("⬅️ Home", callback_data="home")], ] return InlineKeyboardMarkup(rows)

def product_select_keyboard(prefix: str) -> InlineKeyboardMarkup: rows = [] for p in db.get_products(): rows.append([InlineKeyboardButton(p["label"], callback_data=f"{prefix}:{p['id']}")]) rows.append([InlineKeyboardButton("⬅️ Back", callback_data="admin")]) return InlineKeyboardMarkup(rows)

def plan_select_keyboard(product_id: str, prefix: str = "admplan") -> InlineKeyboardMarkup: rows = [] for pl in db.get_plans(product_id): rows.append([InlineKeyboardButton(f"{pl['plan_name']} — {money(pl['price'])}", callback_data=f"{prefix}:{product_id}:{pl['plan_name']}")]) rows.append([InlineKeyboardButton("⬅️ Back", callback_data="admin")]) return InlineKeyboardMarkup(rows)

def pending_order_keyboard(order_id: int) -> InlineKeyboardMarkup: return InlineKeyboardMarkup([ [ InlineKeyboardButton("✅ Approve", callback_data=f"ord:approve:{order_id}"), InlineKeyboardButton("❌ Reject", callback_data=f"ord:reject:{order_id}"), ] ])

def format_product_block(product_id: str) -> str: p = db.get_product(product_id) if not p: return "" lines = [f"{p['label']}", ""] for pl in db.get_plans(product_id): stock = db.stock_count(product_id, pl["plan_name"]) if stock > 0: lines.append(f"• {pl['plan_name']} — {money(pl['price'])}  |  Stock: {stock}") if len(lines) == 2: lines.append("No stock available right now.") return "\n".join(lines)

----------------------------- BOT FLOW --------------------------------

async def send_home(chat, context: ContextTypes.DEFAULT_TYPE, edit: bool = False, query=None): text = ( "Choose a product. Only plans with stock are shown.\n\n" "After payment, send the screenshot and wait for owner verification." ) if edit and query: await query.edit_message_text(text=text, reply_markup=product_keyboard()) else: await chat.send_message(text=text, reply_markup=product_keyboard())

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE): clear_state(update.effective_user.id) if update.message: await send_home(update.message, context) else: await send_home(update.effective_chat, context)

async def history(update: Update, context: ContextTypes.DEFAULT_TYPE): user = update.effective_user rows = db.get_orders_by_user(user.id) if not rows: await update.effective_message.reply_text("No purchase history yet.") return lines = ["Your purchase history:"] for r in rows[:20]: p = db.get_product(r["product_id"]) label = p["label"] if p else r["product_id"] lines.append( f"#{r['id']} | {label} | {r['plan_name']} | {money(r['price'])} | {r['status']}" ) await update.effective_message.reply_text("\n".join(lines))

async def on_callback(update: Update, context: ContextTypes.DEFAULT_TYPE): query = update.callback_query await query.answer() data = query.data or "" uid = query.from_user.id st = get_state(uid)

if data == "home":
    clear_state(uid)
    await send_home(query.message, context, edit=True, query=query)
    return

if data == "history":
    await history(update, context)
    return

if data == "admin":
    if not is_admin(uid):
        await query.edit_message_text("Owner panel is restricted.")
        return
    await query.edit_message_text("Owner panel:", reply_markup=admin_keyboard())
    return

if data.startswith("prod:"):
    _, pid = data.split(":", 1)
    p = db.get_product(pid)
    if not p:
        await query.edit_message_text("Product not found.")
        return
    text = format_product_block(pid)
    await query.edit_message_text(text=text, reply_markup=plans_keyboard(pid), parse_mode="Markdown")
    return

if data.startswith("buy:"):
    _, pid, plan_name = data.split(":", 2)
    p = db.get_product(pid)
    if not p:
        await query.edit_message_text("Product not found.")
        return
    plans = {r["plan_name"]: r["price"] for r in db.get_plans(pid)}
    if plan_name not in plans:
        await query.edit_message_text("Plan not found.")
        return
    stock = db.stock_count(pid, plan_name)
    if stock <= 0:
        await query.edit_message_text("Out of stock.")
        return
    price = plans[plan_name]
    st.clear()
    st.update({"action": "waiting_payment_screenshot", "product_id": pid, "plan_name": plan_name, "price": price})
    current_upi = db.get_setting("UPI_ID", UPI_ID)
    current_qr = db.get_setting("QR_PHOTO", QR_PHOTO)
    text = (
        f"*Payment Page*

" f"Product: {p['label']} " f"Plan: {plan_name} " f"Price: {money(price)}

" f"Pay on this UPI: {current_upi} " f"Send payment screenshot after paying. " f"Status will show as waiting for verification." ) if current_qr: await query.message.reply_photo(photo=current_qr, caption=text, reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Back", callback_data=f"prod:{pid}")]]), parse_mode="Markdown") else: await query.message.reply_text(text=text, reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Back", callback_data=f"prod:{pid}")]]), parse_mode="Markdown") return

if data == "adm:stocks" and is_admin(uid):
    lines = ["Current stock:"]
    for p in db.get_products():
        lines.append(f"\n{p['label']}")
        for pl in db.get_plans(p['id']):
            c = db.stock_count(p['id'], pl['plan_name'])
            lines.append(f"• {pl['plan_name']} — {c}")
    await query.edit_message_text("\n".join(lines), reply_markup=admin_keyboard())
    return

if data == "adm:prices" and is_admin(uid):
    await query.edit_message_text("Pick product to edit prices:", reply_markup=product_select_keyboard("admprice"))
    return

if data.startswith("admprice:") and is_admin(uid):
    _, pid = data.split(":", 1)
    st.clear()
    st.update({"action": "choose_price_plan", "product_id": pid})
    await query.edit_message_text("Pick plan to edit:", reply_markup=plan_select_keyboard(pid, "admplanprice"))
    return

if data.startswith("admplanprice:") and is_admin(uid):
    _, pid, plan_name = data.split(":", 2)
    st.clear()
    st.update({"action": "set_price_value", "product_id": pid, "plan_name": plan_name})
    await query.edit_message_text(
        f"Send new price for {plan_name} (numbers only)."
    )
    return

if data == "adm:template" and is_admin(uid):
    await query.edit_message_text("Pick product to set template:", reply_markup=product_select_keyboard("admtemplate"))
    return

if data.startswith("admtemplate:") and is_admin(uid):
    _, pid = data.split(":", 1)
    st.clear()
    st.update({"action": "set_template", "product_id": pid})
    await query.edit_message_text("Send template text. It will be delivered after approval.")
    return

if data == "adm:apk" and is_admin(uid):
    await query.edit_message_text("Pick product to set APK/link:", reply_markup=product_select_keyboard("admapk"))
    return

if data.startswith("admapk:") and is_admin(uid):
    _, pid = data.split(":", 1)
    st.clear()
    st.update({"action": "set_apk", "product_id": pid})
    await query.edit_message_text("Send APK link or download link text.")
    return

if data == "adm:addkey" and is_admin(uid):
    await query.edit_message_text("Pick product to add a single key:", reply_markup=product_select_keyboard("admsingle"))
    return

if data.startswith("admsingle:") and is_admin(uid):
    _, pid = data.split(":", 1)
    st.clear()
    st.update({"action": "pick_single_plan", "product_id": pid})
    await query.edit_message_text("Pick plan:", reply_markup=plan_select_keyboard(pid, "admsingleplan"))
    return

if data.startswith("admsingleplan:") and is_admin(uid):
    _, pid, plan_name = data.split(":", 2)
    st.clear()
    st.update({"action": "add_single_key", "product_id": pid, "plan_name": plan_name})
    await query.edit_message_text("Send one key now.")
    return

if data == "adm:bulkkeys" and is_admin(uid):
    await query.edit_message_text("Pick product for bulk keys:", reply_markup=product_select_keyboard("admbulk"))
    return

if data.startswith("admbulk:") and is_admin(uid):
    _, pid = data.split(":", 1)
    st.clear()
    st.update({"action": "pick_bulk_plan", "product_id": pid})
    await query.edit_message_text("Pick plan:", reply_markup=plan_select_keyboard(pid, "admbulkplan"))
    return

if data.startswith("admbulkplan:") and is_admin(uid):
    _, pid, plan_name = data.split(":", 2)
    st.clear()
    st.update({"action": "add_bulk_keys", "product_id": pid, "plan_name": plan_name})
    await query.edit_message_text(
        "Send multiple keys, one per line. Each line counts as 1 key. Blank lines are ignored."
    )
    return

if data == "adm:upi" and is_admin(uid):
    st.clear()
    st.update({"action": "set_upi"})
    await query.edit_message_text("Send new UPI ID.")
    return

if data == "adm:qr" and is_admin(uid):
    st.clear()
    st.update({"action": "set_qr"})
    await query.edit_message_text("Send QR image as photo or file_id/text URL.")
    return

if data == "adm:pending" and is_admin(uid):
    pending = db.get_pending_orders()
    if not pending:
        await query.edit_message_text("No pending orders.", reply_markup=admin_keyboard())
        return
    row = pending[0]
    p = db.get_product(row["product_id"])
    label = p["label"] if p else row["product_id"]
    text = (
        f"Pending order #{row['id']}\n"
        f"User: {row['user_id']} @{row['username'] or '-'}\n"
        f"Product: {label}\n"
        f"Plan: {row['plan_name']}\n"
        f"Price: {money(row['price'])}\n"
    )
    if row["screenshot_file_id"]:
        await query.message.reply_photo(photo=row["screenshot_file_id"], caption=text, reply_markup=pending_order_keyboard(row["id"]))
    else:
        await query.message.reply_text(text, reply_markup=pending_order_keyboard(row["id"]))
    return

if data.startswith("ord:") and is_admin(uid):
    _, action, sid = data.split(":", 2)
    order_id = int(sid)
    order = db.get_order(order_id)
    if not order:
        await query.edit_message_text("Order not found.")
        return
    if order["status"] != "WAITING":
        await query.edit_message_text(f"Order already processed: {order['status']}")
        return
    p = db.get_product(order["product_id"])
    label = p["label"] if p else order["product_id"]
    if action == "reject":
        db.set_order_status(order_id, "REJECTED")
        try:
            await context.bot.send_message(order["user_id"], f"Your payment for {label} / {order['plan_name']} was rejected by owner.")
        except Exception:
            pass
        await query.edit_message_text(f"Order #{order_id} rejected.")
        return
    if action == "approve":
        key_value = db.take_key(order["product_id"], order["plan_name"])
        if not key_value:
            await query.edit_message_text("No key stock left. Refill stock before approving.")
            return
        db.set_order_status(order_id, "VERIFIED", key_value=key_value)
        template = p["template"] if p else ""
        apk_link = p["apk_link"] if p else ""
        msg = [
            f"Payment verified for {label} / {order['plan_name']}.",
            "",
            f"Key: `{key_value}`",
        ]
        if template:
            msg.extend(["", f"Template:\n{template}"])
        if apk_link:
            msg.extend(["", f"APK/Link:\n{apk_link}"])
        try:
            await context.bot.send_message(order["user_id"], "\n".join(msg), parse_mode="Markdown")
        except Exception:
            pass
        await query.edit_message_text(f"Order #{order_id} approved and key delivered.")
        return

await query.answer("Unknown action", show_alert=False)

async def on_message(update: Update, context: ContextTypes.DEFAULT_TYPE): user = update.effective_user uid = user.id st = get_state(uid)

# Customer payment screenshot submission
if st.get("action") == "waiting_payment_screenshot":
    photo_id = None
    if update.message.photo:
        photo_id = update.message.photo[-1].file_id
    elif update.message.document:
        photo_id = update.message.document.file_id
    elif update.message.text:
        # allow text if user can't send photo
        photo_id = None
    else:
        await update.message.reply_text("Send payment screenshot as photo or document.")
        return

    pid = st["product_id"]
    plan_name = st["plan_name"]
    price = st["price"]
    order_id = db.create_order(uid, user.username or "", pid, plan_name, price, photo_id)
    st.clear()
    p = db.get_product(pid)
    label = p["label"] if p else pid
    await update.message.reply_text(
        f"Waiting PAYMENT verifying...\nOrder #{order_id}\nProduct: {label}\nPlan: {plan_name}\nPrice: {money(price)}"
    )
    notify_text = (
        f"New payment screenshot\n\n"
        f"Order: #{order_id}\n"
        f"User: {uid} @{user.username or '-'}\n"
        f"Product: {label}\n"
        f"Plan: {plan_name}\n"
        f"Price: {money(price)}"
    )
    try:
        if photo_id:
            await context.bot.send_photo(ADMIN_ID, photo=photo_id, caption=notify_text, reply_markup=pending_order_keyboard(order_id))
        else:
            await context.bot.send_message(ADMIN_ID, notify_text, reply_markup=pending_order_keyboard(order_id))
    except Exception as e:
        log.exception("Failed notifying admin: %s", e)
    return

# Admin workflows
if not is_admin(uid):
    return

action = st.get("action")
text = (update.message.text or "").strip() if update.message.text else ""

if action == "set_price_value":
    if not text.isdigit():
        await update.message.reply_text("Price must be numbers only.")
        return
    db.set_plan_price(st["product_id"], st["plan_name"], int(text))
    clear_state(uid)
    await update.message.reply_text("Price updated.")
    return

if action == "set_template":
    db.set_template(st["product_id"], update.message.text or "")
    clear_state(uid)
    await update.message.reply_text("Template updated.")
    return

if action == "set_apk":
    db.set_apk_link(st["product_id"], update.message.text or "")
    clear_state(uid)
    await update.message.reply_text("APK/link updated.")
    return

if action == "add_single_key":
    count = db.add_keys(st["product_id"], st["plan_name"], [update.message.text or ""])
    clear_state(uid)
    await update.message.reply_text(f"Added {count} key.")
    return

if action == "add_bulk_keys":
    raw = update.message.text or ""
    keys = [line.strip() for line in raw.splitlines() if line.strip()]
    count = db.add_keys(st["product_id"], st["plan_name"], keys)
    clear_state(uid)
    await update.message.reply_text(f"Added {count} keys.")
    return

if action == "set_upi":
    new_upi = text
    if not new_upi:
        await update.message.reply_text("UPI cannot be empty.")
        return
    db.set_setting("UPI_ID", new_upi)
    global UPI_ID
    UPI_ID = new_upi
    clear_state(uid)
    await update.message.reply_text("UPI ID updated.")
    return

if action == "set_qr":
    # accept text (file_id/url) or photo
    if update.message.photo:
        qr_file_id = update.message.photo[-1].file_id
        db.set_setting("QR_PHOTO", qr_file_id)
        global QR_PHOTO
        QR_PHOTO = qr_file_id
        clear_state(uid)
        await update.message.reply_text("QR photo updated.")
        return
    if text:
        db.set_setting("QR_PHOTO", text)
        global QR_PHOTO
        QR_PHOTO = text
        clear_state(uid)
        await update.message.reply_text("QR image/link updated.")
        return
    await update.message.reply_text("Send photo or text link/file_id.")
    return
    await update.message.reply_text("Send photo or text link/file_id.")
    return

async def admin_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE): if not is_admin(update.effective_user.id): await update.message.reply_text("Owner panel is restricted.") return await update.message.reply_text("Owner panel:", reply_markup=admin_keyboard())

async def stats_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE): if not is_admin(update.effective_user.id): return lines = ["Stock summary:"] for p in db.get_products(): total = db.total_stock(p['id']) lines.append(f"{p['label']}: {total}") await update.message.reply_text("\n".join(lines))

async def set_session_settings_job(app: Application): # Sync runtime settings from DB so owner can edit them without restart. global UPI_ID, QR_PHOTO UPI_ID = db.get_setting("UPI_ID", UPI_ID) QR_PHOTO = db.get_setting("QR_PHOTO", QR_PHOTO)

async def post_init(app: Application): await set_session_settings_job(app)

def main() -> None: app = ( ApplicationBuilder() .token(BOT_TOKEN) .post_init(post_init) .build() )

app.add_handler(CommandHandler("start", start))
app.add_handler(CommandHandler("history", history))
app.add_handler(CommandHandler("admin", admin_cmd))
app.add_handler(CommandHandler("stats", stats_cmd))
app.add_handler(CallbackQueryHandler(on_callback))
app.add_handler(MessageHandler(filters.ALL & ~filters.COMMAND, on_message))

log.info("Bot starting...")
app.run_polling(allowed_updates=Update.ALL_TYPES)

if name == "main": main()

========================= RAILWAY DEPLOY =========================

Create these files in same folder:



requirements.txt

----------------

python-telegram-bot==21.6



Procfile

--------

worker: python telegram_key_shop_bot.py



runtime.txt

-----------

python-3.11.9



.env example

------------

BOT_TOKEN=YOUR_BOT_TOKEN

ADMIN_ID=YOUR_TELEGRAM_ID

UPI_ID=mrshoaibxyz@ptaxis

QR_PHOTO=

BOT_USERNAME=PurchaseKeyBot



Railway Steps:

1. Create new GitHub repo

2. Upload all bot files

3. Push to GitHub

4. Open Railway

5. New Project -> Deploy from GitHub Repo

6. Select repository

7. Add environment variables:

BOT_TOKEN

ADMIN_ID

UPI_ID

QR_PHOTO

BOT_USERNAME

8. Deploy

9. Bot starts automatically



Recommended Railway settings:

Restart Policy: ON

Healthcheck: OFF

Auto Deploy: ON



Recommended future upgrades:

- Razorpay/PhonePe auto verify

- Auto invoice system

- Broadcast panel

- Auto backup

- Redeem codes

- Referral system

- Auto delete used screenshots

- Multiple admin support

- Statistics dashboard