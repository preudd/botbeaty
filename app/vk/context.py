from __future__ import annotations

import logging
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.session import async_session_factory
from app.services.chat_proxy_service import ChatProxyService
from app.services.role_resolver import resolve_role
from app.vk.fsm_storage import VkFsmStorage

log = logging.getLogger(__name__)


class VkContext:
    def __init__(
        self,
        *,
        session: AsyncSession,
        redis: Any,
        fsm: VkFsmStorage,
        chat_proxy: ChatProxyService,
        peer_id: int,
        user_id: int,
        role: str,
        master,
        vk_api: Any = None,
    ) -> None:
        self.session = session
        self.redis = redis
        self.fsm = fsm
        self.chat_proxy = chat_proxy
        self.peer_id = peer_id
        self.user_id = user_id
        self.role = role
        self.master = master
        self.vk_api = vk_api


async def build_vk_context(peer_id: int, user_id: int, redis: Any, fsm: VkFsmStorage) -> VkContext:
    from app.core.constants import Channel

    session = async_session_factory()
    await session.__aenter__()
    chat_proxy = ChatProxyService(redis)
    resolved = await resolve_role(session, channel=Channel.VK, external_id=user_id)
    return VkContext(
        session=session,
        redis=redis,
        fsm=fsm,
        chat_proxy=chat_proxy,
        peer_id=peer_id,
        user_id=user_id,
        role=resolved.role,
        master=resolved.master,
    )


async def close_vk_context(ctx: VkContext) -> None:
    try:
        await ctx.session.commit()
    except Exception:
        await ctx.session.rollback()
        raise
    finally:
        await ctx.session.close()
