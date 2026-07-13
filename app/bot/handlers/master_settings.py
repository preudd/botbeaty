import logging
from decimal import Decimal, InvalidOperation

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.keyboards.inline import (
    master_service_delete_confirm_kb,
    master_service_detail_kb,
    master_services_empty_kb,
    master_services_manage_kb,
    master_services_paged_kb,
    master_settings_back_kb,
    master_settings_root_kb,
)
from app.bot.states.master_settings import MasterSettingsStates
from app.core.config import settings
from app.core.constants import Channel, SalonMode
from app.services.account_linking import create_link_code
from app.models import Master, Service
from app.repositories.appointment_repo import AppointmentRepository
from app.repositories.master_repo import MasterRepository
from app.repositories.salon_repo import SalonRepository
from app.repositories.service_repo import ServiceRepository
from app.utils.callback import parse_int

log = logging.getLogger(__name__)

router = Router(name="master_settings")

MAX_WELCOME_LEN = 3000
MAX_SVC_NAME = 255

SETTINGS_ROOT = (
    "Профиль и услуги\n\n"
    "Здесь вы задаёте приветствие для клиентов и услуги с ценами — "
    "это показывается человеку по вашей ссылке перед записью.\n\n"
    "Ссылку для записи можно снова посмотреть кнопкой ниже или в разделе «Настройки» "
    "(клавиатура мастера)."
)


def _format_price_rub(amount: Decimal) -> str:
    q = amount.quantize(Decimal("0.01"))
    if q == q.to_integral_value():
        return str(int(q))
    return str(q)


def _service_card_text(s: Service) -> str:
    p = _format_price_rub(s.price)
    return (
        f"Услуга: {s.name}\n"
        f"Длительность: {s.duration_minutes} мин\n"
        f"Цена: {p} ₽\n\n"
        "Что изменить?"
    )


async def _master(session: AsyncSession, tg_id: int):
    return await MasterRepository(session).get_by_telegram_id(tg_id)


async def _settings_kb(session: AsyncSession, master: Master):
    salon = await SalonRepository(session).get_by_id(master.salon_id)
    show = bool(
        master.is_salon_owner and salon is not None and salon.mode == SalonMode.MULTI.value
    )
    return master_settings_root_kb(show_salon_team=show)


@router.message(F.text == "Профиль и услуги")
async def open_settings_root(message: Message, session: AsyncSession, state: FSMContext, role: str) -> None:
    await state.clear()
    if role != "master":
        await message.answer("У вас нет доступа.")
        return
    m = await _master(session, message.from_user.id)
    if not m:
        await message.answer("Раздел только для зарегистрированных мастеров.")
        return
    await message.answer(SETTINGS_ROOT, reply_markup=await _settings_kb(session, m))


@router.callback_query(F.data == "mst:link")
async def cb_settings_booking_link(
    q: CallbackQuery, session: AsyncSession, state: FSMContext, role: str,
) -> None:
    await state.clear()
    if role != "master":
        await q.answer("Нет доступа", show_alert=True)
        return
    m = await _master(session, q.from_user.id)
    if not m:
        await q.answer("Нет доступа", show_alert=True)
        return
    me = await q.bot.get_me()
    uname = me.username or "bot"
    link = f"https://t.me/{uname}?start={m.slug}"
    body = (
        f"Отправьте клиентам эту ссылку — откроется запись к вам:\n\n{link}\n\n"
        f"Пробная подписка: {settings.trial_days} дней без оплаты. "
        "С тарифами после окончания подписки — меню мастера, кнопка «Подписка»."
    )
    kb = await _settings_kb(session, m)
    try:
        await q.message.edit_text(body, reply_markup=kb)
    except Exception:
        await q.message.answer(body, reply_markup=kb)
    await q.answer()


