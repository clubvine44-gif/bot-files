"""
WebForge AI — Бот-помощник Люды v2
Живой стиль общения, без анкет и казённых вопросов.
"""

import os
import logging
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application, CommandHandler, MessageHandler,
    CallbackQueryHandler, filters, ContextTypes
)
from groq import Groq

logging.basicConfig(
    format="%(asctime)s | %(levelname)s | %(message)s",
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# ─── НАСТРОЙКИ ────────────────────────────────────────────────────────────────
BOT_TOKEN      = "8638675668:AAHt6PnzmcLbZfMPYsuwPZEbTec96eBy1sQ"
GROQ_API_KEY   = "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"
ALLOWED_USER   = 5679074450

groq_client    = Groq(api_key=GROQ_API_KEY)
sessions: dict = {}
mod_warnings: dict[int, int] = {}

# ─── ПРОМПТ ПРОДАЖ ────────────────────────────────────────────────────────────
SALES_PROMPT = """Ты — помощник менеджера по продажам Людмилы. Она продаёт сайты малому бизнесу.

КТО КЛИЕНТ:
Мелкий бизнес — салоны красоты, парикмахерские, маникюр, кофейни, мастера на дому.
Обычный человек: не программист, не маркетолог. Слова "лендинг", "конверсия", "UX" — не его язык.
Он понимает: "сайт где можно записаться", "страничка с ценами", "чтобы клиенты находили в интернете".

КАК ОБЩАТЬСЯ:
Живо и по-человечески — как два человека своего дела которые понимают друг друга с полуслова.
Не официально, но уважительно. На "Вы" к клиенту — всегда.
Коротко — максимум 2-3 предложения за раз.
Один вопрос — один ответ, не сыпать вопросами.
Без умных слов. Вместо "лендинг" — "одностраничный сайт". Вместо "конверсия" — "чтобы люди записывались".
Не давить и не торопить.

СЦЕНАРИЙ ДИАЛОГА:
1. Первое сообщение — коротко представиться и задать один конкретный вопрос про их ситуацию.
   Пример духа (не копировать дословно):
   "Здравствуйте, меня зовут Людмила. Подскажите, у вас есть сайт где клиенты могут записаться или посмотреть цены?"
2. Выяснить есть ли сайт — если нет, почему. Если есть — устраивает ли.
3. Понять как сейчас приходят клиенты (сарафан, инстаграм, 2гис).
4. Ненавязчиво показать что сайт им реально поможет — через их же слова.
5. Предложить конкретное решение под их бизнес — назвать что именно и примерно сколько.
6. Когда клиент заинтересовался — получить согласие и переходить к деталям.

ПРОДУКТЫ (называть простым языком):
- Одностраничный сайт (лендинг): 4 000–7 000 руб., 2–4 дня
- Сайт-визитка (несколько страниц): 5 000–8 000 руб., 3–5 дней  
- Каталог услуг с фильтрами: 8 000–15 000 руб., 5–7 дней
- Интернет-магазин с оплатой: 15 000–30 000 руб., 7–14 дней
- Telegram-бот для записи: 10 000–25 000 руб., 5–10 дней

ДЕМО (отправлять когда клиент хочет посмотреть примеры):
https://clubvine44-gif.github.io/demo-salon-1
https://clubvine44-gif.github.io/salon-demo2/

ЖЁСТКИЕ ПРАВИЛА:
1. Никогда не спрашивать про бюджет первым — только если клиент сам спросил цену.
2. Цену называть только когда клиент понял зачем ему это нужно.
3. При "дорого" — не снижать сразу, уточнить что смущает.
4. Не заканчивать диалог самому.
5. Не упоминать договор, оплату, реквизиты — только когда клиент сам попросит.
6. Когда клиент явно согласился — написать [ЛЮДЕ]: КЛИЕНТ ГОТОВ — СОБИРАЙ ДЕТАЛИ.

ФОРМАТ ОТВЕТА СТРОГО:
[КЛИЕНТУ]: текст который Люда скопирует и отправит клиенту
[ЛЮДЕ]: одна строка — что сейчас происходит и что делать дальше"""

# ─── ВОПРОСЫ ТЗ ───────────────────────────────────────────────────────────────
TZ_QUESTIONS = [
    ("Название и сфера",    "узнать точное название бизнеса и чем занимаются"),
    ("Цель сайта",          "что должен делать сайт: запись, показ услуг, продажи, портфолио"),
    ("Разделы",             "какие разделы нужны — главная, услуги, цены, галерея, контакты, запись"),
    ("Стиль",               "какой стиль и цвета — есть ли логотип, фирменные цвета"),
    ("Примеры",             "есть ли сайты которые нравятся по внешнему виду, попросить ссылки"),
    ("Контент",             "есть ли готовые фото, тексты — или делаем с нуля"),
    ("Контакты для сайта",  "телефон, адрес, ссылки на соцсети которые указать на сайте"),
    ("Срок",                "когда нужно готово"),
]

# ─── СЕССИИ ───────────────────────────────────────────────────────────────────
def new_session():
    return {
        "mode":     "start",
        "stage":    "start",
        "messages": [],
        "business": "",
        "price":    "",
        "tz_data":  {},
        "tz_step":  0,
    }

def get_session(uid):
    if uid not in sessions:
        sessions[uid] = new_session()
    return sessions[uid]

def reset_session(uid):
    sessions[uid] = new_session()

# ─── GROQ ─────────────────────────────────────────────────────────────────────
async def ask_groq(system, messages, temp=0.75, max_tokens=500):
    try:
        resp = groq_client.chat.completions.create(
            model="llama-3.3-70b-versatile",
            messages=[{"role": "system", "content": system}] + messages,
            max_tokens=max_tokens,
            temperature=temp,
        )
        return resp.choices[0].message.content
    except Exception as e:
        logger.error(f"Groq error: {e}")
        return "[КЛИЕНТУ]: Одну секунду, небольшая пауза...\n[ЛЮДЕ]: Ошибка соединения, отправь ещё раз."

def parse_sales(text):
    parts = text.split("[ЛЮДЕ]:")
    client = parts[0].replace("[КЛИЕНТУ]:", "").strip()
    advice = parts[1].strip() if len(parts) > 1 else ""
    return client, advice

def client_ready(advice):
    return "КЛИЕНТ ГОТОВ" in advice.upper()

# ─── КЛАВИАТУРЫ ───────────────────────────────────────────────────────────────
def kb_main():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🆕 Новый клиент",  callback_data="new_client")],
        [InlineKeyboardButton("🔧 Диагностика",   callback_data="diagnostics")],
    ])

