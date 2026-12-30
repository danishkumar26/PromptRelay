"""Team request quotas for local or shared usage accounting."""
import asyncio
import time


class MemoryQuota:
    def __init__(self):
        self.states = {}
        self.lock = asyncio.Lock()

    async def consume(self, team):
        async with self.lock:
            now = time.monotonic()
            tokens, last = self.states.get(team, (60.0, now))
            tokens = min(60.0, tokens + now - last)
            allowed = tokens >= 1
            self.states[team] = (tokens - 1 if allowed else tokens, now)
            return allowed


BUCKET_SCRIPT = """
local now = redis.call('TIME')
local t = tonumber(now[1]) + tonumber(now[2]) / 1000000
local state = redis.call('HMGET', KEYS[1], 'tokens', 'last')
local tokens = tonumber(state[1]) or 60
local last = tonumber(state[2]) or t
tokens = math.min(60, tokens + math.max(0, t - last))
local allowed = 0
if tokens >= 1 then
    tokens = tokens - 1
    allowed = 1
end
redis.call('HSET', KEYS[1], 'tokens', tokens, 'last', t)
redis.call('EXPIRE', KEYS[1], 120)
return allowed
"""


class RedisQuota:
    def __init__(self, client):
        self.client = client

    async def consume(self, team):
        return bool(await self.client.eval(BUCKET_SCRIPT, 1, "promptrelay:quota:" + team))
