"""A command that izin.py cannot read is tried first, on an invisible copy of the home folder: no internet, no desktop, no other programs.
Then it is known what it does, and that is judged instead of its text. The idea is that of github.com/binpash/try; bwrap brings the overlay.

    t = Trial(command, seconds, hidden, fixed).run()
    t.code, t.text          how it ended
    t.new, t.changed, t.moved, t.lost      real paths; lost: files that would be gone and are nowhere else
    t.apply(keep)           makes the same changes in the real folders; keep(path) puts a copy aside first
    t.close()
"""
import hashlib
import os
import re
import shlex
import shutil
import signal
import stat
import subprocess
import tempfile
import time
from pathlib import Path

BWRAP = "/usr/bin/bwrap"
EMPTY = Path(__file__).resolve().parent / "bos"      # stands where a secret file is; /dev/null there was counted as a device, not as a file
MOST = 1_000_000_000
ROOM = "/dev/shm"               # the changes may not lie inside of what they are changes to: not in the home folder
# izin.py did not understand the text. Everything else it asks about (sending, deleting, other programs, other computers) is still asked.
UNREAD = re.compile(r"^(?:Dosyalar veya disk verileri|İşlem için izin verilen normal|Dosya kalıbından|Testlerin hangi|Python betiğinin|Kabuk (?:ifadesi|bloğu)|Bu kabuk yapısı|Karmaşık değişken|Değişken birden|Aritmetik ifade|Koşuldaki dizi|Küme parantez|Here-doc|Girdinin hangi|Komutun bazı argümanları|"
                    r"Python (?:kodunun|dosyayı)|awk |sed (?!başka)|xargs |find dosyaları|Yazma hedefi bulunamadı|JSON aracının|Kaynak dosya belirlenemedi|Metin çıktısı|Sıralama dosyaya)")
BEHIND = re.compile(r"(?<![&>|<\d])&(?![&>\d])")                                                   # something left running: it would end with the trial
# These act on something else than files. Tried in a closed room they would do nothing and still end well.
OUTER = re.compile(r"(?<![\w.-])(?:curl|wget|ssh|scp|sftp|rsync|nc|telnet|ftp|git\s+(?:push|pull|fetch|clone)|systemctl|loginctl|journalctl|kill|pkill|killall|swaymsg|notify-send|xdg-\w+|gio|gtk-launch|gsettings|dconf|"
                   r"busctl|dbus-\w+|gdbus|nmcli|bluetoothctl|wpctl|pactl|playerctl|brightnessctl|at|crontab|sudo|pkexec|run0|mount|umount|docker|podman|pip3?|npm|npx|dnf|flatpak|rpm-ostree|wl-copy|mail|sendmail|gh|tailscale|virsh)(?![\w./-])"
                   r"|\b[ngm]?awk\b[\s\S]*(?:\bsystem\s*\(|\|\s*getline\b|\bprintf?\b[^;\n]*\|)"
                   r"|\b(?:socket|requests|urllib|http\.client|smtplib|ftplib|subprocess|os\.system|os\.kill|webbrowser)\b|/dev/(?:tcp|udp)/")
OUTSIDE = re.compile(r"name resolution|resolve host|Network is unreachable|connect to (?:the )?(?:session |system )?(?:bus|display|D-Bus)|cannot open display|DBUS|No such device|ağa ulaşılamıyor", re.I)