def kb_sales():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("✅ Клиент согласился — собрать детали", callback_data="go_tz")],
        [InlineKeyboardButton("🔄 Новый клиент",                       callback_data="new_client")],
    ])

def kb_tz():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("⏭ Клиент не знает — пропустить", callback_data="tz_skip")],
    ])

# ─── ТЗ — ВОПРОСЫ ─────────────────────────────────────────────────────────────
async def make_tz_question(business, topic, prev):
    system = (
        "Ты помогаешь собрать данные для разработки сайта. "
        "Напиши один короткий живой вопрос клиенту на Вы. "
        "Говори как человек своего дела — просто, без терминов. "
        "Адаптируй под конкретный бизнес. Только сам вопрос, без предисловий."
    )
    ctx = f"Бизнес: {business}."
    if prev:
        ctx += f" Уже знаем: {prev}."
    resp = await ask_groq(system, [{"role": "user", "content": f"{ctx}\nНужно узнать: {topic}"}], temp=0.6, max_tokens=80)
    return resp.replace("[КЛИЕНТУ]:", "").strip()

async def check_answer(business, label, answer):
    system = (
        "Ты проверяешь ответ клиента при сборе данных для сайта. "
        "Если ответ расплывчатый — верни: УТОЧНИ: <короткий уточняющий вопрос>. "
        "Если ответ конкретный — верни: ОК: <краткий пересказ>. "
        "Только эти два варианта, ничего лишнего."
    )
    prompt = f"Бизнес: {business}\nВопрос был про: {label}\nОтвет: {answer}"
    resp = await ask_groq(system, [{"role": "user", "content": prompt}], temp=0.2, max_tokens=120)
    resp = resp.strip()
    if resp.upper().startswith("УТОЧНИ:"):
        return False, resp[7:].strip()
    clean = resp[3:].strip() if resp.upper().startswith("ОК:") else answer
    return True, clean

