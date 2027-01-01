# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""One Claude API request, in its own process (assistant.py starts it).

Run as `python -I assistant_worker.py --sdk <folder>`: the request (a JSON
object: system, messages, tools) on stdin, the answer on stdout as one
JSON object, {"ok": true, "message": {...}} or {"ok": false, "kind",
"error"}. Why a process: the SDK (anthropic, pydantic, httpx2...) is
installed in the plugin's data folder, not in the app's Python, and its
packages must not be imported next to the app's own; a hung network call
is killed with the process.

The key comes in the ANTHROPIC_API_KEY environment variable (never on the
command line, where other users' `ps` would see it); without it the SDK
finds its own credentials (`ant auth login`).
"""

import argparse
import json
import sys

MODEL = "claude-opus-5-5"
MAX_TOKENS = 16000
EFFORT = "medium"
TIMEOUT_S = 240.0
MAX_REQUEST_BYTES = 8 * 1024 * 1024
# A request the safety checks decline is run again on the model they pick
# (server-side fallback; the answer says which model ran).
FALLBACK_BETA = "server-side-fallback-2026-07-01"


def _fail(kind, text):
    json.dump({"ok": False, "kind": kind, "error": text}, sys.stdout)
    sys.stdout.flush()
    return 1


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--sdk", default="")
    args = parser.parse_args(argv)
    if args.sdk:
        sys.path.insert(0, args.sdk)
    raw = sys.stdin.buffer.read(MAX_REQUEST_BYTES + 1)
    if len(raw) > MAX_REQUEST_BYTES:
        return _fail("request", "The request is too big.")
    try:
        request = json.loads(raw)
        system, messages, tools = request["system"], request["messages"], request["tools"]
        if not (isinstance(system, str) and isinstance(messages, list) and isinstance(tools, list)):
            raise TypeError
    except (ValueError, KeyError, TypeError):
        return _fail("request", "The request isn't a valid object.")
    try:
        import anthropic  # noqa: PLC0415 - from --sdk, only in this process
    except ImportError:
        return _fail("sdk", "The Claude SDK isn't installed (Install, in the Ask Claude bar).")

    try:
        client = anthropic.Anthropic(timeout=TIMEOUT_S, max_retries=2)
        message = client.beta.messages.create(
            model=MODEL,
            max_tokens=MAX_TOKENS,
            # The catalog and the rules don't change between requests: cached.
            system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            messages=messages,
            tools=tools,
            tool_choice={"type": "auto"},
            output_config={"effort": EFFORT},
            betas=[FALLBACK_BETA],
            fallbacks="default",
        )
    except anthropic.AuthenticationError:
        return _fail("auth", "Claude refused the API key: check it (Key… in the Ask Claude bar).")
    except anthropic.PermissionDeniedError:
        return _fail("auth", "This API key may not use Claude Opus 5.5.")
    except anthropic.RateLimitError:
        return _fail("rate", "Too many requests: try again in a minute.")
    except anthropic.BadRequestError as exc:
        return _fail("api", f"Claude refused the request: {exc.message}")
    except anthropic.APIStatusError as exc:
        return _fail("api", f"Claude's server answered {exc.status_code}: try again later.")
    except anthropic.APIConnectionError:
        return _fail("network", "No connection to Claude (api.anthropic.com): check the network.")
    except anthropic.AnthropicError as exc:
        # No credentials at all, among others: the SDK's own words.
        return _fail("auth" if "api_key" in str(exc).lower() or "credential" in str(exc).lower() else "api",
                     str(exc)[:500])
    json.dump({"ok": True, "message": message.to_dict()}, sys.stdout)
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