@router.callback_query(F.data == "mst:link_vk")
async def cb_settings_link_vk(
    q: CallbackQuery, session: AsyncSession, state: FSMContext, role: str, redis,
) -> None:
    await state.clear()
    if role != "master":
        await q.answer("Нет доступа", show_alert=True)
        return
    m = await _master(session, q.from_user.id)
    if not m:
        await q.answer("Нет доступа", show_alert=True)
        return
    if m.vk_user_id is not None:
        await q.answer("ВКонтакте уже привязан.", show_alert=True)
        return
    if not settings.vk_enabled:
        await q.answer("VK-бот не настроен на сервере.", show_alert=True)
        return
    code = await create_link_code(
        redis,
        master_id=m.id,
        source_channel=Channel.TELEGRAM,
        target_channel=Channel.VK,
    )
    body = (
        f"Код привязки ВКонтакте (действует 10 минут):\n\n{code}\n\n"
        "Во ВКонтакте отправьте боту: /link КОД"
    )
    kb = await _settings_kb(session, m)
    try:
        await q.message.edit_text(body, reply_markup=kb)
    except Exception:
        await q.message.answer(body, reply_markup=kb)
    await q.answer()


@router.callback_query(F.data == "mst:home")
async def cb_settings_home(q: CallbackQuery, session: AsyncSession, state: FSMContext, role: str) -> None:
    await state.clear()
    if role != "master":
        await q.answer("Нет доступа", show_alert=True)
        return
    m = await _master(session, q.from_user.id)
    if not m:
        await q.answer("Нет доступа", show_alert=True)
        return
    await q.message.edit_text(SETTINGS_ROOT, reply_markup=await _settings_kb(session, m))
    await q.answer()


@router.callback_query(F.data == "mst:welcome")
async def cb_welcome_prompt(q: CallbackQuery, session: AsyncSession, state: FSMContext, role: str) -> None:
    if role != "master":
        await q.answer("Нет доступа", show_alert=True)
        return
    m = await _master(session, q.from_user.id)
    if not m:
        await q.answer("Нет доступа", show_alert=True)
        return
    await state.clear()
    cur = (m.client_welcome_text or "").strip()
    preview = cur if cur else "(сейчас показывается автоматическое: имя и контакт мастера)"
    text = (
        f"Текущий текст:\n{preview}\n\n"
        "Отправьте новый текст одним сообщением — от студии или от себя: описание, адрес, режим работы и т.п.\n\n"
        f"Не больше {MAX_WELCOME_LEN} символов. Чтобы снова использовать автоматический шаблон без своего текста, "
        "отправьте команду /empty"
    )
    await state.set_state(MasterSettingsStates.welcome_text)
    await q.message.edit_text(text, reply_markup=master_settings_back_kb())
    await q.answer()


@router.callback_query(F.data == "mst:logo")
async def cb_logo_prompt(q: CallbackQuery, session: AsyncSession, state: FSMContext, role: str) -> None:
    if role != "master":
        await q.answer("Нет доступа", show_alert=True)
        return
    m = await _master(session, q.from_user.id)
    if not m:
        await q.answer("Нет доступа", show_alert=True)
        return
    await state.clear()
    await state.set_state(MasterSettingsStates.logo_upload)
    cur = "есть" if m.logo_file_id else "нет"
    await q.message.edit_text(
        f"Логотип: сейчас {cur}.\n\n"
        "Отправьте одним сообщением фотографию (как фото, не как файл).\n"
        "Чтобы удалить логотип — отправьте /empty\n\n"
        "/cancel — выйти",
        reply_markup=master_settings_back_kb(),
    )
    await q.answer()


@router.message(MasterSettingsStates.logo_upload)
async def msg_logo_upload(message: Message, session: AsyncSession, state: FSMContext, role: str) -> None:
    if role != "master":
        await state.clear()
        return
    m = await _master(session, message.from_user.id)
    if not m:
        await state.clear()
        return
    if message.text and message.text.strip() in ("/empty", "/clear"):
        m.logo_file_id = None
        await state.clear()
        await message.answer(
            "Логотип удалён.\n\n" + SETTINGS_ROOT,
            reply_markup=await _settings_kb(session, m),
        )
        return
    if not message.photo:
        await message.answer("Нужно отправить фотографию (image) или /empty для удаления.")
        return
    # Берём самое большое фото
    file_id = message.photo[-1].file_id
    m.logo_file_id = file_id
    await state.clear()
    await message.answer(
        "Логотип сохранён.\n\n" + SETTINGS_ROOT,
        reply_markup=await _settings_kb(session, m),
    )


