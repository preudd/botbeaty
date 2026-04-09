import asyncio
import json

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.keyboards.onboarding import POPULAR_TZ, phone_request_kb, REPLY_REMOVE
from app.bot.states.master_wizard_states import MasterWizardStates
from app.models import Master
from app.repositories.master_repo import MasterRepository
from app.repositories.salon_repo import SalonRepository
from app.core.legal_copy import meta_footer_block
from app.services.timezone_service import guess_timezone_by_city

router = Router(name="master_wizard")


def _contacts_payload(master: Master) -> dict[str, str]:
    base: dict[str, str] = {}
    if master.phone:
        base["phone"] = master.phone
    if master.instagram:
        base["instagram"] = master.instagram
    if master.whatsapp:
        base["whatsapp"] = master.whatsapp
    if master.vk:
        base["vk"] = master.vk
    if master.username:
        base["telegram"] = f"@{master.username}"
    raw = master.contacts_json
    if raw:
        try:
            extra = json.loads(raw)
            if isinstance(extra, dict):
                for k, v in extra.items():
                    if isinstance(k, str) and isinstance(v, str):
                        base.setdefault(k, v)
        except (json.JSONDecodeError, TypeError):
            pass
    return base


def _flush_contacts_json(master: Master, contacts: dict[str, str]) -> None:
    master.phone = contacts.get("phone") or None
    master.instagram = contacts.get("instagram") or None
    master.whatsapp = contacts.get("whatsapp") or None
    master.vk = contacts.get("vk") or None
    master.contacts_json = json.dumps(contacts, ensure_ascii=False, separators=(",", ":"))


def _wizard_text(master: Master, salon_name: str, booking_link: str) -> str:
    phone = master.phone or "—"
    return (
        "Настройки профиля\n\n"
        f"Салон/мастер: {salon_name}\n"
        "Напоминания клиентам: включены (обязательно)\n"
        f"Часовой пояс: {master.timezone}\n"
        f"Телефон: {phone}\n\n"
        f"Ссылка для записи клиентов:\n{booking_link}\n\n"
        "Выберите, что изменить:"
    )


def wizard_kb() -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = [
        [InlineKeyboardButton(text="📅 График работы", callback_data="wiz:sched")],
        [InlineKeyboardButton(text="Локация (город/адрес)", callback_data="wiz:loc")],
        [InlineKeyboardButton(text="Часовой пояс", callback_data="wiz:tz")],
        [InlineKeyboardButton(text="Контакты", callback_data="wiz:cnt")],
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def _booking_link(bot, master: Master) -> str:
    me = await bot.get_me()
    uname = me.username or "bot"
    return f"https://t.me/{uname}?start={master.slug}"


@router.message(F.text == "Настройки")
async def open_wizard(
    message: Message, session: AsyncSession, role: str, state: FSMContext,
) -> None:
    await state.clear()
    if role != "master":
        await message.answer("У вас нет доступа.")
        return
    master = await MasterRepository(session).get_by_telegram_id(message.from_user.id)
    if not master:
        await message.answer("Вы не мастер.")
        return
    salon = await SalonRepository(session).get_by_id(master.salon_id)
    salon_name = salon.name if salon else master.name
    link = await _booking_link(message.bot, master)
    await message.answer(_wizard_text(master, salon_name, link), reply_markup=wizard_kb())


@router.callback_query(F.data == "wiz:home")
async def cb_wizard_home(q: CallbackQuery, session: AsyncSession, role: str, state: FSMContext) -> None:
    await state.clear()
    if role != "master":
        await q.answer("Нет доступа", show_alert=True)
        return
    master = await MasterRepository(session).get_by_telegram_id(q.from_user.id)
    if not master:
        await q.answer("Нет доступа", show_alert=True)
        return
    salon = await SalonRepository(session).get_by_id(master.salon_id)
    salon_name = salon.name if salon else master.name
    link = await _booking_link(q.bot, master)
    try:
        await q.message.edit_text(
            _wizard_text(master, salon_name, link),
            reply_markup=wizard_kb(),
        )
    except Exception:
        await q.message.answer(_wizard_text(master, salon_name, link), reply_markup=wizard_kb())
    await q.answer()


def _wiz_cancel_row() -> list[InlineKeyboardButton]:
    return [InlineKeyboardButton(text="◀️ В настройки", callback_data="wiz:home")]


@router.callback_query(F.data == "wiz:loc")
async def cb_wiz_loc(q: CallbackQuery, session: AsyncSession, role: str, state: FSMContext) -> None:
    if role != "master":
        await q.answer("Нет доступа", show_alert=True)
        return
    m = await MasterRepository(session).get_by_telegram_id(q.from_user.id)
    if not m:
        await q.answer("Нет доступа", show_alert=True)
        return
    salon = await SalonRepository(session).get_by_id(m.salon_id)
    cur_city = (salon.city if salon else "") or "—"
    await state.set_state(MasterWizardStates.location_city)
    await q.message.edit_text(
        f"Текущий город: {cur_city}\n\n"
        "Введите новый город одним сообщением:",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[_wiz_cancel_row()]),
    )
    await q.answer()


