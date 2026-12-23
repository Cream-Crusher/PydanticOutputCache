from contextlib import suppress
from functools import wraps
from inspect import signature
from typing import Protocol, get_type_hints

from pydantic import TypeAdapter, ValidationError


class CacheStorage(Protocol):
    async def get(self, key: str) -> bytes | str | None: ...
    async def set(self, key: str, value: bytes | str, ttl: int) -> None: ...
    async def unlink(self, key: str) -> None: ...
    async def delete_by_pattern(self, pattern: str) -> None: ...


def _arguments(method_signature, args, kwargs) -> dict:
    bound = method_signature.bind(*args, **kwargs)
    bound.apply_defaults()
    return bound.arguments


def _format_key(template: str, arguments: dict) -> str:
    key = template.format_map(arguments)
    if key.startswith("*") or key.count("*") != template.count("*"):
        raise ValueError("Only the template may contain a wildcard after a prefix")
    if "?" in key or "[" in key or "]" in key or "\\" in key:
        raise ValueError("Only '*' is supported in cache patterns")
    return key


class PydanticOutputCache:
    def __init__(self, storage: CacheStorage):
        self.storage = storage

    def cached(self, key: str, ttl: int = 300):
        if ttl < 0:
            raise ValueError("ttl must be positive")
        if "*" in key:
            raise ValueError("A query requires an exact cache key")

        def decorate(func):
            method_signature = signature(func)
            return_type = get_type_hints(func)["return"]
            adapter = TypeAdapter(return_type)

            @wraps(func)
            async def wrapper(*args, **kwargs):
                arguments = _arguments(method_signature, args, kwargs)
                cache_key = _format_key(key, arguments)

                cached = await self.storage.get(cache_key)
                if cached is not None:
                    with suppress(ValidationError):
                        return adapter.validate_json(cached)

                result = await func(*args, **kwargs)
                result = adapter.validate_python(result)
                if result:
                    await self.storage.set(cache_key, adapter.dump_json(result), ttl)
                return result

            return wrapper

        return decorate

    def invalidate_cache(self, key: str, *more_keys: str):
        templates = (key, *more_keys)

        def decorate(func):
            method_signature = signature(func)

            @wraps(func)
            async def wrapper(*args, **kwargs):
                arguments = _arguments(method_signature, args, kwargs)
                keys = [_format_key(template, arguments) for template in templates]
                result = await func(*args, **kwargs)

                for cache_key in keys:
                    if "*" in cache_key:
                        await self.storage.delete_by_pattern(cache_key)
                    else:
                        await self.storage.unlink(cache_key)
                return result

            return wrapper

        return decorate
