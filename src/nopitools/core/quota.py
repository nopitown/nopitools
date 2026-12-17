"""Daily limits, counted in generated outputs and stored in Redis."""

from datetime import UTC, date, datetime

from redis.exceptions import RedisError

from ..config import Settings

TTL_SECONDS = 48 * 3600

# Checks both counters first and only then increments both, in one atomic
# step inside Redis. Two requests arriving together can't both slip under
# the limit, and a request that is too big changes nothing. The expiry is
# set only when a counter is created (its value equals `units` right after
# INCRBY), so later requests don't push it back.
RESERVE = """
local units = tonumber(ARGV[1])
local ip_used = tonumber(redis.call('GET', KEYS[1]) or '0')
local total_used = tonumber(redis.call('GET', KEYS[2]) or '0')
if ip_used + units > tonumber(ARGV[2]) then return 1 end
if total_used + units > tonumber(ARGV[3]) then return 2 end
if redis.call('INCRBY', KEYS[1], units) == units then
  redis.call('EXPIRE', KEYS[1], ARGV[4])
end
if redis.call('INCRBY', KEYS[2], units) == units then
  redis.call('EXPIRE', KEYS[2], ARGV[4])
end
return 0
"""


class QuotaExceeded(Exception):
    pass


class QuotaUnavailable(Exception):
    pass


def utc_today() -> date:
    return datetime.now(UTC).date()


def ip_key(ip: str, day: date | None = None) -> str:
    return f"quota:{(day or utc_today()).isoformat()}:ip:{ip}"


def total_key(day: date | None = None) -> str:
    return f"quota:{(day or utc_today()).isoformat()}:total"


async def reserve(redis, settings: Settings, ip: str, units: int) -> None:
    """Reserve `units` outputs for `ip` today, or raise."""
    day = utc_today()
    try:
        result = await redis.eval(
            RESERVE,
            2,
            ip_key(ip, day),
            total_key(day),
            units,
            settings.daily_limit_per_ip,
            settings.daily_limit_total,
            TTL_SECONDS,
        )
    except (RedisError, OSError) as e:
        raise QuotaUnavailable("Limits store unavailable") from e
    if result == 1:
        raise QuotaExceeded("Daily limit for this IP reached")
    if result == 2:
        raise QuotaExceeded("Daily total limit reached")
