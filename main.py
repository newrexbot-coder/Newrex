import asyncio
import html
import json
import logging
import os
import secrets
from urllib.parse import quote

from aiohttp import web
from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.types import CallbackQuery, ChatJoinRequest, InlineKeyboardButton, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder

import db
from questions import POINTS_PER_QUESTION, QUESTIONS, level_for

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("newrex")

BOT_TOKEN = os.environ["BOT_TOKEN"]
DATABASE_URL = os.environ["DATABASE_URL"]
OWNER_ID = int(os.getenv("OWNER_ID", "5839110691"))
MAIN_CHANNEL_LINK = os.getenv("MAIN_CHANNEL_LINK", "https://t.me/+t-71WGeVKpw0NmYy")
PORT = int(os.getenv("PORT", "10000"))
N = len(QUESTIONS)

BOT_USERNAME = "Newrex_friend_bot"  # ishga tushganda get_me() bilan yangilanadi


def norm_chat_id(value) -> int:
    """5749359914 -> -1005749359914 (kanal ID'si -100 bilan boshlanadi)."""
    v = int(value)
    if v > 0:
        v = int(f"-100{v}")
    return v


MAIN_CHANNEL_ID = norm_chat_id(os.getenv("MAIN_CHANNEL_ID", "5749359914"))

router = Router()
router.message.filter(F.chat.type == "private")


def esc(s) -> str:
    return html.escape(str(s or ""))


async def is_admin(uid: int) -> bool:
    return uid == OWNER_ID or await db.is_admin_db(uid)


# ====================== Majburiy kanal ======================
async def missing_channels(bot: Bot, user_id: int):
    missing = []
    for ch in await db.channels():
        if await db.has_join_request(ch["chat_id"], user_id):
            continue  # zayafka tashlagan
        try:
            m = await bot.get_chat_member(ch["chat_id"], user_id)
            ok = m.status in ("member", "administrator", "creator") or (
                m.status == "restricted" and getattr(m, "is_member", False)
            )
        except Exception as e:
            log.warning("get_chat_member xato (%s): %s", ch["chat_id"], e)
            ok = not ch["is_main"]  # asosiy kanalda xato bo'lsa — o'tkazmaymiz
        if not ok:
            missing.append(ch)
    return missing


async def gate(bot: Bot, user_id: int, chat_id: int, payload: str = "-") -> bool:
    """True qaytarsa — foydalanuvchi o'tmagan, xabar yuborilgan."""
    missing = await missing_channels(bot, user_id)
    if not missing:
        return False
    kb = InlineKeyboardBuilder()
    for ch in missing:
        kb.row(InlineKeyboardButton(text="📢 Kanalga qo‘shilish", url=ch["link"]))
    kb.row(InlineKeyboardButton(text="✅ Tekshirish", callback_data=f"chk:{payload}"))
    await bot.send_message(
        chat_id,
        "👋 Botdan foydalanish uchun avval kanalga qo‘shiling (yoki so‘rov yuboring), "
        "keyin <b>Tekshirish</b> tugmasini bosing.",
        reply_markup=kb.as_markup(),
    )
    return True


@router.chat_join_request()
async def on_join_request(req: ChatJoinRequest):
    await db.add_join_request(req.chat.id, req.from_user.id)


@router.callback_query(F.data.startswith("chk:"))
async def on_check(cb: CallbackQuery, bot: Bot):
    payload = cb.data.split(":", 1)[1]
    if await missing_channels(bot, cb.from_user.id):
        await cb.answer("Hali qo‘shilmadingiz ❌", show_alert=True)
        return
    await cb.answer("✅ Rahmat!")
    try:
        await cb.message.delete()
    except Exception:
        pass
    await route(bot, cb.from_user, cb.message.chat.id, None if payload == "-" else payload)


# ====================== /start va menyu ======================
def link_for(code: str) -> str:
    return f"https://t.me/{BOT_USERNAME}?start=t_{code}"


