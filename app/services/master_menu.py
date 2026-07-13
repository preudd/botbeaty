from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.keyboards.reply import master_expired_kb, master_main_kb
from app.core.config import settings
from app.models import Master
from app.services.subscription_service import SubscriptionService


async def master_reply_kb(session: AsyncSession, master: Master):
    sub_svc = SubscriptionService(session)
    sub = await sub_svc.get_effective(master.id)
    if not sub_svc.allows_booking(sub):
        return master_expired_kb(local_dev=settings.local_dev)
    return master_main_kb(local_dev=settings.local_dev)
