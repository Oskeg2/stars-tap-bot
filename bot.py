import asyncio
import logging
import os
import sqlite3
import time
from decimal import Decimal, InvalidOperation

from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandStart
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder
from dotenv import load_dotenv

load_dotenv()
TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_IDS = {int(x) for x in os.getenv("ADMIN_IDS", "").replace(" ", "").split(",") if x}
DB_PATH = os.getenv("DB_PATH", "tapbot.db")
HOURLY_LIMIT = 1000
MIN_WITHDRAW_CENTS = 1500
BASE_REWARD_CENTS = 1
UPGRADE_BASE_COST_CENTS = 500
logging.basicConfig(level=logging.INFO)
log = logging.getLogger("stars-tap-bot")

if not TOKEN:
    raise RuntimeError("BOT_TOKEN is required. Copy .env.example to .env and set the token.")

db = sqlite3.connect(DB_PATH)
db.row_factory = sqlite3.Row
db.execute("PRAGMA journal_mode=WAL")
db.executescript("""
CREATE TABLE IF NOT EXISTS users (
 user_id INTEGER PRIMARY KEY, username TEXT, balance_cents INTEGER NOT NULL DEFAULT 0,
 reserved_cents INTEGER NOT NULL DEFAULT 0, power_level INTEGER NOT NULL DEFAULT 1,
 taps_in_hour INTEGER NOT NULL DEFAULT 0, hour_bucket INTEGER NOT NULL DEFAULT 0,
 total_taps INTEGER NOT NULL DEFAULT 0, awaiting_withdrawal INTEGER NOT NULL DEFAULT 0,
 created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS withdrawals (
 id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
 amount_cents INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'pending',
 created_at INTEGER NOT NULL, handled_at INTEGER, handled_by INTEGER
);
CREATE INDEX IF NOT EXISTS idx_withdrawals_status ON withdrawals(status);
""")
db.commit()

def money(cents: int) -> str:
    return f"{cents // 100}.{cents % 100:02d}"

def get_user(user_id: int, username: str | None = None):
    row = db.execute("SELECT * FROM users WHERE user_id=?", (user_id,)).fetchone()
    if row is None:
        db.execute("INSERT INTO users(user_id, username, created_at) VALUES(?,?,?)",
                   (user_id, username or "", int(time.time())))
        db.commit()
        row = db.execute("SELECT * FROM users WHERE user_id=?", (user_id,)).fetchone()
    elif username and username != row["username"]:
        db.execute("UPDATE users SET username=? WHERE user_id=?", (username, user_id))
        db.commit()
        row = db.execute("SELECT * FROM users WHERE user_id=?", (user_id,)).fetchone()
    return row

def main_keyboard():
    b = InlineKeyboardBuilder()
    b.button(text="👆 ТАПАТЬ", callback_data="tap")
    b.button(text="💰 Баланс", callback_data="balance")
    b.button(text="🚀 Прокачка", callback_data="upgrade")
    b.button(text="💸 Вывод", callback_data="withdraw")
    b.adjust(1, 2, 1)
    return b.as_markup()

def upgrade_cost(level: int) -> int:
    return UPGRADE_BASE_COST_CENTS * level

def profile_text(row) -> str:
    available = row["balance_cents"] - row["reserved_cents"]
    return (
        "⭐ <b>Твой профиль</b>\n\n"
        f"Доступно: <b>{money(available)} ⭐</b>\n"
        f"На выводе: {money(row['reserved_cents'])} ⭐\n"
        f"Сила тапа: <b>{row['power_level']}</b>\n"
        f"Тапов в текущем часу: {row['taps_in_hour']}/{HOURLY_LIMIT}\n"
        f"Всего тапов: {row['total_taps']}\n\n"
        "Начисления — внутренний баланс проекта, не официальный баланс Telegram Stars."
    )

async def start(message: Message):
    get_user(message.from_user.id, message.from_user.username)
    await message.answer(
        "✨ <b>Stars Tap</b>\n\n"
        "Тапай, копи внутренние ⭐ и прокачивай силу тапа!\n"
        "• Базовая награда: 0.01 ⭐ за тап\n"
        f"• Лимит: {HOURLY_LIMIT:,} тапов в час, обновляется в начале каждого часа UTC\n"
        "• Минимальная заявка на вывод: 15 ⭐\n\n"
        "Вывод оформляется заявкой и проверяется администратором.",
        reply_markup=main_keyboard()
    )