async def send_menu(bot: Bot, user, chat_id: int):
    test = await db.get_test_by_owner(user.id)
    kb = InlineKeyboardBuilder()
    if test:
        kb.row(InlineKeyboardButton(text="🔗 Mening havolam", callback_data="mylink"))
        kb.row(InlineKeyboardButton(text="📊 Natijalar", callback_data="results"))
        kb.row(InlineKeyboardButton(text="♻️ Testni qayta yaratish", callback_data="recreate"))
    else:
        kb.row(InlineKeyboardButton(text="📝 Test yaratish", callback_data="create"))
    await bot.send_message(
        chat_id,
        "👥 <b>Newrex — Do‘stlik testi</b>\n\n"
        "20 ta savolga o‘zingiz haqingizda javob bering, havolani do‘stingizga yuboring — "
        "u sizni qanchalik bilishini ko‘ring!",
        reply_markup=kb.as_markup(),
    )


async def route(bot: Bot, user, chat_id: int, payload: str | None):
    if payload and payload.startswith("t_"):
        await start_take(bot, user, chat_id, payload[2:])
    else:
        await send_menu(bot, user, chat_id)


@router.message(CommandStart())
async def cmd_start(message: Message, command: CommandObject, bot: Bot):
    user = message.from_user
    await db.add_user(user.id, user.full_name)
    payload = command.args
    if await gate(bot, user.id, message.chat.id, payload or "-"):
        return
    await route(bot, user, message.chat.id, payload)


# ====================== Savollar ======================
def q_text(kind: str, idx: int, owner_name: str = "") -> str:
    q, _ = QUESTIONS[idx]
    head = f"📝 <b>Savol {idx + 1}/{N}</b>\n"
    if kind == "take":
        head += f"👤 <i>{esc(owner_name)} qanday javob bergan deb o‘ylaysiz?</i>\n"
    else:
        head += "<i>O‘zingiz haqingizda javob bering</i>\n"
    return f"{head}\n<b>{esc(q)}</b>"


def q_kb(idx: int):
    kb = InlineKeyboardBuilder()
    for i, opt in enumerate(QUESTIONS[idx][1]):
        kb.row(InlineKeyboardButton(text=opt, callback_data=f"a:{idx}:{i}"))
    return kb.as_markup()


async def start_create(bot: Bot, user, chat_id: int):
    await db.set_session(user.id, "create", "", 0, [])
    await bot.send_message(chat_id, q_text("create", 0), reply_markup=q_kb(0))


@router.callback_query(F.data == "create")
async def on_create(cb: CallbackQuery, bot: Bot):
    await cb.answer()
    if await gate(bot, cb.from_user.id, cb.message.chat.id):
        return
    if await db.get_test_by_owner(cb.from_user.id):
        await send_menu(bot, cb.from_user, cb.message.chat.id)
        return
    await start_create(bot, cb.from_user, cb.message.chat.id)


@router.callback_query(F.data == "recreate")
async def on_recreate(cb: CallbackQuery):
    await cb.answer()
    kb = InlineKeyboardBuilder()
    kb.row(InlineKeyboardButton(text="✅ Ha, qayta yarataman", callback_data="recreate_yes"))
    kb.row(InlineKeyboardButton(text="❌ Bekor qilish", callback_data="cancel"))
    await cb.message.answer(
        "⚠️ Testni qayta yaratsangiz, <b>eski natijalar o‘chadi</b> (havola o‘sha-o‘sha qoladi). Davom etamizmi?",
        reply_markup=kb.as_markup(),
    )


@router.callback_query(F.data == "recreate_yes")
async def on_recreate_yes(cb: CallbackQuery, bot: Bot):
    await cb.answer()
    if await gate(bot, cb.from_user.id, cb.message.chat.id):
        return
    await start_create(bot, cb.from_user, cb.message.chat.id)


