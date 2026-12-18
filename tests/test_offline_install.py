"""Fresh-clone model provisioning: caching, resumed downloads and integrity."""
import hashlib
import importlib.util
import io
from pathlib import Path
import tempfile
import unittest
import zipfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("offline_prepare", ROOT / "deploy/offline/prepare.py")
prepare = importlib.util.module_from_spec(spec)
spec.loader.exec_module(prepare)


class Reply(io.BytesIO):
    def __init__(self, data, status=200, headers=None):
        super().__init__(data)
        self.status = status
        self.headers = headers or {}


class ProvisioningTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.output = Path(self.temporary.name)
        self.payload = b"verified-local-model"
        self.item = {"target": "llm/model.gguf", "derived": True,
                     "url": "https://example.test/release/model.gguf",
                     "sha256": hashlib.sha256(self.payload).hexdigest()}

    def test_fresh_clone_fetches_converted_model_and_reuses_verified_file(self):
        with patch.object(prepare.urllib.request, "urlopen", return_value=Reply(self.payload)) as network:
            prepare.download(self.item, self.output)
            self.assertEqual(network.call_args.args[0].full_url, self.item["url"])
        with patch.object(prepare.urllib.request, "urlopen") as network:
            prepare.download(self.item, self.output)
            network.assert_not_called()
        self.assertEqual((self.output / self.item["target"]).read_bytes(), self.payload)

    def test_corrupt_download_never_replaces_a_previous_model(self):
        target = self.output / self.item["target"]
        target.parent.mkdir()
        target.write_bytes(b"previous-file")
        with patch.object(prepare.urllib.request, "urlopen", return_value=Reply(b"corrupt")):
            with self.assertRaisesRegex(RuntimeError, "checksum mismatch"):
                prepare.download(self.item, self.output)
        self.assertEqual(target.read_bytes(), b"previous-file")
        self.assertFalse(target.with_suffix(".gguf.partial").exists())

    def test_interrupted_download_resumes_when_server_supports_range(self):
        temporary = self.output / "llm/model.gguf.partial"
        temporary.parent.mkdir()
        temporary.write_bytes(self.payload[:5])
        with patch.object(prepare.urllib.request, "urlopen", return_value=Reply(
                self.payload[5:], 206, {"Content-Range": f"bytes 5-{len(self.payload)-1}/{len(self.payload)}"})) as network:
            prepare.download(self.item, self.output)
            self.assertEqual(network.call_args.args[0].get_header("Range"), "bytes=5-")
        self.assertEqual((self.output / self.item["target"]).read_bytes(), self.payload)

    def test_server_ignoring_range_restarts_instead_of_appending(self):
        temporary = self.output / "llm/model.gguf.partial"
        temporary.parent.mkdir()
        temporary.write_bytes(b"partial")
        with patch.object(prepare.urllib.request, "urlopen", return_value=Reply(self.payload)):
            prepare.download(self.item, self.output)
        self.assertEqual((self.output / self.item["target"]).read_bytes(), self.payload)

    def test_network_retry_preserves_atomic_install(self):
        with patch.object(prepare.urllib.request, "urlopen", side_effect=[OSError("connection lost"), Reply(self.payload)]), patch.object(prepare.time, "sleep"):
            prepare.download(self.item, self.output)
        self.assertEqual((self.output / self.item["target"]).read_bytes(), self.payload)

    def test_download_reports_intermediate_progress_and_verification(self):
        payload = b"x" * (3 * 65536)
        item = dict(self.item, sha256=hashlib.sha256(payload).hexdigest())
        output = io.StringIO()
        with patch.object(prepare.urllib.request, "urlopen", return_value=Reply(
                payload, headers={"Content-Length": str(len(payload))})), \
                patch.object(prepare.time, "monotonic", side_effect=range(100)), \
                patch("sys.stdout", output):
            prepare.download(item, self.output)
        log = output.getvalue()
        self.assertIn("33.3%", log)
        self.assertIn("100.0%", log)
        self.assertIn("MiB/s", log)
        self.assertIn("Verifying", log)
        self.assertIn("Ready " + item["target"], log)
        self.assertEqual((self.output / item["target"]).read_bytes(), payload)

    def test_resume_progress_counts_previously_downloaded_bytes(self):
        temporary = self.output / "llm/model.gguf.partial"
        temporary.parent.mkdir()
        temporary.write_bytes(self.payload[:5])
        output = io.StringIO()
        with patch.object(prepare.urllib.request, "urlopen", return_value=Reply(
                self.payload[5:], 206, {"Content-Range": f"bytes 5-{len(self.payload)-1}/{len(self.payload)}"})), \
                patch("sys.stdout", output):
            prepare.download(self.item, self.output)
        log = output.getvalue()
        self.assertIn("Resuming", log)
        self.assertIn(f"{5 / len(self.payload):.1%}", log)
        self.assertIn("100.0%", log)
        self.assertEqual((self.output / self.item["target"]).read_bytes(), self.payload)

    def test_completed_partial_is_verified_before_network_access(self):
        temporary = self.output / "llm/model.gguf.partial"
        temporary.parent.mkdir()
        temporary.write_bytes(self.payload)
        with patch.object(prepare.urllib.request, "urlopen") as network:
            prepare.download(self.item, self.output)
            network.assert_not_called()
        self.assertEqual((self.output / self.item["target"]).read_bytes(), self.payload)

    def test_expired_partial_range_restarts_download(self):
        temporary = self.output / "llm/model.gguf.partial"
        temporary.parent.mkdir()
        temporary.write_bytes(b"invalid-long-partial-data")
        error = prepare.urllib.error.HTTPError(self.item["url"], 416, "Range unavailable", {}, None)
        with patch.object(prepare.urllib.request, "urlopen", side_effect=[error, Reply(self.payload)]), patch.object(prepare.time, "sleep"):
            prepare.download(self.item, self.output)
        self.assertEqual((self.output / self.item["target"]).read_bytes(), self.payload)

    def test_empty_face_cache_downloads_and_extracts_only_verified_models(self):
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, "w") as package:
            package.writestr("det_500m.onnx", b"detector")
            package.writestr("w600k_mbf.onnx", b"recognizer")
            package.writestr("../not-a-model.txt", b"ignored")
        contents = archive.getvalue()
        manifest = {"face_pack": {"url": "https://example.test/buffalo_s.zip", "target": "face/buffalo_s.zip",
                                  "sha256": hashlib.sha256(contents).hexdigest()},
                    "face_files": {"det_500m.onnx": hashlib.sha256(b"detector").hexdigest(),
                                   "w600k_mbf.onnx": hashlib.sha256(b"recognizer").hexdigest()}}
        folder = self.output / "face/models/buffalo_s"
        folder.mkdir(parents=True)
        with patch.object(prepare.urllib.request, "urlopen", return_value=Reply(contents)):
            prepare.prepare_faces(manifest, self.output, self.output / "absent-source")
        self.assertEqual(sorted(p.name for p in folder.iterdir()), sorted(manifest["face_files"]))
        self.assertFalse((self.output / "face/not-a-model.txt").exists())
        with patch.object(prepare.urllib.request, "urlopen") as network:
            prepare.prepare_faces(manifest, self.output, self.output / "absent-source")
            network.assert_not_called()
        # A damaged extracted file is restored from the verified local ZIP.
        (folder / "det_500m.onnx").write_bytes(b"damaged")
        with patch.object(prepare.urllib.request, "urlopen") as network:
            prepare.prepare_faces(manifest, self.output, self.output / "absent-source")
            network.assert_not_called()
        self.assertEqual((folder / "det_500m.onnx").read_bytes(), b"detector")


if __name__ == "__main__":
    unittest.main()
