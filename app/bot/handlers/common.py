import logging

from aiogram import F, Router
from aiogram.filters import Command, CommandObject, CommandStart, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.handlers.client_booking import start_booking_flow
from app.bot.keyboards.inline import client_reset_confirm_kb, test_reset_confirm_kb
from app.bot.keyboards.reply import (
    CLIENT_RESET_MENU_TEXT,
    MASTER_MAIN_MENU_TEXTS,
    TEST_RESET_MENU_TEXT,
    master_main_kb,
)
from app.bot.states.master_reg import MasterJoinStates
from app.bot.states.privacy import DeleteMeStates
from app.core.config import settings
from app.core.legal_copy import PRIVACY_POLICY_URL, SUPPORT_TELEGRAM_USERNAME, privacy_command_text
from app.core.constants import SalonMode
from app.repositories.master_repo import MasterRepository
from app.repositories.salon_repo import SalonRepository
from app.services.client_privacy import delete_client_and_related, load_client
from app.services.db_wipe import wipe_all_business_data
from app.services.master_menu import master_reply_kb
from app.services.master_onboarding import MasterOnboardingService
from app.services.subscription_service import SubscriptionService
from app.services.test_reset import reset_telegram_user_for_testing
from app.utils.slug import is_valid_slug

log = logging.getLogger(__name__)

router = Router(name="common")

_CLIENT_RESET_ASK_TEXT = (
    "👤 Сброс клиентских данных\n\n"
    "Будут удалены согласие на обработку ПДн, имя, телефон и все ваши записи как клиента.\n"
    "Профиль мастера (если есть) не затрагивается."
)


def _client_reset_done_text(*, deleted: bool, is_master: bool) -> str:
    if is_master:
        tail = (
            "\n\nПрофиль мастера не затронут. "
            "Откройте ссылку на запись снова или «Как видит клиент»."
        )
    else:
        tail = "\n\nОткройте ссылку мастера на запись ещё раз."
    if deleted:
        return "Клиентские данные сброшены." + tail
    return "Отдельного профиля клиента не было — экран согласия покажется при записи." + tail


async def _ask_client_reset(message: Message) -> None:
    await message.answer(_CLIENT_RESET_ASK_TEXT, reply_markup=client_reset_confirm_kb())


async def _run_client_reset(
    session: AsyncSession,
    state: FSMContext,
    telegram_id: int,
) -> tuple[bool, bool]:
    """Удаляет клиентский профиль. Возвращает (deleted, is_master)."""
    is_master = await MasterRepository(session).get_by_telegram_id(telegram_id) is not None
    await state.clear()
    deleted = await delete_client_and_related(session, telegram_id)
    await session.commit()
    return deleted, is_master


@router.message(Command("cancel"))
async def cmd_cancel(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer("Отменено.")


@router.message(Command("privacy"))
async def cmd_privacy(message: Message) -> None:
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="📄 Политика", url=PRIVACY_POLICY_URL)],
            [
                InlineKeyboardButton(
                    text="💬 Поддержка",
                    url=f"https://t.me/{SUPPORT_TELEGRAM_USERNAME}",
                )
            ],
        ],
    )
    await message.answer(privacy_command_text(), reply_markup=kb)


@router.message(Command("delete_me"))
async def cmd_delete_me(message: Message, session: AsyncSession, state: FSMContext) -> None:
    masters = MasterRepository(session)
    if await masters.get_by_telegram_id(message.from_user.id):
        await message.answer(
            "Эта команда для клиентов записи. Вы зарегистрированы как мастер.\n\n"
            "Чтобы заново пройти сценарий клиента (экран согласия ПДн), отправьте "
            "/client_reset — удалится только клиентский профиль, мастерский не затронут.\n\n"
            f"Вопросы по персональным данным — @{SUPPORT_TELEGRAM_USERNAME}.",
        )
        return
    cl = await load_client(session, message.from_user.id)
    if not cl:
        await message.answer(
            "У вас нет сохранённых данных в боте.\n"
            "Профиль клиента появляется после согласия на обработку данных или при записи.",
        )
        return
    await state.set_state(DeleteMeStates.confirm)
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="✅ Да, удалить всё", callback_data="pdn:del_yes")],
            [InlineKeyboardButton(text="Отмена", callback_data="pdn:del_no")],
        ],
    )
    await message.answer(
        "Удалить все ваши данные в боте? Это действие необратимо.\n\n"
        "Будут удалены ваш профиль клиента и все связанные записи.",
        reply_markup=kb,
    )