@router.callback_query(F.data == "cancel")
async def on_cancel(cb: CallbackQuery):
    await cb.answer()
    try:
        await cb.message.delete()
    except Exception:
        pass


async def start_take(bot: Bot, user, chat_id: int, code: str):
    test = await db.get_test(code)
    if not test:
        await bot.send_message(chat_id, "😕 Bu test topilmadi yoki o‘chirilgan.")
        await send_menu(bot, user, chat_id)
        return
    if test["owner_id"] == user.id:
        await bot.send_message(chat_id, "ℹ️ Bu sizning testingiz. Havolani do‘stlaringizga yuboring!")
        await send_menu(bot, user, chat_id)
        return
    prev = await db.get_result(code, user.id)
    if prev:
        emoji, name, line = level_for(prev["score"])
        await bot.send_message(
            chat_id,
            f"✅ Siz bu testni allaqachon yechgansiz.\n\n"
            f"🎯 Natija: <b>{prev['score']}%</b>\n{emoji} Siz {esc(test['owner_name'])} bilan <b>{name}</b> ekansiz!",
            reply_markup=create_button_kb(),
        )
        return
    await db.set_session(user.id, "take", code, 0, [], test["owner_name"] or "")
    await bot.send_message(
        chat_id,
        f"👋 <b>{esc(test['owner_name'])}</b> sizni do‘stlik testiga taklif qildi!\n"
        f"Natija faqat oxirida ko‘rsatiladi. Boshladik 👇",
    )
    await bot.send_message(chat_id, q_text("take", 0, test["owner_name"] or ""), reply_markup=q_kb(0))


def create_button_kb():
    kb = InlineKeyboardBuilder()
    kb.row(InlineKeyboardButton(text="🧪 O‘zingiz ham test yarating", callback_data="create"))
    return kb.as_markup()


@router.callback_query(F.data.startswith("a:"))
async def on_answer(cb: CallbackQuery, bot: Bot):
    _, idx_s, opt_s = cb.data.split(":")
    idx, opt = int(idx_s), int(opt_s)
    sess = await db.get_session(cb.from_user.id)
    if not sess or sess["kind"] not in ("create", "take"):
        await cb.answer("Bu test tugagan. /start bosing.", show_alert=True)
        return
    if sess["idx"] != idx:
        await cb.answer()  # ikki marta bosish
        return
    answers = json.loads(sess["answers"])
    answers.append(opt)
    nxt = idx + 1
    if nxt < N:
        await db.set_session(cb.from_user.id, sess["kind"], sess["test_code"], nxt, answers, sess["extra"])
        await cb.answer()
        try:
            await cb.message.edit_text(q_text(sess["kind"], nxt, sess["extra"]), reply_markup=q_kb(nxt))
        except TelegramBadRequest:
            pass
        return
    await cb.answer()
    await db.del_session(cb.from_user.id)
    try:
        await cb.message.edit_reply_markup(reply_markup=None)
    except TelegramBadRequest:
        pass
    if sess["kind"] == "create":
        await finish_create(bot, cb.from_user, cb.message.chat.id, answers)
    else:
        await finish_take(bot, cb.from_user, cb.message.chat.id, sess["test_code"], answers)


async def finish_create(bot: Bot, user, chat_id: int, answers: list[int]):
    code = await db.save_test(user.id, user.full_name, secrets.token_urlsafe(6), answers)
    await send_link(bot, chat_id, code, "✅ <b>Test tayyor!</b>")


async def send_link(bot: Bot, chat_id: int, code: str, head: str):
    url = link_for(code)
    share = f"https://t.me/share/url?url={quote(url)}&text={quote('Meni qanchalik bilasan? Do‘stlik testini yech 👇')}"
    kb = InlineKeyboardBuilder()
    kb.row(InlineKeyboardButton(text="📤 Do‘stga yuborish", url=share))
    kb.row(InlineKeyboardButton(text="📊 Natijalar", callback_data="results"))
    await bot.send_message(
        chat_id,
        f"{head}\n\nMana sizning havolangiz — uni istalgancha do‘stingizga yuboring:\n\n{url}\n\n"
        f"Kim yechsa, natijani sizga ham yuboraman.",
        reply_markup=kb.as_markup(),
        disable_web_page_preview=True,
    )


