import logging

from aiogram import F, Router
from aiogram.filters import Command, CommandObject, CommandStart, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.handlers.client_booking import start_booking_flow
from app.bot.keyboards.reply import MASTER_MAIN_MENU_TEXTS, master_main_kb
from app.bot.states.master_reg import MasterJoinStates
from app.bot.states.privacy import DeleteMeStates
from app.core.config import settings
from app.core.legal_copy import PRIVACY_POLICY_URL, SUPPORT_TELEGRAM_USERNAME, privacy_command_text
from app.core.constants import SalonMode
from app.repositories.master_repo import MasterRepository
from app.repositories.salon_repo import SalonRepository
from app.services.client_privacy import delete_client_and_related, load_client
from app.services.db_wipe import wipe_all_business_data
from app.services.master_onboarding import MasterOnboardingService
from app.services.subscription_service import SubscriptionService
from app.utils.slug import is_valid_slug

log = logging.getLogger(__name__)

router = Router(name="common")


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
            "Эта команда для клиентов записи. Вы зарегистрированы как мастер.\n"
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
            await message.answer(
                "Меню мастера.\n"
                "Без второго Telegram: кнопка «Как видит клиент» или команда /preview_client — "
                "тот же сценарий, что по вашей ссылке.",
                reply_markup=master_main_kb(),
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
            await message.answer("Вы уже зарегистрированы.", reply_markup=master_main_kb())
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
        reply_markup=master_main_kb(),
    )


@router.message(MasterJoinStates.waiting_slug)
async def join_slug_need_text(message: Message) -> None:
    await message.answer("Пришлите код ссылки текстом или /cancel.")