@router.message(MasterWizardStates.location_city, F.text)
async def msg_wiz_city(message: Message, session: AsyncSession, state: FSMContext, role: str) -> None:
    if role != "master":
        await state.clear()
        return
    m = await MasterRepository(session).get_by_telegram_id(message.from_user.id)
    if not m:
        await state.clear()
        return
    city = (message.text or "").strip()[:128]
    if len(city) < 1:
        return
    salon = await SalonRepository(session).get_by_id(m.salon_id)
    if salon:
        salon.city = city
    tz_guess = await guess_timezone_by_city(city)
    tz_msg = ""
    if tz_guess:
        m.timezone = tz_guess
        tz_msg = f"\nЧасовой пояс обновлён: {tz_guess} (по городу)."
    await _typing_then_delete(message)
    cur_addr = (salon.address if salon else "") or "—"
    await state.set_state(MasterWizardStates.location_address)
    await message.answer(
        f"Город сохранён: {city}.{tz_msg}\n\n"
        f"Текущий адрес: {cur_addr}\n"
        "Введите адрес (улица, дом) или «онлайн»:",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[_wiz_cancel_row()]),
    )


@router.message(MasterWizardStates.location_address, F.text)
async def msg_wiz_address(message: Message, session: AsyncSession, state: FSMContext, role: str) -> None:
    if role != "master":
        await state.clear()
        return
    m = await MasterRepository(session).get_by_telegram_id(message.from_user.id)
    if not m:
        await state.clear()
        return
    addr = (message.text or "").strip()[:255]
    if len(addr) < 1:
        return
    salon = await SalonRepository(session).get_by_id(m.salon_id)
    if salon:
        salon.address = addr
    await state.clear()
    await _typing_then_delete(message)
    link = await _booking_link(message.bot, m)
    salon_name = salon.name if salon else m.name
    await message.answer(
        "Локация обновлена.\n\n" + _wizard_text(m, salon_name, link),
        reply_markup=wizard_kb(),
    )


@router.callback_query(F.data == "wiz:tz")
async def cb_wiz_tz(q: CallbackQuery, session: AsyncSession, role: str, state: FSMContext) -> None:
    if role != "master":
        await q.answer("Нет доступа", show_alert=True)
        return
    m = await MasterRepository(session).get_by_telegram_id(q.from_user.id)
    if not m:
        await q.answer("Нет доступа", show_alert=True)
        return
    await state.clear()
    kb = InlineKeyboardBuilder()
    for tz in POPULAR_TZ:
        mark = " ✅" if tz == m.timezone else ""
        kb.row(InlineKeyboardButton(text=f"{tz}{mark}", callback_data=f"wiz:set_tz:{tz}"))
    kb.row(InlineKeyboardButton(text="◀️ В настройки", callback_data="wiz:home"))
    await q.message.edit_text(
        f"Текущий часовой пояс: {m.timezone}\n\nВыберите пояс:",
        reply_markup=kb.as_markup(),
    )
    await q.answer()


@router.callback_query(F.data.startswith("wiz:set_tz:"))
async def cb_wiz_set_tz(q: CallbackQuery, session: AsyncSession, role: str, state: FSMContext) -> None:
    if role != "master":
        await q.answer("Нет доступа", show_alert=True)
        return
    m = await MasterRepository(session).get_by_telegram_id(q.from_user.id)
    if not m:
        await q.answer("Нет доступа", show_alert=True)
        return
    tz = q.data[11:]
    m.timezone = tz
    await state.clear()
    salon = await SalonRepository(session).get_by_id(m.salon_id)
    salon_name = salon.name if salon else m.name
    link = await _booking_link(q.bot, m)
    try:
        await q.message.edit_text(
            _wizard_text(m, salon_name, link),
            reply_markup=wizard_kb(),
        )
    except Exception:
        await q.message.answer(_wizard_text(m, salon_name, link), reply_markup=wizard_kb())
    await q.answer("Сохранено")


