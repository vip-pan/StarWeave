"""Run from spikes/planning with uv run --locked --extra online python -m checks.online_mock."""
import json

import httpx

from online import compare_one
from pilot import TASKS, replay_tasks


def respond(request):
    data = json.loads(request.content)
    messages = data["messages"]
    assert [t["function"]["name"] for t in data["tools"]] == ["read_rule"]
    if messages[-1]["role"] == "tool":
        assert messages[-1]["content"] == TASKS[case]
        plan = {"case": case, "tasks": replay_tasks(case)}
        msg = {"role": "assistant", "content": json.dumps(plan)}
        reason = "stop"
    else:
        msg = {"role": "assistant", "content": None, "tool_calls": [{
            "type": "function", "id": "read-1",
            "function": {"name": "read_rule", "arguments": json.dumps({"case": case})}
        }]}
        reason = "tool_calls"
    return httpx.Response(200, json={
        "id": "mock", "model": "mock", "object": "chat.completion", "created": 1,
        "choices": [{"index": 0, "message": msg, "finish_reason": reason}],
        "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
    })


if __name__ == "__main__":
    for case in TASKS:
        pair = compare_one(case, "mock", "unused", transport=httpx.MockTransport(respond))
        assert len(pair) == 2 and pair[0]["plan"] == pair[1]["plan"]
        assert all(r["calls"] == 2 and r["usage"]["mock"]["total_tokens"] == 30 for r in pair)
        print(case, "mock only", [r["builder"] for r in pair])
