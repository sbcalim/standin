#!/usr/bin/env python3
# /// script
# requires-python = ">=3.12"
# dependencies = ["httpx"]
# ///
"""Does Ollama stop generating when the client closes the stream? (risk R5)

Run on the desktop with the worker model, nothing else on the GPU:

    uv run eval/ollama_stop_test.py

It takes about two minutes, needs no standin code and sends only made-up text.

  1. Control: one long answer that is not cancelled. Shows that the GPU would
     stay busy for a long time if a cancel had no effect.
  2. Cancel during the answer, and cancel while the prompt is still being read.
     After each cancel it measures how long the GPU stays busy.
  3. The same two cancels, each followed at once by a new question. Measures how
     long that question waits, compared with the same question on an idle GPU.
  4. A prompt that is too long, sent with "truncate": false. Expected: an error.
"""

from __future__ import annotations

import argparse
import json
import statistics
import subprocess
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

import httpx

NUM_CTX = 8192
LONG_ANSWER = 1500
LONG_TASK = "Write the numbers from 1 to 2000 in words, one per line. Do not stop early."


def gpu_util() -> int:
    out = subprocess.run(
        ["nvidia-smi", "--query-gpu=utilization.gpu", "--format=csv,noheader,nounits"],
        capture_output=True, text=True, check=True, timeout=10,
    ).stdout
    return int(out.split()[0])


def body(model: str, text: str, num_predict: int) -> dict:
    # The random first words keep Ollama's prompt cache from helping any call.
    return {
        "model": model,
        "messages": [{"role": "user", "content": f"[{uuid.uuid4()}] {text}"}],
        "stream": True,
        "think": False,
        "truncate": False,
        "keep_alive": -1,
        "options": {"num_ctx": NUM_CTX, "num_predict": num_predict, "temperature": 0.2},
    }


def pieces(resp: httpx.Response):
    if resp.status_code != 200:
        resp.read()
        sys.exit(f"Ollama answered HTTP {resp.status_code}: {resp.text[:300]}")
    for line in resp.iter_lines():
        if line:
            msg = json.loads(line)
            if "error" in msg:
                sys.exit(f"Ollama reported an error: {msg['error']}")
            yield msg


def first_token_s(client: httpx.Client, model: str) -> float:
    start = time.monotonic()
    first = None
    with client.stream("POST", "/api/chat", json=body(model, "Say hello.", 8)) as r:
        for msg in pieces(r):
            if first is None and msg.get("message", {}).get("content"):
                first = time.monotonic() - start
    if first is None:
        sys.exit("The short question gave no text.")
    return first


def cancel_in_answer(client: httpx.Client, model: str) -> None:
    n = 0
    with client.stream("POST", "/api/chat", json=body(model, LONG_TASK, LONG_ANSWER)) as r:
        for msg in pieces(r):
            n += bool(msg.get("message", {}).get("content"))
            if n >= 60:
                return  # leaving the block closes the connection
    sys.exit("The long answer ended before it could be cancelled.")


def cancel_in_prompt(client: httpx.Client, model: str) -> None:
    text = "alpha beta gamma delta " * 1300 + LONG_TASK
    # No answer within 0.7 s: httpx gives up and closes the connection.
    limit = httpx.Timeout(10, read=0.7)
    try:
        with client.stream("POST", "/api/chat", json=body(model, text, LONG_ANSWER), timeout=limit) as r:
            for _ in pieces(r):
                break
        print("    note: the first token came before the cancel, so this is not a prompt cancel")
    except httpx.ReadTimeout:
        pass


def busy_after(threshold: int, watch_s: float) -> float:
    """Seconds until the GPU is quiet for 1 s. Returns watch_s if it never is."""
    start = time.monotonic()
    quiet_since = None
    while (now := time.monotonic() - start) < watch_s:
        if gpu_util() < threshold:
            quiet_since = now if quiet_since is None else quiet_since
            if now - quiet_since >= 1.0:
                return quiet_since
        else:
            quiet_since = None
        time.sleep(0.1)
    return watch_s


