"""WebSocket fan-out.

Two backends:

* `local`  - in-process delivery. Enough for a single worker and needs no Redis.
* `redis`  - Redis pub/sub, so any worker can reach sockets held by another.

The published payloads are the same ones the old channel layer sent:
chat messages and `pending_count` badge updates.
"""

import asyncio
import json
import logging

import redis.asyncio as aioredis

from . import config

logger = logging.getLogger(__name__)

CHANNEL_PREFIX = 'crowpigeon:room:'


def _channel(room_id):
    return f'{CHANNEL_PREFIX}{room_id}'


# ---------------------------------------------------------------------------
# In-process backend
# ---------------------------------------------------------------------------

class LocalSubscription:
    def __init__(self, hub, room_id, queue):
        self._hub = hub
        self._room_id = room_id
        self._queue = queue

    async def start(self):
        return None

    async def get(self):
        return await self._queue.get()

    async def aclose(self):
        self._hub.unsubscribe(self._room_id, self._queue)


class LocalBroadcaster:
    def __init__(self):
        self._rooms = {}

    async def start(self):
        return None

    async def close(self):
        self._rooms.clear()

    def subscribe(self, room_id):
        queue = asyncio.Queue()
        self._rooms.setdefault(room_id, set()).add(queue)
        return LocalSubscription(self, room_id, queue)

    def unsubscribe(self, room_id, queue):
        subscribers = self._rooms.get(room_id)
        if not subscribers:
            return
        subscribers.discard(queue)
        if not subscribers:
            self._rooms.pop(room_id, None)

    async def publish(self, room_id, payload):
        for queue in list(self._rooms.get(room_id, ())):
            queue.put_nowait(payload)


# ---------------------------------------------------------------------------
# Redis backend
# ---------------------------------------------------------------------------

class RedisSubscription:
    def __init__(self, client, room_id):
        self._client = client
        self._room_id = room_id
        self._channel = _channel(room_id)
        self._queue = asyncio.Queue()
        self._pubsub = None
        self._task = None

    async def start(self):
        self._pubsub = self._client.pubsub()
        await self._pubsub.subscribe(self._channel)
        self._task = asyncio.create_task(self._reader())

    async def _reader(self):
        try:
            async for message in self._pubsub.listen():
                if message.get('type') != 'message':
                    continue
                try:
                    self._queue.put_nowait(json.loads(message['data']))
                except (KeyError, TypeError, ValueError):
                    continue
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception('Redis subscription failed for room %s', self._room_id)

    async def get(self):
        return await self._queue.get()

    async def aclose(self):
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):
                pass
        if self._pubsub is not None:
            try:
                await self._pubsub.unsubscribe(self._channel)
            except Exception:
                pass
            try:
                await self._pubsub.aclose()
            except Exception:
                pass


class RedisBroadcaster:
    def __init__(self):
        self._client = aioredis.from_url(config.REDIS_URL, decode_responses=True)

    async def start(self):
        try:
            await self._client.ping()
        except Exception:
            logger.exception('Redis is not reachable at %s; realtime updates will fail', config.REDIS_URL)

    async def close(self):
        try:
            await self._client.aclose()
        except Exception:
            pass

    def subscribe(self, room_id):
        return RedisSubscription(self._client, room_id)

    async def publish(self, room_id, payload):
        try:
            await self._client.publish(_channel(room_id), json.dumps(payload))
        except Exception:
            logger.exception('Failed to publish to room %s', room_id)


# ---------------------------------------------------------------------------
# Singleton
# ---------------------------------------------------------------------------

_broadcaster = None


def get_broadcaster():
    global _broadcaster
    if _broadcaster is None:
        if config.REALTIME_BACKEND == 'redis':
            _broadcaster = RedisBroadcaster()
        else:
            _broadcaster = LocalBroadcaster()
    return _broadcaster


async def close_broadcaster():
    global _broadcaster
    if _broadcaster is not None:
        await _broadcaster.close()
        _broadcaster = None
