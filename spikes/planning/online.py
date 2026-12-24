"""Opt-in, single-case, two-builder comparison. No provider import on preview."""
import argparse
import json
import os

from compare import custom, deep, run
from pilot import TASKS


def compare_one(case, model, key, *, transport=None):
    import httpx
    from langchain_core.callbacks import get_usage_metadata_callback
    from langchain_openai import ChatOpenAI

    if case not in TASKS:
        raise ValueError("only public development tasks")
    results = []
    for builder in (custom, deep):
        calls = 0

        def before_send(request):
            nonlocal calls
            if calls >= 2 or request.url != httpx.URL("https://api.openai.com/v1/chat/completions"):
                raise PermissionError("request outside experiment")
            calls += 1

        with httpx.Client(transport=transport, follow_redirects=False, timeout=45,
                          event_hooks={"request": [before_send]}) as client:
            chat = ChatOpenAI(model=model, api_key=key, http_client=client,
                              base_url="https://api.openai.com/v1", max_retries=0,
                              max_tokens=1024, use_responses_api=False, http_socket_options=())
            with get_usage_metadata_callback() as usage:
                plan, trace, elapsed = run(builder, case, model=chat)
            results.append(dict(case=case, model=model, builder=builder.__name__, calls=calls,
                                usage=usage.usage_metadata, elapsed_ms=elapsed, trace=trace,
                                plan=plan.model_dump()))
    return results


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--case", choices=TASKS, required=True)
    parser.add_argument("--model")
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    if not args.execute:
        print(json.dumps({"mode": "preview", "case": args.case, "task": TASKS[args.case],
                          "max_requests": 4, "max_output_tokens_per_request": 1024},
                         ensure_ascii=False))
        return
    if os.getenv("CI") or not args.model or not os.getenv("OPENAI_API_KEY"):
        parser.error("local execution requires --model and OPENAI_API_KEY, outside CI")
    os.environ.update(LANGSMITH_TRACING="false", LANGCHAIN_TRACING_V2="false",
                      LANGCHAIN_TRACING="false")
    results = compare_one(args.case, args.model, os.environ["OPENAI_API_KEY"])
    print(json.dumps(results, ensure_ascii=False))


if __name__ == "__main__":
    main()