async def tap(callback: CallbackQuery):
    uid = callback.from_user.id
    user = get_user(uid, callback.from_user.username)
    bucket = int(time.time()) // 3600
    if user["hour_bucket"] != bucket:
        db.execute("UPDATE users SET hour_bucket=?, taps_in_hour=0 WHERE user_id=?", (bucket, uid))
        user = db.execute("SELECT * FROM users WHERE user_id=?", (uid,)).fetchone()
    if user["taps_in_hour"] >= HOURLY_LIMIT:
        await callback.answer("⏳ Лимит 1 000 тапов на этот час исчерпан.", show_alert=True)
        return
    reward = BASE_REWARD_CENTS * user["power_level"]
    db.execute("""UPDATE users SET taps_in_hour=taps_in_hour+1, total_taps=total_taps+1,
                  balance_cents=balance_cents+? WHERE user_id=?""", (reward, uid))
    db.commit()
    user = db.execute("SELECT * FROM users WHERE user_id=?", (uid,)).fetchone()
    await callback.answer(f"+{money(reward)} ⭐")
    try:
        await callback.message.edit_text(
            f"👆 <b>Тап!</b> +{money(reward)} ⭐\n"
            f"Баланс: <b>{money(user['balance_cents'] - user['reserved_cents'])} ⭐</b>\n"
            f"Тапов в этом часу: {user['taps_in_hour']}/{HOURLY_LIMIT}",
            reply_markup=main_keyboard()
        )
    except Exception:
        pass

async def balance(callback: CallbackQuery):
    row = get_user(callback.from_user.id, callback.from_user.username)
    await callback.answer()
    await callback.message.answer(profile_text(row), reply_markup=main_keyboard())

async def upgrade(callback: CallbackQuery):
    row = get_user(callback.from_user.id, callback.from_user.username)
    cost = upgrade_cost(row["power_level"])
    available = row["balance_cents"] - row["reserved_cents"]
    b = InlineKeyboardBuilder()
    b.button(text=f"⬆️ Улучшить за {money(cost)} ⭐", callback_data="buy_upgrade")
    b.button(text="⬅️ Назад", callback_data="home")
    b.adjust(1)
    await callback.answer()
    await callback.message.answer(
        "🚀 <b>Прокачка силы тапа</b>\n"
        f"Текущий уровень: <b>{row['power_level']}</b>\n"
        f"Награда за тап: <b>{money(BASE_REWARD_CENTS * row['power_level'])} ⭐</b>\n"
        f"Следующий уровень: <b>{row['power_level'] + 1}</b>\n"
        f"Цена улучшения: <b>{money(cost)} ⭐</b>\n"
        f"Доступно: {money(available)} ⭐",
        reply_markup=b.as_markup()
    )

async def buy_upgrade(callback: CallbackQuery):
    uid = callback.from_user.id
    row = get_user(uid, callback.from_user.username)
    cost = upgrade_cost(row["power_level"])
    available = row["balance_cents"] - row["reserved_cents"]
    if available < cost:
        await callback.answer(f"Не хватает {money(cost - available)} ⭐", show_alert=True)
        return
    db.execute("UPDATE users SET balance_cents=balance_cents-?, power_level=power_level+1 WHERE user_id=?",
               (cost, uid))
    db.commit()
    row = db.execute("SELECT * FROM users WHERE user_id=?", (uid,)).fetchone()
    await callback.answer("Уровень повышен! 🚀", show_alert=True)
    await callback.message.answer(profile_text(row), reply_markup=main_keyboard())

async def withdraw(callback: CallbackQuery):
    row = get_user(callback.from_user.id, callback.from_user.username)
    db.execute("UPDATE users SET awaiting_withdrawal=1 WHERE user_id=?", (callback.from_user.id,))
    db.commit()
    available = row["balance_cents"] - row["reserved_cents"]
    await callback.answer()
    await callback.message.answer(
        "💸 <b>Заявка на вывод</b>\n"
        f"Доступно: <b>{money(available)} ⭐</b>\n"
        f"Минимум: <b>{money(MIN_WITHDRAW_CENTS)} ⭐</b>\n\n"
        "Отправь сумму числом, например <code>15</code> или <code>18.50</code>. "
        "Для отмены напиши /cancel."
    )

async def cancel(message: Message):
    db.execute("UPDATE users SET awaiting_withdrawal=0 WHERE user_id=?", (message.from_user.id,))
    db.commit()
    await message.answer("Действие отменено. Нажми /start, чтобы открыть меню.")

