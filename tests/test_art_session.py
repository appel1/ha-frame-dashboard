"""Tests for asynchronous Art Mode connection management."""

import asyncio
import sys
import threading
import types
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = (
    Path(__file__).resolve().parents[1]
    / "custom_components"
    / "frame_dashboard"
)

package = types.ModuleType("frame_dashboard")
package.__path__ = [str(ROOT)]
sys.modules.setdefault("frame_dashboard", package)

from frame_dashboard.art_session import ArtSession


class ArtSessionTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.hass = Mock()
        self.hass.async_add_executor_job.side_effect = (
            lambda function, *args:
            asyncio.get_running_loop().run_in_executor(
                None, function, *args
            )
        )

        patcher = patch(
            "frame_dashboard.art_session.ArtClient"
        )
        self.client_factory = patcher.start()
        self.addCleanup(patcher.stop)

        self.client = self.client_factory.return_value

    async def test_reuses_connection(self):
        self.client.current.return_value = "current"
        self.client.available.return_value = ["artwork"]

        async with ArtSession(self.hass, "test-tv") as session:
            self.assertEqual(
                await session.run("current"),
                "current",
            )
            self.assertEqual(
                await session.run("available"),
                ["artwork"],
            )

        self.client_factory.assert_called_once_with("test-tv")
        self.client.__enter__.assert_called_once()
        self.client.__exit__.assert_called_once()

    async def test_open_failure_closes_connection(self):
        self.client.__enter__.side_effect = OSError(
            "Connection failed"
        )

        with self.assertRaises(OSError):
            async with ArtSession(self.hass, "test-tv"):
                self.fail("Session should not open")

        self.client.__exit__.assert_called_once()

    async def test_body_failure_closes_connection(self):
        with self.assertRaisesRegex(RuntimeError, "Storage failed"):
            async with ArtSession(self.hass, "test-tv"):
                raise RuntimeError("Storage failed")

        self.client.__exit__.assert_called_once()

    async def test_operation_failure_closes_connection(self):
        self.client.current.side_effect = TimeoutError()

        with self.assertRaises(TimeoutError):
            async with ArtSession(self.hass, "test-tv") as session:
                await session.run("current")

        self.client.__exit__.assert_called_once()

    async def test_cancellation_waits_for_operation(self):
        started = asyncio.Event()
        release = threading.Event()
        loop = asyncio.get_running_loop()

        def upload():
            loop.call_soon_threadsafe(started.set)
            if not release.wait(timeout=5):
                raise TimeoutError("Test operation timed out")

        self.client.upload.side_effect = upload

        async def publish():
            async with ArtSession(self.hass, "test-tv") as session:
                await session.run("upload")

        task = asyncio.create_task(publish())

        try:
            await asyncio.wait_for(started.wait(), timeout=5)

            task.cancel()
            await asyncio.sleep(0)

            self.assertFalse(task.done())
            self.client.__exit__.assert_not_called()
        finally:
            release.set()

            with self.assertRaises(asyncio.CancelledError):
                await asyncio.wait_for(task, timeout=5)

        self.client.__exit__.assert_called_once()

    async def test_cancellation_waits_for_open(self):
        started = asyncio.Event()
        release = threading.Event()
        loop = asyncio.get_running_loop()

        def open_connection():
            loop.call_soon_threadsafe(started.set)
            if not release.wait(timeout=5):
                raise TimeoutError("Test operation timed out")

        self.client.__enter__.side_effect = open_connection

        async def publish():
            async with ArtSession(self.hass, "test-tv"):
                self.fail("Cancelled session should not be entered")

        task = asyncio.create_task(publish())

        try:
            await asyncio.wait_for(started.wait(), timeout=5)

            task.cancel()
            await asyncio.sleep(0)

            self.assertFalse(task.done())
            self.client.__exit__.assert_not_called()
        finally:
            release.set()

            with self.assertRaises(asyncio.CancelledError):
                await asyncio.wait_for(task, timeout=5)

        self.client.__exit__.assert_called_once()

    async def test_operation_requires_open_session(self):
        session = ArtSession(self.hass, "test-tv")

        with self.assertRaisesRegex(RuntimeError, "not open"):
            await session.run("current")


if __name__ == "__main__":
    unittest.main()
