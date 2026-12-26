"""python3 -B -m unittest test_ses"""
import unittest
import subprocess
import threading
from unittest.mock import Mock, patch
from ses import Voice, audible, sound
from ses import clean, sentences


class Playback(unittest.TestCase):
    def setUp(self):
        self.v = Voice.__new__(Voice)
        self.v.lock, self.v.quiet, self.v.player = threading.Lock(), threading.Event(), None
        self.v.wav = Mock(return_value=b"wav")

    def test_paplay_timeout_kills_reaps_and_does_not_claim_success(self):
        with patch.object(subprocess, "Popen") as start:
            p = start.return_value
            p.communicate.side_effect = subprocess.TimeoutExpired("paplay", 60)
            p.wait.return_value = -9
            play = getattr(self.v, "play", self.v.say)
            self.assertFalse(play("Merhaba."))
            p.kill.assert_called()
            p.wait.assert_called()
            self.assertIsNone(self.v.player)

    def test_stop_during_player_start(self):
        player = Mock()
        player.poll.return_value = None
        def start(*args, **kwargs):
            self.v.stop()
            return player
        with patch.object(subprocess, "Popen", side_effect=start):
            self.assertFalse(self.v.play("Merhaba."))
        player.communicate.assert_not_called()
        player.terminate.assert_called()

    def test_ignoring_terminate(self):
        p = self.v.player = Mock()
        p.poll.return_value = None
        p.wait.side_effect = [subprocess.TimeoutExpired("paplay", .5), -9]
        self.v.stop()
        p.kill.assert_called_once()
        self.assertEqual(p.wait.call_count, 2)


class Speaker(unittest.TestCase):
    def setUp(self):
        self.muted, self.level, self.failure = True, .84, None
        self.commands = []

        def wpctl(op, target, *args):
            if op == "inspect":
                return "id 44, type PipeWire:Interface:Node/3"
            self.commands.append((op, target, *args))
            if op == "get-volume":
                value = f"Volume: {self.level:.2f}" + (" [MUTED]" if self.muted else "")
            elif op == "set-volume":
                self.level = float(args[0])
            else:
                self.muted = args[0] == "1"
            if self.failure == op:
                self.failure = None
                raise subprocess.TimeoutExpired(op, 4)
            return value if op == "get-volume" else ""
        self.enterContext(patch("ses.sound", side_effect=wpctl))

    def test_setup_timeouts_roll_back_even_if_command_took_effect(self):
        for op in ("set-volume", "set-mute"):
            with self.subTest(op=op):
                self.failure = op
                with self.assertRaises(subprocess.TimeoutExpired), audible():
                    self.fail("unexpected playback")
                self.assertEqual((self.muted, self.level), (True, .84))

    def test_failed_final_read_still_mutes(self):
        try:
            with audible():
                self.failure = "get-volume"
        except subprocess.TimeoutExpired:
            pass
        self.assertTrue(self.muted)

    def test_user_change_preserved_and_original_sink_muted(self):
        for volume in (.44, .26):
            with self.subTest(volume=volume):
                self.muted, self.level = True, .84
                with audible():
                    self.assertEqual((self.muted, self.level), (False, .45))
                    self.level = volume
                self.assertEqual((self.muted, self.level), (True, volume))
        self.assertTrue(all(c[1] == "44" for c in self.commands))

    def test_player_error_restores_and_temporary_mute_restored_too(self):
        for mute in (False, True):
            with self.subTest(mute=mute):
                with self.assertRaises(RuntimeError), audible():
                    self.muted = mute
                    raise RuntimeError
                self.assertEqual((self.muted, self.level), (True, .84))

    def test_failed_wpctl_is_not_success(self):
        with patch("ses.subprocess.run", return_value=Mock(returncode=1, stdout="")) as run:
            try:
                sound("set-mute", "44", "1")
            except subprocess.CalledProcessError:
                return
            self.assertTrue(run.call_args.kwargs.get("check"))


class Text(unittest.TestCase):
    def test_clean(self):
        self.assertEqual(clean("**Tamam**, [site](https://a.com/x) açıldı ✅"), "Tamam, site açıldı")
        self.assertEqual(clean("Dosya /home/kullanici/Documents/not.txt içinde"), "Dosya not.txt içinde")
        self.assertEqual(clean("https://www.ornek.com/uzun/yol?x=1 adresinde"), "ornek.com adresinde")
        self.assertEqual(clean("1/2 oranında, 3-4 dakika"), "1/2 oranında, 3-4 dakika")

    def test_numbers(self):
        for text, heard in (("Saat 20:17.", "Saat 20 17."), ("20:05", "20 sıfır 5"), ("09:00", "9"), ("15.754.053 kişi", "15754053 kişi"),
                            ("%80, 52°", "yüzde 80, 52 derece"), ("347.50 TL", "347 virgül 50 lira"), ("sürüm 3.14.2", "sürüm 3.14.2"), ("22.12.2026", "22.12.2026")):
            self.assertEqual(clean(text), heard)

    def test_sentences(self):
        self.assertEqual(sentences("Merhaba! Nasılsın? İyi."), ["Merhaba!", "Nasılsın?", "İyi."])
        long = sentences("kelime " * 100)
        self.assertTrue(all(len(p) <= 220 for p in long)); self.assertEqual(" ".join(long), ("kelime " * 100).strip())

    def test_desktop_number_is_part_of_the_sentence(self):
        self.assertEqual(sentences("Pencere 2. masaüstünde. Ses %40."), ["Pencere ikinci masaüstünde.", "Ses yüzde 40."])
        self.assertEqual(sentences("3. masaüstündesin."), ["üçüncü masaüstündesin."])
        self.assertEqual(sentences("Ses yüzde 20. Sonraki adım."), ["Ses yüzde 20.", "Sonraki adım."])

    def test_seconds_and_units(self):
        for text, heard in (("09:00:07", "9 saat 0 dakika 7 saniye"), ("20:05:12", "20 saat 5 dakika 12 saniye"),
                            ("1.234,56 TL.", "1234 virgül 56 lira."), ("80% ve % 12,5", "yüzde 80 ve yüzde 12 virgül 5"),
                            ("₺150 ve 25°C", "150 lira ve 25 derece"), ("192.168.100.100", "192.168.100.100"),
                            ("22.12.26", "22.12.26"), ("3,14159", "3 virgül 14159"),
                            ("80% 20%", "yüzde 80 yüzde 20"), ("1.234.567.890", "1234567890")):
            with self.subTest(text=text):
                self.assertEqual(clean(text), heard)


if __name__ == "__main__":
    unittest.main()
