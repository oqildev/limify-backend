from __future__ import annotations
from django.core.cache import cache
from django.utils import timezone


# Keys
def _k_online(uid: int) -> str:
    return f"presence:tutor:{uid}:online"


def _k_last_seen(uid: int) -> str:
    return f"presence:tutor:{uid}:last"


DEFAULT_TTL_SEC = 180  # 3 minutes online window


def set_online(uid: int, ttl: int | None = None) -> None:
    ttl = int(ttl or DEFAULT_TTL_SEC)
    cache.set(_k_online(uid), True, timeout=ttl)
    cache.set(_k_last_seen(uid), timezone.now().isoformat(), timeout=ttl * 24)


def set_offline(uid: int) -> None:
    cache.delete_many([_k_online(uid)])
    # keep last_seen for a while


def is_online(uid: int) -> bool:
    return bool(cache.get(_k_online(uid)))


def last_seen(uid: int) -> str | None:
    return cache.get(_k_last_seen(uid))


def get_many_online(uids: list[int]) -> dict[int, bool]:
    keys = {_k_online(uid): uid for uid in uids}
    vals = cache.get_many(list(keys.keys()))
    out: dict[int, bool] = {}
    for k, v in vals.items():
        out[keys[k]] = bool(v)
    return out