@router.callback_query(DeleteMeStates.confirm, F.data == "pdn:del_no")
async def delete_me_cancel(q: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await q.message.edit_text("Отменено.")
    await q.answer()


@router.callback_query(DeleteMeStates.confirm, F.data == "pdn:del_yes")
async def delete_me_confirmed(q: CallbackQuery, session: AsyncSession, state: FSMContext) -> None:
    masters = MasterRepository(session)
    if await masters.get_by_telegram_id(q.from_user.id):
        await state.clear()
        await q.answer("Для мастеров эта операция недоступна.", show_alert=True)
        return
    deleted = await delete_client_and_related(session, q.from_user.id)
    await state.clear()
    if deleted:
        text = "Ваши данные удалены. При следующей записи снова появится экран согласия."
    else:
        text = "Данные не найдены (возможно, уже удалены)."
    await q.message.edit_text(text)
    await q.answer()


@router.message(Command("client_reset"))
async def cmd_client_reset(message: Message, session: AsyncSession, state: FSMContext) -> None:
    """Сброс профиля клиента — снова экран согласия ПДн (LOCAL_DEV: с подтверждением)."""
    if settings.local_dev:
        await _ask_client_reset(message)
        return
    try:
        deleted, is_master = await _run_client_reset(session, state, message.from_user.id)
    except Exception:
        log.exception("client_reset_failed user_id=%s", message.from_user.id)
        await session.rollback()
        await message.answer("Ошибка сброса. Попробуйте /client_reset ещё раз.")
        return
    await message.answer(_client_reset_done_text(deleted=deleted, is_master=is_master))


@router.message(F.text == CLIENT_RESET_MENU_TEXT)
async def menu_client_reset_entry(message: Message) -> None:
    if not settings.local_dev:
        await message.answer("Доступно только в режиме LOCAL_DEV.")
        return
    await _ask_client_reset(message)


@router.callback_query(F.data == "client_reset:ask")
async def cb_client_reset_ask(q: CallbackQuery) -> None:
    if not settings.local_dev:
        await q.answer("Недоступно", show_alert=True)
        return
    if q.message:
        await q.message.answer(_CLIENT_RESET_ASK_TEXT, reply_markup=client_reset_confirm_kb())
    await q.answer()


@router.callback_query(F.data == "client_reset:no")
async def cb_client_reset_cancel(q: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    if q.message:
        await q.message.edit_text("Сброс клиентских данных отменён.")
    await q.answer()


@router.callback_query(F.data == "client_reset:yes")
async def cb_client_reset_confirm(
    q: CallbackQuery,
    session: AsyncSession,
    state: FSMContext,
) -> None:
    if not settings.local_dev:
        await q.answer("Недоступно", show_alert=True)
        return
    data = await state.get_data()
    master_id = data.get("master_id")
    try:
        deleted, is_master = await _run_client_reset(session, state, q.from_user.id)
    except Exception:
        log.exception("client_reset_failed user_id=%s", q.from_user.id)
        await session.rollback()
        await q.answer("Ошибка сброса.", show_alert=True)
        return

    text = _client_reset_done_text(deleted=deleted, is_master=is_master)
    if q.message:
        await q.message.edit_text(text)
    await q.answer("Сброшено")

    if master_id and q.message:
        from app.bot.handlers.client_booking import start_booking_flow

        master = await MasterRepository(session).get_by_id(int(master_id))
        if master:
            await start_booking_flow(q.message, session, state, master)


@router.message(
    ~StateFilter(None),
    F.text.in_(MASTER_MAIN_MENU_TEXTS),
)
async def unstick_on_menu_button(message: Message, state: FSMContext) -> None:
    """If a FSM state is active but the user pressed a main-menu reply button,
    clear the stuck state so the button's real handler can run on the next try."""
    await state.clear()
    await message.answer("Предыдущее действие отменено. Нажмите кнопку ещё раз.")


def _is_admin(user_id: int) -> bool:
    return settings.admin_telegram_id is not None and user_id == settings.admin_telegram_id


@router.message(Command("deletebd"))
@router.message(Command("deletedb"))
async def cmd_delete_all_db_data(message: Message, session: AsyncSession, state: FSMContext) -> None:
    """Сброс всех данных для тестов (только при LOCAL_DEV=true + admin)."""
    if not settings.local_dev:
        await message.answer("Команда выключена (LOCAL_DEV != true).")
        return
    if not _is_admin(message.from_user.id):
        log.warning("deletedb_denied user_id=%s", message.from_user.id)
        await message.answer("Нет доступа.")
        return
    await state.clear()
    await wipe_all_business_data(session)
    await message.answer(
        "Готово: база очищена (мастера, салоны, записи, клиенты и т.д.).\n"
        "Схема таблиц сохранена. Зарегистрируйтесь снова: /master\n\n"
        "Если FSM «завис» в Redis, перезапустите бота."
    )


@router.message(CommandStart())
async def cmd_start(
    message: Message,
    session: AsyncSession,
    state: FSMContext,
    command: CommandObject,
) -> None:
    await state.clear()
    raw = (command.args or "").strip()
    slug = raw.lower()
    masters = MasterRepository(session)
    # Если есть параметр start=... — всегда считаем это клиентским входом
    # (в т.ч. когда мастер открывает ссылку на запись).
    if not slug:
        me = await masters.get_by_telegram_id(message.from_user.id)
        if me:
            kb = await master_reply_kb(session, me)
            await message.answer(
                "Меню мастера.\n"
                "Без второго Telegram: кнопка «Как видит клиент» или команда /preview_client — "
                "тот же сценарий, что по вашей ссылке.",
                reply_markup=kb,
            )
            return
        await message.answer("Мастер? → /master\nКлиент? → откройте ссылку мастера.")
        return

    master = await masters.get_by_slug(slug)
    if master:
        sub_svc = SubscriptionService(session)
        sub = await sub_svc.get_effective(master.id)
        if not sub_svc.allows_booking(sub):
            await message.answer("Запись недоступна. Свяжитесь с мастером.")
            return
        await start_booking_flow(message, session, state, master)
        return

    if slug.startswith("inv_"):
        token = slug[4:]
        srepo = SalonRepository(session)
        salon = await srepo.get_by_invite_token(token)
        if not salon or salon.mode != SalonMode.MULTI.value:
            await message.answer("Приглашение недействительно.")
            return
        await state.set_state(MasterJoinStates.waiting_slug)
        await state.update_data(
            join_salon_id=salon.id,
            pending_name=message.from_user.full_name or "Мастер",
        )
        onb = MasterOnboardingService(session)
        suggestion = onb.suggest_slug(
            message.from_user.full_name or "master",
            message.from_user.id,
        )
        await message.answer(
            f"Приглашение в салон «{salon.name}».\n\n"
            f"Придумайте код вашей персональной ссылки на запись (латиница, цифры, _ или -).\n"
            f"Пример: {suggestion}\n\n/cancel — отмена."
        )
        return

    await message.answer("Мастер не найден.")


@router.message(Command("preview_client"))
@router.message(F.text == "Как видит клиент")
async def cmd_master_client_preview(
    message: Message,
    session: AsyncSession,
    state: FSMContext,
) -> None:
    """Тот же сценарий записи, что по deep-link; для теста без второго аккаунта."""
    await state.clear()
    mrepo = MasterRepository(session)
    master = await mrepo.get_by_telegram_id(message.from_user.id)
    if not master:
        await message.answer("Это для мастеров. Оформите /master.")
        return
    sub_svc = SubscriptionService(session)
    sub = await sub_svc.get_effective(master.id)
    if not sub_svc.allows_booking(sub):
        await message.answer(
            "Сейчас запись закрыта — так же увидит и клиент по ссылке (неактивная подписка)."
        )
        return
    await message.answer(
        "Проверка: дальше тот же диалог, что у клиента по вашей ссылке. "
        "Можно дойти до конца — запишетесь на себя. /cancel — выйти в любой момент."
    )
    await start_booking_flow(message, session, state, master, skip_pdn_consent=True)


## /master onboarding реализован в `master_onboarding_fsm.py` (FSM)


@router.message(MasterJoinStates.waiting_slug, F.text)
async def join_slug_received(message: Message, session: AsyncSession, state: FSMContext) -> None:
    if message.text == "/cancel":
        await state.clear()
        await message.answer("Отменено.")
        return
    slug = (message.text or "").strip().lower()
    if not is_valid_slug(slug):
        await message.answer("Неверный формат. a-z, 0-9, _, дефис.")
        return
    data = await state.get_data()
    name = data.get("pending_name") or message.from_user.full_name or "Мастер"
    salon_id = data.get("join_salon_id")
    if not salon_id:
        await message.answer("Сессия устарела. Попросите новую ссылку у владельца салона.")
        await state.clear()
        return
    onb = MasterOnboardingService(session)
    try:
        m = await onb.register_invited_master(
            telegram_id=message.from_user.id,
            name=name,
            username=message.from_user.username,
            slug=slug,
            salon_id=int(salon_id),
        )
    except ValueError as e:
        if str(e) == "slug_taken":
            await message.answer("Этот slug занят. Другой.")
            return
        if str(e) == "already_registered":
            await state.clear()
            existing = await MasterRepository(session).get_by_telegram_id(message.from_user.id)
            kb = (
                await master_reply_kb(session, existing)
                if existing
                else master_main_kb(local_dev=settings.local_dev)
            )
            await message.answer("Вы уже зарегистрированы.", reply_markup=kb)
            return
        if str(e) == "invalid_salon":
            await message.answer("Салон недоступен. Попросите новую ссылку.")
            await state.clear()
            return
        await message.answer("Ошибка регистрации.")
        return

    await state.clear()
    me = await message.bot.get_me()
    uname = me.username or "your_bot"
    link = f"https://t.me/{uname}?start={m.slug}"
    await message.answer(
        f"Вы в команде салона.\nВаша ссылка на запись: {link}\n\n"
        f"Проверить как клиент: «Как видит клиент» или /preview_client.",
        reply_markup=master_main_kb(local_dev=settings.local_dev),
    )


@router.message(F.text == TEST_RESET_MENU_TEXT)
@router.message(Command("test_reset"))
async def cmd_test_reset_entry(message: Message, state: FSMContext) -> None:
    if not settings.local_dev:
        await message.answer("Доступно только в режиме LOCAL_DEV.")
        return
    await state.clear()
    await message.answer(
        "🔄 Сброс для теста\n\n"
        "Будут удалены ваш профиль мастера (услуги, график, подписка, салон) "
        "и профиль клиента (согласие ПДн, записи).\n\n"
        "После сброса можно заново пройти /master как новый пользователь.",
        reply_markup=test_reset_confirm_kb(),
    )


@router.callback_query(F.data == "test_reset:no")
async def test_reset_cancel(q: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    if q.message:
        await q.message.edit_text("Сброс отменён.")
    await q.answer()


@router.callback_query(F.data == "test_reset:yes")
async def test_reset_confirm(
    q: CallbackQuery,
    session: AsyncSession,
    state: FSMContext,
) -> None:
    if not settings.local_dev:
        await q.answer("Недоступно", show_alert=True)
        return
    await state.clear()
    try:
        changed = await reset_telegram_user_for_testing(session, q.from_user.id)
        await session.commit()
    except Exception:
        log.exception("test_reset_failed user_id=%s", q.from_user.id)
        await session.rollback()
        await q.answer("Ошибка сброса. Попробуйте ещё раз или /deletebd.", show_alert=True)
        return
    text = (
        "Готово: данные сброшены. Регистрация с нуля: /master\n\n"
        "Клиентский сценарий (согласие ПДн) — снова по ссылке на запись."
        if changed
        else "Данных не было. Начните с /master."
    )
    if q.message:
        await q.message.edit_text(text)
    await q.answer("Сброшено")


@router.message(MasterJoinStates.waiting_slug)
async def join_slug_need_text(message: Message) -> None:
    await message.answer("Пришлите код ссылки текстом или /cancel.")
