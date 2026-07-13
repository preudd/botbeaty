"""
Master onboarding — card-based UX.

Every step is a single message with inline field-buttons + [Назад | Шаг X/7 | Вперед].
User messages are auto-deleted to keep the chat clean.
The bot edits the single "card" message in-place whenever possible.
"""
import asyncio
import logging
from decimal import Decimal, InvalidOperation

from aiogram import F, Router
from aiogram.filters import Command, CommandObject
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.keyboards.onboarding import (
    REPLY_REMOVE,
    SERVICE_TEMPLATES,
    editing_cancel_kb,
    phone_request_kb,
    step1_kb,
    step1_text,
    step2_kb,
    step2_text,
    step3_kb,
    step3_text,
    step4_kb,
    step4_text,
    step5_kb,
    step5_text,
    step6_kb,
    step6_text,
    step7_kb,
    step7_text,
    svc_duration_kb,
    svc_price_kb,
    svc_templates_kb,
)
from app.bot.keyboards.reply import master_main_kb
from app.core.config import settings
from app.repositories.master_repo import MasterRepository
from app.services.master_menu import master_reply_kb
from app.bot.states.master_onboarding import MasterOnboarding
from app.core.legal_copy import meta_footer_block
from app.services.master_onboarding import MasterOnboardingService
from app.services.timezone_service import guess_timezone_by_city
from app.utils.callback import parse_int

log = logging.getLogger(__name__)

router = Router(name="master_onboarding_fsm")

FIELD_LABELS: dict[str, str] = {
    "first_name": "Введите ваше имя (или название):",
    "studio_name": "Введите название студии / места работы:",
    "city": "Введите город:",
    "address": "Введите адрес (улица, дом) или «онлайн»:",
    "c_instagram": "Введите Instagram (например @name):",
    "c_whatsapp": "Введите номер WhatsApp (с кодом страны, например +79001234567):",
    "c_vk": "Введите ссылку VK:",
    "c_max": "Введите ваш ID в MAX:",
}

STEP_STATE = {
    1: MasterOnboarding.step_1,
    2: MasterOnboarding.step_2,
    3: MasterOnboarding.step_3,
    4: MasterOnboarding.step_4,
    5: MasterOnboarding.step_5,
    6: MasterOnboarding.step_6,
    7: MasterOnboarding.step_7,
}

FIELD_TO_STEP: dict[str, int] = {
    "first_name": 1,
    "studio_name": 2,
    "city": 2,
    "address": 2,
    "c_instagram": 6,
    "c_whatsapp": 6,
    "c_vk": 6,
    "c_max": 6,
}

_BUILDERS = {
    1: (step1_text, step1_kb),
    2: (step2_text, step2_kb),
    3: (step3_text, step3_kb),
    4: (step4_text, step4_kb),
    5: (step5_text, step5_kb),
    6: (step6_text, step6_kb),
    7: (step7_text, step7_kb),
}


# ━━━━━━━━━━━━━━━ Helpers ━━━━━━━━━━━━━━━

async def _safe_delete(msg: Message) -> None:
    try:
        await msg.delete()
    except Exception:
        pass


async def _delete_user_message_with_effect(message: Message) -> None:
    """Короткий индикатор перед удалением входящего сообщения."""
    try:
        await message.bot.send_chat_action(message.chat.id, "typing")
        await asyncio.sleep(0.35)
    except Exception:
        pass
    await _safe_delete(message)


async def _render(
    target: Message | CallbackQuery,
    data: dict,
    step: int,
    state: FSMContext,
) -> None:
    """Render a step card — edit the stored card message or send a new one."""
    text_fn, kb_fn = _BUILDERS[step]
    text = text_fn(data)
    kb = kb_fn(data)

    if isinstance(target, CallbackQuery):
        msg = target.message
        try:
            await msg.edit_text(text, reply_markup=kb)
        except Exception:
            sent = await msg.answer(text, reply_markup=kb)
            await state.update_data(card_msg_id=sent.message_id)
            return
        await state.update_data(card_msg_id=msg.message_id)
    else:
        # target is a user Message — try to edit existing card in-place
        d = await state.get_data()
        card_id = d.get("card_msg_id")
        if card_id:
            try:
                await target.bot.edit_message_text(
                    text,
                    chat_id=target.chat.id,
                    message_id=card_id,
                    reply_markup=kb,
                )
                return
            except Exception:
                pass
        sent = await target.answer(text, reply_markup=kb)
        await state.update_data(card_msg_id=sent.message_id)