async def finish_take(bot: Bot, user, chat_id: int, code: str, answers: list[int]):
    test = await db.get_test(code)
    if not test:
        await bot.send_message(chat_id, "😕 Test topilmadi.")
        return
    right = json.loads(test["answers"])
    correct = sum(1 for a, b in zip(answers, right) if a == b)
    score = correct * POINTS_PER_QUESTION
    await db.add_result(code, user.id, user.full_name, score)
    emoji, name, line = level_for(score)
    await bot.send_message(
        chat_id,
        f"🎯 <b>Natija: {score}%</b> ({correct}/{N} to‘g‘ri)\n\n"
        f"{emoji} Siz {esc(test['owner_name'])} bilan <b>{name}</b> ekansiz!\n<i>{line}</i>",
        reply_markup=create_button_kb(),
    )
    try:
        await bot.send_message(
            test["owner_id"],
            f"🔔 <b>{esc(user.full_name)}</b> testingizni yechdi!\n\n"
            f"🎯 Natija: <b>{score}%</b> ({correct}/{N})\n{emoji} Sizlar <b>{name}</b> ekansizlar.",
        )
    except Exception as e:
        log.info("Egasiga yuborib bo'lmadi: %s", e)


@router.callback_query(F.data == "mylink")
async def on_mylink(cb: CallbackQuery):
    await cb.answer()
    test = await db.get_test_by_owner(cb.from_user.id)
    if not test:
        await cb.message.answer("Sizda hali test yo‘q. /start bosing.")
        return
    await send_link(cb.bot, cb.message.chat.id, test["code"], "🔗 <b>Sizning havolangiz</b>")


@router.callback_query(F.data == "results")
async def on_results(cb: CallbackQuery):
    await cb.answer()
    test = await db.get_test_by_owner(cb.from_user.id)
    if not test:
        await cb.message.answer("Sizda hali test yo‘q. /start bosing.")
        return
    summary = await db.results_summary(test["code"])
    if not summary["n"]:
        await cb.message.answer("📊 Hozircha hech kim testingizni yechmagan.")
        return
    rows = await db.list_results(test["code"], 30)
    lines = [f"📊 <b>Natijalar</b> — jami {summary['n']} ta, o‘rtacha {int(summary['avg'])}%\n"]
    for i, r in enumerate(rows, 1):
        emoji, name, _ = level_for(r["score"])
        lines.append(f"{i}. {esc(r['taker_name'])} — <b>{r['score']}%</b> {emoji} {name}")
    await cb.message.answer("\n".join(lines))


# ====================== Admin panel ======================
def admin_kb(is_owner: bool):
    kb = InlineKeyboardBuilder()
    kb.row(InlineKeyboardButton(text="📈 Statistika", callback_data="adm:stats"))
    kb.row(InlineKeyboardButton(text="📢 Kanallar", callback_data="adm:chs"))
    kb.row(
        InlineKeyboardButton(text="➕ Kanal qo‘shish", callback_data="adm:addch"),
        InlineKeyboardButton(text="➖ Kanal o‘chirish", callback_data="adm:delch"),
    )
    if is_owner:
        kb.row(InlineKeyboardButton(text="👮 Adminlar", callback_data="adm:list"))
        kb.row(
            InlineKeyboardButton(text="➕ Admin qo‘shish", callback_data="adm:addadm"),
            InlineKeyboardButton(text="➖ Admin o‘chirish", callback_data="adm:deladm"),
        )
    return kb.as_markup()


