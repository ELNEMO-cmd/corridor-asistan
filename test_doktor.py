"""Doktor kontrolleri sahte kayıt süreci ve geçici dosyalarla çalışır."""
import json
from pathlib import Path
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch

import doktor


class Kontroller(unittest.TestCase):
    def test_sessiz_boru(self):
        with (patch.object(subprocess, "Popen") as start, patch("select.select", return_value=([], [], [])),
              patch.object(time, "sleep")):
            proc = start.return_value
            proc.stdout.read.side_effect = AssertionError("Süresiz okuma")
            proc.wait.side_effect = [subprocess.TimeoutExpired("parecord", 1), -9]
            self.assertFalse(doktor.microphone()[0])
            proc.terminate.assert_called_once()
            proc.kill.assert_called_once()
            self.assertEqual(proc.wait.call_count, 2)

    def test_parcali_kayit(self):
        with patch.object(subprocess, "Popen") as start, patch("select.select", return_value=([1], [], [])):
            proc = start.return_value
            proc.stdout.read1.side_effect = [b"\x01", b"\0"*31999]
            self.assertTrue(doktor.microphone()[0])
            proc.wait.assert_called_once()

    def test_eksik_panel(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (root / "home").mkdir()
        (root / "home/home-panel").write_text("panel")
        with patch.object(doktor, "HERE", root), patch.object(Path, "home", return_value=root):
            self.assertFalse(doktor.deployed()[0])

    def test_kapi(self):
        for error, ok in (("disk error", False), ("QEMU exit: QEMU exited with exit status: 0", True)):
            state = dict(timestamp=time.time(), doors={"zorin": dict(state="failed", last_error=error)})
            with (self.subTest(error=error), patch.object(Path, "read_text", return_value=json.dumps(state)),
                  patch.object(Path, "is_file", return_value=True), patch.object(Path, "read_bytes", return_value=b"x")):
                self.assertEqual(doktor.doors()[0], ok)
