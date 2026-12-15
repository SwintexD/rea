"""Reply-protocol regressions for the shared decoder runtime; no pwntools imports."""
import json
from pathlib import Path
import runpy
import tempfile
import unittest


RUNTIME = Path(__file__).with_name("decoder_runtime.py")


class DecoderRuntimeReplyTests(unittest.TestCase):
    def run_main(self, root, snapshot="payload.bin"):
        runtime = runpy.run_path(str(RUNTIME))
        request = root / "request.json"
        request.write_text(json.dumps({
            "snapshot_path": str(root / snapshot),
            "reply_path": str(root / "reply.json"),
            "producer_limits": {
                "input_bytes": 1048576,
                "output_bytes": 1048576,
                "diagnostic_bytes": 65536,
                "address_space_bytes": 1 << 30,
                "file_bytes": 1 << 30,
                "cpu_seconds": 60,
            },
        }))
        def inspect(_snapshot_path, _cache):
            return {"value": "decoded", "limitations": []}
        class DecodeFailure(Exception):
            reason = "decoder"
        runtime["main"](str(request), inspect, DecodeFailure, "layout")
        return json.loads((root / "reply.json").read_text())

    def test_first_attempt_writes_limits_and_reply(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            result = self.run_main(root)
            self.assertTrue(result["ok"], result)
            self.assertEqual(result["profile"], "layout")
            self.assertEqual(result["value"]["value"], "decoded")
            limits = json.loads((root / "limits.json").read_text())
            self.assertEqual(limits["cpu_seconds"], 60)

    def test_replaces_a_prior_attempts_stale_limits_and_reply(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            # A prior attempt of the same owned request aborted after writing
            # its artifacts; the retry must replace them instead of dying on
            # EEXIST at the reply boundary.
            (root / "limits.json").write_text('{"cpu_seconds": 1}')
            (root / "reply.json").write_text('{"ok": false, "reason": "decoder", "message": "stale"}')
            result = self.run_main(root)
            self.assertTrue(result["ok"], result)
            self.assertEqual(result["value"]["value"], "decoded")
            self.assertEqual(
                json.loads((root / "reply.json").read_text()),
                result,
                "the retry's reply must be the one the supervisor reads",
            )
            limits = json.loads((root / "limits.json").read_text())
            self.assertEqual(limits["cpu_seconds"], 60)

    def test_typed_decoder_failure_still_reaches_the_reply(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            runtime = runpy.run_path(str(RUNTIME))
            request = root / "request.json"
            request.write_text(json.dumps({
                "snapshot_path": str(root / "payload.bin"),
                "reply_path": str(root / "reply.json"),
                "producer_limits": {
                    "input_bytes": 1024,
                    "output_bytes": 1024,
                    "diagnostic_bytes": 512,
                    "address_space_bytes": 1 << 20,
                    "file_bytes": 1 << 20,
                    "cpu_seconds": 5,
                },
            }))
            def inspect(_snapshot_path, _cache):
                raise RuntimeError("decoder exploded")
            class DecodeFailure(Exception):
                reason = "decoder"
            runtime["main"](str(request), inspect, DecodeFailure, "layout")
            result = json.loads((root / "reply.json").read_text())
            self.assertFalse(result["ok"])
            self.assertEqual(result["reason"], "decoder")


if __name__ == "__main__":
    unittest.main()
