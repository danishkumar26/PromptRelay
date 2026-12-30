"""Observe OpenAI-style SSE usage without changing the stream."""
import json


class StreamUsage:
    def __init__(self, max_event_bytes=1_048_576):
        self.buffer = b""
        self.data = []
        self.size = 0
        self.limit = max_event_bytes
        self.disabled = False
        self.done = False
        self.usage = None

    def feed(self, chunk):
        if self.disabled:
            return
        self.buffer += chunk
        while b"\n" in self.buffer:
            line, self.buffer = self.buffer.split(b"\n", 1)
            line = line.rstrip(b"\r")
            self.size += len(line)
            if self.size > self.limit:
                self.disabled = True
                self.buffer, self.data = b"", []
                return
            if not line:
                self.event(b"\n".join(self.data))
                self.data, self.size = [], 0
            elif line.startswith(b"data:"):
                self.data.append(line[5:].lstrip(b" "))
        if len(self.buffer) + self.size > self.limit:
            self.disabled = True
            self.buffer, self.data = b"", []

    def event(self, data):
        if data == b"[DONE]":
            self.done = True
            return
        try:
            item = json.loads(data)
        except (ValueError, UnicodeDecodeError):
            return
        if isinstance(item, dict) and isinstance(item.get("usage"), dict):
            self.usage = item["usage"]

    def final_usage(self):
        if self.disabled or not self.done or self.usage is None:
            return None
        return self.usage
