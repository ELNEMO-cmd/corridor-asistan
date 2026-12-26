"""python3 -B -m unittest test_gozcu"""
import unittest
import asyncio
import io
import sys
import subprocess
import threading
from unittest.mock import AsyncMock, MagicMock, Mock, patch
import gozcu as g
import esp32 as e
if not hasattr(e, "Araci"):
    from esp32 import esp32 as e
from gozcu import Presence, quiet_now, spent


class Recovery(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(g, "config", return_value=dict(g.DEFAULTS)))
        self.service = g.Service()

    def test_bounded_queue_releases_old_waiters(self):
        q = self.service.words
        first = threading.Event()
        q.put(("eski", first))
        for i in range(100):
            self.service.say(str(i))
        self.assertLessEqual(q.qsize(), 10)
        self.assertTrue(first.is_set())
        self.assertEqual(q.queue[-1][0], "99")
        self.service.hush()
        self.assertTrue(q.empty())

    def test_piper_reloads_and_releases_waiters(self):
        replies = [(t, g.SpeechDone(0), False) for t in "abc"]
        voice = Mock()
        voice.play.side_effect = [RuntimeError(), True]
        with patch("ses.Voice", side_effect=[RuntimeError(), voice, voice]), \
                patch.object(self.service.words, "get", side_effect=replies + [StopIteration]), \
                patch.object(self.service.words, "task_done"), self.assertRaises(StopIteration):
            self.service.speak()
        self.assertTrue(all(done.is_set() for _, done, _ in replies))
        voice.play.assert_called_with("c", "", cancel=replies[-1][1].cancel)

    def order(self, **data):
        conn = MagicMock()
        conn.makefile.return_value = io.BytesIO(g.json.dumps(data).encode() + b"\n")
        self.service.serve(conn)
        return g.json.loads(conn.sendall.call_args.args[0])

    def test_late_answer_after_hush_does_not_play(self):
        self.order(op="sus", sira=22)
        self.order(op="soyle", metin="geç", sira=21)
        self.assertTrue(self.service.words.empty())

    def test_hush_while_waiting_for_a_greeting(self):
        def late(*args, **kwargs):
            self.assertTrue(self.service.hush())
            return dict(durum="done", sonuc="Merhaba")

        with patch("istemci.ask", side_effect=late), patch.object(g.subprocess, "run"), \
                patch.object(g, "quiet_now", return_value=False):
            self.service.greet(18000, "test")
            self.assertTrue(self.service.words.empty())
            self.assertTrue(self.service.say("Yeni yanıt"))

    def test_failed_or_timed_out_playback_cannot_authorize_listening(self):
        with patch.object(threading.Event, "wait", return_value=False):
            self.assertFalse(self.order(op="soyle", metin="ses", bekle=True)["ok"])

    def test_hush_between_dequeue_and_play(self):
        voice = Mock()
        q = self.service.words
        self.service.say("geç")
        item = q.get()
        def get():
            self.service.hush()
            return item
        with patch("ses.Voice", return_value=voice), patch.object(q, "get", side_effect=[get(), StopIteration]), self.assertRaises(StopIteration):
            self.service.speak()
        voice.play.assert_not_called()
        self.assertTrue(item[1].is_set())

    def test_playback_result_follows_player_and_restoration(self):
        for played in (True, False):
            with self.subTest(played=played):
                voice = Mock()
                voice.play.return_value = played
                q = self.service.words
                self.service.say("cevap", heard=True)
                item = q.get()
                with patch("ses.Voice", return_value=voice), patch("ses.audible") as audible, \
                        patch.object(q, "get", side_effect=[item, StopIteration]), self.assertRaises(StopIteration):
                    self.service.speak()
                audible.return_value.__exit__.assert_called_once()
                self.assertIs(item[1].played, played)

    def test_unspeakable_answer_does_not_unmute_or_authorize_followup(self):
        q = self.service.words
        self.service.say("✅", heard=True)
        item = q.get()
        with patch("ses.Voice") as voice, patch("ses.audible") as audible, \
                patch.object(q, "get", side_effect=[item, StopIteration]), self.assertRaises(StopIteration):
            self.service.speak()
        self.assertTrue(item[1].is_set())
        self.assertFalse(item[1].played)
        audible.assert_not_called()
        voice.return_value.play.assert_not_called()

    def test_silent_client_and_disk_error(self):
        for line in (b"", b'{"op":"ayar","selam":false}\n'):
            conn = MagicMock()
            conn.makefile.return_value = io.BytesIO(line)
            with patch.object(g, "CONFIG", Mock()), patch.object(g, "store", side_effect=OSError(28, "disk"), create=True):
                g.CONFIG.write_text.side_effect = OSError(28, "disk")
                self.service.serve(conn)
            conn.settimeout.assert_called()
            self.assertTrue(self.service.settings["selam"])

    def test_swayidle_exit_leaves_camera_off(self):
        p = MagicMock()
        p.__enter__.return_value = p
        p.stdout = io.StringIO("bos\n")
        p.poll.return_value = 1
        self.service.active = False
        with patch.object(g.subprocess, "Popen", side_effect=[FileNotFoundError, p]), \
                patch.object(g.time, "sleep", side_effect=[None, StopIteration]), self.assertRaises(StopIteration):
            self.service.idle()
        self.assertTrue(self.service.active)
        self.assertIsNone(self.service.presence.away_since)

    def test_face_failure_reopens_detector(self):
        cv, eye = Mock(), g.Eye("esp32")
        eye.frame = Mock(return_value=Mock(shape=(480, 640, 3)))
        eye.frame.return_value.mean.return_value = 100
        detector = cv.FaceDetectorYN.create.return_value
        detector.detect.side_effect = [RuntimeError(), (None, [[0, 0, 150]])]
        with patch.dict(sys.modules, cv2=cv):
            self.assertIsNone(eye.face())
            self.assertTrue(eye.face())
        self.assertEqual(cv.FaceDetectorYN.create.call_count, 2)

    def test_blocked_camera_is_retired(self):
        with patch.object(g.subprocess, "run", side_effect=[subprocess.TimeoutExpired("probe", 20), Mock(stdout=b"1\n")]):
            eye = g.Eye("laptop")
            self.assertIsNone(eye.probe())
            self.assertTrue(eye.probe())

    def test_board_client_one_deadline_for_broken_frames(self):
        with patch.object(e, "_baglanti") as connect, patch.object(e.select, "select", return_value=([1], [], [])), \
                patch.object(e, "an", side_effect=[0, 0, 16, 16], create=True):
            sock = connect.return_value.__enter__.return_value
            sock.recv.side_effect = [b"a", b"b", e.cerceve(b"J", b"old")]
            with self.assertRaises(e.Hata):
                e.kare()