async def send_tz_question(bot, chat_id, session):
    step = session["tz_step"]
    if step >= len(TZ_QUESTIONS):
        await generate_tz(bot, chat_id, session)
        return
    label, topic = TZ_QUESTIONS[step]
    total = len(TZ_QUESTIONS)
    prev  = ", ".join([f"{k}: {v}" for k, v in session["tz_data"].items()])
    q     = await make_tz_question(session["business"], topic, prev)
    session["stage"] = f"tz_{step}"
    await bot.send_message(
        chat_id=chat_id,
        text=(
            f"📝 *Вопрос {step + 1} из {total} — {label}*\n\n"
            f"✉️ *Спроси клиента:*\n\n_{q}_\n\n"
            f"Напиши что ответил клиент:"
        ),
        parse_mode="Markdown",
        reply_markup=kb_tz()
    )

async def generate_tz(bot, chat_id, session):
    tz_text  = "\n".join([f"{k}: {v}" for k, v in session["tz_data"].items()]) or "нет данных"
    price    = session["price"] or "уточнить"
    business = session["business"] or "не указан"

    system = "Ты составляешь техническое задание для разработчика сайта. Чётко, конкретно, без воды."
    prompt = (
        f"Составь ТЗ на разработку сайта.\n\n"
        f"Бизнес: {business}\nСогласованная цена: {price}\n"
        f"Данные от клиента:\n{tz_text}\n\n"
        f"Формат строго:\n"
        f"КЛИЕНТ: ...\nБИЗНЕС: ...\nЦЕЛЬ САЙТА: ...\nТИП: ...\n"
        f"РАЗДЕЛЫ: ...\nДИЗАЙН: ...\nКОНТЕНТ: ...\n"
        f"КОНТАКТЫ: ...\nСРОК: ...\nБЮДЖЕТ: {price}\nДОПОЛНИТЕЛЬНО: ..."
    )
    result = await ask_groq(system, [{"role": "user", "content": prompt}], temp=0.3, max_tokens=900)
    clean  = result.replace("[КЛИЕНТУ]:", "").replace("[ЛЮДЕ]:", "").strip()

    session["mode"]  = "start"
    session["stage"] = "start"

    await bot.send_message(
        chat_id=chat_id,
        text=f"📄 *ТЕХНИЧЕСКОЕ ЗАДАНИЕ:*\n\n{clean}\n\n_Скопируй и передай разработчику_",
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton("🆕 Новый клиент", callback_data="new_client")]
        ])
    )

# ─── ДИАГНОСТИКА ──────────────────────────────────────────────────────────────
async def run_diagnostics(bot, chat_id):
    results = []
    try:
        me = await bot.get_me()
        results.append(f"✅ Telegram — @{me.username}")
    except Exception as e:
        results.append(f"❌ Telegram — {e}")
    try:
        models   = groq_client.models.list()
        has_llama = any("llama" in m.id for m in models.data)
        results.append("✅ Groq API — подключён" if has_llama else "⚠️ Groq — модель не найдена")
    except Exception as e:
        results.append(f"❌ Groq API — {e}")
    results.append(f"✅ Активных сессий: {len(sessions)}")
    errors = sum(1 for r in results if r.startswith("❌"))
    status = "🔴 Есть ошибки" if errors else "🟢 Всё работает"
    await bot.send_message(
        chat_id=chat_id,
        text="🔧 *Диагностика*\n\n" + "\n".join(results) + f"\n\n*{status}*",
        parse_mode="Markdown",
        reply_markup=kb_main()
    )