async def _edit_card_text(
    state: FSMContext,
    chat_id: int,
    bot,
    text: str,
    reply_markup=None,
) -> None:
    """Edit the stored card message to arbitrary text (for prompts)."""
    d = await state.get_data()
    card_id = d.get("card_msg_id")
    if not card_id:
        return
    try:
        await bot.edit_message_text(
            text,
            chat_id=chat_id,
            message_id=card_id,
            reply_markup=reply_markup,
        )
    except Exception:
        pass


def _missing_fields(data: dict, step: int) -> list[str]:
    if step == 1:
        m = []
        if not data.get("first_name"):
            m.append("Имя")
        if not data.get("work_type"):
            m.append("Формат")
        return m
    if step == 2:
        m = []
        if not data.get("studio_name"):
            m.append("Название")
        if not data.get("city"):
            m.append("Город")
        if not data.get("address"):
            m.append("Адрес")
        return m
    if step == 3:
        return ["Часовой пояс"] if not data.get("timezone") else []
    if step == 5:
        return ["Хотя бы 1 услуга"] if not data.get("services") else []
    return []


# ━━━━━━━━━━━━━━━ Entry point ━━━━━━━━━━━━━━━

@router.message(Command("master"))
async def cmd_master_start(
    message: Message,
    session: AsyncSession,
    state: FSMContext,
    role: str,
    command: CommandObject | None = None,
) -> None:
    if role == "master":
        await state.clear()
        master = await MasterRepository(session).get_by_telegram_id(message.from_user.id)
        if master:
            kb = await master_reply_kb(session, master)
        else:
            kb = master_main_kb(local_dev=settings.local_dev)
        await message.answer("Меню мастера", reply_markup=kb)
        return

    invite = (settings.master_invite_code or "").strip()
    if invite:
        arg = ((command.args if command else None) or "").strip()
        if arg != invite:
            await message.answer(
                "Регистрация мастера доступна по коду приглашения.\n\n"
                "Отправьте: /master <код>\n"
                "Код выдаёт администратор сервиса.",
            )
            return

    await _safe_delete(message)
    await state.clear()

    data = {
        "current_step": 1,
        "first_name": None,
        "work_type": None,
        "studio_name": None,
        "city": None,
        "address": None,
        "timezone": None,
        "services": [],
        "contacts": {},
        "tg_username": message.from_user.username,
    }
    await state.update_data(**data)
    await state.set_state(MasterOnboarding.step_1)

    sent = await message.answer(step1_text(data), reply_markup=step1_kb(data))
    await state.update_data(card_msg_id=sent.message_id)


# ━━━━━━━━━━━━━━━ Navigation ━━━━━━━━━━━━━━━