class Board(unittest.IsolatedAsyncioTestCase):
    async def test_unplug_while_opening_does_not_poison_next_device(self):
        board = e.Araci()
        loop = Mock()
        loop.add_reader.side_effect = [OSError(), None]
        with patch.object(e, "port_bul", return_value="test"), patch.object(e, "port_ac", side_effect=[20, 21]), \
                patch.object(e.asyncio, "get_running_loop", return_value=loop), patch.object(e.os, "close") as close:
            with self.assertRaises(OSError):
                board.ac()
            self.assertIsNone(board.fd)
            close.assert_called_with(20)
            board.ac()
            self.assertEqual(board.fd, 21)

    async def test_monitor_survives_bad_stream_reply(self):
        board = e.Araci()
        board.baglan = AsyncMock(side_effect=[ValueError(), asyncio.CancelledError()])
        with patch.object(e.asyncio, "sleep", new_callable=AsyncMock), self.assertRaises(asyncio.CancelledError):
            await board.izle()
        self.assertEqual(board.baglan.await_count, 2)


class Arrival(unittest.TestCase):
    def setUp(self):
        self.p = Presence(600)
        self.p.input(1000)

    def test_working_user_never_turns_the_camera_on(self):
        for t in range(1000, 5000, 60):
            self.p.input(t)
            self.assertFalse(self.p.look(t + 59))

    def leave(self, looks=5):
        self.assertTrue(self.p.look(1700))
        for i in range(looks):
            self.assertIsNone(self.p.face(1702 + i, False))

    def test_watching_a_film_is_not_an_arrival(self):
        self.p.look(1700)
        self.assertIsNone(self.p.face(1702, True))
        self.assertIsNone(self.p.face(1704, True))
        self.assertFalse(self.p.look(1706))             # present: the camera goes off again
        self.p.look(2400); self.assertIsNone(self.p.input(2500))

    def test_dark_room_says_nothing(self):
        self.p.look(1700)
        for i in range(50):
            self.p.face(1702 + i, None)
        self.assertIsNone(self.p.input(2500))
        self.p.look(3200); self.assertAlmostEqual(self.p.input(2600 + 8000), 8000)

    def test_arrival_by_face_needs_two_looks_and_happens_once(self):
        self.leave()
        self.assertIsNone(self.p.face(4000, True))
        self.assertAlmostEqual(self.p.face(4002, True), 4002 - 1100)
        self.assertFalse(self.p.look(4004))
        self.assertIsNone(self.p.face(4006, True))

    def test_one_false_face_is_ignored(self):
        self.leave()
        for t, found in ((1702, True), (1704, False), (1706, True), (1708, False)):
            self.assertIsNone(self.p.face(t, found))

    def test_arrival_by_keyboard(self):
        self.leave()
        self.assertAlmostEqual(self.p.input(2000), 900)
        self.assertIsNone(self.p.input(2001))

    def test_quiet_hours(self):
        self.assertEqual([quiet_now([0, 7], h) for h in (23, 0, 6, 7)], [False, True, True, False])
        self.assertEqual([quiet_now([23, 7], h) for h in (22, 23, 3, 7)], [False, True, True, False])

    def test_spent(self):
        self.assertEqual([spent(660), spent(3660), spent(9000)], ["11 dakika", "1 saat", "2 saat 30 dakika"])


if __name__ == "__main__":
    unittest.main()
