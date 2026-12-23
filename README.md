# Pydantic Output Cache

Cache the results of async Python functions in Redis or your own storage.
A cache hit returns the annotated type, including Pydantic models and lists of
models. The storage only needs to handle JSON and key deletion.

Requires Python 3.10+ and Pydantic 2.

## Installation

For Redis, install the optional client dependency.

```bash
python -m pip install "pydantic-output-cache[redis]"
```

For a custom storage backend, use `python -m pip install pydantic-output-cache`.

## Quick start with Redis

Run this script with a local Redis server. The dictionary stands in for a
database. `UserService` caches each user by ID.

```python
import asyncio

from pydantic import BaseModel
from redis.asyncio import Redis

from pydantic_output_cache import PydanticOutputCache
from pydantic_output_cache.redis import RedisStorage


class RedisConfig(BaseModel):
    host: str = "localhost"
    port: int = 6379


class Config(BaseModel):
    redis_config: RedisConfig


config = Config(redis_config=RedisConfig())
redis_client = Redis(host=config.redis_config.host, port=config.redis_config.port)
cache = PydanticOutputCache(storage=RedisStorage(redis_client))


class UserDTO(BaseModel):
    id: int
    name: str


users_test_dict = {
    1: UserDTO(id=1, name="test_1"),
    2: UserDTO(id=2, name="test_2"),
}


class UserService:
    @cache.cached("demo:user:{user_id}", ttl=60)
    async def get_user_by_id(self, user_id: int) -> UserDTO:
        print(f"Reading user {user_id} from the dictionary")
        return users_test_dict[user_id]

    @cache.invalidate_cache("demo:user:{user_id}")
    async def update_user_by_id(self, user_id: int, name: str) -> None:
        users_test_dict[user_id].name = name


user_service = UserService()


async def main() -> None:
    print(await user_service.get_user_by_id(1))
    print(await user_service.get_user_by_id(1))  # Reads Redis

    await user_service.update_user_by_id(1, name="test_3") # Delete Redis Value by Key

    print(await user_service.get_user_by_id(1))  # Reads the updated user


if __name__ == "__main__":
    asyncio.run(main())
```

The second call to `get_user_by_id(1)` returns a `UserDTO` from Redis without
printing the dictionary message. After the update succeeds, the decorator
deletes `demo:user:1`. The next call reads the updated name `test_3` from
the dictionary. If you rerun the script within 60 seconds, the first call
may already return the cached user.

## Cache behavior

- `@cache.cached(key, ttl=300)` requires an async function with a return
  annotation that Pydantic can validate and serialize as JSON. Use a positive
  number of seconds for Redis. The decorator accepts zero, but Redis rejects it.
- On a miss or an invalid cached value, the function runs and Pydantic validates
  the result. Only truthy results are written. Values such as `None`, `False`,
  `0` and empty lists are returned without being cached.
- Key templates use Python format fields with named arguments, including
  defaults. Include every argument that can change the result, such as a
  tenant ID. Different functions sharing a key also share the cached value.
- `@cache.invalidate_cache(key, *more_keys)` deletes entries only after the
  function succeeds. Only invalidation templates allow `*`, and a prefix is
  required. Avoid glob characters in argument values.
- Redis connection errors and timeouts are suppressed. Reads then behave as
  misses and invalidation may leave stale data. Pattern deletion stops after
  at most 100 Redis SCAN calls, so large databases may require exact keys or
  shorter TTLs. The caller owns the Redis client.

## Custom storage

Pass an object implementing `CacheStorage` from `pydantic_output_cache` to
`PydanticOutputCache(storage)`. All four methods are async.

| Method | Expected behavior |
| --- | --- |
| `get(key)` | Return JSON as bytes or text, or `None` on a miss. |
| `set(key, value, ttl)` | Store the JSON value with a lifetime in seconds. |
| `unlink(key)` | Remove a single key if present. |
| `delete_by_pattern(pattern)` | Remove matching keys using `*` as the wildcard. |

## Development

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[redis]"
python -m unittest discover -s tests
```

The unit tests use a mock Redis client and run without a server.
