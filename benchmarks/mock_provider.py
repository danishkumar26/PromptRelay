"""Local-only provider fixture for HTTP benchmarks."""
import json

from fastapi import FastAPI
from fastapi.responses import JSONResponse, StreamingResponse

app = FastAPI()


@app.post("/v1/chat/completions")
async def complete(body: dict):
    if body["model"] == "unavailable":
        return JSONResponse({"error": "simulated"}, status_code=503)
    usage = {"prompt_tokens": 4, "completion_tokens": 2, "total_tokens": 6}
    if body.get("stream"):
        async def chunks():
            yield 'data: {"choices":[{"delta":{"content":"Hi"}}]}\n\n'
            yield "data: " + json.dumps({"usage": usage}) + "\n\n"
            yield "data: [DONE]\n\n"
        return StreamingResponse(chunks(), media_type="text/event-stream")
    return {"choices": [{"message": {"role": "assistant", "content": "Hi"}}], "usage": usage}
