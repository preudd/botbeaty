from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.constants import Channel
from app.models import Client, ClientIdentity


class ClientRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_by_channel_id(self, channel: Channel | str, external_id: int) -> Client | None:
        ch = channel.value if isinstance(channel, Channel) else channel
        stmt = (
            select(Client)
            .join(ClientIdentity, ClientIdentity.client_id == Client.id)
            .where(ClientIdentity.channel == ch, ClientIdentity.external_id == external_id)
            .options(selectinload(Client.identities))
        )
        r = await self._session.execute(stmt)
        return r.scalars().first()

    async def get_by_telegram_id(self, telegram_id: int) -> Client | None:
        return await self.get_by_channel_id(Channel.TELEGRAM, telegram_id)

    async def get_by_vk_user_id(self, vk_user_id: int) -> Client | None:
        return await self.get_by_channel_id(Channel.VK, vk_user_id)

    async def get_identity(
        self, channel: Channel | str, external_id: int,
    ) -> ClientIdentity | None:
        ch = channel.value if isinstance(channel, Channel) else channel
        r = await self._session.execute(
            select(ClientIdentity).where(
                ClientIdentity.channel == ch,
                ClientIdentity.external_id == external_id,
            ),
        )
        return r.scalars().first()

    async def ensure_identity(
        self,
        client: Client,
        channel: Channel | str,
        external_id: int,
    ) -> ClientIdentity:
        existing = await self.get_identity(channel, external_id)
        if existing:
            return existing
        ch = channel.value if isinstance(channel, Channel) else channel
        ident = ClientIdentity(client_id=client.id, channel=ch, external_id=external_id)
        self._session.add(ident)
        await self._session.flush()
        if ident not in client.identities:
            client.identities.append(ident)
        return ident

    async def add(self, client: Client) -> Client:
        self._session.add(client)
        await self._session.flush()
        return client

    async def delete_by_channel_id(self, channel: Channel | str, external_id: int) -> bool:
        client = await self.get_by_channel_id(channel, external_id)
        if not client:
            return False
        await self._session.delete(client)
        return True