@router.message(MasterSettingsStates.welcome_text, F.text)
async def msg_welcome_save(message: Message, session: AsyncSession, state: FSMContext, role: str) -> None:
    if role != "master":
        await state.clear()
        return
    m = await _master(session, message.from_user.id)
    if not m:
        await state.clear()
        return
    raw = (message.text or "").strip()
    if raw in ("/empty", "/clear"):
        m.client_welcome_text = None
    else:
        if len(raw) > MAX_WELCOME_LEN:
            await message.answer(f"Слишком длинно. Максимум {MAX_WELCOME_LEN} символов.")
            return
        m.client_welcome_text = raw
    await state.clear()
    await message.answer(
        "Сохранено.\n\n" + SETTINGS_ROOT,
        reply_markup=await _settings_kb(session, m),
    )


@router.message(MasterSettingsStates.welcome_text)
async def msg_welcome_need_text(message: Message) -> None:
    await message.answer("Пришлите текст или /empty для сброса.")


@router.callback_query(F.data == "mst:list")
async def cb_services_list(q: CallbackQuery, session: AsyncSession, state: FSMContext, role: str) -> None:
    await state.clear()
    if role != "master":
        await q.answer("Нет доступа", show_alert=True)
        return
    m = await _master(session, q.from_user.id)
    if not m:
        await q.answer("Нет доступа", show_alert=True)
        return
    svcs = await ServiceRepository(session).list_for_master(m.id)
    if not svcs:
        await q.message.edit_text(
            "У вас ещё нет услуг.",
            reply_markup=master_services_empty_kb(),
        )
        await q.answer()
        return
    await q.message.edit_text(
        "Ваши услуги (нажмите для редактирования):",
        reply_markup=master_services_paged_kb(svcs, page=1, per_page=5),
    )
    await q.answer()


@router.callback_query(F.data.startswith("services_page:"))
async def cb_services_page(q: CallbackQuery, session: AsyncSession, state: FSMContext, role: str) -> None:
    await state.clear()
    if role != "master":
        await q.answer("Нет доступа", show_alert=True)
        return
    m = await _master(session, q.from_user.id)
    if not m:
        await q.answer("Нет доступа", show_alert=True)
        return
    try:
        page = int(q.data.split(":", 1)[1])
    except Exception:
        await q.answer()
        return
    svcs = await ServiceRepository(session).list_for_master(m.id)
    if not svcs:
        await q.message.edit_text("У вас ещё нет услуг.", reply_markup=master_services_empty_kb())
        await q.answer()
        return
    await q.message.edit_reply_markup(reply_markup=master_services_paged_kb(svcs, page=page, per_page=5))
    await q.answer()


@router.callback_query(F.data == "mst:add")
async def cb_add_service_start(q: CallbackQuery, session: AsyncSession, state: FSMContext, role: str) -> None:
    m = await _master(session, q.from_user.id)
    if role != "master":
        await q.answer("Нет доступа", show_alert=True)
        return
    if not m:
        await q.answer("Нет доступа", show_alert=True)
        return
    await state.clear()
    await state.set_state(MasterSettingsStates.add_name)
    await q.message.edit_text(
        "Новая услуга. Шаг 1 из 3: название одной строкой (так его увидит клиент).",
        reply_markup=master_settings_back_kb(),
    )
    await q.answer()


@router.message(MasterSettingsStates.add_name)
async def msg_add_service_name(
    message: Message,
    session: AsyncSession,
    state: FSMContext,
    role: str,
) -> None:
    m = await _master(session, message.from_user.id)
    if role != "master":
        await state.clear()
        return
    if not m:
        await state.clear()
        return
    if not message.text:
        await message.answer("Пришлите название текстом.")
        return
    name = message.text.strip()
    if not name or len(name) > MAX_SVC_NAME:
        await message.answer(f"Нужна непустая строка до {MAX_SVC_NAME} символов.")
        return
    await state.update_data(new_svc_name=name)
    await state.set_state(MasterSettingsStates.add_duration)
    await message.answer("Шаг 2 из 3: длительность в минутах (целое число, например 60).")


