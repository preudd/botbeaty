"""Утилиты VK-транспорта."""

from __future__ import annotations

import time


def vk_random_id() -> int:
    return int(time.time() * 1_000_000) % 2_000_000_000