async def amount_message(message: Message, bot: Bot):
    row = get_user(message.from_user.id, message.from_user.username)
    if not row["awaiting_withdrawal"]:
        return
    raw = (message.text or "").strip().replace(",", ".")
    try:
        amount = Decimal(raw)
        cents_decimal = amount * 100
        if not amount.is_finite() or cents_decimal != cents_decimal.to_integral_value():
            raise InvalidOperation
        cents = int(cents_decimal)
    except (InvalidOperation, ValueError):
        await message.answer("Введи сумму числом, например 15 или 18.50. Для отмены — /cancel.")
        return
    if cents < MIN_WITHDRAW_CENTS:
        await message.answer("Минимальная сумма вывода — 15 ⭐.")
        return
    row = get_user(message.from_user.id, message.from_user.username)
    available = row["balance_cents"] - row["reserved_cents"]
    if cents > available:
        await message.answer(f"Недостаточно средств. Доступно: {money(available)} ⭐.")
        return
    now = int(time.time())
    cur = db.execute("INSERT INTO withdrawals(user_id, amount_cents, created_at) VALUES(?,?,?)",
                     (message.from_user.id, cents, now))
    request_id = cur.lastrowid
    db.execute("UPDATE users SET reserved_cents=reserved_cents+?, awaiting_withdrawal=0 WHERE user_id=?",
               (cents, message.from_user.id))
    db.commit()
    await message.answer(
        f"✅ Заявка #{request_id} на <b>{money(cents)} ⭐</b> создана. "
        "Сумма зарезервирована до решения администратора."
    )
    if ADMIN_IDS:
        uname = f"@{message.from_user.username}" if message.from_user.username else "нет username"
        kb = InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="✅ Одобрить", callback_data=f"wd:approve:{request_id}"),
            InlineKeyboardButton(text="❌ Отклонить", callback_data=f"wd:reject:{request_id}")
        ]])
        for admin_id in ADMIN_IDS:
            try:
                await bot.send_message(admin_id,
                    f"💸 <b>Новая заявка #{request_id}</b>\n"
                    f"Пользователь: {message.from_user.full_name} ({uname})\n"
                    f"ID: <code>{message.from_user.id}</code>\n"
                    f"Сумма: <b>{money(cents)} ⭐</b>",
                    reply_markup=kb)
            except Exception:
                log.exception("Could not notify admin %s", admin_id)

async def handle_withdrawal(callback: CallbackQuery):
    if callback.from_user.id not in ADMIN_IDS:
        await callback.answer("Нет доступа.", show_alert=True)
        return
    _, action, req_s = callback.data.split(":")
    req_id = int(req_s)
    req = db.execute("SELECT * FROM withdrawals WHERE id=?", (req_id,)).fetchone()
    if not req or req["status"] != "pending":
        await callback.answer("Заявка уже обработана или не найдена.", show_alert=True)
        return
    now = int(time.time())
    if action == "approve":
        db.execute("UPDATE users SET balance_cents=balance_cents-?, reserved_cents=reserved_cents-? WHERE user_id=?",
                   (req["amount_cents"], req["amount_cents"], req["user_id"]))
        status = "approved"
        note = "Одобрена. Фактическую отправку Stars администратор выполняет отдельно."
        user_msg = f"✅ Заявка #{req_id} одобрена. Администратор должен выполнить перевод отдельно."
    else:
        db.execute("UPDATE users SET reserved_cents=reserved_cents-? WHERE user_id=?",
                   (req["amount_cents"], req["user_id"]))
        status = "rejected"
        note = "Отклонена, резерв возвращён в доступный баланс."
        user_msg = f"❌ Заявка #{req_id} отклонена. Сумма возвращена на баланс."
    db.execute("UPDATE withdrawals SET status=?, handled_at=?, handled_by=? WHERE id=?",
               (status, now, callback.from_user.id, req_id))
    db.commit()
    await callback.answer("Готово.")
    await callback.message.edit_text(callback.message.text + f"\n\n<b>{note}</b>")
    try:
        await callback.bot.send_message(req["user_id"], user_msg)
    except Exception:
        log.exception("Could not notify user")

async def requests(message: Message):
    if message.from_user.id not in ADMIN_IDS:
        return
    rows = db.execute("SELECT * FROM withdrawals WHERE status='pending' ORDER BY created_at").fetchall()
    if not rows:
        await message.answer("Ожидающих заявок нет.")
        return
    for req in rows:
        await message.answer(
            f"Заявка #{req['id']} — {money(req['amount_cents'])} ⭐\n"
            f"Пользователь ID: {req['user_id']}\nСтатус: {req['status']}"
        )

async def home(callback: CallbackQuery):
    await callback.answer()
    await callback.message.answer("Главное меню:", reply_markup=main_keyboard())

async def main():
    bot = Bot(TOKEN)
    dp = Dispatcher()
    dp.message.register(start, CommandStart())
    dp.message.register(cancel, Command("cancel"))
    dp.message.register(requests, Command("requests"))
    dp.message.register(amount_message, F.text)
    dp.callback_query.register(tap, F.data == "tap")
    dp.callback_query.register(balance, F.data == "balance")
    dp.callback_query.register(upgrade, F.data == "upgrade")
    dp.callback_query.register(buy_upgrade, F.data == "buy_upgrade")
    dp.callback_query.register(withdraw, F.data == "withdraw")
    dp.callback_query.register(handle_withdrawal, F.data.startswith("wd:"))
    dp.callback_query.register(home, F.data == "home")
    log.info("Stars Tap bot started")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