@router.message(MasterSettingsStates.add_duration)
async def msg_add_service_duration(message: Message, state: FSMContext, role: str) -> None:
    if role != "master":
        await state.clear()
        return
    if not message.text:
        await message.answer("Пришлите число минут текстом.")
        return
    raw = message.text.strip()
    try:
        minutes = int(raw)
    except ValueError:
        await message.answer("Нужно целое число минут.")
        return
    if minutes < 1 or minutes > 24 * 60:
        await message.answer("Допустимо от 1 до 1440 минут (сутки).")
        return
    await state.update_data(new_svc_duration=minutes)
    await state.set_state(MasterSettingsStates.add_price)
    await message.answer("Шаг 3 из 3: цена в рублях (например 2500 или 1990.50).")


@router.message(MasterSettingsStates.add_price)
async def msg_add_service_price(
    message: Message,
    session: AsyncSession,
    state: FSMContext,
    role: str,
) -> None:
    m = await _master(session, message.from_user.id)
    if role != "master":
        await state.clear()
        return
    if not m:
        await state.clear()
        return
    if not message.text:
        await message.answer("Пришлите цену текстом.")
        return
    raw = message.text.strip().replace(",", ".")
    try:
        price = Decimal(raw)
    except (InvalidOperation, ValueError):
        await message.answer("Не получилось разобрать цену. Пример: 1500 или 1990.5")
        return
    if price <= 0:
        await message.answer("Цена должна быть больше нуля.")
        return
    data = await state.get_data()
    name = data.get("new_svc_name")
    minutes = data.get("new_svc_duration")
    if not name or minutes is None:
        await state.clear()
        await message.answer("Сессия сброшена. Откройте «Профиль и услуги» снова.")
        return
    session.add(
        Service(
            master_id=m.id,
            name=name,
            duration_minutes=int(minutes),
            price=price,
        )
    )
    await state.clear()
    await message.answer(
        "Услуга добавлена.\n\n" + SETTINGS_ROOT,
        reply_markup=await _settings_kb(session, m),
    )


@router.callback_query(F.data.startswith("mst:p:"))
async def cb_pick_service(q: CallbackQuery, session: AsyncSession, state: FSMContext, role: str) -> None:
    await state.clear()
    if role != "master":
        await q.answer("Нет доступа", show_alert=True)
        return
    m = await _master(session, q.from_user.id)
    if not m:
        await q.answer("Нет доступа", show_alert=True)
        return
    try:
        sid = int(q.data.split(":")[2])
    except (IndexError, ValueError):
        await q.answer()
        return
    svc_repo = ServiceRepository(session)
    svc = await svc_repo.get_by_id_for_master(sid, m.id)
    if not svc:
        await q.answer("Услуга не найдена", show_alert=True)
        return
    await q.message.edit_text(_service_card_text(svc), reply_markup=master_service_detail_kb(sid))
    await q.answer()


@router.callback_query(F.data.startswith("mst:e:"))
async def cb_edit_service_field(q: CallbackQuery, session: AsyncSession, state: FSMContext, role: str) -> None:
    m = await _master(session, q.from_user.id)
    if role != "master":
        await q.answer("Нет доступа", show_alert=True)
        return
    if not m:
        await q.answer("Нет доступа", show_alert=True)
        return
    parts = q.data.split(":")
    if len(parts) != 4:
        await q.answer()
        return
    try:
        sid = int(parts[2])
    except ValueError:
        await q.answer()
        return
    field = parts[3]
    if field not in ("n", "d", "p"):
        await q.answer()
        return
    svc_repo = ServiceRepository(session)
    svc = await svc_repo.get_by_id_for_master(sid, m.id)
    if not svc:
        await q.answer("Услуга не найдена", show_alert=True)
        return
    await state.set_state(MasterSettingsStates.edit_field)
    await state.update_data(edit_svc_id=sid, edit_field=field)
    prompts = {
        "n": "Новое название услуги одной строкой:",
        "d": "Новая длительность в минутах (целое число):",
        "p": "Новая цена в рублях:",
    }
    await q.message.edit_text(prompts[field], reply_markup=master_settings_back_kb())
    await q.answer()


