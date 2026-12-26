import io
import queue
import sys
import unittest
from unittest.mock import Mock, patch

try:
    import numpy
except ImportError:
    sys.modules["numpy"] = Mock()

from uyandir import Ear, Mode, detect, main


class Listening(unittest.TestCase):
    def setUp(self):
        self.state = Mode()

    def play(self, start=0, count=8):
        for i in range(count):
            self.state.sound(200, start + i / 5)

    def test_window_and_silence(self):
        self.play(count=7)
        self.assertEqual(self.state.current(1.2), "normal")
        self.state.sound(180, 1.4)
        self.assertEqual(self.state.current(1.4), "normal")
        self.play(6, 1)
        self.assertEqual(self.state.current(6), "normal")
        self.play(6.2, 7)
        self.assertEqual(self.state.current(7.5), "sıkı")
        self.state.order("D 1", 8)
        self.assertEqual(self.state.current(8), "sağır")
        self.state.order("D 0", 9)
        self.assertEqual(self.state.current(13.39), "sıkı")
        self.assertEqual(self.state.current(13.4), "normal")

    def test_own_voice(self):
        self.state.order("S 1", 0)
        self.play()
        self.state.order("S 0", 2)
        self.play(2, 5)
        self.play(3, 7)
        self.assertEqual(self.state.current(4.2), "normal")
        self.state.sound(200, 4.4)
        self.assertEqual(self.state.current(4.4), "sıkı")

    def test_panel(self):
        for line in ("D 1", "S 1", "S 0", "D 0", "unknown"):
            self.assertFalse(self.state.order(line + "\n", 0))
        self.assertTrue(self.state.order("\n", 1))

    def test_no_monitor(self):
        self.state.order("D 1", 0)
        mode = self.state.current(100)
        self.assertEqual(mode, "normal")
        ear = Ear.__new__(Ear)
        ear.last = 0
        ear.score = Mock(side_effect=[.5, .1, .3, .3])
        self.assertEqual([detect(ear, None, mode) for _ in range(4)], [.5, 0, 0, .3])

    def test_strict(self):
        ear = Ear.__new__(Ear)
        ear.last = 0
        ear.score = Mock(side_effect=[.5, .3, .35, .35, .55])
        self.assertEqual([detect(ear, None, "sıkı") for _ in range(5)], [0, 0, 0, .35, .55])

    def test_stalled_microphone_exits_even_after_a_partial_read(self):
        with patch("uyandir.threading.Thread"), patch("uyandir.Ear"), \
                patch("uyandir.subprocess.Popen") as mic, \
                patch("select.select", side_effect=[([1], [], []), ([], [], [])]) as wait:
            mic.return_value.stdout.read.side_effect = [b"x", AssertionError("blocking read")]
            self.assertEqual(main(), 1)
            self.assertEqual(wait.call_count, 2)
            self.assertGreater(wait.call_args.args[-1], 0)
            mic.return_value.terminate.assert_called_once()

    @patch("select.select", return_value=([1], [], []))
    def test_protocol(self, wait):
        orders = queue.Queue()
        for i in range(8):
            orders.put((i / 5, 200.0))
        commands = iter(["D 1", "S 0", "D 0", "S 1", "\n", None])

        def read(size):
            orders.put((2, next(commands)))
            return bytes(size)

        with patch("uyandir.queue.Queue", return_value=orders), patch("uyandir.threading.Thread"), \
                patch("uyandir.subprocess.Popen") as mic, patch("uyandir.Ear") as ear, \
                patch("uyandir.time.monotonic", return_value=2), patch("sys.stdout", new_callable=io.StringIO) as out:
            mic.return_value.stdout.read.side_effect = read
            ear.return_value.heard.return_value = .9
            self.assertEqual(main(), 0)
            lines = out.getvalue().splitlines()
            self.assertEqual(lines[:4], ["R", "K sağır", "K sıkı", "W 0.90 sıkı"])
            self.assertEqual([line[:2] for line in lines[4:]], ["F ", "F "])
            self.assertEqual(ear.return_value.reset.call_count, 2)
            self.assertEqual(ear.return_value.heard.call_count, 2)

    def test_deaf(self):
        self.play()
        self.state.order("D 1", 2)
        ear = Mock()
        self.assertEqual(detect(ear, None, self.state.current(2)), 0)
        self.assertFalse(ear.mock_calls)


if __name__ == "__main__":
    unittest.main()