def main() -> None:
    ap = argparse.ArgumentParser(description="Test whether Ollama stops after a cancelled stream.")
    ap.add_argument("--host", default="http://127.0.0.1:11434")
    ap.add_argument("--model", default="qwen3:8b")
    ap.add_argument("--rounds", type=int, default=3)
    ap.add_argument("--out", type=Path, default=None, help="result file (default: in this folder)")
    args = ap.parse_args()
    if args.rounds < 1:
        ap.error("--rounds must be at least 1")

    try:
        gpu_util()
    except (OSError, subprocess.SubprocessError, ValueError, IndexError) as e:
        sys.exit(f"nvidia-smi does not work here: {e}")

    # trust_env=False: a proxy setting must not get between this script and Ollama.
    with httpx.Client(base_url=args.host, timeout=httpx.Timeout(10, read=180), trust_env=False) as client:
        try:
            version = client.get("/api/version").json()["version"]
        except httpx.HTTPError as e:
            sys.exit(f"Ollama is not reachable at {args.host}: {e}")
        print(f"Ollama {version}, model {args.model}. Loading the model ...")
        first_token_s(client, args.model)
        loaded = client.get("/api/ps").json().get("models", [])
        if not any(m.get("size_vram", 0) >= 0.99 * m.get("size", 1) for m in loaded):
            sys.exit("The model is not fully in VRAM, so GPU load would say little. Free the GPU and run again.")

        time.sleep(3)
        idle_samples = []
        for _ in range(15):
            idle_samples.append(gpu_util())
            time.sleep(0.2)
        idle = max(idle_samples)
        if idle > 40:
            sys.exit(f"The GPU is already {idle}% busy. Close other GPU programs and run again.")
        threshold = idle + 20
        baseline = statistics.median(first_token_s(client, args.model) for _ in range(3))
        print(f"Idle GPU: up to {idle}%. Short question on an idle GPU: first token after {baseline:.2f} s")

        print("1. Control: a long answer, not cancelled")
        start = time.monotonic()
        load, tokens, sampled = [], 0, 0.0
        with client.stream("POST", "/api/chat", json=body(args.model, LONG_TASK, LONG_ANSWER)) as r:
            for msg in pieces(r):
                tokens = msg.get("eval_count", tokens)
                if time.monotonic() - sampled > 1:
                    load.append(gpu_util())
                    sampled = time.monotonic()
        control_s = time.monotonic() - start
        control_load = statistics.median(load)
        print(f"    {tokens} tokens in {control_s:.1f} s, GPU at {control_load:.0f}%")
        if control_s < 12 or control_load < threshold:
            sys.exit("The control run was too short or did not load the GPU, so the test would prove nothing.")

        cases = {"during the answer": cancel_in_answer, "while reading the prompt": cancel_in_prompt}
        results = {}
        for name, cancel in cases.items():
            print(f"2/3. Cancel {name}")
            busy, waits = [], []
            for _ in range(args.rounds):
                cancel(client, args.model)
                busy.append(busy_after(threshold, 8.0))
                time.sleep(1)
            for _ in range(args.rounds):
                cancel(client, args.model)
                waits.append(first_token_s(client, args.model))
                time.sleep(2)
            stops = max(busy) < 3 and max(waits) < baseline + 1.5
            results[name] = {"gpu_busy_s": busy, "next_first_token_s": waits, "stops": stops}
            print("    GPU busy after the cancel:      " + ", ".join(f"{b:.1f} s" for b in busy)
                  + "   (8.0 = never quiet)")
            print("    next question, first token:     " + ", ".join(f"{w:.2f} s" for w in waits))

        print("4. A prompt that is too long, with truncate = false")
        r = client.post("/api/chat", json=body(args.model, "alpha beta gamma delta " * 2600, 1))
        refused = r.status_code >= 400
        print(f"    HTTP {r.status_code}: {r.text.strip()[:160]}")

    print()
    for name, res in results.items():
        print(f"Cancel {name}: {'Ollama STOPS' if res['stops'] else 'Ollama does NOT clearly stop'}")
    print(f"Too long prompt: {'refused with an error' if refused else 'NOT refused'}")

    now = datetime.now(timezone.utc)
    out = args.out or Path(f"ollama_stop_{now:%Y%m%d_%H%M%S}.json")
    out.write_text(json.dumps({
        "created": now.isoformat(), "ollama_version": version, "model": args.model,
        "idle_gpu_percent": idle, "baseline_first_token_s": baseline,
        "control": {"seconds": control_s, "tokens": tokens, "gpu_percent": control_load},
        "cancel": results, "too_long": {"status": r.status_code, "refused": refused},
    }, indent=2), encoding="utf-8")
    print(f"Wrote {out}")


if __name__ == "__main__":
    main()