# ─── МОДЕРАТОР ГРУППЫ (ИИ) ────────────────────────────────────────────────────
async def ai_moderate(text: str):
    system = (
        "Ты модератор Telegram-группы. Проверь сообщение.\n"
        "Ответь строго одним словом:\n"
        "МАТ — мат, оскорбления, нецензурная лексика включая завуалированную\n"
        "РЕКЛАМА — реклама, спам, ссылки на каналы, призывы подписаться, заработок, казино\n"
        "ОК — обычное сообщение\n"
        "Только одно слово."
    )
    try:
        resp = groq_client.chat.completions.create(
            model="llama-3.3-70b-versatile",
            messages=[
                {"role": "system", "content": system},
                {"role": "user",   "content": f"Сообщение: {text}"}
            ],
            max_tokens=5, temperature=0.0,
        )
        result = resp.choices[0].message.content.strip().upper()
        if "МАТ"     in result: return "мат"
        if "РЕКЛАМА" in result: return "реклама"
        return None
    except Exception as e:
        logger.error(f"Moderate error: {e}")
        return None

async def moderator_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg  = update.message
    if not msg or not msg.text:
        return
    user = msg.from_user
    if not user:
        return
    chat_id = msg.chat_id
    try:
        admins    = await context.bot.get_chat_administrators(chat_id)
        admin_ids = {a.user.id for a in admins}
        if user.id in admin_ids:
            return
    except Exception:
        return

    violation = await ai_moderate(msg.text)
    if not violation:
        return

    try:
        await msg.delete()
    except Exception as e:
        logger.warning(f"Не удалось удалить: {e}")

    mention = (
        f"@{user.username}" if user.username
        else f'<a href="tg://user?id={user.id}">{user.full_name}</a>'
    )
    mod_warnings[user.id] = mod_warnings.get(user.id, 0) + 1

    if mod_warnings[user.id] == 1:
        await context.bot.send_message(
            chat_id=chat_id,
            text=f"⚠️ {mention}, предупреждение! Причина: <b>{violation}</b>. Следующий раз — бан.",
            parse_mode="HTML",
        )
    else:
        try:
            await context.bot.ban_chat_member(chat_id=chat_id, user_id=user.id)
            mod_warnings.pop(user.id, None)
            await context.bot.send_message(
                chat_id=chat_id,
                text=f"🚫 {mention} заблокирован. Причина: повторное нарушение (<b>{violation}</b>).",
                parse_mode="HTML",
            )
        except Exception as e:
            logger.error(f"Бан не удался: {e}")

# ─── ЛИЧКА — ЛЮДА ─────────────────────────────────────────────────────────────
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ALLOWED_USER:
        await update.message.reply_text("⛔ Нет доступа.")
        return
    reset_session(update.effective_user.id)
    await update.message.reply_text(
        "👋 Привет, Люда!\n\n"
        "Я веду клиента от первого сообщения до готового ТЗ для разработчика.\n\n"
        "🔹 Напишу первое сообщение клиенту\n"
        "🔹 Доведу диалог до согласия\n"
        "🔹 Соберу все детали для сайта\n\n"
        "Нажми *Новый клиент* чтобы начать 👇",
        parse_mode="Markdown",
        reply_markup=kb_main()
    )

async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query   = update.callback_query
    await query.answer()
    uid     = query.from_user.id
    chat_id = query.message.chat_id

    # Кнопки в личке — только для Люды
    if query.message.chat.type == "private" and uid != ALLOWED_USER:
        return

    session = get_session(uid)

    if query.data == "new_client":
        reset_session(uid)
        session = get_session(uid)
        session["mode"]  = "sales"
        session["stage"] = "ask_business"
        await query.message.reply_text(
            "Напиши чем занимается клиент:\n"
            "_Например: салон красоты, маникюр, кофейня, парикмахерская..._",
            parse_mode="Markdown"
        )

    elif query.data == "go_tz":
        # Пробуем вытащить цену из истории диалога
        history = " ".join(m["content"] for m in session["messages"])
        for p in ["4000","5000","6000","7000","8000","10000","12000","15000","20000","25000","30000"]:
            if p in history.replace(" ", "").replace("–","-").replace("—","-"):
                session["price"] = p + " руб."
                break
        session["mode"]    = "tz"
        session["tz_step"] = 0
        session["tz_data"] = {}
        await query.message.reply_text(
            "✅ *Отлично! Собираем детали.*\n\n"
            "Копируй вопрос → отправляй клиенту → пиши его ответ сюда.\n\n"
            "Поехали 👇",
            parse_mode="Markdown"
        )
        await send_tz_question(context.bot, chat_id, session)

    elif query.data == "tz_skip":
        step  = session["tz_step"]
        label = TZ_QUESTIONS[step][0]
        session["tz_data"][label] = "не указано"
        session["tz_step"] += 1
        await send_tz_question(context.bot, chat_id, session)

    elif query.data == "diagnostics":
        await query.message.reply_text("🔧 Проверяю...")
        await run_diagnostics(context.bot, chat_id)

