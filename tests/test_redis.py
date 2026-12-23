from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, call

from redis.exceptions import ConnectionError, TimeoutError

from pydantic_output_cache.redis import RedisStorage


class RedisStorageTests(IsolatedAsyncioTestCase):
    def setUp(self):
        self.client = AsyncMock()
        self.storage = RedisStorage(self.client)

    async def test_read_write_and_delete(self):
        self.client.get.return_value = b"42"
        await self.storage.set("k", b"42", ttl=60)
        self.client.set.assert_awaited_once_with("k", b"42", ex=60)
        self.assertEqual(await self.storage.get("k"), b"42")
        self.client.get.assert_awaited_once_with("k")
        await self.storage.unlink("k")
        self.client.unlink.assert_awaited_once_with("k")

    async def test_scan_continues_through_empty_batch(self):
        self.client.scan.side_effect = [(10, []), (0, [b"k:1", b"k:2"])]
        await self.storage.delete_by_pattern("k:*")
        self.assertEqual(
            self.client.scan.await_args_list,
            [call(cursor=0, match="k:*", count=1000), call(cursor=10, match="k:*", count=1000)],
        )
        self.client.unlink.assert_awaited_once_with(b"k:1", b"k:2")

    async def test_connection_errors_and_timeouts(self):
        self.client.get.side_effect = ConnectionError
        self.client.set.side_effect = TimeoutError
        self.client.unlink.side_effect = ConnectionError
        self.client.scan.side_effect = TimeoutError
        self.assertIsNone(await self.storage.get("k"))
        await self.storage.set("k", b"42", ttl=60)
        await self.storage.unlink("k")
        await self.storage.delete_by_pattern("k:*")
