"""Coalesce token accounting writes without delaying provider dispatch."""
import asyncio


class TokenBatcher:
    def __init__(self, ledger, loop):
        self.ledger = ledger
        self.loop = loop
        self.pending = []
        self.scheduled = False
        self.writer = asyncio.Lock()

    async def call(self, operation, *args):
        future = self.loop.create_future()
        self.pending.append((operation, args, future))
        if not self.scheduled:
            self.scheduled = True
            self.loop.call_later(0.001, self.start_flush)
        return await future

    def start_flush(self):
        batch, self.pending = self.pending, []
        self.scheduled = False
        self.loop.create_task(self.flush(batch))

    async def flush(self, batch):
        active = [(op, args, future) for op, args, future in batch if not future.cancelled()]
        if not active:
            return
        try:
            async with self.writer:
                results = await asyncio.to_thread(self.ledger.batch,
                    [(op, *args) for op, args, _ in active])
        except Exception as exc:
            results = [exc] * len(active)
        for (_, _, future), result in zip(active, results):
            if future.done():
                continue
            if isinstance(result, Exception):
                future.set_exception(result)
            else:
                future.set_result(result)
