import json
import logging
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.constants import PlanType, SalonMode
from app.models import Master, Salon
from app.models.service import Service
from app.repositories.master_repo import MasterRepository
from app.repositories.salon_repo import SalonRepository, generate_invite_token
from app.repositories.schedule_repo import ScheduleRepository
from app.services.subscription_service import SubscriptionService
from app.utils.slug import is_valid_slug, slugify

log = logging.getLogger(__name__)

def json_dumps(obj: object) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


@dataclass
class MasterOnboardingService:
    session: AsyncSession

    async def register_master(
        self,
        *,
        telegram_id: int,
        name: str,
        username: str | None,
        slug: str,
        org_mode: str,
        salon_display_name: str,
    ) -> Master:
        if not is_valid_slug(slug):
            raise ValueError("invalid_slug")
        if org_mode not in (SalonMode.SOLO.value, SalonMode.MULTI.value):
            raise ValueError("invalid_org_mode")

        masters = MasterRepository(self.session)
        if await masters.get_by_telegram_id(telegram_id):
            raise ValueError("already_registered")
        if await masters.slug_exists(slug):
            raise ValueError("slug_taken")

        srepo = SalonRepository(self.session)
        display = (salon_display_name or name or "Мастер")[:255]
        if org_mode == SalonMode.SOLO.value:
            salon = Salon(
                mode=SalonMode.SOLO.value,
                name=display,
                invite_token=None,
            )
        else:
            salon = Salon(
                mode=SalonMode.MULTI.value,
                name=display,
                invite_token=generate_invite_token(),
            )
        await srepo.add(salon)

        m = Master(
            telegram_id=telegram_id,
            name=name,
            username=username,
            slug=slug,
            salon_id=salon.id,
            is_salon_owner=True,
            timezone=settings.default_master_timezone,
        )
        await masters.add(m)

        sched = ScheduleRepository(self.session)
        await sched.add_default_week(m.id)

        self.session.add(
            Service(
                master_id=m.id,
                name="Консультация",
                duration_minutes=60,
                price=Decimal("1000.00"),
            )
        )
        await self.session.flush()

        sub = SubscriptionService(self.session)
        default_plan = PlanType.SOLO.value if org_mode == SalonMode.SOLO.value else PlanType.SMALL_SALON.value
        await sub.create_trial(m.id, default_plan)

        log.info("master_registered id=%s slug=%s salon_id=%s mode=%s", m.id, m.slug, salon.id, org_mode)
        return m

    async def register_master_vk(
        self,
        *,
        vk_user_id: int,
        name: str,
        slug: str,
        org_mode: str = SalonMode.SOLO.value,
    ) -> Master:
        if not is_valid_slug(slug):
            raise ValueError("invalid_slug")
        masters = MasterRepository(self.session)
        if await masters.get_by_vk_user_id(vk_user_id):
            raise ValueError("already_registered")
        if await masters.slug_exists(slug):
            raise ValueError("slug_taken")

        srepo = SalonRepository(self.session)
        salon = Salon(
            mode=org_mode,
            name=(name or "Мастер")[:255],
            invite_token=None if org_mode == SalonMode.SOLO.value else generate_invite_token(),
        )
        await srepo.add(salon)

        m = Master(
            vk_user_id=vk_user_id,
            name=name,
            username=None,
            slug=slug,
            salon_id=salon.id,
            is_salon_owner=True,
            timezone=settings.default_master_timezone,
        )
        await masters.add(m)

        sched = ScheduleRepository(self.session)
        await sched.add_default_week(m.id)

        self.session.add(
            Service(
                master_id=m.id,
                name="Консультация",
                duration_minutes=60,
                price=Decimal("1000.00"),
            )
        )
        await self.session.flush()

        default_plan = PlanType.SOLO.value
        await SubscriptionService(self.session).create_trial(m.id, default_plan)
        log.info("master_vk_registered id=%s slug=%s", m.id, m.slug)
        return m

    async def register_invited_master(
        self,
        *,
        telegram_id: int,
        name: str,
        username: str | None,
        slug: str,
        salon_id: int,
    ) -> Master:
        if not is_valid_slug(slug):
            raise ValueError("invalid_slug")

        masters = MasterRepository(self.session)
        if await masters.get_by_telegram_id(telegram_id):
            raise ValueError("already_registered")
        if await masters.slug_exists(slug):
            raise ValueError("slug_taken")

        srepo = SalonRepository(self.session)
        salon = await srepo.get_by_id(salon_id)
        if not salon or salon.mode != SalonMode.MULTI.value:
            raise ValueError("invalid_salon")

        m = Master(
            telegram_id=telegram_id,
            name=name,
            username=username,
            slug=slug,
            salon_id=salon.id,
            is_salon_owner=False,
            timezone=settings.default_master_timezone,
        )
        await masters.add(m)

        sched = ScheduleRepository(self.session)
        await sched.add_default_week(m.id)

        self.session.add(
            Service(
                master_id=m.id,
                name="Консультация",
                duration_minutes=60,
                price=Decimal("1000.00"),
            )
        )
        await self.session.flush()

        await SubscriptionService(self.session).create_trial(m.id, PlanType.SOLO.value)

        log.info("master_invited_registered id=%s salon_id=%s", m.id, salon.id)
        return m

    def suggest_slug(self, name: str, telegram_id: int) -> str:
        base = slugify(name) or "master"
        suffix = str(telegram_id % 10000)
        candidate = f"{base}_{suffix}"
        return candidate[:62]

    async def generate_unique_slug(self, base_name: str, telegram_id: int) -> str:
        base = slugify(base_name) or "master"
        masters = MasterRepository(self.session)
        # first try suggested
        cand = self.suggest_slug(base, telegram_id)
        if not await masters.slug_exists(cand):
            return cand
        # fallback with incremental suffix
        for i in range(1, 2000):
            alt = f"{base}_{telegram_id % 10000}_{i}"[:62]
            if not await masters.slug_exists(alt):
                return alt
        raise RuntimeError("slug_generation_failed")

    async def create_master_from_onboarding(
        self,
        *,
        telegram_id: int | None = None,
        vk_user_id: int | None = None,
        username: str | None = None,
        display_name: str,
        work_type: str,
        city: str,
        address: str,
        timezone: str,
        services: list[dict],
        contacts: dict[str, str],
        studio_name: str | None = None,
    ) -> Master:
        """
        Creates: Salon + Master + default schedule + services + trial subscription.
        Services must be non-empty. Напоминания клиентам всегда включены.
        """
        if not telegram_id and not vk_user_id:
            raise ValueError("no_channel_id")
        if not services:
            raise ValueError("no_services")
        org_mode = SalonMode.SOLO.value if work_type == "solo" else SalonMode.MULTI.value
        plan = PlanType.SOLO.value if work_type == "solo" else PlanType.SMALL_SALON.value

        masters = MasterRepository(self.session)
        if telegram_id and await masters.get_by_telegram_id(telegram_id):
            raise ValueError("already_registered")
        if vk_user_id and await masters.get_by_vk_user_id(vk_user_id):
            raise ValueError("already_registered")

        slug_seed = telegram_id or vk_user_id or 0
        slug = await self.generate_unique_slug(display_name, slug_seed)

        salon_label = (studio_name or display_name or "Салон")[:255]
        is_online = (address or "").strip().lower() == "онлайн"
        srepo = SalonRepository(self.session)
        salon = Salon(
            mode=org_mode,
            name=salon_label,
            city=(city or "")[:128] or None,
            address=(address or "")[:255] or None,
            is_online=is_online,
            invite_token=generate_invite_token() if org_mode == SalonMode.MULTI.value else None,
        )
        await srepo.add(salon)

        m = Master(
            telegram_id=telegram_id,
            vk_user_id=vk_user_id,
            name=(display_name or "Мастер")[:255],
            username=username,
            slug=slug,
            salon_id=salon.id,
            is_salon_owner=True,
            timezone=timezone,
            reminders_enabled=True,
            phone=contacts.get("phone") or None,
            instagram=contacts.get("instagram") or None,
            vk=contacts.get("vk") or None,
            email=contacts.get("email") or None,
            whatsapp=contacts.get("whatsapp") or None,
            contacts_json=json_dumps(contacts),
        )
        await masters.add(m)

        sched = ScheduleRepository(self.session)
        await sched.add_default_week(m.id)

        # Services
        for s in services:
            self.session.add(
                Service(
                    master_id=m.id,
                    name=str(s["name"])[:255],
                    duration_minutes=int(s["duration_minutes"]),
                    price=Decimal(str(s["price"])),
                )
            )
        await self.session.flush()

        await SubscriptionService(self.session).create_trial(m.id, plan)
        log.info("onboarding_master_created id=%s salon_id=%s", m.id, salon.id)
        return m
