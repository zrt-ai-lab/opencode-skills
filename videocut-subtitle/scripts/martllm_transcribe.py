#!/usr/bin/env python3
"""Transcribe media with word timestamps through MartLLM's OpenAI-compatible API."""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import uuid
from pathlib import Path
from typing import Any, Callable, Sequence
from urllib.error import HTTPError
from urllib.request import Request, urlopen


BASE_URL = "https://api.martllm.com/v1"
ENDPOINT = f"{BASE_URL}/audio/transcriptions"
# ElevenLabs Scribe v3 times every word and lists Mandarin Chinese among its languages.
DEFAULT_MODEL = "elevenlabs/elevenlabs-scribe-v3"
MAX_LOCAL_BYTES = 40 * 1024 * 1024
USER_AGENT = "videocut-martllm-stt/1.0"


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Preview or execute a MartLLM speech-to-text request with word timestamps."
    )
    parser.add_argument("--input", type=Path, required=True, help="Local media file (up to 40 MiB)")
    parser.add_argument("--output", type=Path, default=Path("martllm-transcript.json"))
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--language", help="Spoken language code, e.g. zh or en; omitted = detected")
    parser.add_argument("--keyterm", action="append", default=[])
    parser.add_argument(
        "--max-cost",
        type=float,
        help="Upper bound in USD; the request is never billed above it",
    )
    parser.add_argument(
        "--execute",
        action="store_true",
        help="Submit the billable request; without this flag the command only previews",
    )
    return parser.parse_args(argv)


def resolve_output(path: Path, root: Path | None = None) -> Path:
    root = (root or Path.cwd()).resolve()
    output = (root / path).resolve() if not path.is_absolute() else path.resolve()
    try:
        output.relative_to(root)
    except ValueError as exc:
        raise ValueError("output must stay inside the current working directory") from exc
    if output.exists():
        raise FileExistsError(f"refusing to overwrite existing file: {output}")
    return output


def validate_args(args: argparse.Namespace) -> None:
    if not args.model or "/" not in args.model:
        raise ValueError("--model must be a MartLLM model id such as elevenlabs/elevenlabs-scribe-v3")
    if args.max_cost is not None and args.max_cost <= 0:
        raise ValueError("--max-cost must be positive")
    if any(not term.strip() or len(term) > 50 for term in args.keyterm):
        raise ValueError("each key term must contain 1 to 50 characters")
    if not args.input.is_file():
        raise ValueError(f"input file does not exist: {args.input}")
    size = args.input.stat().st_size
    if size == 0:
        raise ValueError("input file must not be empty")
    if size > MAX_LOCAL_BYTES:
        raise ValueError("local input exceeds 40 MiB; extract or compress the audio first")


def build_fields(args: argparse.Namespace) -> list[tuple[str, str]]:
    validate_args(args)
    fields = [
        ("model", args.model),
        ("response_format", "verbose_json"),
        ("timestamp_granularities[]", "word"),
    ]
    if args.language:
        fields.append(("language", args.language))
    if args.keyterm:
        # The model's documented "prompt": words to expect, such as names.
        fields.append(("prompt", ", ".join(term.strip() for term in args.keyterm)))
    if args.max_cost is not None:
        fields.append(("max_cost", f"{args.max_cost:g}"))
    return fields


def encode_multipart(fields: list[tuple[str, str]], media: Path) -> tuple[bytes, str]:
    boundary = f"videocut-{uuid.uuid4().hex}"
    parts: list[bytes] = []
    for name, value in fields:
        parts.append(
            f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode()
        )
    filename = media.name.replace('"', "_")
    parts.append(
        (
            f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{filename}"\r\n'
            "Content-Type: application/octet-stream\r\n\r\n"
        ).encode()
        + media.read_bytes()
        + b"\r\n"
    )
    parts.append(f"--{boundary}--\r\n".encode())
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


def error_message(exc: HTTPError) -> str:
    try:
        payload = json.loads(exc.read().decode("utf-8"))
        error = payload.get("error", payload) if isinstance(payload, dict) else {}
        message = error.get("message") if isinstance(error, dict) else None
    except (OSError, ValueError, AttributeError):
        message = None
    return f"MartLLM answered HTTP {exc.code}" + (f": {message}" if message else "")


def normalize_words(raw: Any) -> list[dict[str, Any]]:
    """Keep spoken words only: Scribe also returns spacing and audio events; Whisper names the key `word`."""
    if not isinstance(raw, list):
        raise RuntimeError("MartLLM response is missing word timestamps")
    words = []
    for item in raw:
        if not isinstance(item, dict) or item.get("type", "word") != "word":
            continue
        text = item.get("text", item.get("word"))
        start, end = item.get("start"), item.get("end")
        if not isinstance(text, str) or not isinstance(start, (int, float)) or not isinstance(end, (int, float)):
            raise RuntimeError("MartLLM returned a word without text, start or end")
        words.append({"text": text, "start": float(start), "end": float(end)})
    if not words:
        raise RuntimeError("MartLLM response is missing word timestamps")
    return words


def submit_once(
    fields: list[tuple[str, str]], media: Path, api_key: str, opener: Callable[..., Any]
) -> dict[str, Any]:
    body, content_type = encode_multipart(fields, media)
    request = Request(
        ENDPOINT,
        data=body,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": content_type,
            "User-Agent": USER_AGENT,
        },
        method="POST",
    )
    try:
        with opener(request, timeout=600) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        raise RuntimeError(error_message(exc)) from exc
    if not isinstance(payload, dict) or not isinstance(payload.get("text"), str):
        raise RuntimeError("MartLLM returned a response without a transcript")
    result: dict[str, Any] = {"text": payload["text"], "words": normalize_words(payload.get("words"))}
    for key in ("language", "duration", "segments", "usage"):
        if key in payload:
            result[key] = payload[key]
    return result


def write_json_atomic(data: dict[str, Any], output: Path) -> int:
    output.parent.mkdir(parents=True, exist_ok=True)
    encoded = (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    fd, temporary = tempfile.mkstemp(prefix=f".{output.name}.", dir=output.parent)
    try:
        with os.fdopen(fd, "wb") as file_handle:
            file_handle.write(encoded)
            file_handle.flush()
            os.fsync(file_handle.fileno())
        os.link(temporary, output)
        os.unlink(temporary)
        return len(encoded)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def run(argv: Sequence[str] | None = None, opener: Callable[..., Any] = urlopen) -> dict[str, Any]:
    args = parse_args(argv)
    output = resolve_output(args.output)
    fields = build_fields(args)
    if not args.execute:
        result = {
            "mode": "preview",
            "billable_request_sent": False,
            "endpoint": ENDPOINT,
            "fields": dict(fields),
            "file": f"{args.input.name} ({args.input.stat().st_size} bytes)",
            "output": str(output),
        }
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return result

    api_key = os.environ.get("MARTLLM_API_KEY")
    if not api_key:
        raise RuntimeError("MARTLLM_API_KEY is required with --execute")
    transcription = submit_once(fields, args.input, api_key, opener)
    size = write_json_atomic(transcription, output)
    result = {
        "mode": "execute",
        "model": args.model,
        "output": str(output),
        "bytes": size,
        "words": len(transcription["words"]),
        "cost_usd": (transcription.get("usage") or {}).get("cost_usd"),
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return result


def main() -> int:
    try:
        run()
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