@router.message(Command("admin"))
async def cmd_admin(message: Message):
    uid = message.from_user.id
    if not await is_admin(uid):
        return
    await db.del_session(uid)
    await message.answer("🛠 <b>Admin panel</b>", reply_markup=admin_kb(uid == OWNER_ID))


@router.callback_query(F.data.startswith("adm:"))
async def on_admin(cb: CallbackQuery):
    uid = cb.from_user.id
    if not await is_admin(uid):
        await cb.answer("Ruxsat yo‘q", show_alert=True)
        return
    await cb.answer()
    action = cb.data.split(":", 1)[1]
    owner_only = action in ("list", "addadm", "deladm")
    if owner_only and uid != OWNER_ID:
        await cb.message.answer("Bu amal faqat asosiy admin uchun.")
        return

    if action == "stats":
        s = await db.stats()
        await cb.message.answer(
            f"📈 <b>Statistika</b>\n\n👥 Foydalanuvchilar: {s['users']} (24 soatda +{s['users_today']})\n"
            f"📝 Yaratilgan testlar: {s['tests']}\n✅ Yechilgan testlar: {s['results']}"
        )
    elif action == "chs":
        lines = ["📢 <b>Majburiy kanallar</b>\n"]
        for ch in await db.channels():
            mark = " 🔒 (asosiy)" if ch["is_main"] else ""
            lines.append(f"• {esc(ch['title'])}{mark}\n  ID: <code>{ch['chat_id']}</code>\n  {esc(ch['link'])}")
        await cb.message.answer("\n".join(lines), disable_web_page_preview=True)
    elif action == "addch":
        await db.set_session(uid, "adm_ch_id")
        await cb.message.answer(
            "Kanal ID sini yuboring (masalan <code>-1001234567890</code>) "
            "yoki kanaldan istalgan postni shu yerga forward qiling.\n"
            "Bot o‘sha kanalda admin bo‘lishi shart. Bekor qilish: /admin"
        )
    elif action == "delch":
        kb = InlineKeyboardBuilder()
        chs = [c for c in await db.channels() if not c["is_main"]]
        if not chs:
            await cb.message.answer("O‘chiriladigan qo‘shimcha kanal yo‘q (asosiy kanalni o‘chirib bo‘lmaydi).")
            return
        for ch in chs:
            kb.row(InlineKeyboardButton(text=f"🗑 {ch['title']}", callback_data=f"dch:{ch['chat_id']}"))
        await cb.message.answer("Qaysi kanalni o‘chiramiz?", reply_markup=kb.as_markup())
    elif action == "list":
        ids = await db.admins()
        text = "👮 <b>Adminlar</b>\n\n👑 Asosiy: <code>%d</code>\n" % OWNER_ID
        text += "\n".join(f"• <code>{i}</code>" for i in ids) if ids else "Qo‘shimcha adminlar yo‘q."
        await cb.message.answer(text)
    elif action == "addadm":
        await db.set_session(uid, "adm_add")
        await cb.message.answer("Yangi adminning Telegram ID sini yuboring. Bekor qilish: /admin")
    elif action == "deladm":
        ids = await db.admins()
        if not ids:
            await cb.message.answer("Qo‘shimcha adminlar yo‘q.")
            return
        kb = InlineKeyboardBuilder()
        for i in ids:
            kb.row(InlineKeyboardButton(text=f"🗑 {i}", callback_data=f"rma:{i}"))
        await cb.message.answer("Qaysi adminni o‘chiramiz?", reply_markup=kb.as_markup())


@router.callback_query(F.data.startswith("dch:"))
async def on_del_channel(cb: CallbackQuery):
    if not await is_admin(cb.from_user.id):
        await cb.answer("Ruxsat yo‘q", show_alert=True)
        return
    await db.del_channel(int(cb.data.split(":", 1)[1]))
    await cb.answer("O‘chirildi ✅")
    await cb.message.edit_text("✅ Kanal o‘chirildi.")


