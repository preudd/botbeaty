from enum import StrEnum


class AppointmentStatus(StrEnum):
    BOOKED = "booked"
    CANCELLED = "cancelled"
    COMPLETED = "completed"


class SubscriptionStatus(StrEnum):
    TRIAL = "trial"
    ACTIVE = "active"
    EXPIRED = "expired"


class PaymentStatus(StrEnum):
    PENDING = "pending"
    SUCCEEDED = "succeeded"
    CANCELLED = "cancelled"


class SalonMode(StrEnum):
    SOLO = "solo"
    MULTI = "multi"


class PlanType(StrEnum):
    SOLO = "solo"
    SMALL_SALON = "small_salon"
    BIG_SALON = "big_salon"


class Channel(StrEnum):
    TELEGRAM = "telegram"
    VK = "vk"
