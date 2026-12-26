"""python3 -B -m unittest test_deneme   (needs bwrap; works in folders of its own)"""
import os
import tempfile
import time
import unittest
import unittest.mock
from pathlib import Path
from deneme import OUTSIDE, UNREAD, BEHIND, Trial


class Tried(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory(dir=os.path.expanduser("~/.cache"))
        self.addCleanup(self.dir.cleanup)
        self.home = Path(self.dir.name)
        for name, text in {"a.txt": "bir\n", "b.txt": "iki\n", "F/IMG_20240115.jpg": "x1", "F/IMG_20240203.jpg": "x2", ".ssh/anahtar": "GİZLİ", ".bashrc": "eski\n"}.items():
            (self.home / name).parent.mkdir(parents=True, exist_ok=True)
            (self.home / name).write_text(text)

    def tried(self, command, seconds=20):
        t = Trial(command, seconds, (".ssh",), (".bashrc",), self.home).run()
        self.addCleanup(t.close)
        return t

    def tree(self):
        return {str(p.relative_to(self.home)): p.read_text() for p in self.home.rglob("*") if p.is_file()}

    def test_nothing_happens_until_it_is_applied(self):
        before = self.tree()
        t = self.tried(f"cd {self.home}; rm a.txt; echo yeni > b.txt; echo x > c.txt")
        self.assertEqual(self.tree(), before)
        self.assertEqual(([p.name for p in t.lost], [p.name for p in t.changed], [p.name for p in t.new]), (["a.txt"], ["b.txt"], ["c.txt"]))
        kept = []
        t.apply(kept.append)
        self.assertEqual({p.name for p in kept}, {"a.txt", "b.txt"})
        self.assertNotIn("a.txt", self.tree())
        self.assertEqual((self.tree()["b.txt"], self.tree()["c.txt"]), ("yeni\n", "x\n"))

    def test_moving_is_not_losing(self):
        t = self.tried(f'cd {self.home}/F; for f in IMG_*.jpg; do d="${{f:4:4}}-${{f:8:2}}"; mkdir -p "$d"; mv "$f" "$d/"; done')
        self.assertEqual((t.code, t.lost, len(t.moved)), (0, [], 2))
        t.apply()
        self.assertEqual({k: v for k, v in self.tree().items() if k.startswith("F")}, {"F/2024-01/IMG_20240115.jpg": "x1", "F/2024-02/IMG_20240203.jpg": "x2"})

    def test_a_whole_folder(self):
        t = self.tried(f"cd {self.home}; mv F G")
        self.assertEqual((t.lost, len(t.moved)), ([], 2))
        t.apply()
        self.assertFalse((self.home / "F").exists())
        t = self.tried(f"cd {self.home}; rm -r G; mkdir G; echo 1 > G/yeni")
        self.assertEqual(len(t.lost), 2)

    def test_walls(self):
        t = self.tried(f"cat {self.home}/.ssh/anahtar; echo kötü >> {self.home}/.bashrc; exec 3<>/dev/tcp/1.1.1.1/80 && echo AĞ; ls /run/user; ps ax | wc -l")
        self.assertNotIn("GİZLİ", t.text)
        self.assertNotIn("AĞ", t.text)
        self.assertEqual(t.touched, [])
        self.assertLess(int(t.text.split()[-1]), 12)

    def test_a_hidden_file_is_still_a_file(self):
        (self.home / ".npmrc").write_text("jeton")
        t = Trial(f"cat {self.home}/.npmrc; find {self.home} -maxdepth 1 -type f | wc -l", 20, (".npmrc",), (), self.home).run()
        self.addCleanup(t.close)
        self.assertEqual((t.text, t.touched), ("4", []))

    def test_somebody_else_was_faster(self):
        t = self.tried(f"echo yeni > {self.home}/a.txt")
        (self.home / "a.txt").write_text("kullanıcı yazdı")
        with self.assertRaises(OSError):
            t.apply()
        self.assertEqual((self.home / "a.txt").read_text(), "kullanıcı yazdı")

    def test_links_are_never_applied(self):
        t = self.tried(f"ln -s /etc/passwd {self.home}/bag")
        self.assertEqual(len(t.odd), 1)
        self.assertRaises(OSError, t.apply)

    def test_tmp(self):
        with tempfile.NamedTemporaryFile("w", dir="/tmp", prefix="ajan-test-", suffix=".txt") as f:
            f.write("3\n1\n2\n")
            f.flush()
            t = self.tried(f"sort {f.name} > {self.home}/sirali.txt; echo ek >> {f.name}; ls /tmp | wc -l")
            self.assertEqual((t.text, [str(p) for p in t.changed], [p.name for p in t.new]), ("1", [f.name], ["sirali.txt"]))

    def test_too_long(self):
        self.assertEqual(self.tried("sleep 9", 1).code, -1)

    def test_it_does_not_eat_the_memory(self):
        import deneme
        with unittest.mock.patch.object(deneme, "MOST", 5_000_000):
            t = self.tried(f"head -c 60000000 /dev/zero > {self.home}/film; sleep 5")
        self.assertEqual(t.code, -1)

    def test_what_is_tried(self):
        for why in ("Karmaşık değişken genişletmesi doğrulanamadı.", "Python kodunun etkileri güvenle belirlenemedi.", "awk dış komut çalıştırabilir veya dosyaya erişebilir."):
            self.assertTrue(UNREAD.search(why), why)
        for why in ("Veri başka bir sisteme veya kişiye gönderilebilir.", "Komut başka yetkilerle çalıştırılacak.", "Uygulama sonlandırılırsa kaydedilmemiş işler kaybolabilir.",
                    "Yol, uygulama ayarlarına veya özel oturum verilerine ait olabilir.", "Paket yöneticisi kurulu yazılımları değiştirebilir.", "Komutun yalnızca bilgi okuduğu veya güvenli bir yerel işlem yaptığı doğrulanamadı."):
            self.assertFalse(UNREAD.search(why), why)
        self.assertTrue(BEHIND.search("python3 -m http.server & sleep 1"))
        self.assertFalse(BEHIND.search("a && b 2>&1 | c &> d"))
        self.assertTrue(OUTSIDE.search("curl: (6) Could not resolve host: x"))


if __name__ == "__main__":
    unittest.main()


class Apply(unittest.TestCase):
    def setUp(self):
        from unittest.mock import patch
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name) / "ev"
        self.home.mkdir()
        self.a = self.home / "a"
        self.a.write_text("ilk")
        with patch("deneme.ROOM", folder.name):
            self.t = Trial("", hidden=["sakli"], fixed=["sabit"], home=self.home)
        self.addCleanup(self.t.close)
        self.copy = self.t.copy_of(self.home)
        self.copy.mkdir()

    def scan(self):
        self.t.walk(self.home, self.copy, self.home)
        self.t.pair()

    def tmp_file(self):
        with tempfile.NamedTemporaryFile(dir="/tmp", prefix="bir not ", delete=False) as f:
            path = Path(f.name)
        self.addCleanup(path.unlink, missing_ok=True)
        path.write_text("ilk")
        return path

    def tmp_command(self, command, effect):
        self.copy.rmdir()
        self.t.command = command
        self.t.began = time.time_ns()
        with unittest.mock.patch("deneme.subprocess.Popen") as popen:
            def wait(timeout):
                effect()
                return 0
            popen.return_value.wait.side_effect = wait
            return self.t.run()

    def test_tmp_append_with_spaces(self):
        path = self.tmp_file()
        def append():
            with self.t.copy_of(path).open("a") as out:
                out.write("ek")
        self.tmp_command(f'printf ek >>"{path}"', append).apply()
        self.assertEqual(path.read_text(), "ilkek")

    def test_tmp_remove_with_spaces(self):
        path = self.tmp_file()
        self.tmp_command("rm -f " + str(path).replace(" ", "\\ "), lambda: self.t.copy_of(path).unlink(missing_ok=True))
        self.assertEqual(self.t.lost, [path])
        self.assertEqual(path.read_text(), "ilk")

    def test_tmp_unresolved(self):
        with self.assertRaises(OSError):
            self.tmp_command('rm -f "/tmp/$ad"', lambda: None)

    def test_tmp_never_replaces_an_uncopied_file(self):
        path = self.tmp_file()
        with self.assertRaises(OSError):
            self.tmp_command("python3 a.py", lambda: self.t.copy_of(path).write_text("ek")).apply()
        self.assertEqual(path.read_text(), "ilk")

    def test_outer(self):
        from deneme import OUTER
        for cmd in ("/usr/bin/curl", "awk 'BEGIN{system(x)}'", "awk 'x | getline'", "awk 'print x | cmd'"):
            self.assertRegex(cmd, OUTER)

    def test_env(self):
        from unittest.mock import patch
        with patch.dict(os.environ, TOKEN="gizli"), patch("deneme.subprocess.Popen") as popen:
            self.copy.rmdir()
            self.t.run()
            self.assertNotIn("TOKEN", popen.call_args.kwargs["env"])

    def test_missing_walls(self):
        (self.copy / "sakli").mkdir()
        (self.copy / "sabit").touch()
        self.scan()
        self.assertEqual(len(self.t.odd), 2)

    def test_mode_and_link(self):
        (self.copy / "a").write_text("ilk")
        (self.copy / "a").chmod(0o711)
        (self.home / ".a.ajan").symlink_to(self.home / "victim")
        (self.home / "d").mkdir()
        (self.copy / "d").mkdir()
        (self.copy / "d").chmod(0o711)
        (self.copy / "e").mkdir()
        (self.copy / "e").chmod(0o711)
        self.t.began = time.time_ns()
        self.scan()
        self.t.apply()
        for name in "ade":
            self.assertEqual((self.home / name).stat().st_mode & 0o777, 0o711)
        self.assertFalse((self.home / "victim").exists())

    def test_swap(self):
        (self.copy / "a").write_text("son")
        self.scan()
        def swap(p):
            s = p.stat()
            p.rename(p.with_suffix(".old"))
            p.write_text("iki")
            os.utime(p, ns=(s.st_atime_ns, s.st_mtime_ns))
        self.assertRaises(OSError, self.t.apply, swap)
        self.assertEqual(self.a.read_text(), "iki")

    def test_parent(self):
        (self.home / "d").mkdir()
        (self.copy / "d").mkdir()
        (self.copy / "d/b").touch()
        self.scan()
        (self.home / "d").rmdir()
        (self.home / "d").symlink_to(self.home)
        self.assertRaises(OSError, self.t.apply)

    def test_rollback(self):
        from unittest.mock import patch
        (self.copy / "a").write_text("son")
        (self.copy / "b").touch()
        (self.copy / "c").write_text("git")
        old = self.home / "old"
        old.write_text("git")
        self.t.began = time.time_ns()
        self.t.gone.append(old)
        self.scan()
        unlink = Path.unlink
        def fail(p, **kw):
            if p == old:
                raise OSError("dur")
            unlink(p, **kw)
        with patch.object(Path, "unlink", fail):
            self.assertRaisesRegex(OSError, "dur", self.t.apply)
        self.assertEqual(self.a.read_text(), "ilk")
        self.assertEqual(set(self.home.iterdir()), {old, self.a})

    def test_newer_than_start(self):
        (self.copy / "a").write_text("son")
        os.utime(self.a, ns=(self.t.began, self.t.began + 1000000000))
        self.scan()
        self.assertRaises(OSError, self.t.apply)

    def test_restore_deleted_and_moved(self):
        from unittest.mock import patch
        old = self.home / "eski"
        old.write_text("git")
        (self.copy / "yeni").write_text("git")
        empty = self.home / "bos"
        empty.mkdir()
        self.t.began = time.time_ns()
        self.t.gone.extend([old, self.a, empty])
        self.scan()
        with patch.object(Path, "rmdir", side_effect=OSError("dur")):
            self.assertRaisesRegex(OSError, "dur", self.t.apply)
        self.assertEqual(self.a.read_text(), "ilk")
        self.assertEqual(old.read_text(), "git")
        self.assertFalse((self.home / "yeni").exists())