@router.message(MasterSettingsStates.edit_field)
async def msg_edit_service_save(
    message: Message,
    session: AsyncSession,
    state: FSMContext,
    role: str,
) -> None:
    m = await _master(session, message.from_user.id)
    if role != "master":
        await state.clear()
        return
    if not m:
        await state.clear()
        return
    data = await state.get_data()
    sid = data.get("edit_svc_id")
    field = data.get("edit_field")
    if not sid or field not in ("n", "d", "p"):
        await state.clear()
        return
    if not message.text:
        await message.answer("Пришлите новое значение текстом.")
        return
    svc_repo = ServiceRepository(session)
    svc = await svc_repo.get_by_id_for_master(int(sid), m.id)
    if not svc:
        await state.clear()
        await message.answer("Услуга не найдена.")
        return
    text = message.text.strip()
    if field == "n":
        if not text or len(text) > MAX_SVC_NAME:
            await message.answer(f"Нужна непустая строка до {MAX_SVC_NAME} символов.")
            return
        svc.name = text
    elif field == "d":
        try:
            minutes = int(text)
        except ValueError:
            await message.answer("Нужно целое число минут.")
            return
        if minutes < 1 or minutes > 24 * 60:
            await message.answer("От 1 до 1440 минут.")
            return
        svc.duration_minutes = minutes
    else:
        raw = text.replace(",", ".")
        try:
            price = Decimal(raw)
        except (InvalidOperation, ValueError):
            await message.answer("Не получилось разобрать цену.")
            return
        if price <= 0:
            await message.answer("Цена должна больше нуля.")
            return
        svc.price = price
    await state.clear()
    await message.answer("Сохранено.")
    await message.answer(
        _service_card_text(svc),
        reply_markup=master_service_detail_kb(svc.id),
    )


@router.callback_query(F.data.startswith("mst:r:"))
async def cb_delete_service_ask(q: CallbackQuery, session: AsyncSession, state: FSMContext, role: str) -> None:
    await state.clear()
    if role != "master":
        await q.answer("Нет доступа", show_alert=True)
        return
    m = await _master(session, q.from_user.id)
    if not m:
        await q.answer("Нет доступа", show_alert=True)
        return
    try:
        sid = int(q.data.split(":")[2])
    except (IndexError, ValueError):
        await q.answer()
        return
    svc_repo = ServiceRepository(session)
    svc = await svc_repo.get_by_id_for_master(sid, m.id)
    if not svc:
        await q.answer("Услуга не найдена", show_alert=True)
        return
    appt_repo = AppointmentRepository(session)
    n = await appt_repo.count_booked_for_service(sid, m.id)
    extra = ""
    if n:
        extra = f"\n\nСейчас по этой услуге есть {n} активных записей — удалить нельзя, пока они не отменены."
    await q.message.edit_text(
        f"Удалить услугу «{svc.name}»?{extra}",
        reply_markup=master_service_delete_confirm_kb(sid),
    )
    await q.answer()


@router.callback_query(F.data.startswith("mst:y:"))
async def cb_delete_service_confirm(q: CallbackQuery, session: AsyncSession, state: FSMContext, role: str) -> None:
    await state.clear()
    if role != "master":
        await q.answer("Нет доступа", show_alert=True)
        return
    m = await _master(session, q.from_user.id)
    if not m:
        await q.answer("Нет доступа", show_alert=True)
        return
    try:
        sid = int(q.data.split(":")[2])
    except (IndexError, ValueError):
        await q.answer()
        return
    appt_repo = AppointmentRepository(session)
    n = await appt_repo.count_booked_for_service(sid, m.id)
    if n:
        await q.answer(
            "Нельзя удалить: есть активные записи по этой услуге. Отмените их в «Мои записи».",
            show_alert=True,
        )
        return
    svc_repo = ServiceRepository(session)
    svc = await svc_repo.get_by_id_for_master(sid, m.id)
    if not svc:
        await q.answer("Уже удалено", show_alert=True)
        return
    await svc_repo.delete(svc)
    svcs = await svc_repo.list_for_master(m.id)
    if not svcs:
        await q.message.edit_text(
            "Услуга удалена. Список пуст — добавьте новую через «Добавить услугу».",
            reply_markup=master_settings_back_kb(),
        )
    else:
        await q.message.edit_text(
            "Услуга удалена. Ваши услуги:",
            reply_markup=master_services_manage_kb(svcs),
        )
    await q.answer()