@router.callback_query(F.data == "wiz:cnt")
async def cb_wiz_cnt_menu(q: CallbackQuery, session: AsyncSession, role: str, state: FSMContext) -> None:
    if role != "master":
        await q.answer("Нет доступа", show_alert=True)
        return
    m = await MasterRepository(session).get_by_telegram_id(q.from_user.id)
    if not m:
        await q.answer("Нет доступа", show_alert=True)
        return
    await state.clear()
    c = _contacts_payload(m)
    rows = [
        [InlineKeyboardButton(text="📱 Телефон", callback_data="wiz:c:phone")],
        [InlineKeyboardButton(text="Instagram", callback_data="wiz:c:instagram")],
        [InlineKeyboardButton(text="WhatsApp", callback_data="wiz:c:whatsapp")],
        [InlineKeyboardButton(text="VK", callback_data="wiz:c:vk")],
        [InlineKeyboardButton(text="MAX", callback_data="wiz:c:max")],
        _wiz_cancel_row(),
    ]
    lines = [f"• {k}: {v}" for k, v in sorted(c.items())] or ["(пока не указаны)"]
    await q.message.edit_text(
        "Контакты для клиентов\n\n"
        + "\n".join(lines)
        + "\n\nВыберите поле:"
        f"{meta_footer_block()}",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
    )
    await q.answer()


@router.callback_query(F.data.startswith("wiz:c:"))
async def cb_wiz_cnt_field(q: CallbackQuery, session: AsyncSession, role: str, state: FSMContext) -> None:
    if role != "master":
        await q.answer("Нет доступа", show_alert=True)
        return
    m = await MasterRepository(session).get_by_telegram_id(q.from_user.id)
    if not m:
        await q.answer("Нет доступа", show_alert=True)
        return
    field = q.data[6:]
    if field == "phone":
        await state.set_state(MasterWizardStates.contact_phone_text)
        await state.update_data(wiz_reply_kb_msg_id=None)
        await q.message.edit_text(
            "Введите номер телефона текстом (например +79001234567) или нажмите кнопку ниже."
            + meta_footer_block(),
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[
                    [InlineKeyboardButton(text="📱 Отправить контакт", callback_data="wiz:cphone_kb")],
                    _wiz_cancel_row(),
                ],
            ),
        )
        await q.answer()
        return

    prompts = {
        "instagram": ("Введите Instagram (например @name):", MasterWizardStates.contact_instagram),
        "whatsapp": ("Введите WhatsApp (номер с +7…):", MasterWizardStates.contact_whatsapp),
        "vk": ("Введите ссылку VK:", MasterWizardStates.contact_vk),
        "max": ("Введите ID в MAX:", MasterWizardStates.contact_max),
    }
    pack = prompts.get(field)
    if not pack:
        await q.answer()
        return
    txt, st = pack
    await state.set_state(st)
    await q.message.edit_text(
        txt + meta_footer_block(),
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[_wiz_cancel_row()]),
    )
    await q.answer()


@router.callback_query(F.data == "wiz:cphone_kb")
async def cb_wiz_phone_kb(q: CallbackQuery, state: FSMContext, role: str) -> None:
    if role != "master":
        await q.answer("Нет доступа", show_alert=True)
        return
    await state.set_state(MasterWizardStates.contact_phone_text)
    sent = await q.message.answer("↓", reply_markup=phone_request_kb())
    await state.update_data(wiz_reply_kb_msg_id=sent.message_id)
    await q.answer()


async def _typing_then_delete(message: Message) -> None:
    try:
        await message.bot.send_chat_action(message.chat.id, "typing")
        await asyncio.sleep(0.35)
    except Exception:
        pass
    try:
        await message.delete()
    except Exception:
        pass


def _apply_contact(m: Master, key: str, value: str) -> None:
    contacts = _contacts_payload(m)
    if value:
        contacts[key] = value
    else:
        contacts.pop(key, None)
    _flush_contacts_json(m, contacts)