@router.callback_query(F.data.startswith("rma:"))
async def on_del_admin(cb: CallbackQuery):
    if cb.from_user.id != OWNER_ID:
        await cb.answer("Faqat asosiy admin", show_alert=True)
        return
    await db.del_admin(int(cb.data.split(":", 1)[1]))
    await cb.answer("O‘chirildi ✅")
    await cb.message.edit_text("✅ Admin o‘chirildi.")


@router.message()
async def on_any_message(message: Message, bot: Bot):
    """Admin panel qadamlari (matn kutilganda)."""
    uid = message.from_user.id
    sess = await db.get_session(uid)
    if not sess or not sess["kind"].startswith("adm_"):
        return
    if not await is_admin(uid):
        await db.del_session(uid)
        return
    kind = sess["kind"]

    if kind == "adm_add":
        if uid != OWNER_ID:
            return
        txt = (message.text or "").strip()
        if not txt.isdigit():
            await message.answer("Faqat raqamli ID yuboring. Bekor qilish: /admin")
            return
        await db.add_admin(int(txt))
        await db.del_session(uid)
        await message.answer(f"✅ <code>{txt}</code> admin qilindi.")
        return

    if kind == "adm_ch_id":
        origin = getattr(message, "forward_origin", None)
        chat_id = None
        if origin is not None and getattr(origin, "chat", None) is not None:
            chat_id = origin.chat.id
        else:
            txt = (message.text or "").strip()
            if txt.lstrip("-").isdigit():
                chat_id = norm_chat_id(txt)
        if chat_id is None:
            await message.answer("ID yoki forward qilingan post yuboring. Bekor qilish: /admin")
            return
        try:
            chat = await bot.get_chat(chat_id)
            me = await bot.get_chat_member(chat_id, bot.id)
            if me.status not in ("administrator", "creator"):
                raise ValueError("bot admin emas")
        except Exception as e:
            await message.answer(f"❌ Kanal topilmadi yoki bot unda admin emas ({esc(e)}).")
            return
        title = chat.title or str(chat_id)
        if chat.username:
            await db.add_channel(chat_id, f"https://t.me/{chat.username}", title)
            await db.del_session(uid)
            await message.answer(f"✅ <b>{esc(title)}</b> majburiy kanallarga qo‘shildi.")
        else:
            await db.set_session(uid, "adm_ch_link", extra=json.dumps({"chat_id": chat_id, "title": title}))
            await message.answer(
                f"Kanal: <b>{esc(title)}</b>\nEndi kanalning taklif havolasini yuboring "
                "(masalan <code>https://t.me/+AbCd...</code>)."
            )
        return

    if kind == "adm_ch_link":
        link = (message.text or "").strip()
        if not link.startswith("https://t.me/"):
            await message.answer("Havola <code>https://t.me/</code> bilan boshlanishi kerak.")
            return
        data = json.loads(sess["extra"])
        await db.add_channel(data["chat_id"], link, data["title"])
        await db.del_session(uid)
        await message.answer(f"✅ <b>{esc(data['title'])}</b> majburiy kanallarga qo‘shildi.")


# ====================== Server va ishga tushirish ======================
async def health(_request):
    return web.Response(text="OK")


async def main():
    global BOT_USERNAME
    await db.init(DATABASE_URL)
    await db.upsert_main_channel(MAIN_CHANNEL_ID, MAIN_CHANNEL_LINK, "Newrex")

    bot = Bot(BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    BOT_USERNAME = (await bot.get_me()).username
    await bot.delete_webhook(drop_pending_updates=False)

    # Render + UptimeRobot uchun kichik veb-server
    app = web.Application()
    app.router.add_get("/", health)
    app.router.add_get("/health", health)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", PORT).start()

    dp = Dispatcher()
    dp.include_router(router)
    log.info("Bot @%s ishga tushdi", BOT_USERNAME)
    await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())


if __name__ == "__main__":
    asyncio.run(main())