def digest(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while part := f.read(1 << 20):
            h.update(part)
    return h.hexdigest()


class Trial:
    def __init__(self, command, seconds=60, hidden=(), fixed=(), home=None, started=lambda child: None):
        self.command, self.seconds, self.home, self.started = command, seconds, Path(home or Path.home()), started
        self.hidden, self.fixed = [self.home / n for n in hidden], [self.home / n for n in fixed]
        self.room = Path(tempfile.mkdtemp(prefix="ajan-deneme-", dir=ROOM))
        self.roots = {self.home: self.room / "ev", Path("/tmp"): self.room / "tmp"}
        self.new, self.changed, self.moved, self.lost, self.folders, self.gone = [], [], [], [], [], []
        self.brought, self.walled, self.expected = [], set(), {}
        self.tmp_modes = {}
        self.odd = []                       # links, pipes and the like: not judged, so not done unasked
        self.code, self.text, self.began = None, "", time.time_ns()

    def tmp_paths(self):
        """Only complete shell words can supply the original contents of a /tmp file."""
        if "/tmp/" not in self.command:
            return
        words = shlex.shlex(self.command, posix=True, punctuation_chars=True)
        words.whitespace_split, words.commenters = True, ""
        unclear = "Geçici dosyanın yolunu doğrulayamadığım için işlemi durdurdum."
        try:
            names = set(words)
        except ValueError:
            raise OSError(unclear) from None
        for word in names:
            if "/tmp/" not in word:
                continue
            name = re.sub(r"^(?:--?[\w-]+|\w+)=", "", word)
            path = Path(name)
            if path.is_relative_to(self.home):
                continue
            if not name.startswith("/tmp/") or ".." in path.parts or any(c in name for c in "$`*?[]{}"):
                raise OSError(unclear)
            info = self.identity(path)
            if info is not None:
                if not stat.S_ISREG(info[4]) or info[2] >= 50_000_000:
                    raise OSError("Geçici dosyayı deneme ortamına güvenle kopyalayamadım.")
                yield path

    def walls(self):
        out = [BWRAP, "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc", "--unshare-all", "--die-with-parent", "--new-session"]
        for copy in self.roots.values():
            copy.mkdir()
        (work := self.room / "is").mkdir()
        # A tmpfs can not lie under an overlay here: /tmp is an empty room of its own, with those files brought in that the command names.
        out += ["--bind", str(self.room / "tmp"), "/tmp"]
        for path in self.tmp_paths():
            self.copy_of(path).parent.mkdir(parents=True, exist_ok=True)
            # Synthetic /tmp parents have our umask until the command changes them.
            for folder in path.parents:
                if folder == Path("/tmp"):
                    break
                self.tmp_modes[folder] = self.copy_of(folder).stat().st_mode
            shutil.copy2(path, self.copy_of(path))
            self.brought.append(path)
        out += ["--overlay-src", str(self.home), "--overlay", str(self.room / "ev"), str(work), str(self.home)]
        if Path("/run/user").is_dir():
            out += ["--tmpfs", "/run/user"]
        for path in self.fixed:
            if path.exists():
                self.walled.add(path)
                out += ["--ro-bind", str(path), str(path)]
        for path in self.hidden:
            if path.exists():
                self.walled.add(path)
            if path.is_dir():
                out += ["--tmpfs", str(path)]
            elif path.exists():
                out += ["--ro-bind", str(EMPTY), str(path)]
        return [*out, "--chdir", str(self.home), "--"]

    def run(self):
        env = {k: v for k, v in os.environ.items() if k in ("HOME", "PATH", "LANG", "USER", "TERM", "TZ") or k.startswith("LC_")}
        with tempfile.TemporaryFile() as out:
            child = subprocess.Popen([*self.walls(), "/bin/bash", "-c", self.command], stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT, env=env, start_new_session=True)
            self.started(child)
            end, before = time.monotonic() + self.seconds, shutil.disk_usage(ROOM).used
            try:
                while self.code is None:
                    try:
                        self.code = child.wait(timeout=.1)
                    except subprocess.TimeoutExpired:
                        # The copy lives in memory: a film that is moved would fill it. Such a command is asked about instead.
                        if time.monotonic() > end or shutil.disk_usage(ROOM).used - before > MOST:
                            os.killpg(child.pid, signal.SIGKILL)
                            child.wait()
                            self.code = -1
            finally:
                self.started(None)
            out.seek(0)
            self.text = out.read(400000).decode(errors="replace").strip()
        for real, copy in self.roots.items():
            self.walk(real, copy, real)
        if any(p.is_relative_to("/tmp") and not p.is_relative_to(self.home) and p.is_file() and p not in self.brought
               for p in self.changed):
            raise OSError("Geçici dosyanın ilk içeriği bilinmediği için işlemi durdurdum.")
        self.gone += [p for p in self.brought if not self.copy_of(p).exists()]
        self.pair()
        return self

    def walk(self, real, copy, root):
        for entry in os.scandir(copy):
            here, there = Path(entry.path), real / entry.name
            if there in self.hidden or there in self.fixed:             # only the place where a wall stood
                if there not in self.walled:
                    self.odd.append(there)
                continue
            mode = entry.stat(follow_symlinks=False).st_mode
            before = there.lstat() if os.path.lexists(there) else None
            if stat.S_ISCHR(mode):                                      # overlayfs: this name is gone
                if before:
                    self.gone.append(there)
            elif stat.S_ISDIR(mode):
                if before is None:
                    self.folders.append(there)
                elif not stat.S_ISDIR(before.st_mode):
                    self.odd.append(there)
                    continue
                elif mode != before.st_mode and mode != self.tmp_modes.get(there):
                    self.changed.append(there)
                if before and self.replaced(here):
                    self.gone += [p for p in there.iterdir() if not os.path.lexists(here / p.name)]
                self.walk(there, here, root)
            elif not stat.S_ISREG(mode) or before and not stat.S_ISREG(before.st_mode):
                self.odd.append(there)
            elif before is None:
                self.new.append(there)
            elif mode != before.st_mode or before.st_size != entry.stat().st_size or digest(here) != digest(there):
                self.changed.append(there)

    @staticmethod
    def replaced(folder):
        for name in ("user.overlay.opaque", "trusted.overlay.opaque"):
            try:
                if os.getxattr(folder, name) == b"y":
                    return True
            except OSError:
                pass
        return False

    def copy_of(self, path):
        root = self.home if path.is_relative_to(self.home) else Path("/tmp")
        return self.roots[root] / path.relative_to(root)

    def pair(self):
        """Gone here and new there with the same content: moved, not lost."""
        files = []
        for path in self.gone:
            if path.is_symlink() or not path.is_dir() and not path.is_file():
                self.odd.append(path)
            elif path.is_dir():
                files += [p for p in path.rglob("*") if p.is_symlink() or not p.is_dir()]
            else:
                files.append(path)
        self.removed = {p for p in self.gone if not p.is_symlink() and p.is_dir()}
        for p in list(self.removed):
            self.removed.update(q for q in p.rglob("*") if not q.is_symlink() and q.is_dir())
        for p in files:
            if p.is_symlink() or not p.is_file():
                self.odd.append(p)
        fresh = {}
        for path in self.new:
            fresh.setdefault(self.copy_of(path).stat().st_size, []).append(path)
        for path in files:
            found = next((n for n in fresh.get(path.stat().st_size, []) if digest(self.copy_of(n)) == digest(path)), None) if path.is_file() and not path.is_symlink() else None
            if found:
                fresh[path.stat().st_size].remove(found)
                self.new.remove(found)
                self.moved.append((path, found))
            else:
                self.lost.append(path)

        fresh = set(self.new + self.folders + [b for _, b in self.moved])
        if not self.odd:
            for path in set(self.touched) | self.removed:
                info = self.identity(path)
                self.expected[path] = info
                if (info is None) != (path in fresh) or info and info[3] > self.began:
                    self.expected[path] = False

    @property
    def touched(self):
        """Every path that would be another one afterwards."""
        return [*self.new, *self.changed, *self.lost, *self.folders, *self.odd, *self.gone, *(p for pair in self.moved for p in pair)]

    def told(self):
        name = lambda p: "~/" + str(p.relative_to(self.home)) if p.is_relative_to(self.home) else str(p)
        some = lambda paths: ", ".join(map(name, paths[:6])) + (f" ve {len(paths) - 6} tane daha" if len(paths) > 6 else "")
        parts = []
        if self.lost:
            parts.append(f"SİLİNECEK {len(self.lost)} dosya: {some(self.lost)}")
        if self.moved:
            parts.append(f"taşınan {len(self.moved)}: " + ", ".join(f"{name(a)} → {name(b)}" for a, b in self.moved[:6]) + (" …" if len(self.moved) > 6 else ""))
        if self.changed:
            parts.append(f"değişen {len(self.changed)}: {some(self.changed)}")
        if self.new:
            parts.append(f"yeni {len(self.new)}: {some(self.new)}")
        if self.odd:
            parts.append(f"bağ ya da özel dosya {len(self.odd)}: {some(self.odd)}")
        if not parts and (self.folders or self.gone):
            parts.append(f"klasör: {some(self.folders + self.gone)}")
        return "; ".join(parts)

    @staticmethod
    def identity(path):
        if any(p.is_symlink() for p in path.parents):
            raise OSError(f"{path} üst dizini bağ oldu")
        try:
            s = path.lstat()
        except FileNotFoundError:
            return None
        if not (stat.S_ISDIR(s.st_mode) or stat.S_ISREG(s.st_mode)):
            raise OSError(f"{path} özel dosya")
        return s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_mode

    def stale(self):
        return next((p for p, expected in self.expected.items() if self.identity(p) != expected), None)

    def apply(self, keep=lambda path: None):
        if self.odd:
            raise OSError("Bağ ya da özel dosya uygulanamaz.")
        if other := self.stale():
            raise OSError(f"{other} bu arada değişti")
        expected, undo, backups = self.expected.copy(), [], {}

        def check(p):
            if self.identity(p) != expected[p]:
                raise OSError(f"{p} bu arada değişti")

        def refresh_parent(p):
            # Our own writes also change the containing directory.
            if p.parent in expected:
                old, now = expected[p.parent], self.identity(p.parent)
                if old and now and old[:2] == now[:2] and old[4] == now[4]:
                    expected[p.parent] = now

        def refresh(p):
            expected[p] = self.identity(p)
            refresh_parent(p)

        def install(src, p):
            check(p)
            fd, name = tempfile.mkstemp(dir=p.parent)
            tmp = Path(name)
            try:
                with os.fdopen(fd, "wb") as out, src.open("rb") as inp:
                    shutil.copyfileobj(inp, out)
                    out.flush()
                    original = src.stat()
                    os.fchmod(fd, stat.S_IMODE(original.st_mode))
                    os.utime(fd, ns=(original.st_atime_ns, original.st_mtime_ns))
                    if not os.path.samestat(tmp.lstat(), os.fstat(fd)):
                        raise OSError(f"{tmp} değişti")
                    check(p)
                    os.replace(tmp, p)
            except BaseException:
                if not any(d.is_symlink() for d in tmp.parents):
                    tmp.unlink(missing_ok=True)
                    refresh_parent(p)
                raise

        def change(p, action, reverse):
            check(p)
            action()
            undo.append((p, reverse))
            refresh(p)

        def chmod(p, mode):
            check(p)
            old = stat.S_IMODE(expected[p][4])
            if old != mode:
                change(p, lambda: p.chmod(mode), lambda: p.chmod(old))

        dirs, went = set(self.folders), dict(self.moved)
        for p in [*self.changed, *self.lost, *(a for a, _ in self.moved)]:
            check(p)
            if stat.S_ISDIR(expected[p][4]):
                dirs.add(p)
                continue
            if p in self.changed or p in self.lost:
                keep(p)
            check(p)
            if p in went:                           # the copy at its new place is the same file already
                backups[p] = self.copy_of(went[p])
                continue
            backups[p] = self.room / f"yedek-{len(backups)}"
            shutil.copy2(p, backups[p])
        try:
            for p in self.folders:
                change(p, lambda: p.mkdir(mode=0o700), p.rmdir)
            for p in [*self.new, *self.changed, *(b for _, b in self.moved)]:
                if p not in dirs:
                    reverse = (lambda p=p: install(backups[p], p)) if p in backups else p.unlink
                    change(p, lambda: install(self.copy_of(p), p), reverse)
            for p in [*(a for a, _ in self.moved), *self.lost]:
                change(p, p.unlink, lambda p=p: install(backups[p], p))
            for p in sorted(self.removed, key=lambda p: -len(p.parts)):
                mode = stat.S_IMODE(expected[p][4])
                def restore(p=p, mode=mode):
                    p.mkdir(mode=0o700)
                    p.chmod(mode)
                change(p, p.rmdir, restore)
            for p in sorted(dirs, key=lambda p: -len(p.parts)):
                chmod(p, stat.S_IMODE(self.copy_of(p).stat().st_mode))
        except BaseException as error:
            failed = []
            for p, reverse in reversed(undo):
                try:
                    check(p)
                    reverse()
                    refresh(p)
                except Exception:
                    failed.append(str(p))
            if failed:
                raise OSError("Geri alınamadı: " + ", ".join(failed)) from error
            raise

    def close(self):
        for folder, names, _ in os.walk(self.room):
            for name in names:
                if not os.path.islink(os.path.join(folder, name)):
                    os.chmod(os.path.join(folder, name), 0o700)
        shutil.rmtree(self.room, ignore_errors=True)
