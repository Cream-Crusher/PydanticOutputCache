from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock

from pydantic import BaseModel, ValidationError

from pydantic_output_cache import CacheStorage, PydanticOutputCache


class User(BaseModel):
    id: int


class CacheTests(IsolatedAsyncioTestCase):
    def setUp(self):
        self.storage = AsyncMock(spec=CacheStorage)
        self.storage.get.return_value = None
        self.cache = PydanticOutputCache(self.storage)

    async def test_round_trip_with_default_and_named_arguments(self):
        calls = []

        @self.cache.cached("users:{page}", ttl=60)
        async def users(page: int = 1) -> list[User]:
            calls.append(page)
            return [User(id=page)]

        first = await users()
        key, value, ttl = self.storage.set.await_args.args
        self.assertEqual((key, ttl), ("users:1", 60))
        self.assertIsInstance(value, bytes)
        for cached in (value, value.decode()):
            self.storage.get.return_value = cached
            result = await users(page=1)
            self.assertEqual(result, first)
            self.assertIsInstance(result[0], User)
        self.assertEqual(calls, [1])
        self.storage.get.assert_awaited_with("users:1")
        self.storage.set.assert_awaited_once()

    async def test_invalid_cache_entry_is_replaced(self):
        self.storage.get.return_value = b'{"id":"invalid"}'

        @self.cache.cached("user:{uid}")
        async def user(uid: int) -> User:
            return User(id=uid)

        self.assertEqual(await user(7), User(id=7))
        self.storage.set.assert_awaited_once_with("user:7", b'{"id":7}', 300)

    async def test_invalid_function_result_is_rejected(self):
        @self.cache.cached("user")
        async def user() -> User:
            return {}

        with self.assertRaises(ValidationError):
            await user()
        self.storage.set.assert_not_awaited()

    async def test_falsy_result_skips_write(self):
        @self.cache.cached("users")
        async def users() -> list[User]:
            return []

        self.assertEqual(await users(), [])
        self.storage.set.assert_not_awaited()

    async def test_invalidation_after_success_only(self):
        @self.cache.invalidate_cache("user:{uid}", "users:*")
        async def update(uid: int) -> int:
            if uid < 0:
                raise ValueError
            return uid

        with self.assertRaises(ValueError):
            await update(-1)
        self.storage.unlink.assert_not_awaited()
        self.storage.delete_by_pattern.assert_not_awaited()

        self.assertEqual(await update(5), 5)
        self.storage.unlink.assert_awaited_once_with("user:5")
        self.storage.delete_by_pattern.assert_awaited_once_with("users:*")

    async def test_wildcards_in_arguments_are_rejected_before_mutation(self):
        @self.cache.invalidate_cache("user:{uid}")
        async def update(uid: str):
            self.fail("mutation ran with an invalid key")

        for uid in ("*", "?", "[1]", "\\"):
            with self.subTest(uid=uid), self.assertRaises(ValueError):
                await update(uid)

    def test_invalid_decorator_arguments(self):
        with self.assertRaises(ValueError):
            self.cache.cached("user:*")
        with self.assertRaises(ValueError):
            self.cache.cached("user", ttl=-1)