@router.callback_query(F.data == "onb:nav:fwd")
async def nav_forward(q: CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()
    step = data.get("current_step", 1)
    if step >= 7:
        await q.answer()
        return
    nxt = step + 1
    await state.update_data(current_step=nxt)
    await state.set_state(STEP_STATE[nxt])
    data["current_step"] = nxt
    await _render(q, data, nxt, state)
    await q.answer()


@router.callback_query(F.data == "onb:nav:fwd_disabled")
async def nav_forward_disabled(q: CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()
    step = data.get("current_step", 1)
    missing = _missing_fields(data, step)
    if missing:
        await q.answer(f"Заполните: {', '.join(missing)}", show_alert=True)
    else:
        await q.answer("Сначала заполните обязательные поля", show_alert=True)


@router.callback_query(F.data == "onb:nav:back")
async def nav_back(q: CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()
    step = data.get("current_step", 1)
    if step <= 1:
        await q.answer()
        return
    prev = step - 1
    await state.update_data(current_step=prev)
    await state.set_state(STEP_STATE[prev])
    data["current_step"] = prev
    await _render(q, data, prev, state)
    await q.answer()


@router.callback_query(F.data == "onb:noop")
async def noop(q: CallbackQuery) -> None:
    await q.answer()


# ━━━━━━━━━━━━━━━ Toggles (button-only, no text input) ━━━━━━━━━━━━━━━

@router.callback_query(F.data == "onb:toggle:work_type")
async def toggle_work_type(q: CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()
    nxt = "salon" if data.get("work_type") == "solo" else "solo"
    await state.update_data(work_type=nxt)
    data["work_type"] = nxt
    await _render(q, data, 1, state)
    await q.answer()


@router.callback_query(F.data.startswith("onb:tz:"))
async def pick_timezone(q: CallbackQuery, state: FSMContext) -> None:
    tz = q.data[7:]
    await state.update_data(timezone=tz)
    data = await state.get_data()
    data["timezone"] = tz
    await _render(q, data, 3, state)
    await q.answer()


# ━━━━━━━━━━━━━━━ Field editing (text input with auto-delete) ━━━━━━━━━━━━━━━

@router.callback_query(F.data.startswith("onb:edit:"))
async def start_field_edit(q: CallbackQuery, state: FSMContext) -> None:
    field = q.data[9:]

    if field == "cancel":
        data = await state.get_data()
        step = data.get("current_step", 1)
        await state.set_state(STEP_STATE[step])
        # clean up leftover reply keyboard if any
        reply_kb_id = data.get("reply_kb_msg_id")
        if reply_kb_id:
            try:
                await q.bot.delete_message(q.message.chat.id, reply_kb_id)
            except Exception:
                pass
            await state.update_data(reply_kb_msg_id=None)
        await _render(q, data, step, state)
        await q.answer()
        return

    label = FIELD_LABELS.get(field)
    if not label:
        await q.answer()
        return
    if field.startswith("c_") and field != "c_phone":
        label = f"{label}{meta_footer_block()}"

    await state.update_data(editing_field=field)
    await state.set_state(MasterOnboarding.editing_field)
    await _edit_card_text(state, q.message.chat.id, q.bot, label, editing_cancel_kb())
    await q.answer()


@router.message(MasterOnboarding.editing_field, F.text)
async def receive_field_value(message: Message, state: FSMContext) -> None:
    await _delete_user_message_with_effect(message)

    data = await state.get_data()
    field = data.get("editing_field")
    if not field:
        step = data.get("current_step", 1)
        await state.set_state(STEP_STATE[step])
        return

    # Номер телефона только через кнопку «Отправить номер телефона»
    if field == "c_phone":
        reply_kb_id = data.get("reply_kb_msg_id")
        if reply_kb_id:
            try:
                await message.bot.delete_message(message.chat.id, reply_kb_id)
            except Exception:
                pass
            await state.update_data(reply_kb_msg_id=None)
        try:
            stub = await message.answer(".", reply_markup=REPLY_REMOVE)
            await _safe_delete(stub)
        except Exception:
            pass
        await state.update_data(editing_field=None, current_step=6)
        await state.set_state(MasterOnboarding.step_6)
        data = await state.get_data()
        data["current_step"] = 6
        await _render(message, data, 6, state)
        return

    value = (message.text or "").strip()
    if not value or len(value) > 255:
        return

    if field.startswith("c_"):
        contact_key = field[2:]
        contacts = dict(data.get("contacts") or {})
        contacts[contact_key] = value
        await state.update_data(contacts=contacts)
    else:
        await state.update_data(**{field: value})

    # Auto-detect timezone when city is entered
    if field == "city":
        tz = await guess_timezone_by_city(value)
        if tz:
            await state.update_data(timezone=tz)

    step = FIELD_TO_STEP.get(field, data.get("current_step", 1))
    await state.update_data(editing_field=None, current_step=step)
    await state.set_state(STEP_STATE[step])
    data = await state.get_data()
    data["current_step"] = step
    await _render(message, data, step, state)


# ━━━━━━━━━━━━━━━ Phone via request_contact ━━━━━━━━━━━━━━━

@router.callback_query(F.data == "onb:phone")
async def start_phone_request(q: CallbackQuery, state: FSMContext) -> None:
    await state.update_data(editing_field="c_phone")
    await state.set_state(MasterOnboarding.editing_field)

    await _edit_card_text(
        state, q.message.chat.id, q.bot,
        "Нажмите кнопку ниже, чтобы отправить номер телефона.",
        editing_cancel_kb(),
    )
    sent = await q.message.answer(
        "↓", reply_markup=phone_request_kb(),
    )
    await state.update_data(reply_kb_msg_id=sent.message_id)
    await q.answer()


@router.message(MasterOnboarding.editing_field, F.contact)
async def receive_phone_contact(message: Message, state: FSMContext) -> None:
    await _delete_user_message_with_effect(message)

    phone = message.contact.phone_number
    if phone and not phone.startswith("+"):
        phone = f"+{phone}"

    data = await state.get_data()
    contacts = dict(data.get("contacts") or {})
    contacts["phone"] = phone or ""
    await state.update_data(contacts=contacts, editing_field=None)

    # Remove the reply keyboard helper message
    reply_kb_id = data.get("reply_kb_msg_id")
    if reply_kb_id:
        try:
            await message.bot.delete_message(message.chat.id, reply_kb_id)
        except Exception:
            pass
        await state.update_data(reply_kb_msg_id=None)

    # Send+delete a stub to dismiss the reply keyboard
    try:
        stub = await message.answer("✓", reply_markup=REPLY_REMOVE)
        await _safe_delete(stub)
    except Exception:
        pass

    step = 6
    await state.update_data(current_step=step)
    await state.set_state(STEP_STATE[step])
    data = await state.get_data()
    data["current_step"] = step
    await _render(message, data, step, state)


# ━━━━━━━━━━━━━━━ Step 5: Services ━━━━━━━━━━━━━━━

@router.callback_query(F.data == "onb:svc:templates")
async def svc_show_templates(q: CallbackQuery, state: FSMContext) -> None:
    await _edit_card_text(
        state, q.message.chat.id, q.bot,
        "Выберите услугу из списка:", svc_templates_kb(),
    )
    await q.answer()


@router.callback_query(F.data.startswith("onb:svc:tpl:"))
async def svc_pick_template(q: CallbackQuery, state: FSMContext) -> None:
    idx = parse_int(q, 3)
    if idx is None:
        await q.answer()
        return
    name = SERVICE_TEMPLATES[idx] if 0 <= idx < len(SERVICE_TEMPLATES) else None
    if not name:
        await q.answer()
        return
    await state.update_data(svc_name_prefill=name)
    await state.set_state(MasterOnboarding.adding_svc_duration)
    await _edit_card_text(
        state, q.message.chat.id, q.bot,
        f"Услуга: {name}\nВыберите длительность:", svc_duration_kb(),
    )
    await q.answer()


@router.callback_query(F.data == "onb:svc:custom")
async def svc_custom_start(q: CallbackQuery, state: FSMContext) -> None:
    await state.update_data(svc_name_prefill=None)
    await state.set_state(MasterOnboarding.adding_svc_name)
    await _edit_card_text(
        state, q.message.chat.id, q.bot,
        "Введите название услуги:", editing_cancel_kb(),
    )
    await q.answer()


@router.callback_query(F.data == "onb:svc:back")
async def svc_back_to_card(q: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(MasterOnboarding.step_5)
    data = await state.get_data()
    await _render(q, data, 5, state)
    await q.answer()


@router.callback_query(F.data == "onb:svc:del_last")
async def svc_delete_last(q: CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()
    services = list(data.get("services") or [])
    if services:
        removed = services.pop()
        await state.update_data(services=services)
        data["services"] = services
        await _render(q, data, 5, state)
        await q.answer(f"Удалена: {removed['name']}")
    else:
        await q.answer("Нечего удалять")


@router.message(MasterOnboarding.adding_svc_name, F.text)
async def svc_custom_name(message: Message, state: FSMContext) -> None:
    await _delete_user_message_with_effect(message)
    name = (message.text or "").strip()
    if not name or len(name) > 255:
        return
    await state.update_data(svc_name_prefill=name)
    await state.set_state(MasterOnboarding.adding_svc_duration)
    await _edit_card_text(
        state, message.chat.id, message.bot,
        f"Услуга: {name}\nВыберите длительность:", svc_duration_kb(),
    )


# ── Duration ──

@router.callback_query(MasterOnboarding.adding_svc_duration, F.data.startswith("onb:dur:"))
async def svc_duration_pick(q: CallbackQuery, state: FSMContext) -> None:
    val = q.data[8:]
    if val == "custom":
        await _edit_card_text(
            state, q.message.chat.id, q.bot,
            "Введите длительность в минутах (число):", editing_cancel_kb(),
        )
        await q.answer()
        return
    try:
        minutes = int(val)
    except ValueError:
        await q.answer()
        return
    await state.update_data(svc_duration=minutes)
    await state.set_state(MasterOnboarding.adding_svc_price)
    data = await state.get_data()
    name = data.get("svc_name_prefill", "")
    await _edit_card_text(
        state, q.message.chat.id, q.bot,
        f"Услуга: {name}, {minutes} мин\nВыберите цену:", svc_price_kb(),
    )
    await q.answer()


@router.message(MasterOnboarding.adding_svc_duration, F.text)
async def svc_duration_custom_text(message: Message, state: FSMContext) -> None:
    await _delete_user_message_with_effect(message)
    raw = (message.text or "").strip()
    try:
        minutes = int(raw)
    except ValueError:
        return
    if minutes < 1 or minutes > 1440:
        return
    await state.update_data(svc_duration=minutes)
    await state.set_state(MasterOnboarding.adding_svc_price)
    data = await state.get_data()
    name = data.get("svc_name_prefill", "")
    await _edit_card_text(
        state, message.chat.id, message.bot,
        f"Услуга: {name}, {minutes} мин\nВыберите цену:", svc_price_kb(),
    )


# ── Price ──

@router.callback_query(MasterOnboarding.adding_svc_price, F.data.startswith("onb:price:"))
async def svc_price_pick(q: CallbackQuery, state: FSMContext) -> None:
    val = q.data[10:]
    if val == "custom":
        await _edit_card_text(
            state, q.message.chat.id, q.bot,
            "Введите цену в рублях (число):", editing_cancel_kb(),
        )
        await q.answer()
        return
    try:
        price = Decimal(val)
    except (InvalidOperation, ValueError):
        await q.answer()
        return
    await _save_service(q, state, price)
    await q.answer()


@router.message(MasterOnboarding.adding_svc_price, F.text)
async def svc_price_custom_text(message: Message, state: FSMContext) -> None:
    await _delete_user_message_with_effect(message)
    raw = (message.text or "").strip().replace(",", ".")
    try:
        price = Decimal(raw)
    except (InvalidOperation, ValueError):
        return
    if price <= 0:
        return
    await _save_service(message, state, price)


async def _save_service(
    target: Message | CallbackQuery, state: FSMContext, price: Decimal,
) -> None:
    data = await state.get_data()
    name = data.get("svc_name_prefill")
    minutes = data.get("svc_duration")
    if not name or minutes is None:
        return
    services = list(data.get("services") or [])
    services.append({"name": name, "duration_minutes": int(minutes), "price": str(price)})
    await state.update_data(
        services=services, svc_name_prefill=None, svc_duration=None, current_step=5,
    )
    await state.set_state(MasterOnboarding.step_5)
    data = await state.get_data()
    data["current_step"] = 5
    await _render(target, data, 5, state)


# ━━━━━━━━━━━━━━━ Step 7: Finish ━━━━━━━━━━━━━━━

@router.callback_query(F.data == "onb:finish")
async def finish_onboarding(
    q: CallbackQuery, session: AsyncSession, state: FSMContext,
) -> None:
    data = await state.get_data()
    work_type = data.get("work_type")
    first_name = data.get("first_name")
    studio_name = data.get("studio_name")
    city = data.get("city")
    address = data.get("address")
    timezone = data.get("timezone") or settings.default_master_timezone
    services = list(data.get("services") or [])
    contacts = dict(data.get("contacts") or {})
    username = q.from_user.username

    if username:
        contacts.setdefault("telegram", f"@{username}")

    if not all([work_type, first_name, studio_name, city, address]) or not services:
        await q.answer("Не все поля заполнены. Вернитесь и проверьте.", show_alert=True)
        return

    await _edit_card_text(state, q.message.chat.id, q.bot, "Создаю профиль…")

    try:
        m = await MasterOnboardingService(session).create_master_from_onboarding(
            telegram_id=q.from_user.id,
            username=username,
            display_name=str(first_name),
            work_type=str(work_type),
            city=str(city),
            address=str(address),
            timezone=str(timezone),
            services=services,
            contacts=contacts,
            studio_name=str(studio_name),
        )
    except ValueError as e:
        err = str(e)
        if err == "already_registered":
            await q.message.answer("Вы уже зарегистрированы.", reply_markup=master_main_kb(local_dev=settings.local_dev))
        elif err == "no_services":
            await q.message.answer("Нужна хотя бы одна услуга. Вернитесь на шаг 5.")
        else:
            await q.message.answer("Ошибка регистрации. Попробуйте /master ещё раз.")
        await state.clear()
        await q.answer()
        return

    me = await q.message.bot.get_me()
    uname = me.username or "your_bot"
    link = f"https://t.me/{uname}?start={m.slug}"
    extra = ""
    if work_type == "salon":
        from app.repositories.salon_repo import SalonRepository
        salon = await SalonRepository(session).get_by_id(m.salon_id)
        if salon and salon.invite_token:
            extra = (
                f"\n\nСсылка-приглашение для мастеров:\n"
                f"https://t.me/{uname}?start=inv_{salon.invite_token}"
            )

    # Delete the card and send the final clean message
    d = await state.get_data()
    card_id = d.get("card_msg_id")
    if card_id:
        try:
            await q.bot.delete_message(q.message.chat.id, card_id)
        except Exception:
            pass

    await q.message.answer(
        "🎉 Бот готов к работе!\n\n"
        "Теперь вы можете принимать записи от клиентов.\n\n"
        f"Ваша ссылка:\n{link}"
        f"{extra}\n\n"
        f"Вам активирована пробная подписка на {settings.trial_days} дней — "
        "можно принимать записи без оплаты.\n"
        "С тарифами после окончания подписки можно ознакомиться в меню мастера: "
        "кнопка «Подписка».\n\n"
        "Ссылку для записи всегда можно найти в «Профиль и услуги» "
        "или в пункте «Настройки».",
        reply_markup=master_main_kb(local_dev=settings.local_dev),
    )
    await state.clear()
    await q.answer()


# ━━━━━━━━━━━━━━━ Cancel ━━━━━━━━━━━━━━━

@router.callback_query(F.data == "onb:cancel")
async def onb_cancel(q: CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()
    reply_kb_id = data.get("reply_kb_msg_id")
    if reply_kb_id:
        try:
            await q.bot.delete_message(q.message.chat.id, reply_kb_id)
        except Exception:
            pass
    await state.clear()
    try:
        await q.message.edit_text("Регистрация отменена. Чтобы начать заново — /master")
    except Exception:
        await q.message.answer("Регистрация отменена. Чтобы начать заново — /master")
    await q.answer()