@router.message(MasterWizardStates.contact_phone_text, F.text)
async def msg_wiz_phone_text(message: Message, session: AsyncSession, state: FSMContext, role: str) -> None:
    if role != "master":
        await state.clear()
        return
    m = await MasterRepository(session).get_by_telegram_id(message.from_user.id)
    if not m:
        await state.clear()
        return
    data = await state.get_data()
    rmid = data.get("wiz_reply_kb_msg_id")
    if rmid:
        try:
            await message.bot.delete_message(message.chat.id, rmid)
        except Exception:
            pass
        await state.update_data(wiz_reply_kb_msg_id=None)
    try:
        stub = await message.answer(".", reply_markup=REPLY_REMOVE)
        try:
            await stub.delete()
        except Exception:
            pass
    except Exception:
        pass
    phone = (message.text or "").strip()
    if phone and not phone.startswith("+"):
        phone = f"+{phone}"
    _apply_contact(m, "phone", phone[:64])
    await state.clear()
    await _typing_then_delete(message)
    await _finish_contacts_menu(message, session, m)


@router.message(MasterWizardStates.contact_phone_text, F.contact)
async def msg_wiz_phone_contact(message: Message, session: AsyncSession, state: FSMContext, role: str) -> None:
    if role != "master":
        await state.clear()
        return
    m = await MasterRepository(session).get_by_telegram_id(message.from_user.id)
    if not m:
        await state.clear()
        return
    data = await state.get_data()
    rmid = data.get("wiz_reply_kb_msg_id")
    if rmid:
        try:
            await message.bot.delete_message(message.chat.id, rmid)
        except Exception:
            pass
    phone = message.contact.phone_number if message.contact else ""
    if phone and not str(phone).startswith("+"):
        phone = f"+{phone}"
    _apply_contact(m, "phone", str(phone)[:64])
    await state.clear()
    await _typing_then_delete(message)
    try:
        stub = await message.answer(".", reply_markup=REPLY_REMOVE)
        await stub.delete()
    except Exception:
        pass
    await _finish_contacts_menu(message, session, m)


async def _finish_contacts_menu(message: Message, session: AsyncSession, m: Master) -> None:
    c = _contacts_payload(m)
    lines = [f"• {k}: {v}" for k, v in sorted(c.items())] or ["(пока не указаны)"]
    rows = [
        [InlineKeyboardButton(text="📱 Телефон", callback_data="wiz:c:phone")],
        [InlineKeyboardButton(text="Instagram", callback_data="wiz:c:instagram")],
        [InlineKeyboardButton(text="WhatsApp", callback_data="wiz:c:whatsapp")],
        [InlineKeyboardButton(text="VK", callback_data="wiz:c:vk")],
        [InlineKeyboardButton(text="MAX", callback_data="wiz:c:max")],
        _wiz_cancel_row(),
    ]
    await message.answer(
        "Сохранено.\n\nКонтакты для клиентов\n\n"
        + "\n".join(lines)
        + "\n\nВыберите поле:"
        f"{meta_footer_block()}",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
    )


async def _save_contact_text_message(
    message: Message, session: AsyncSession, state: FSMContext, role: str, key: str,
) -> None:
    if role != "master":
        await state.clear()
        return
    m = await MasterRepository(session).get_by_telegram_id(message.from_user.id)
    if not m:
        await state.clear()
        return
    raw = (message.text or "").strip()[:255]
    _apply_contact(m, key, raw)
    await state.clear()
    await _typing_then_delete(message)
    await _finish_contacts_menu(message, session, m)


@router.message(MasterWizardStates.contact_instagram, F.text)
async def msg_wiz_ig(message: Message, session: AsyncSession, state: FSMContext, role: str) -> None:
    await _save_contact_text_message(message, session, state, role, "instagram")


@router.message(MasterWizardStates.contact_whatsapp, F.text)
async def msg_wiz_wa(message: Message, session: AsyncSession, state: FSMContext, role: str) -> None:
    await _save_contact_text_message(message, session, state, role, "whatsapp")


@router.message(MasterWizardStates.contact_vk, F.text)
async def msg_wiz_vk(message: Message, session: AsyncSession, state: FSMContext, role: str) -> None:
    await _save_contact_text_message(message, session, state, role, "vk")


@router.message(MasterWizardStates.contact_max, F.text)
async def msg_wiz_max(message: Message, session: AsyncSession, state: FSMContext, role: str) -> None:
    await _save_contact_text_message(message, session, state, role, "max")
