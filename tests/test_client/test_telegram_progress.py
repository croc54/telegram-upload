
import asyncio
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from telethon.errors import FloodWaitError, MessageNotModifiedError

from telegram_upload.client.telegram_progress import TelegramProgressReporter


class TestTelegramProgressReporter(unittest.IsolatedAsyncioTestCase):

    def setUp(self):
        self.client = MagicMock()
        self.entity = "chat"
        self.message = MagicMock()
        self.client.send_message = AsyncMock(return_value=self.message)
        self.message.edit = AsyncMock()
        self.message.delete = AsyncMock()

        self.reporter = TelegramProgressReporter(
            self.client,
            self.entity,
            "file.bin",
            1000,
        )

    async def test_start_sends_one_message(self):
        with patch(
            "telegram_upload.client.telegram_progress.time.monotonic",
            return_value=100.0,
        ):
            result = await self.reporter.start()

        self.assertIs(self.message, result)
        self.assertIs(self.message, self.reporter.message)
        self.client.send_message.assert_awaited_once()

        args = self.client.send_message.await_args.args
        self.assertEqual(self.entity, args[0])
        self.assertIn("Uploading", args[1])
        self.assertIn("0%", args[1])

    async def test_update_is_throttled(self):
        with patch(
            "telegram_upload.client.telegram_progress.time.monotonic",
            side_effect=[100.0, 100.5, 102.1],
        ):
            await self.reporter.start()
            await self.reporter.update(100, 1000)
            await self.reporter.update(200, 1000)

        self.message.edit.assert_awaited_once()

    async def test_slow_upload_callbacks_are_throttled(self):
        """Frequent callbacks should not cause frequent Telegram edits."""
        times = [
            100.0,  # start
            100.05,
            100.10,
            100.15,
            100.20,
            100.25,
            100.30,
            100.35,
            100.40,
            102.05,
        ]

        with patch(
            "telegram_upload.client.telegram_progress.time.monotonic",
            side_effect=times,
        ):
            await self.reporter.start()

            for current in range(100, 900, 100):
                await self.reporter.update(current, 1000)

            await self.reporter.update(900, 1000)

        self.message.edit.assert_awaited_once()

    async def test_update_at_100_percent_is_not_delayed(self):
        with patch(
            "telegram_upload.client.telegram_progress.time.monotonic",
            side_effect=[100.0, 100.1],
        ):
            await self.reporter.start()
            await self.reporter.update(1000, 1000)

        self.message.edit.assert_awaited_once()
        self.assertIn("100%", self.message.edit.await_args.args[0])

    async def test_progress_does_not_go_backwards(self):
        with patch(
            "telegram_upload.client.telegram_progress.time.monotonic",
            side_effect=[100.0, 103.0],
        ):
            await self.reporter.start()
            await self.reporter.update(500, 1000)
            await self.reporter.update(400, 1000)

        self.message.edit.assert_awaited_once()

    async def test_identical_message_is_not_edited_twice(self):
        self.reporter.update_interval = 0

        with patch(
            "telegram_upload.client.telegram_progress.time.monotonic",
            return_value=101.0,
        ):
            await self.reporter.start()
            await self.reporter.update(500, 1000)
            await self.reporter.update(500, 1000)

        self.message.edit.assert_awaited_once()

    async def test_concurrent_identical_updates_do_not_duplicate_edit(self):
        self.reporter.update_interval = 0

        with patch(
            "telegram_upload.client.telegram_progress.time.monotonic",
            return_value=103.0,
        ):
            await self.reporter.start()

            await asyncio.gather(
                self.reporter.update(500, 1000),
                self.reporter.update(500, 1000),
                self.reporter.update(500, 1000),
            )

        self.message.edit.assert_awaited_once()

    async def test_message_not_modified_is_suppressed(self):
        self.message.edit = AsyncMock(
            side_effect=MessageNotModifiedError(None)
        )

        with patch(
            "telegram_upload.client.telegram_progress.time.monotonic",
            side_effect=[100.0, 103.0],
        ):
            await self.reporter.start()
            await self.reporter.update(500, 1000)

        self.message.edit.assert_awaited_once()
        self.assertEqual(500, self.reporter.last_current)

    async def test_flood_wait_is_suppressed_and_delays_next_update(self):
        self.message.edit = AsyncMock(
            side_effect=FloodWaitError(None, 5)
        )

        with patch(
            "telegram_upload.client.telegram_progress.time.monotonic",
            side_effect=[100.0, 103.0, 103.0, 104.0],
        ):
            await self.reporter.start()

            # Telegram rejects this edit and requests a five-second wait.
            await self.reporter.update(500, 1000)

            # This update must be suppressed during the wait.
            await self.reporter.update(600, 1000)

        self.message.edit.assert_awaited_once()

    async def test_finish_deletes_message(self):
        await self.reporter.start()
        await self.reporter.finish()

        self.message.delete.assert_awaited_once()
        self.assertIsNone(self.reporter.message)

    async def test_fail_keeps_message(self):
        await self.reporter.start()
        await self.reporter.fail("Network error")

        text = self.message.edit.await_args.args[0]
        self.assertIn("Upload failed", text)
        self.assertIn("Network error", text)
        self.assertIs(self.message, self.reporter.message)

    async def test_filename_and_error_are_html_escaped(self):
        reporter = TelegramProgressReporter(
            self.client,
            self.entity,
            "<script>.bin",
            1000,
        )

        await reporter.start()
        await reporter.fail("<b>Network error</b>")

        text = self.message.edit.await_args.args[0]

        self.assertIn("&lt;script&gt;.bin", text)
        self.assertIn("&lt;b&gt;Network error&lt;/b&gt;", text)
        self.assertNotIn("<script>", text)

    def test_format_helpers(self):
        self.assertEqual("0 B", self.reporter._format_bytes(0))
        self.assertEqual("1.00 KiB", self.reporter._format_bytes(1024))
        self.assertEqual("1.00 MiB", self.reporter._format_bytes(1024 ** 2))

        self.assertEqual("5s", self.reporter._format_duration(5))
        self.assertEqual("1m 05s", self.reporter._format_duration(65))
        self.assertEqual("1h 01m", self.reporter._format_duration(3660))
        self.assertEqual("—", self.reporter._format_duration(None))


if __name__ == "__main__":
    unittest.main()