@router.callback_query(F.data == "mst:team")
async def cb_salon_team(q: CallbackQuery, session: AsyncSession, state: FSMContext, role: str) -> None:
    await state.clear()
    if role != "master":
        await q.answer("Нет доступа", show_alert=True)
        return
    m = await _master(session, q.from_user.id)
    if not m or not m.is_salon_owner:
        await q.answer("Только владелец салона", show_alert=True)
        return
    srepo = SalonRepository(session)
    salon = await srepo.get_by_id(m.salon_id)
    if not salon or salon.mode != SalonMode.MULTI.value:
        await q.answer("Не применимо", show_alert=True)
        return
    await srepo.ensure_multi_invite(salon)
    await session.refresh(salon)
    from app.services.subscription_plans import get_plan
    from app.services.subscription_service import SubscriptionService

    sub = await SubscriptionService(session).get_effective(m.id)
    plan = get_plan(sub.plan_type if sub else "solo")
    me = await q.bot.get_me()
    uname = me.username or "your_bot"
    link = f"https://t.me/{uname}?start=inv_{salon.invite_token}"
    mrepo = MasterRepository(session)
    members = await mrepo.list_by_salon(salon.id)
    over = len(members) >= plan.max_masters
    lines = [
        f"Салон: {salon.name}",
        f"Мастеров в команде: {len(members)}",
        f"Лимит по тарифу: {plan.max_masters}",
        "",
        "Попросите коллегу открыть ссылку в Telegram и пройти регистрацию:",
        link if not over else "(лимит достигнут — продлите/смените тариф)",
        "",
        "После «Новая ссылка» старые приглашения перестают работать.",
    ]
    kb = InlineKeyboardBuilder()
    if not over:
        kb.row(InlineKeyboardButton(text="Новая ссылка-приглашение", callback_data="mst:newinv"))
    kb.row(InlineKeyboardButton(text="Назад", callback_data="mst:home"))
    await q.message.edit_text("\n".join(lines), reply_markup=kb.as_markup())
    await q.answer()


@router.callback_query(F.data == "mst:newinv")
async def cb_salon_new_invite(q: CallbackQuery, session: AsyncSession, state: FSMContext, role: str) -> None:
    await state.clear()
    if role != "master":
        await q.answer("Нет доступа", show_alert=True)
        return
    m = await _master(session, q.from_user.id)
    if not m or not m.is_salon_owner:
        await q.answer("Нет доступа", show_alert=True)
        return
    srepo = SalonRepository(session)
    salon = await srepo.get_by_id(m.salon_id)
    if not salon or salon.mode != SalonMode.MULTI.value:
        await q.answer("Не применимо", show_alert=True)
        return
    await srepo.rotate_invite(salon)
    me = await q.bot.get_me()
    uname = me.username or "your_bot"
    link = f"https://t.me/{uname}?start=inv_{salon.invite_token}"
    mrepo = MasterRepository(session)
    members = await mrepo.list_by_salon(salon.id)
    lines = [
        f"Салон: {salon.name}",
        f"Мастеров в команде: {len(members)}",
        "",
        "Новая ссылка для коллег:",
        link,
        "",
        "Старая ссылка больше не действует.",
    ]
    kb = InlineKeyboardBuilder()
    kb.row(InlineKeyboardButton(text="Новая ссылка-приглашение", callback_data="mst:newinv"))
    kb.row(InlineKeyboardButton(text="Назад", callback_data="mst:home"))
    await q.message.edit_text("\n".join(lines), reply_markup=kb.as_markup())
    await q.answer("Ссылка обновлена")
