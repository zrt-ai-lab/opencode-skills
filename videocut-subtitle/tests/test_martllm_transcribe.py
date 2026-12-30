import importlib.util
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError


SCRIPT = Path(__file__).parents[1] / "scripts" / "martllm_transcribe.py"
SPEC = importlib.util.spec_from_file_location("martllm_transcribe", SCRIPT)
martllm_transcribe = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(martllm_transcribe)


class FakeResponse:
    def __init__(self, body):
        self.body = json.dumps(body).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self):
        return self.body


class MartLLMTranscribeTests(unittest.TestCase):
    def test_preview_does_not_access_the_network(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            media = root / "clip.mp4"
            media.write_bytes(b"media")

            def opener(*_args, **_kwargs):
                raise AssertionError("preview must not access the network")

            with patch.object(Path, "cwd", return_value=root), redirect_stdout(io.StringIO()):
                result = martllm_transcribe.run(
                    ["--input", str(media), "--language", "zh", "--keyterm", "Claude"],
                    opener=opener,
                )

        self.assertEqual("preview", result["mode"])
        self.assertFalse(result["billable_request_sent"])
        self.assertEqual("verbose_json", result["fields"]["response_format"])
        self.assertEqual("word", result["fields"]["timestamp_granularities[]"])
        self.assertEqual("zh", result["fields"]["language"])
        self.assertEqual("Claude", result["fields"]["prompt"])
        self.assertEqual("clip.mp4 (5 bytes)", result["file"])

    def test_execute_sends_one_post_and_keeps_spoken_words_only(self):
        requests = []
        body = {
            "text": "你好 there.",
            "duration": 1.2,
            "words": [
                {"text": "你好", "start": 0.1, "end": 0.4, "type": "word"},
                {"text": " ", "start": 0.4, "end": 0.45, "type": "spacing"},
                {"text": "(laughs)", "start": 0.45, "end": 0.6, "type": "audio_event"},
                {"word": "there.", "start": 0.6, "end": 0.9},
            ],
            "usage": {"type": "duration", "seconds": 2, "cost_usd": 0.00002},
        }

        def opener(request, **_kwargs):
            requests.append(request)
            return FakeResponse(body)

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            media = root / "clip.mp4"
            media.write_bytes(b"media-bytes")
            output = root / "transcript.json"
            with patch.object(Path, "cwd", return_value=root), patch.dict(
                os.environ, {"MARTLLM_API_KEY": "mart_test"}
            ), redirect_stdout(io.StringIO()):
                result = martllm_transcribe.run(
                    ["--input", str(media), "--output", "transcript.json", "--max-cost", "0.05", "--execute"],
                    opener=opener,
                )
            saved = json.loads(output.read_text(encoding="utf-8"))

        self.assertEqual(1, len(requests))
        request = requests[0]
        self.assertEqual("POST", request.get_method())
        self.assertEqual("https://api.martllm.com/v1/audio/transcriptions", request.full_url)
        self.assertEqual("Bearer mart_test", request.get_header("Authorization"))
        sent = request.data.decode("utf-8")
        self.assertIn('name="model"\r\n\r\nelevenlabs/elevenlabs-scribe-v3\r\n', sent)
        self.assertIn('name="max_cost"\r\n\r\n0.05\r\n', sent)
        self.assertIn('filename="clip.mp4"', sent)
        self.assertIn("media-bytes", sent)
        self.assertEqual(2, result["words"])
        self.assertEqual(0.00002, result["cost_usd"])
        self.assertEqual(
            [
                {"text": "你好", "start": 0.1, "end": 0.4},
                {"text": "there.", "start": 0.6, "end": 0.9},
            ],
            saved["words"],
        )

    def test_http_error_is_not_retried_and_keeps_the_reason(self):
        requests = []

        def opener(request, **_kwargs):
            requests.append(request)
            reason = io.BytesIO(
                json.dumps({"error": {"code": "timestamps_unavailable", "message": "No timings."}}).encode()
            )
            raise HTTPError(request.full_url, 400, "Bad Request", {}, reason)

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            media = root / "clip.mp4"
            media.write_bytes(b"media")
            with patch.object(Path, "cwd", return_value=root), patch.dict(
                os.environ, {"MARTLLM_API_KEY": "mart_test"}
            ), self.assertRaisesRegex(RuntimeError, "HTTP 400: No timings."):
                martllm_transcribe.run(["--input", str(media), "--execute"], opener=opener)
            self.assertFalse((root / "martllm-transcript.json").exists())

        self.assertEqual(1, len(requests))

    def test_answer_without_word_timestamps_is_refused(self):
        with self.assertRaisesRegex(RuntimeError, "missing word timestamps"):
            martllm_transcribe.normalize_words([{"text": " ", "start": 0, "end": 0.1, "type": "spacing"}])
        with self.assertRaisesRegex(RuntimeError, "missing word timestamps"):
            martllm_transcribe.normalize_words(None)

    def test_execute_requires_key_and_inputs_are_checked(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            media = root / "clip.mp4"
            media.write_bytes(b"media")
            empty = root / "empty.mp4"
            empty.write_bytes(b"")
            with patch.object(Path, "cwd", return_value=root), patch.dict(os.environ, {}, clear=True):
                with self.assertRaisesRegex(RuntimeError, "MARTLLM_API_KEY"):
                    martllm_transcribe.run(["--input", str(media), "--execute"])
                with self.assertRaisesRegex(ValueError, "must not be empty"):
                    martllm_transcribe.run(["--input", str(empty)])
                with self.assertRaisesRegex(ValueError, "--max-cost"):
                    martllm_transcribe.run(["--input", str(media), "--max-cost", "0"])
            with self.assertRaises(ValueError):
                martllm_transcribe.resolve_output(root.parent / "escape.json", root)


if __name__ == "__main__":
    unittest.main()