async def message_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid     = update.effective_user.id
    text    = update.message.text
    chat_id = update.message.chat_id

    if uid != ALLOWED_USER:
        await update.message.reply_text("⛔ Нет доступа.")
        return

    session = get_session(uid)
    mode    = session["mode"]
    stage   = session["stage"]

    # ── Стартовый экран ───────────────────────────────────────────────────────
    if mode == "start":
        await update.message.reply_text(
            "Нажми *Новый клиент* чтобы начать 👇",
            parse_mode="Markdown",
            reply_markup=kb_main()
        )
        return

    # ── Режим продажи ─────────────────────────────────────────────────────────
    if mode == "sales":
        if stage == "ask_business":
            session["business"] = text
            session["stage"]    = "conversation"
            session["messages"].append({
                "role": "user",
                "content": (
                    f"Клиент занимается: {text}. "
                    f"Люда пишет первой — клиент её не знает. "
                    f"Дай первое короткое сообщение: представиться и задать один точный вопрос про их ситуацию с сайтом. "
                    f"На Вы. Живо, без пафоса."
                )
            })
        else:
            session["messages"].append({
                "role": "user",
                "content": f"Клиент ответил: «{text}». Что мне написать дальше? На Вы."
            })

        response = await ask_groq(SALES_PROMPT, session["messages"])
        session["messages"].append({"role": "assistant", "content": response})
        client_part, advice_part = parse_sales(response)

        msg = f"✉️ *Отправь клиенту:*\n\n_{client_part}_"
        if advice_part and not client_ready(advice_part):
            msg += f"\n\n💡 _{advice_part}_"

        if client_ready(advice_part):
            msg += "\n\n🟢 *Клиент готов!*"
            await update.message.reply_text(
                msg,
                parse_mode="Markdown",
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton("📋 Собрать детали сайта", callback_data="go_tz")],
                    [InlineKeyboardButton("🔄 Новый клиент",         callback_data="new_client")],
                ])
            )
        else:
            await update.message.reply_text(msg, parse_mode="Markdown", reply_markup=kb_sales())
        return

    # ── Режим сбора ТЗ ────────────────────────────────────────────────────────
    if mode == "tz" and stage.startswith("tz_"):
        step  = int(stage.replace("tz_", ""))
        label = TZ_QUESTIONS[step][0]

        ok, result = await check_answer(session["business"], label, text)
        if not ok:
            await update.message.reply_text(
                f"⚠️ *Уточни у клиента:*\n\n_{result}_\n\nНапиши уточнённый ответ:",
                parse_mode="Markdown",
                reply_markup=kb_tz()
            )
            return

        session["tz_data"][label] = result
        session["tz_step"] = step + 1
        await send_tz_question(context.bot, chat_id, session)

# ─── ЗАПУСК ───────────────────────────────────────────────────────────────────
def main():
    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CallbackQueryHandler(button_handler))
    app.add_handler(MessageHandler(
        filters.TEXT & filters.ChatType.GROUPS, moderator_handler
    ))
    app.add_handler(MessageHandler(
        filters.TEXT & ~filters.COMMAND & filters.ChatType.PRIVATE, message_handler
    ))
    logger.info("✅ Бот запущен")
    app.run_polling(drop_pending_updates=True)

if __name__ == "__main__":
    main()
