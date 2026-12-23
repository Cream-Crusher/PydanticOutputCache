from contextlib import suppress

from redis.asyncio import Redis
from redis.exceptions import ConnectionError, TimeoutError


class RedisStorage:
    def __init__(self, redis: Redis):
        self.redis = redis

    async def get(self, key: str) -> bytes | str | None:
        with suppress(ConnectionError, TimeoutError):
            return await self.redis.get(key)
        return None

    async def set(self, key: str, value: bytes | str, ttl: int) -> None:
        with suppress(ConnectionError, TimeoutError):
            await self.redis.set(key, value, ex=ttl)

    async def unlink(self, key: str) -> None:
        with suppress(ConnectionError, TimeoutError):
            await self.redis.unlink(key)

    async def delete_by_pattern(self, pattern: str) -> None:
        cursor = 0
        with suppress(ConnectionError, TimeoutError):
            for _ in range(100):
                cursor, keys = await self.redis.scan(cursor=cursor, match=pattern, count=1000)
                if keys:
                    await self.redis.unlink(*keys)
                if cursor == 0:
                    break
