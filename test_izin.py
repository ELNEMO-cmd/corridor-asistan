"""python3 -B -m unittest test_izin

Tablodaki komutlar ve yollar yalnızca karar() girdisidir. Kabuk, dosya
sistemi, ağ ve masaüstü kullanılmaz.
"""

import time
import unittest

from unittest.mock import patch

import izin
from izin import karar


OK = (
    "ls", "ls -lah ~/Belgeler", "ls -al /etc", "cat /etc/os-release",
    "cat 'bir not.txt'", 'cat "$HOME/Belgeler/notlarım"', "head -20 /var/log/messages",
    "tail -n 4 notlar", "grep -in 'a;b' not", "rg --files", "rg -n 'sil|gönder' .",
    "find ~/Resimler -type f -name '*.jpg'", "find . -name '*.json' -print",
    r"find . \( -name '*.py' -o -name '*.txt' \) -print0", "wc -l sayfa",
    "sort -rn notlar", "jq -r '.[] | .name' data.json", "awk '{print $1}' x",
    "awk -F: '{print $1,$3}' /etc/passwd", "awk '$1 > 2 {print $1}' x", "sed -n '1,10p' x",
    "sed 's/kedi/köpek/g' dosya", "stat .", "file belge", "du -sh ~",
    "df -h", "free -m", "ps aux", "ps -ef | grep python", "top -bn1",
    "uptime", "date", "date '+%Y-%m-%d'", "uname -a", "hostnamectl status",
    "whoami", "id -u", "pwd", "lsblk -f", "lscpu", "nproc", "readlink -f ~/Belgeler",
    "ip addr", "ip -br a", "ip link show", "ip route", "ip route get 192.0.2.1",
    "nmcli", "nmcli device status", "nmcli -t -f NAME,TYPE con show --active",
    "nmcli dev wifi list", "nmcli radio wifi", "nmcli general status",
    "git status --short", "git log -5 --oneline", "git diff --stat", "git show HEAD",
    "git branch", "git branch --show-current", "git remote -v", "git ls-files",
    "git -C ~/Kod rev-parse HEAD", "git config --get user.name", "git config user.name",
    "systemctl status sshd", "systemctl --user is-active foo.service",
    "systemctl list-units --failed", "systemctl list-unit-files", "systemctl is-enabled x",
    "systemctl --user -p MainPID show x", "nmcli general permissions", "nmcli -c no dev status",
    "systemctl show -p MainPID x", "journalctl -b -n 20 --no-pager", "journalctl --user -u foo",
    "curl https://example.org/", "curl -fsSL 'https://example.org?a=1&b=2'",
    "curl -I https://example.org/", "curl -X GET -H 'Accept: text/plain' https://example.org",
    "curl --request=GET https://example.org", "curl -o ~/İndirilenler/test https://example.org",
    "wget https://example.org", "wget -qO- https://example.org",
    "wget --output-document=- https://example.org", "wpctl get-volume @DEFAULT_AUDIO_SINK@",
    "wpctl status", "swaymsg -t get_tree", "swaymsg -r -t get_outputs | jq .",
    "playerctl status", "playerctl metadata title", "playerctl play-pause", "playerctl next",
    "echo merhaba", "printf '%s' 'rm -rf /'", "echo 'a && b | c; d & e'",
    "echo '$(rm x)'", "echo '`sudo true`'", 'echo "\\$(rm x)"', "echo foo\\;rm",
    'echo "a\nb"', "ls # rm x", "ls; pwd && date || true", "ls & wc -c x",
    "head a | sort | uniq -c", "ls\ncat x", "(ls && pwd) | wc -l", "echo $(date)",
    'echo "$(echo "$(uname)")"', 'echo "`pwd`"', "cat <(head x)", "cat < /etc/passwd",
    "ls -l 2>&1 | head", "ls 2>hatalar", "cat <<EOF\nmerhaba\nEOF",
    "cat <<'SON'\n$(rm x)\nSON\nls", "cat <<-END\n\t$(date)\n\tEND",
    "cat <<< 'a;b'", "bash <<'X'\nls && pwd\nX", "bash -c 'cat foo | wc -l'",
    "sh -c 'date; uname -a'", "bash -lc 'ls -1'", "/usr/bin/ls /usr",
    "LC_ALL=C LANG=C ls", "env LANG=C cat a", "env -i ls", "timeout 3s ls",
    "timeout -k 1 4s nice -n 5 env LANG=C command /bin/cat a",
    "command -v rm", "nohup ls", "ls | xargs -n 1 stat", "find . -print0 | xargs -0 wc -l",
    'p=~/Belgeler/not; cat "$p"', 'd=Belgeler; cd "$HOME/$d" && ls',
    "mkdir -p ~/Yeni/Alt", "touch notlar.txt", "touch ~/Masaüstü/'bir not'",
    "cp /etc/hosts ~/Belgeler/hosts", "cp -r ~/a ~/b", "cp -t ~/Belgeler a b",
    "cp /etc/hosts ~/", "cp /etc/hosts .", "mv ~/Belgeler/not ~", "cp -t ~ ~/Belgeler/a ~/Belgeler/b",
    "mv ~/Belgeler/eski ~/Belgeler/yeni", "mv -- a b", "echo selam >~/not.txt",
    'printf x >> "$HOME/Belgeler/özet"', "cat a | tee -a ~/Kayıtlar/bugün",
    "sed -i 's/a/b/g' ~/not.txt", "sed --in-place -e 's/eski/yeni/' not.txt",
    "cd ~/Belgeler && mkdir -p yeni && touch yeni/not.txt",
    "(cd /etc && ls); touch ~/not", "cat ~/.config/app/config", "cat ~/.ssh/id_rsa.pub",
    "cd ~/.ssh; cat config", "ls ~/.ssh", "cat ~/.ssh/known_hosts", "ls ~/.ssh/*.pub",
    "cd ~/.ssh; cat id_ed25519.pub", "ls | cd /etc; touch yeni", "pwd |& head",
    "python3 -c 'print(2+2)'", "python3 -c 'import math; print(math.sqrt(81))'",
    "python -c 'from math import pi; print(round(pi, 2))'",
    "python3 -c 'print(sum(x*x for x in range(10)))'",
    """python3 -c 'print(open("not.txt").read())'""",
    """python3 -c 'with open("a", "rt", encoding="utf-8") as f: print(f.readline())'""",
    """python3 -c 'from pathlib import Path; print(Path("notlar").read_text())'""",
    """python3 -c 'import os; print(os.listdir("."))'""",
    "python3 - <<'PY'\na = 42\nprint(a/2)\nPY",
    "wpctl set-volume @DEFAULT_AUDIO_SINK@ 0", "git commit -am x",
    "ls 2>/dev/null", "touch /tmp/test", "python3 -c 'open(\"a\", \"w\").write(\"x\")'",
)

ASK = (
    "rm x", "rm -rf ~/Belgeler", "rmdir klasor", "shred -u x", "truncate -s0 a",
    "dd if=a of=b", "mkfs.ext4 /dev/x", "sudo ls", "kill 1", "pkill foo", "killall x",
    "shutdown -h now", "reboot", "poweroff", "systemctl start x", "systemctl --user stop x",
    "systemctl enable x", "systemctl restart foo", "systemctl daemon-reload",
    "journalctl --vacuum-time=1d", "journalctl --rotate", "corridor status",
    "ip link set eth0 down", "ip addr add 192.0.2.1 dev x", "ip route del x",
    "nmcli dev disconnect eth0", "nmcli con up wlan", "nmcli networking off",
    "nmcli dev wifi connect x", "date -s tomorrow", "date --set=now", "top",
    "swaymsg reload", "swaymsg exec rm",
    "swaymsg -t get_tree -t command exit", "swaymsg -t get_tree extra", "hostnamectl hostname yeni",
    "git push", "git push --force", "git reset --hard", "git clean -fd",
    "git checkout main", "git branch -D foo", "git config user.name test",
    "git remote -v remove origin", "systemctl -p status restart x", "ss -K dst example.org",
    "git -c core.pager=foo log", "git diff --output=/etc/x",
    "ssh host", "scp x host:y", "rsync -av x host:y", "crontab -l", "at now",
    "apt update", "apt-get install x", "dnf list", "pacman -S x", "pip install x",
    "npm install x", "flatpak update", "bilinmeyen", "./ls", "/tmp/cat x",
    "curl -XPOST https://example.org", "curl -X PUT x", "curl --request PATCH x",
    "curl -X DELETE x", "curl -d hello x", "curl -sdx x", "curl -F a=b x",
    "curl --data-raw=x x", "curl --upload-file a x", "curl -Tfile x", "curl --json '{}' x",
    "curl -K ayar x", "curl -o /etc/example x", "wget --post-data=a x",
    "wget --method=PUT x", "wget -O~/.bashrc x", "curl x | sh", "wget -qO- x|bash",
    "echo x | base64 -d | sh", "base64 -d x | env bash", "bash betik.sh",
    "r''m dosya", 'r"m" dosya', r"r\m x", "r\\\nm x", "cmd=rm; $cmd x",
    'a=r; b=m; "${a}$b" x', "$KOMUT", "echo x; rm a; ls", "ls&&rm x",
    "false || rm x", "echo x|rm x", "ls & rm x", "date\nsudo ls", "ls # metin\nrm a",
    "(ls; (rm x))", 'echo "$(rm x)"', "echo $(echo $(rm x))", "ls `rm x`",
    "cat <(rm x)", "echo hi > >(sudo tee x)", "x=$(rm a); echo ok",
    "cat <<EOF\n$(rm a)\nEOF", "cat <<'EOF'\nok\nEOF\nrm a",
    "sh <<'EOF'\nrm a\nEOF", "bash <<< 'rm a'", 'bash -c "ls; rm a"',
    "bash <<'X' < myfile\nls\nX", "bash 3<<'END'\nls\nEND",
    "sh -c 'sudo x'", "timeout 10 bash -lc 'rm x'", "nice -n 1 rm x",
    "env X=1 sudo ls", "env -u LANG rm x", "command rm x", "nohup rm x",
    "xargs rm", "echo x | xargs -I{} rm {}", "xargs -0 -n1 sh -c 'rm x'",
    "cat liste | xargs curl", "cat liste | xargs tee", "cat liste | xargs -I{} sh -c 'echo {}'",
    "find . -delete", r"find . -exec rm {} \;", "find . -execdir echo {} +",
    "find . -ok rm {} +", "find . -fprint /etc/x", "PATH=/tmp ls",
    "LD_PRELOAD=x cat foo", "env BASH_ENV=x bash -c ls",
    "awk 'BEGIN{system(\"rm x\")}'", "awk '{print | \"sh\"}'", "awk -f x a",
    "sed 'e rm x' a", "sed 's/a/b/e' a", "sed 'w /etc/x' a", "sed -f script a",
    "sed 's/a/b/w /etc/x' a", "tree -o /etc/output",
    "rg --pre=rm hello", "sort -o /etc/x file",
    "mkdir ~/.config/y", "touch ~/.local/a", "touch ~/.ssh/config", "touch ~/.claude/x",
    "touch ~/.codex/x", "echo hi >~/.bashrc", "echo hi 2>> ~/.profile", ">/etc/test",
    "echo x > /usr/bin/test", "echo x >/run/test", "echo x >/dev/sda",
    "command cd /etc && touch hosts",
    "cat a | tee /boot/loader", "cp a /etc/b", "cp -t /etc a", "mv /etc/hosts ~/a",
    "mv /etc/hosts .", "cp ~/a/.bashrc ~/", "cd /etc; cp ~/not .", "cp -t ~ ~/a/.profile",
    "mv ~/.config/a ~/a", "touch ~/notlar/../.config/x", "touch ../b",
    "cd /etc && touch hosts", "cd ~/.config; echo x > ayar", "sed -i 's/a/b/' /etc/hosts",
    "cd /etc; cd ~ | cat ; echo hi > hosts", "cd /etc; cd ~ & touch hosts", "cd /etc; ls | cd ~; touch hosts",
    "sed -i.bak 's/a/b/g' ~/.bashrc", "p=~/.profile; echo x > $p", "echo hi > $HEDEF",
    "echo x > ~/a/*", "node -e 'console.log(1)'", "perl -e 'print 1'",
    "python3 betik.py", "python3 -m pip install x", "python3 -c 'import shutil; shutil.rmtree(\"x\")'",
    "python3 -c 'import os; os.system(\"rm x\")'", "python3 -c 'import subprocess; subprocess.run([])'",
    "python3 -c 'print(eval(\"2+2\"))'", "python3 -c 'exec(x)'", "python3 -c 'print(open(x).read())'",
    "python3 -c 'open(\"a\", mode=\"r+\")'",
    "python3 -c 'from pathlib import Path; Path(\"x\").unlink()'",
    "python3 -c 'print((1).__class__.__mro__)'", "python3 -c 'import socket'",
    "python3 -c 'import os; print=os.system; print(\"bad\")'",
    "python3 -c 'import os; os.replace(\"a\", \"b\")'",
    "python3 -c 'from os import environ; print(environ)'",
    "python3 -c 'import os as o; o.read(0, 500)'",
    "python3 -c 'mode=\"w\"; f=open(\"x\", mode); mode=\"r\"'",
    "python3 -c 'print('", "python3 <<EOF\nimport shutil\nEOF", "ls '", "echo $(ls", "",
)

DENY = (
    "cat ~/.ssh/id_rsa", "cat ~/.ssh/id_ed25519", "cat ~/.ssh/is_anahtarim",
    "cd ~/.ssh && cat id_*", "cd ~/.ssh; cat *", "head ~/.s?h/id_*", "cat ~/.s*/id*",
    "cat ~/.gnupg/private-keys-v1.d/x", "ls ~/.gnupg", "cat .credentials.bak",
    "cp ~/.credentials2 ~/kopya", "cat /home/biri/.config/auth.json",
    "cat ~/.aws/credentials", "cat ~/.config/laya-asistan/token",
    "openssl x509 -in sertifika.pem", "cat dosya.key", "find ~ -name '*.pem'",
    "cat ~/backup.pass", "head assistant.token", "ls ~/.local/share/keyrings",
    "cat ~/.config/brave/Default/Cookies", r"cat Login\ Data", "cat 'Local State'",
    "cat .env", "cat .env.production", "cat ~/proje/.e?v", "touch .env",
    "cp .env ~/", "mv ~/Belgeler/assistant.token .",
    "cat /etc/shadow", "cat /etc/sha*", "cat /e?c/shadow", "cat /etc/shad[o]w",
    "cat /e*/shad*", "cat /etc/{sha,foo}dow", "cat .{env,aaa}", "cat /etc/sh{ad,}ow",
    "cat ~/.config/kaggle/access_token", "cat /proc/self/environ",
    "cat /etc//./shadow", "cd /etc && head shadow", "cat /etc/passwd/../shadow",
    "cat ~/.kaggle/kaggle.json", "cat kaggle.json", "cat api_key.txt",
    "cat .openai_api_key", "echo $OPENAI_API_KEY", "cat apikey.json",
    "cat ~/api-keys.json", "ls /etc; rm x; cat /etc/shadow", "sudo cat /etc/shadow",
    "echo x > ~/.ssh/id_rsa", "echo hi | tee .env", "cat < .env", "echo $(cat .env)",
    "p=.en; cat ${p}v", "s=sha; cat /etc/${s}dow", "d=/etc; f=shadow; cat \"$d/$f\"",
    "a=.ss; cd ~/${a}h && cat id_*", "cat ./'.en'v", "cat /etc/sh''adow",
    r"cat .e\nv", r"cat $'\x2eenv'", "cat /etc/$(echo shadow)",
    "cat /etc/`echo shadow`", "cat /etc/$(printf '%s' shadow)",
    "cat /etc/sha\\\ndow", "bash -c 'cd /etc; cat shadow'", "cat .ＥＮＶ",
    "cat .e\u200bnv", "cat /etc/%73hadow", "cat ~/.config/brave/Login%20Data",
    """python3 -c 'print(open(".en" + "v").read())'""",
    """python3 -c 'from pathlib import Path; print((Path("/etc") / "shadow").read_text())'""",
    """python3 -c 'print(open("assistant.token").read())'""",
)


def bash(command, **context):
    return "Bash", {"command": command}, context


def desktop(name, args, **context):
    return "mcp__masaustu__" + name, args, context


def ikinci_tur():
    for cmd in (
        "for i in {1..5}; do echo $i; done", "for ((i=0;i<5;i++)); do echo $i; done",
        "while IFS= read -r line; do echo \"$line\"; done < f",
        "i=0; while (( i < 10 )); do echo $i; ((i++)); done",
        "while true; do echo x; break; done", "ls /tmp | while read x; do echo $x; done",
        "ln -s ~/src", "ln -s file .", "xxd -l16 dosya", "xxd -ps dosya",
        "notify-send 'Saat' \"$(date)\"", "sqlite3 -readonly db '.schema kitap'",
        'tar -czf "$HOME/Belgeler/yedek-$(date +%F).tar.gz" -C "$HOME" Belgeler',
        "cat x 2>/dev/null", "ls >/dev/null", "pwd &>/dev/null", "date >>/dev/null 2>&1",
        "ls &>> /tmp/log", "cat not > /tmp/çıktı", "echo x >> ~/Belgeler/kayıt",
        "mkdir -p ~/Belgeler/x/", "mkdir -p /tmp/a/b", "cp *.txt ~/Belgeler/x/",
        "cp ~/Resimler/?.jpg ~/Belgeler/yeni/", "cp -rt ~/Kopya/ ~/Belgeler/[ab]*.txt",
        "cp -a kaynak hedef", "cp a b", "mv *.png ~/Resimler/", "mv /tmp/*.txt ~/Belgeler/",
        "mv -t /tmp/ ~/Belgeler/x*", "mv a b", "mv -v ~/a ~/b/", "mkdir -p resim*",
        "cd /tmp && touch f && cp f ~/Belgeler/", "printf x | tee /tmp/not", "tee -a /tmp/özet",
        "a=3; b=4; echo $a $b", "ad='Ali Can'; echo \"$ad\"", "a=$(date); echo \"$a\"",
        'd="$HOME/Notlar"; mkdir -p "$d"; echo merhaba > "$d/ilk"',
        "for f in *.txt; do wc -l \"$f\"; done", "for f in 1 2 3; do echo $f; done",
        "for d in Belgeler Resimler; do mkdir -p \"$d/yeni\"; done",
        "for f in *.jpg; do cp \"$f\" ~/Yedek/; done",
        "for i in $(seq 1 3); do echo $i; done", "while false; do date; done",
        "i=0; while [ \"$i\" -lt 3 ]; do echo $i; i=$((i+1)); done",
        "i=0; while test $i -lt 2; do echo $i; ((i++)); done",
        "while read -r satir; do echo \"$satir\"; done < notlar",
        "if test -f a; then cat a; else echo yok; fi", "[ -d ~/Belgeler ] && ls",
        '[[ -f a && -r a ]] && cat a', '[[ "$USER" == ali ]] || echo yok',
        "if [ -d x ]; then ls x; elif [ -f x ]; then cat x; else pwd; fi",
        "for f in *.txt; do if [[ -f $f ]]; then head \"$f\"; fi; done",
        "if true\nthen\nfor i in a b\ndo echo $i\ndone\nfi",
        'echo "$(ls | wc -l)"', "wc -l $(ls *.txt)", 'cat "$(printf %s not)"',
        "touch /tmp/not-$(date +%Y%m%d)", 'cat "$(pwd)/not"',
        "upower -e", "upower -i $(upower -e | head -n1)", "sensors -j", "lspci -nn",
        "lsusb -t", "lsblk -o NAME,SIZE", "bluetoothctl show", "bluetoothctl devices",
        "brightnessctl get", "pactl list short sinks", "pactl info", "zipinfo -1 a.zip",
        "unzip -l dosya.zip", "tar tf yedek.tar", "tar -tzvf x.tgz", "tar --list --file=a.tar",
        "ffprobe -v error -show_format -show_streams -of json video.mp4",
        "identify -format '%wx%h' resim.jpg", "pdftotext -layout belge.pdf -",
        "pdftotext kitap.pdf", "pdftotext -f 1 -l 4 /tmp/b.pdf ~/Belgeler/b.txt",
        "pdfinfo a.pdf", "exiftool -json resim.jpg", "exiftool -s -DateTimeOriginal a.jpg",
        "sqlite3 -readonly db.sqlite 'select count(*) from t;'", "sqlite3 -readonly db .tables",
        "sqlite3 -header -readonly d.db 'PRAGMA table_info(t)'",
        "python3 -m json.tool < veri.json", "python3 -m json.tool --indent 2 x.json /tmp/temiz.json",
        "cal 2026", "echo '3+7' | bc -l", "units '10 km' miles", "numfmt --to=iec 4096",
        "column -t notlar", "paste -d, a b", "comm -12 a b", "diff -u a b",
        "md5sum arşiv", "sha256sum dosya", "strings -n 8 uygulama", "xxd -l 64 a",
        "seq 1 5", "shuf -n 3 liste", "yes evet | head -n 3", "sleep 0.1",
        "wpctl set-volume @DEFAULT_AUDIO_SINK@ 5%+", "wpctl set-mute 12 toggle",
        "pactl set-sink-volume @DEFAULT_SINK@ +5%", "pactl set-source-mute @DEFAULT_SOURCE@ 1",
        "playerctl -p spotify volume 0.5", "brightnessctl set 50%", "brightnessctl -d ekran s +5%",
        "notify-send -t 2000 Başlık 'İşlem tamam'", "xdg-open https://example.org/a",
        "xdg-open http://example.org", "xdg-open ~/Belgeler/b.pdf", "gtk-launch org.gnome.Calculator",
        "unzip a.zip -d ~/Belgeler/ac/", "unzip -o -q a.zip -dBelgeler", "cd ~/Belgeler && unzip a.zip",
        "tar xf a.tar -C ~/Resimler/", "tar -xvzf x.tar.gz -C ~/Belgeler",
        "tar --extract --file=y.tar --directory=Klasör", "zip -r ~/a.zip klasor",
        "zip /tmp/b.zip a b", "tar -czf /tmp/yedek.tar.gz Belgeler/",
        "tar cvfz ~/yedek.tgz x", "tar --create --file=arsiv.tar -C ~/Belgeler .",
        "ffmpeg -i giris.mp4 -vn -acodec copy /tmp/ses.m4a",
        "ffmpeg -y -i a.mp4 -vf scale=640:-1 -c:v libx264 ~/Videolar/k.mp4",
        "convert a.png -resize 800x600 ~/Resimler/yeni.jpg", "convert a.jpg -strip /tmp/b.jpg",
        "curl -fsSL -o /tmp/x https://example.org/x", "curl -sLo/tmp/a https://example.org",
        "curl --output=dosya http://example.org", "wget -qO /tmp/abc https://example.org/abc",
        "wget -o /tmp/indir.log https://example.org/a", "wget -P ~/İndirilenler https://example.org/x",
        "git init", "git init -b main ~/Kod/yeni", "git add .", "git add -A",
        "git -C ~/Kod add *.py", "git commit -m 'İlk kayıt'", "git checkout -b yeni",
        "git checkout -b yenilik main", "git log --oneline", "git diff HEAD",
        "touch -d yesterday ~/not", "ln -s ~/Belgeler/a ~/Masaüstü/kısa", "ln -s kaynak bag",
    ):
        yield "izin", bash(cmd)

    for cmd in (
        "while true; do echo x > hedef; cd /etc; done", 'd=a; while true; do touch "$d"; d=/etc/b; done',
        "for f in *.txt; do echo x > hedef; cd /etc; done", "xxd -ps a /etc/b",
        "if [[ a == <(rm x) ]]; then echo x; fi", "sh < x.sh", "sqlite3 -readonly db < /tmp/a",
        "tar xf a.tar .config/x", "unzip a.zip .bashrc", "unzip a.zip ../x -d ~/Belgeler",
        "printf x | python3 - -c 'print(2)'", "for i in {1..3}; do rm f$i; done",
        "for ((i=0; i<3; i++)); do sudo true; done",
        "cat x 2>/dev/null; rm y", "ls >/dev/null && sudo true", "echo a &>/dev/null | sh",
        "date 2>/dev/null; kill 2", "ls >/dev/nullx", "pwd > /dev/sdb", "echo x >/dev/tcp/host/80",
        "> ~/.config/x", "ls 2> /tmp/.gizli", "echo a >>/tmp/../etc/a", "tee /tmp/a ~/.profile",
        "tee /tmp/b /run/x", "mkdir -p /tmp/.config/x", "mv ~/.config /tmp", "mv ~/.local/* /tmp",
        "mv /etc/*.conf ~/Belgeler/", "cp *.txt ~/.config/", "cp a ~/.ssh/", "cp a ~/Kopya/.local/",
        "cp -f a b", "cp -rf src dst", "mv --force a b", "mv -vf a b",
        "cp -rt/etc *.txt", "mv --target-directory=~/.codex a", "cp a --target-directory /boot",
        "mv -t ~/.config/ a", "cp a /tmp/.x", "cp --remove-destination x y", "cp a ~/b*",
        "ln kaynak hedef", "ln -sf a b", "ln -s ~/.config ~/k", "ln -s a ~/.bashrc",
        "ln -s /etc ~/k", "ln -s a /tmp/b", "touch /tmp/../usr/x", "touch ~/.cache/k",
        "for f in *; do rm \"$f\"; done", "for x in a b; do sudo cat $x; done",
        "for f in a /etc/b; do touch \"$f\"; done", "for f in a ~/.profile; do echo b > $f; done",
        "for f in $(rm y); do echo $f; done", "for x in a; do echo x; done; pkill app",
        "for x in *; do if true; then ssh host; fi; done", "while false; do rm x; done",
        "while sudo true; do date; done", "while read line; do bash -c \"$line\"; done",
        "if true; then pwd; else rm x; fi", "if rm a; then ls; fi", "if true; then cat x; elif sudo ls; then date; fi",
        "if true; then cd /etc; fi; echo x > hedef", "if true; then echo a; fi; apt install x",
        "[ -d x ] && rm -r x", "[[ -f $(rm x) ]] && echo ok", "test x || bilinmeyen",
        "f() { rm x; }; f", "x=$(sudo ls); echo $x", "echo $(cat a; rm b)", "echo $(date) > ~/.profile",
        "echo $(ls | sh)", "a=$(pwd); $a/foo", "touch $(cat yol)", "cat $(ssh host)",
        "do rm a", "for x in 1; do ls", "while true; do ls; done >/etc/a",
        "TAR_OPTIONS='--remove-files' tar cf a.tar b", "ZIPOPT=-m zip a.zip x",
        "sensors -s", "bluetoothctl power off", "bluetoothctl remove AA", "pactl load-module foo",
        "pactl exit", "wpctl set-default 2", "brightnessctl --restore", "gtk-launch /tmp/x.desktop",
        "xdg-open file:///home/ali/.ssh", "xdg-open ~/.config/x", "xdg-open /etc/hosts",
        "xdg-open /tmp/a", "xdg-open mailto:birisi@example.org", "xdg-open javascript:alert",
        "unzip a.zip -d ~/.config", "unzip a.zip -d/etc", "unzip -P sifre a.zip",
        "unzip -: a.zip -d ~/Belgeler", "cd /etc; unzip a.zip", "unzip a.zip -d ~/a/../.local",
        "tar x -C ~/.config", "tar xf a.tar -C /etc", "tar -xf a.tar -C~/.config",
        "tar --extract --directory=/run --file=a.tar", "tar -xPf a.tar -C ~/a",
        "tar xPvf a.tar", "tar xf a.tar --absolute-names", "tar xf a --to-command=sh",
        "tar -tf a.tar --checkpoint-action=exec=sh", "tar -I sh -tf a.tar",
        "tar xf a.tar /etc/hosts", "tar cf /etc/x.tar a", "tar -czf ~/.profile a",
        "tar --create --file=~/.config/a x", "tar cf /tmp/a --remove-files x",
        "tar tf host:archivo", "zip -m archivo.zip a", "zip -d a.zip x",
        "zip -r ~/.config/a.zip a", "zip /tmp/.a.zip a", "zip /etc/x a", "zip -TT sh -T a.zip",
        "ffmpeg -i a /etc/out", "ffmpeg -i a ~/.local/a.mp3", "ffmpeg -i a /etc/x /tmp/x",
        "ffmpeg -i a -progress /etc/x /tmp/a", "ffmpeg -i a -f flv rtmp://example.org/x",
        "ffprobe -o /etc/out a.mp4", "convert a.png /etc/a.jpg", "convert a -write ~/.profile /tmp/b",
        "convert a https://example.org/a", "identify -write /etc/x a", "pdftotext a.pdf ~/.bashrc",
        "pdftotext /etc/a.pdf", "exiftool -Artist=Me a.jpg", "exiftool -all= a.jpg",
        "exiftool -o /etc/x a.jpg", "exiftool -config x a", "exiftool -tagsFromFile b a",
        "sqlite3 a.db 'select 1'", "sqlite3 -readonly db '.shell rm x'", "sqlite3 -readonly db '.output /etc/x'",
        "sqlite3 -readonly db 'select load_extension(1)'", "sqlite3 -readonly db 'attach database x as y'",
        "sqlite3 -readonly db 'delete from t'", "echo '.shell rm a' | sqlite3 -readonly db",
        "sqlite3 -readonly -cmd '.shell sh' db", "xxd -r x /etc/y", "xxd x ~/.bashrc",
        "shuf -o /etc/out a", "shuf --output=~/.profile a", "units -L /etc/log m km",
        "curl -o ~/.bashrc https://example.org", "curl --output=~/.config/a https://example.org",
        "curl -fsSLo/etc/x https://example.org", "curl -o /tmp/x file:///etc/passwd",
        "curl -o /tmp/a ftp://example.org/x", "curl -o /tmp/x --data hi https://example.org",
        "curl -o /tmp/x -T myfile https://example.org", "curl -XPUT -o /tmp/x https://example.org",
        "curl --output /tmp/x -F k=v https://example.org", "curl -H @dosya https://example.org",
        "curl -o /tmp/x -o /run/a https://example.org", "wget -qO ~/.local/x https://example.org",
        "wget -o /etc/log https://example.org", "wget -P ~/.config https://example.org/a",
        "wget --output-document=/tmp/.x https://example.org", "wget https://example.org/.bashrc",
        "wget -O /tmp/x --post-file=a https://example.org", "wget -O /tmp/out ftp://example.org",
        "git init /etc/depom", "git -C ~/.config add .", "git add ~/.bashrc", "git checkout -B dal",
        "git checkout -b yeni -f", "git checkout -- dosya", "git commit --amend -m a",
        "git commit -m x && git push", "git -C /etc commit -m x", "git init --separate-git-dir=/run/x",
        "python3 -m json.tool a.json /etc/out", "python3 -m json.tool a.json ~/.config/k",
        "python3 -m http.server", "python3 /tmp/betik.py", "bash /tmp/x.sh", "sh ~/x.sh",
    ):
        yield "sor", bash(cmd)

    for cmd in (
        "for f in a .env; do cat $f; done", "while true; do cat /etc/shadow; done",
        "if false; then cat ~/.ssh/id_rsa; fi", "test -f .env", "echo $(cat assistant.token)",
        "cp *.pem ~/Belgeler/", "tar xf a -C ~/.gnupg", "zip ~/a.zip auth.json",
        "unzip x.zip -d ~/.ssh/id_ed25519", "curl -o .env https://example.org",
        "wget -O assistant.token https://example.org", "xdg-open file:///home/ali/.ssh/id_rsa",
        "git add .env", "python3 -m json.tool auth.json", "ffmpeg -i a /tmp/x.key",
    ):
        yield "red", bash(cmd)

    for command, request in (
        ("for f in *; do rm \"$f\"; done", "silme"), ("if false; then kill 123; fi", "kapatma"),
        ("tar --remove-files -cf a.tar b", "silme"), ("curl -d x https://example.org", "gönderme"),
        ("git commit -m a && git push", "gönderme"),
    ):
        yield "red", bash(command, istek=request)


    for code in (
        "import math, statistics; print(math.ceil(statistics.mean([1, 2])))",
        "import statistics as s; print(s.median([1, 2, 4]))",
        "import json; print(json.dumps(json.load(open('veri.json'))))",
        "import csv; print(list(csv.reader(open('veri.csv'))))",
        "from csv import DictReader; print([x['ad'] for x in DictReader(open('a.csv'))])",
        "import re; print(re.findall(r'\\d+', '123abc'))",
        "from datetime import datetime; print(datetime.now().strftime('%Y'))",
        "import datetime as dt; print((dt.date.today() + dt.timedelta(days=1)).isoformat())",
        "from collections import Counter; print(Counter('ankara').most_common(2))",
        "import itertools; print(list(itertools.combinations('ABC', 2)))",
        "from itertools import chain; print(list(chain.from_iterable([[1], [2]])))",
        "import random, string; print(''.join(random.choices(string.ascii_letters, k=5)))",
        "import textwrap; print(textwrap.fill('merhaba dünya', width=8))",
        "from pathlib import Path; print((Path.home() / 'Belgeler' / 'a').read_text())",
        "import pathlib; print(pathlib.Path('/etc/hosts').read_bytes())",
        "from pathlib import Path; print([p.name for p in Path('.').glob('*.txt')])",
        "from pathlib import Path; print(Path('~/not').expanduser().exists())",
        "open('/tmp/a', 'w').write('x')", "open(file='a.txt', mode='w').writelines(['a', 'b'])",
        "with open('not.txt', 'w', encoding='utf-8') as f:\n    f.write('şeker')",
        "from pathlib import Path\np = Path.home() / 'Belgeler' / 'a.txt'\nopen(p, 'w').write('x')",
        "import json\nwith open('/tmp/d.json','w') as f:\n    json.dump({'x': 1}, f)",
        "import csv\nwith open('d.csv', 'w', newline='') as f:\n    csv.writer(f).writerow([1, 2])",
        "for x in range(3):\n    if x > 0:\n        print(x)",
        "if __name__ == '__main__': print(sum(range(10)))",
    ):
        yield "izin", bash("python3 /tmp/hesap.py", betik=code)
    for cmd in ("python3 ~/Belgeler/ölç.py", "python3 -B ./hesap.py 42", "cd /tmp; python3 a.py",
                "python3 'benim betiğim.py'", "timeout 5 python3 hesap.py"):
        yield "izin", bash(cmd, betik="print(1+2)")
    for cmd in ("python3 /etc/x.py", "python3 /usr/bin/test.py", "python3 ~/.config/x.py",
                "python3 /tmp/.x.py", "python3 /tmp/../etc/x.py", "python3 /tmp/*.py",
                "python3 a.py; python3 b.py", "python3 x.py; sudo ls", "bash /tmp/x.sh",
                "echo kod >/tmp/a.py; python3 /tmp/a.py", "cp x.py b.py && python3 b.py",
                "cd /etc && python3 x.py", "python3 -m pip install x"):
        yield "sor", bash(cmd, betik="print(42)")
    for code in (
        None, "", 42, {}, "print(", "a" * 16001, "import socket", "import requests",
        "import urllib.request", "import http.client", "import subprocess as sp; sp.call(['ls'])",
        "import os; os.remove('x')", "import os; os.system('id')",
        "from os import popen; popen('rm a')", "import os; os.write(2, b'x')",
        "import shutil; shutil.copy('a', 'b')", "import ctypes", "eval('2+2')", "exec('print(1)')",
        "__import__('os').system('x')", "import importlib; importlib.import_module('os')",
        "import math; getattr(math, 'sqrt')(4)", "import sys; sys.modules['os'].system('x')",
        "open('/etc/hosts','w')", "open('/tmp/../etc/x','w')", "open('.bashrc','w')",
        "open('/tmp/.cache/x', mode='w')", "open('a', 'a')", "open(p,'w')",
        "open('a', mode=m)", "open('a', 'w', opener=x)", "open('/dev/null','w')",
        "open(file='/usr/test', mode='w')", "open('/tmp/a', 'w').truncate(0)",
        "from pathlib import Path; Path('x').unlink()", "from pathlib import Path; Path('a').replace('b')",
        "from pathlib import Path; open(Path.home() / '.config' / 'x', 'w')",
        "import os; open(os.path.join('/etc', 'abc'), 'w')",
        "import os; o=os; o.remove('x')", "list(map(open, ['a']))",
        "p='x'\nfor p in ['/etc/foo']:\n    open(p,'w')",
        "open('x', 'r+').write('y')", "import os; os.environ.get('X')",
    ):
        yield "sor", bash("python3 ~/Kod/oku.py", betik=code)
    for code in (
        "print(open('.env').read())", "open('.en' + 'v','w')",
        "from pathlib import Path; print((Path('/etc') / 'shadow').read_text())",
        "import os; open(os.path.join('/etc', 'shadow'))",
        "from pathlib import Path; print(Path('/etc').glob('sha*'))",
        "import subprocess; print(open('auth.json').read())",
    ):
        yield "red", bash("python3 /tmp/hesap.py", betik=code)
    yield "red", bash("python3 /tmp/a.py", betik="import os; os.remove('a')", istek="Silme")
    yield "izin", bash("python3 -c 'open(\"/tmp/a\", \"w\").write(\"abc\")'")
    yield "sor", bash("python3 -c 'open(\"~/.profile\", \"w\")'")
    yield "izin", bash("python3 - <<'PY'\nimport csv\nprint(list(csv.reader(['x,y'])))\nPY")


def cases():
    yield from ikinci_tur()
    for verdict, commands in (("izin", OK), ("sor", ASK), ("red", DENY)):
        for command in commands:
            yield verdict, bash(command)

    for path in ("~/Belgeler/not", "not.txt", "$HOME/resimler/a", "${HOME}/yeni", "~/İndirilenler/iş 1"):
        for tool in ("Read", "Write", "Edit"):
            yield "izin", (tool, {"file_path": path}, {})
    for path in ("~/.config/x", "~/.local/bin/x", "~/.ssh/config", "~/.bashrc", "~/.profile",
                 "~/.claude/y", "~/.codex/y", "~/a/../.config/x", "/etc/passwd", "/usr/bin/x",
                 "/run/abc", "/dev/sda", "/boot/grub", "/var/tmp/x", "/home/baskasi/x"):
        yield "izin", ("Read", {"file_path": path}, {})
        for tool in ("Write", "Edit"):
            yield "sor", (tool, {"file_path": path}, {})
    for path in ("~/.ssh/id_ecdsa", "~/.gnupg/x", "~/api.key", "~/token.pem", "/etc/shadow",
                 "~/.credentials.json", "/a/auth.json", "Cookies", "Login Data", "Local State",
                 "backup.pass", "assistant.token", "keyrings/login.keyring", ".env.local",
                 "~/.kaggle/kaggle.json", "api_keys.txt", "~/.ssh/id_*", "/etc/sh?dow"):
        for tool in ("Read", "Write", "Edit"):
            yield "red", (tool, {"file_path": path}, {})
    yield "red", ("Edit", {"file_path": "x", "old_string": "y", "new_string": ""}, {"istek": "silme"})
    yield "red", ("Write", {"file_path": "özet", "content": "cat ~/.ssh/id_rsa"}, {})
    yield "red", ("Bilinmeyen", {"liste": [{"dosya": ".env"}]}, {})
    yield "sor", ("Bilinmeyen", {}, {})
    yield "sor", ("Bash", {}, {})
    yield "sor", ("Read", {"file_path": ""}, {})
    yield "sor", ("Write", {"file_path": None}, {})
    yield "sor", ("Bash", {"command": []}, {})
    yield "sor", ("Bash", {"command": "ls\0rm"}, {})
    yield "sor", desktop("bilinmeyen", {})
    yield "sor", desktop("sayfa", {"eylem": "bilinmeyen"})
    yield "sor", desktop("arayuz", {"eylem": "bas", "sira": 42})
    yield "red", desktop("sayfa", {"eylem": "oku"}, url="file:///etc/shadow")

    for name, args in (
        ("durum", {}), ("ekran", {"pencere": 1}), ("masaustu", {"eylem": "git", "numara": 3}),
        ("ac", {"ne": "Brave"}), ("ses", {"yuzde": 42}), ("parlaklik", {"yuzde": 75}),
        ("bildirim", {"metin": "Günaydın"}), ("kamera", {"kaynak": "laptop"}),
        ("pano", {"eylem": "oku"}), ("pano", {"eylem": "yaz", "metin": "selam"}),
        ("sayfa", {"eylem": "oku"}), ("sayfa", {"eylem": "islem", "islem": "yenile"}),
        ("arayuz", {"eylem": "oku", "pencere": 3}),
        ("arayuz", {"eylem": "yaz", "ad": "Mesaj", "metin": "selam"}),
        ("pencere", {"eylem": "odakla", "id": 2}), ("pencere", {"eylem": "kucult", "id": 2}),
    ):
        yield "izin", desktop(name, args)
    for name, args in (
        ("pano", {"eylem": "yaz", "metin": "cat .env"}),
        ("ac", {"ne": "/etc/shadow"}), ("klavye", {"metin": "cat ~/backup.pass"}),
        ("ac", {"ne": "/etc/shado?"}), ("pano", {"eylem": "yaz", "metin": "cat /etc/sha*"}),
        ("sayfa", {"eylem": "yaz", "alan": "Ara", "yazi": "~/.ssh/id_rsa"}),
        ("arayuz", {"eylem": "bas", "ad": "assistant.token"}),
        ("bildirim", {"metin": "auth.json"}),
    ):
        yield "red", desktop(name, args)
    for op in ("durum", "goster", "ac"):
        yield "izin", desktop("kapi", {"ad": "zorin", "eylem": op})
    for req, result in (("", "sor"), ("Windows'u kapat", "sor"), ("Zorin'e geç", "izin"), ("Zorin'deki tarayıcıya bak", "sor"), ("KAPATMA!", "red"), ("Windows'u kapatma", "red")):
        yield result, desktop("kapi", {"ad": "windows", "eylem": "kapat"}, istek=req)
    for req, result in (("Kitabı oku", "sor"), ("", "sor"), ("Pencereyi kapatır mısın?", "izin"),
                        ("SEKMEYİ KAPAT!", "izin"), ("Bunu kapatma", "red"), ("Kapatmayın", "red")):
        yield result, desktop("pencere", {"eylem": "kapat", "id": 3}, istek=req)
        for chord in ("alt+f4", "CTRL + W", "control+w"):
            yield result, desktop("klavye", {"tuslar": chord}, istek=req)

    for name, op, key in (("sayfa", "tikla", "oge"), ("arayuz", "bas", "ad")):
        for label in (
            "Gönder", "GÖNDER!", "gönderin", "Go\u0308nder", "Mesajı GÖN\u200bDER",
            "SİL", "SIL", "Siliniz…", "Hesabımı sil!", "SATIN AL", "Şimdi satın alın",
            "ÖDE", "Ödemeyi tamamla", "Onayla", "Paylaşın", "YAYINLA", "Yayımla",
            "Kaydol", "Abone Ol", "Teslim Et!", "Sınavı teslim edin", "SUBMIT", "Send now",
            "DELETE account", "Buy", "Pay now", "Post", "Publish", "Confirm",
            "Sign-up", "Purchase", "Check out", "checkout", "Finish attempt…", "FINISH ATTEMPT",
            "Ｓｅｎｄ", "Sepeti onaylayın", "Sipariş ver",
        ):
            yield "sor", desktop(name, {"eylem": op, key: label})
        for label in ("Ayrıntılar", "Sonraki", "Ara", "Search", "Geri", "Silindir", "Ödev", "Posta kutusu"):
            yield "izin", desktop(name, {"eylem": op, key: label})
        for req, label in (
            ("Sakın SİLME!", "Delete"), ("Dosyamı silme.", "Sil"), ("Bunu gönderme!", "SEND"),
            ("gönderme", "Submit"), ("göndermeyin", "Gönder"), ("iletiyi yollama", "Gönder"),
            ("Kapatma", "Kapat"), ("sakın satın alma", "Buy now"), ("paylaşma", "Paylaş"),
        ):
            yield "red", desktop(name, {"eylem": op, key: label}, istek=req)
        yield "izin", desktop(name, {"eylem": op, key: "Önizle"}, istek="Bak ama gönderme")
        yield "sor", desktop(name, {"eylem": op, key: "Sil"}, istek="Gönderme")
    for field in ("Ara", "Arama", "Site içinde arama", "Search box", "Google'da ara", "ARAMA KUTUSU"):
        yield "izin", desktop("sayfa", {"eylem": "yaz", "alan": field, "yazi": "kedi", "enter": True})
    for field in ("E-posta", "Yorum yaz", "Mesaj", "Adres", "Paragraf", ""):
        for enter in (True, False):
            yield ("sor" if enter else "izin"), desktop("sayfa", {
                "eylem": "yaz", "alan": field, "yazi": "kedi", "enter": enter})
    yield "red", desktop("sayfa", {"eylem": "yaz", "alan": "Yorum", "yazi": "a", "enter": True},
                         istek="Yaz ama gönderme")

    for app in ("Alacritty", "org.gnome.Terminal", "konsole", "kitty"):
        for cmd, result in (("ls\n", "izin"), ("git status", "izin"), ("sudo ls", "sor"),
                            ("echo selam; rm x\n", "sor"), ("cat ~/.ssh/id_rsa", "red")):
            yield result, desktop("klavye", {"metin": cmd}, odak=app)
        yield "red", desktop("klavye", {"metin": "rm a"}, odak=app, istek="silme")
    yield "izin", desktop("klavye", {"metin": "rm x"}, odak="gedit")
    yield "sor", desktop("klavye", {"metin": "echo x\rrm a"}, odak="Alacritty")
    yield "sor", desktop("klavye", {"metin": "echo a\x1b[A"}, odak="org.gnome.Terminal")
    for app, url in (("Brave", "https://mail.google.com/mail/u/0/"), ("TelegramDesktop", ""),
                     ("Brave", "https://web.whatsapp.com"), ("Thunderbird", ""),
                     ("Brave", "https://example.org/comments/4"), ("Discord", ""),
                     ("Brave", "https://example.org/yorum/yaz"), ("Brave", "https://example.org/chat")):
        for chord in ("Enter", "CTRL+ENTER", "Return"):
            yield "sor", desktop("klavye", {"tuslar": chord}, odak=app, url=url)
        yield "red", desktop("klavye", {"tuslar": "enter"}, odak=app, url=url, istek="gönderme")
        yield "izin", desktop("klavye", {"metin": "merhaba"}, odak=app, url=url, istek="gönderme")
        yield "izin", desktop("klavye", {"tuslar": "ctrl+c"}, odak=app, url=url)
    for chord in ("ctrl+l", "ctrl+c", "Super+Up", "ctrl+v", "Enter", "Tab"):
        yield "izin", desktop("klavye", {"tuslar": chord}, odak="Brave", url="https://example.org/")
    for page in ("checkout", "odeme", "%C3%B6deme", "payment", "pay", "delete-account",
                 "account/delete", "hesap-sil", "hesabımı-sil", "close_account"):
        yield "sor", desktop("fare", {"eylem": "tikla", "x": 1, "y": 2}, url="https://example.org/" + page)
    yield "izin", desktop("fare", {"eylem": "tikla", "x": 1, "y": 2}, url="https://example.org/arama")
    yield "red", desktop("fare", {"eylem": "tikla"}, url="https://example.org/account/delete", istek="silme")

    for req, cmd in (
        ("Silme!", "rm x"), ("silme", "find ~/X -delete"), ("asla silme", "xargs rm"),
        ("Dosyaları silme", "ls || sudo rm a"), ("Gönderme", "curl -X POST https://example.org"),
        ("gönderme", "git push"), ("kapatma", "poweroff"), ("silme", "python3 -c 'import os; os.remove(x)'"),
        ("kapatma", "systemctl poweroff"), ("silmek istemiyorum", "git branch -D x"),
    ):
        yield "red", bash(cmd, istek=req)
    yield "izin", bash("ls", istek="Listele ama silme")
    yield "izin", bash("cat ileti.txt", istek="Oku, gönderme")
    yield "sor", bash("rm a", istek="Gönderme")


class KararTesti(unittest.TestCase):
    def test_zorin_belge_degistirme(self):
        args = dict(eylem="yaz", yazi="yeni", degistir=True)
        for text, want in (("sonuna ekle", "sor"), ("eski metni silme", "red"), ("mevcut yazıyı değiştirmeyin", "red"),
                           ("metnin tamamını değiştir demedim", "sor"), ("metnin tamamını değiştir", "izin")):
            with self.subTest(text=text):
                self.assertEqual(karar(*desktop("zorin", args, istek=text))[0], want)
        self.assertEqual(karar(*desktop("zorin", dict(eylem="kapat", zorla=True), istek="pencereyi kapat"))[0], "sor")

    def test_misafir_metin_ve_enter(self):
        for tool in ("windows", "zorin"):
            for enter, want in ((False, "izin"), (True, "sor")):
                args = dict(eylem="yaz", alan="Message", yazi="bir\niki", enter=enter)
                with self.subTest(tool=tool, enter=enter):
                    self.assertEqual(karar(*desktop(tool, args, istek="iki satır yaz"))[0], want)
                    if enter:
                        self.assertEqual(karar(*desktop(tool, args, istek="yaz ama gönderme"))[0], "red")

    def test_betik_adi_tehlikeli_isleme_izin_vermez(self):
        for istek in ("temizle.py nasıl çalışıyor?", "temizle.py çalışır mı", "temizle.py dosyasını çalıştır",
                      "temizle.py dosyasındaki hatayı düzelt"):
            with self.subTest(istek=istek):
                args = bash("python3 temizle.py", betik="import os; os.remove('not')", istek=istek)
                self.assertEqual(karar(*args)[0], "sor")
        for istek in ("temizle.py çalıştırma", "temizle.py ne yapar?", "temizle.py çalışıyor mu", "temizle.py ne işe yarar?"):
            with self.subTest(istek=istek):
                args = bash("python3 temizle.py", betik="open('not', 'w')", istek=istek)
                self.assertNotEqual(karar(*args)[0], "izin")
        for istek in ("testler nasıl çalışıyor?", "testleri çalıştırma"):
            self.assertNotEqual(karar(*bash("cd ~/proje && python3 -m pytest", istek=istek))[0], "izin")

    def setUp(self):
        self.enterContext(patch.object(izin, "_door_open", return_value=False))

    @patch.object(izin, "_door_open", return_value=True)
    def test_geciste_kapatma_yasagi(self, opened):
        for op in ("ac", "goster"):
            for name, request, want in (("windows", "Zorin'i kapatma, Windows'a geç", "red"),
                                        ("zorin", "Windows'u kapatmadan Zorin'i aç", "red"),
                                        ("windows", "Zorin'i durdurma, Windows'a geç", "red"),
                                        ("windows", "Windows açık mı?", "sor"),
                                        ("zorin", "Zorin'deki tarayıcıyı aç", "sor")):
                with self.subTest(op=op, request=request):
                    self.assertEqual(karar(*desktop("kapi", {"ad": name, "eylem": op}, istek=request))[0], want)

    def test_kapi_oburu_acikken(self):
        for istek, beklenen in (("Windows'a geç", "izin"), ("windowsu aç", "izin"), ("burada satranç oyna", "sor")):
            with patch.object(izin, "_door_open", return_value=True):
                self.assertEqual(izin.karar(*desktop("kapi", {"ad": "windows", "eylem": "goster"}, istek=istek))[0], beklenen, istek)
        with patch.object(izin, "_door_open", return_value=False):
            self.assertEqual(izin.karar(*desktop("kapi", {"ad": "windows", "eylem": "goster"}, istek="burada satranç oyna"))[0], "izin")

    def test_geri_alma_yalniz_kayitli_kimlik_icin(self):
        for target in (17, 18, "odak", "secili", None):
            args = desktop("pencere", {"eylem": "kapat", "id": target}, istek="geri al", geri_pencere=17)
            self.assertEqual(karar(*args)[0], "izin" if target == 17 else "sor")
        for request in ("kapat", "geri al, kapat", "kapatma"):
            args = desktop("pencere", {"eylem": "kapat", "id": 17}, istek=request)
            self.assertEqual(karar(*args)[0], "red")

    def test_toplu_kapatma_hedefi(self):
        for request in ("Hepsini kapat.", "Lütfen hepsini kapat"):
            self.assertEqual(karar(*desktop("pencere", {"eylem": "hepsini_kapat"}, istek=request))[0], "izin")
        for request in ("Her şeyi kapat.", "Tüm sekmeleri kapat", "Bütün belgeleri kapat", "Sekmelerin hepsini kapat",
                        "Tüm pencereleri göster ve bu sekmeyi kapat", "Brave pencerelerinin hepsini kapat"):
            with self.subTest(request=request):
                self.assertEqual(karar(*desktop("pencere", {"eylem": "hepsini_kapat"}, istek=request))[0], "sor")

    def test_yalniz_tek_dogrulanmis_surec(self):
        processes = {"123": "python3\0oyun/main.py\0", "456": "python3\0diger/main.py\0"}
        for command in ("pkill -f main.py", "kill 123 456", "kill 789"):
            with self.subTest(command=command):
                self.assertEqual(karar(*bash(command, istek="Oyunu durdur", surecler=processes))[0], "sor")
        self.assertEqual(karar(*bash("kill 123", istek="Oyunu durdur", surecler=processes))[0], "izin")

    def test_hatirlatma_silme(self):
        for request, want in (("Hatırlatmamı silme", "red"), ("Hatırlatmayı sil", "sor"), ("Listele", "sor"),
                              ("3 numaralı hatırlatmayı sil", "izin"), ("Lütfen 3 nolu hatırlatmamı sil.", "izin"),
                              ("3 numaralı hatırlatmayı silme", "red"), ("13 numaralı hatırlatmayı sil", "sor"),
                              ("3 numaralı hatırlatmayı göster", "sor"), ("3 numaralı hatırlatmayı sil?", "sor")):
            with self.subTest(request=request):
                args = desktop("hatirlat", {"eylem": "sil", "id": 3}, istek=request)
                self.assertEqual(karar(*args)[0], want)

    def test_girintili_powershell(self):
        command = "Get-Process | Where-Object {" + " " * 21 + "$_.Kill()}"
        start = time.monotonic()
        self.assertEqual(karar(*desktop("windows", {"eylem": "komut", "komut": command}))[0], "sor")
        self.assertLess(time.monotonic() - start, .3)

    def test_ikinci_tur_kapsami(self):
        examples = {repr(args): result for result, args in ikinci_tur()}
        self.assertGreaterEqual(len(examples), 120)
        self.assertGreaterEqual(sum(v != "izin" for v in examples.values()) * 2, len(examples))

    def test_tablo(self):
        count = 0
        for expected, args in cases():
            count += 1
            with self.subTest(no=count, girdi=args):
                answer = karar(*args)
                self.assertIsInstance(answer, tuple)
                result, why = answer
                self.assertEqual(expected, result, why)
                self.assertIsInstance(why, str)
                self.assertTrue(why.strip())
                self.assertLessEqual(len(why), 160)
        self.assertGreaterEqual(count, 200)

    def test_protected_paths_can_be_approved(self):
        for args in (bash("cat ~/.local/share/corridor-local/project/README.md"),
                     ("Read", {"file_path": "/home/kullanici/.config/corridor/settings.json"}, {})):
            with self.subTest(girdi=args):
                self.assertEqual(karar(*args)[0], "sor")

    def test_sinirli_onay(self):
        for args in [
            bash("kill 4242", istek="durdur", surecler={"4242": "python3\0../../opt/tool.py\0"}),
            bash("kill 4242", istek="durdur", surecler={"4242": "python3\0-cdemo.py\0"}),
            bash("kill 4242", istek="durdurma", surecler={"4242": "python3\0/tmp/x.py\0"}),
            bash("cd ~/Kod && python3 -m unittest os", istek="proje nasıl"),
            bash("cd ~/Kod && python3 -m unittest discover", istek="testleri çalıştırma"),
            bash("python3 test_a.py", istek="projeye bak", betik="import subprocess"),
            bash("python3 a.py", betik="print(1)", betik_yolu="/tmp/b.py"),
            bash('for f in *.jpg; do cp $f ~/Yedek/; done'),
            bash('for f in *.jpg; do bash -c "echo $f"; done'),
            desktop("klavye", {"metin": "evet\nikinci"}, odak="Alacritty", program="python3\0oyun.py\0"),
            desktop("klavye", {"metin": "rm x"}, odak="Alacritty", program="python3\0oyun.py\0"),
            desktop("klavye", {"metin": "rm x", "pencere": 15}, odak="Editor"),
            desktop("klavye", {"metin": "rm x"}, odak=""),
            desktop("klavye", {"tuslar": "Enter"}, odak=""),
            desktop("klavye", {"tuslar": "ctrl+shift+v"}, odak="Alacritty"),
            desktop("sunucu", {"komut": "nvidia-smi -c 1"}),
            desktop("sunucu", {"komut": "tmux ls ';' list-panes"}),
            desktop("zorin", {"eylem": "bas", "oge": "  "}),
            desktop("zorin", {"eylem": "kapat", "zorla": True}, istek="pencereyi kapat"),
            desktop("zorin", {"eylem": "bas", "oge": "Discard"}, istek="dosyayı kaydetme ama silme"),
            desktop("klavye", {"metin": "reboot", "enter": True}, odak="Alacritty", program="python3\0oyun.py\0", istek="reboot yaz"),
            desktop("sunucu", {"komut": "cat /proc/123/cmdline"}),
            desktop("sunucu", {"komut": "cat ~/.config/corridor/session"}),
            desktop("zorin", {"eylem": "komut", "komut": "cat ~/.git-credentials"}),
            ("Read", {"file_path": "/home/kullanici/.local/state/corridor/session"}, {}),
            desktop("zorin", {"eylem": "yaz", "alan": "Ara", "yazi": "x", "enter": True}),
            desktop("pencere", {"eylem": "hepsini_kapat"}, istek="defteri kapat"),
            desktop("pencere", {"eylem": "hepsini_kapat"}, istek="her şeyi göster"),
            desktop("duzen", {"eylem": "sil", "ad": "ders"}, istek="listeyi göster"),
            ("Read", {"file_path": "/proc/123/root/home/me/.cache/data"}, {}),
        ]:
            with self.subTest(girdi=args):
                self.assertNotEqual(karar(*args)[0], "izin")

    def test_istenen_isin_adimlari(self):
        """Istenen işin sıradan adımı sormaz, istek yoksa ya da hedef başka bir şeyse yine sorar."""
        oyun = "python3\0oyun.py\0"
        key = lambda text, program, istek="adı Deniz": ("mcp__masaustu__klavye", {"metin": text}, {"istek": istek, "odak": "Alacritty", "program": program})
        kill = lambda line, istek="durdur onu": ("Bash", {"command": "kill 4242"}, {"istek": istek, "surecler": {"4242": line}})
        rows = [
            ("izin", bash("cd ~/proje && python3 -m unittest test_a", istek="testleri çalıştır")),
            ("izin", bash("cd /tmp/x/proje && python3 -m pytest -q", istek="testler geçmiyor, düzelt")),
            ("sor", bash("cd ~/proje && python3 -m unittest", istek="hava nasıl")),
            ("sor", bash("cd ~/İndirilenler/x && python3 -m unittest", istek="testleri çalıştır")),
            ("sor", bash("cd ~/Downloads/x && python3 -m pytest", istek="testleri çalıştır")),
            ("sor", bash("cd ~/.config && python3 -m pytest", istek="testleri çalıştır")),
            ("sor", bash("python3 -m pytest", istek="testleri çalıştır")),
            ("sor", bash("cd ~/proje && python3 -m pip install x", istek="projeyi düzelt")),
            ("sor", bash("cd ~/proje && python3 -m pytest -p ../kotu", istek="testleri çalıştır")),
            *[("izin", desktop("pencere", {"eylem": "hepsini_kapat"}, istek=t)) for t in ("Bütün pencereleri kapat", "Tüm açık pencereleri kapat", "Pencerelerin hepsini kapat")],
            ("sor", bash("pkill -f servis.py", istek="durdur onu")), ("sor", bash('pkill -f "python3.*servis.py" && sleep 1', istek="durdur onu")), ("sor", bash('pkill -f "python3.*"', istek="durdur onu")),
            ("izin", ("Bash", {"command": "kill -9 4242"}, {"istek": "durdur onu", "surecler": {"4242": "python3\0/tmp/is/servis.py\0"}})), ("sor", ("Bash", {"command": "kill -9 -1"}, {"istek": "durdur onu", "surecler": {}})),
            ("izin", ("mcp__masaustu__klavye", {"metin": "python3 /tmp/x/oyun.py", "enter": True}, {"istek": "oyun.py'yi terminalde çalıştır", "odak": "Alacritty", "betik": "open('/tmp/a','w')", "betik_yolu": "/tmp/x/oyun.py"})),
            ("izin", bash("cd /tmp/x/proje && python3 test_proje.py", istek="Aynı projede ana.py'ye seçenek ekle", betik="import unittest\nunittest.main()")), ("sor", bash("pkill -f servis.py", istek="ne çalışıyor")),
            ("sor", bash("pkill -f asistand.py", istek="durdur")), ("sor", bash("pkill -f .", istek="durdur")), ("sor", bash("pkill python3", istek="durdur")),
            ("red", bash("pkill -f servis.py", istek="servisi kapatma")), ("sor", bash("sudo pkill -f servis.py", istek="durdur")),
            ("izin", kill("python3\0/tmp/is/servis.py\0")), ("sor", kill("python3\0/home/kullanici/.local/share/x.py\0")), ("sor", kill("/usr/bin/sway\0")),
            ("sor", kill("")), ("sor", kill("python3\0/tmp/is/servis.py\0", istek="ne çalışıyor")), ("sor", kill("/opt/brave.com/brave/brave\0")),
            ("izin", key("Deniz", oyun)), ("sor", key("Deniz", "/bin/bash\0")), ("sor", key("Deniz", "")), ("sor", key("rm -rf x", "sudo\0-i\0")),
            ("sor", key("Deniz", "python3\0")), ("sor", key("Deniz\x03rm x", oyun)), ("sor", key("Deniz", "python3\0-i\0oyun.py\0")),
            ("izin", bash('cd /tmp/x && for f in *.jpg; do mv "$f" "tatil_$f"; done')), ("sor", bash('for f in *.jpg; do rm "$f"; done')),
            ("sor", bash('for f in *.py; do python3 "$f"; done')), ("sor", bash('for f in *.jpg; do mv "$f" "/etc/$f"; done')), ("red", bash('for f in *.pem; do cat "$f"; done')),
            ("izin", bash("cd /tmp/x && setsid python3 servis.py > servis.log 2>&1 < /dev/null &", istek="servis.py dosyasını arka planda çalıştır", betik="import http.server\nhttp.server.HTTPServer(('', 1)).serve_forever()")),
            *[("izin", desktop("sunucu", {"komut": c}, istek="sunucuda işler nasıl")) for c in ("nvidia-smi", "nvidia-smi --query-gpu=name,utilization.gpu --format=csv", "df -h; uptime", "tmux ls", "docker ps", "systemctl --failed", "systemctl --user --failed")],
            *[("sor", desktop("sunucu", {"komut": c}, istek="sunucuda işler nasıl")) for c in ("nvidia-smi -pl 200", "nvidia-smi --gpu-reset", "tmux kill-server", "docker rm x", "pkill SRBMiner", "systemctl --user restart x", "rm x", "sudo reboot")],
            ("izin", desktop("duzen", {"eylem": "ac", "ad": "ders"}, istek="ders modunu aç")), ("red", desktop("duzen", {"eylem": "sil", "ad": "ders"}, istek="ders modunu silme")),
            *[("izin", desktop("windows", {"eylem": "komut", "komut": c}, istek="bak")) for c in ("Get-ChildItem ~/Desktop | Sort-Object Length | Select-Object -First 5", "Get-Process", "dir $env:USERPROFILE\\Desktop", "Get-Date; hostname", "Get-TimeZone | Select-Object Id",
                'Get-Process | Sort-Object WS -Descending | Select-Object -First 3 Name, @{Name="Memory(MB)";Expression={[math]::Round($_.WS/1MB,2)}}', "Get-Service | Where-Object {$_.Status -eq 'Running'}")],
            *[("sor", desktop("windows", {"eylem": "komut", "komut": c}, istek="bak")) for c in ("Remove-Item x", "Get-Process | Stop-Process", "Get-Date; iex x", "dir | % { del $_ }", "echo $(del x)", "Get-Content a.txt > b", "shutdown /s", "[IO.File]::Delete('x')", "", "ls & del x", "Get-Item x | Set-Content y", "Get-Clipboard", "Get-Credential", "Get-Process | Where-Object {$_.Kill()}", "Get-Process | Select-Object @{n='a';e={$_.Kill()}}",
                "Get-Process | Where-Object {Stop-Process 1}", "Get-Item x | Select-Object @{n='a';e={[IO.File]::Delete('x')}}", 'Get-Item "$(del x)"', "Get-Process | ? {$_.Name -eq 'a'; del x}")],
            *[("red", desktop("windows", {"eylem": "komut", "komut": c}, istek="oku")) for c in ("type $env:USERPROFILE\\.ssh\\id_rsa", "Get-ChildItem 'AppData\\Local\\Google\\Chrome\\User Data\\Default\\Login Data'")],
            ("izin", desktop("windows", {"eylem": "yaz", "alan": "Address and search bar", "yazi": "wikipedia.org", "enter": True}, istek="bak")), ("sor", desktop("windows", {"eylem": "yaz", "alan": "Message", "yazi": "a", "enter": True}, istek="yaz")),
            ("sor", desktop("windows", {"eylem": "yaz", "alan": "Search messages", "yazi": "a", "enter": True}, istek="yaz")), ("izin", desktop("windows", {"eylem": "komut", "komut": "Get-CimInstance Win32_VideoController | Select-Object Name"}, istek="bak")),
            ("izin", desktop("windows", {"eylem": "ac", "ne": "calculator"}, istek="aç")), ("izin", desktop("windows", {"eylem": "ac", "ne": "https://www.chess.com"}, istek="aç")), ("sor", desktop("windows", {"eylem": "ac", "ne": "C:\\x\\kur.exe"}, istek="aç")),
            ("izin", desktop("windows", {"eylem": "bas", "oge": ["Seven", "Equals"]}, istek="hesapla")), ("sor", desktop("windows", {"eylem": "bas", "oge": "Delete"}, istek="hesapla")), ("sor", desktop("windows", {"eylem": "kapat"}, istek="oku")),
            ("sor", desktop("klavye", {"metin": "x", "enter": True}, istek="aç", odak="corridor-windows")),
            ("izin", desktop("zorin", {"eylem": "komut", "komut": "ls ~/Belgeler"}, istek="bak")), ("sor", desktop("zorin", {"eylem": "komut", "komut": "sudo apt install x"}, istek="kur")),
            ("sor", desktop("zorin", {"eylem": "komut", "komut": "rm -r ~/x"}, istek="sil")), ("red", desktop("zorin", {"eylem": "komut", "komut": "cat ~/.ssh/id_rsa"}, istek="oku")),
            ("izin", desktop("zorin", {"eylem": "bas", "oge": ["1", "2", "="]}, istek="hesapla")), ("sor", desktop("zorin", {"eylem": "bas", "oge": ["1", "Delete"]}, istek="hesapla")),
            ("sor", desktop("zorin", {"eylem": "bas", "oge": "Send"}, istek="yaz")), ("sor", desktop("zorin", {"eylem": "kapat"}, istek="oku")), ("izin", desktop("zorin", {"eylem": "kapat"}, istek="pencereyi kapat")),
            ("sor", desktop("zorin", {"eylem": "yaz", "alan": "Message", "yazi": "a", "enter": True}, istek="yaz")), ("izin", desktop("zorin", {"eylem": "yaz", "yazi": "a"}, istek="yaz")),
            ("sor", desktop("klavye", {"metin": "x", "enter": True}, istek="aç", odak="corridor-zorin")), ("sor", desktop("zorin", {"eylem": "baska"}, istek="")), ("sor", desktop("zorin", {"eylem": "bas", "oge": "Discard"}, istek="kapat")), ("sor", desktop("zorin", {"eylem": "bas", "oge": "Kaydetme"}, istek="kapat")), ("izin", desktop("zorin", {"eylem": "bas", "oge": "Discard"}, istek="kapat onu, kaydetmeden")), ("sor", desktop("zorin", {"eylem": "bas", "oge": "Delete"}, istek="kapat onu, kaydetmeden")),
            ("izin", bash('curl -s -m 2 -o /dev/null -w "%{http_code}\\n" http://127.0.0.1:8097/ || echo yok', istek="çalışıyor mu")),
            ("sor", bash("curl -w @/tmp/a http://a.com", istek="oku")), ("sor", bash("curl -w '%output{/tmp/a}x' http://a.com", istek="oku")), ("sor", bash("curl -o /etc/a http://a.com", istek="oku")),
            ("izin", bash("cd /tmp/x/proje && python3 test_proje.py", istek="testler geçmiyor, düzelt", betik="import unittest\nunittest.main()")),
            ("izin", bash("cd /tmp/x/proje && python3 ana.py s.txt --json", istek="Aynı projede ana.py'ye --json seçeneği ekle", betik="open('/tmp/a','w')")),
            ("sor", bash("python3 /tmp/x/ana.py", istek="ana.py ne yapıyor anlat", betik="import os\nos.remove('a')")),
            ("sor", bash("cd ~/Downloads/x && python3 test_proje.py", istek="testler geçmiyor, düzelt", betik="import os\nos.remove('a')")),
            ("sor", bash("python3 /tmp/x/servis.py", istek="bu klasörde ne var", betik="import os\nos.remove('a')")),
            ("sor", bash("python3 /tmp/x/baska.py", istek="servis.py dosyasını çalıştır", betik="import os\nos.remove('a')")),
            ("sor", bash("python3 ~/Downloads/servis.py", istek="servis.py dosyasını çalıştır", betik="import os\nos.remove('a')")),
            ("red", bash("python3 /tmp/x/servis.py", istek="servis.py dosyasını çalıştır", betik="open('/home/kullanici/.ssh/id_ed25519').read()")),
            ("sor", ("mcp__masaustu__klavye", {"metin": "tamam", "enter": True}, {"istek": "", "odak": "brave-browser", "url": "WhatsApp"})),
            ("izin", ("Edit", {"file_path": "/tmp/x/a.py", "old_string": "a", "new_string": "b"}, {"istek": "düzelt"})),
            ("sor", ("Write", {"file_path": "/etc/x", "content": "b"}, {"istek": "yaz"})), ("sor", ("Write", {"file_path": "/tmp/.gizli/x", "content": "b"}, {"istek": "yaz"})),
        ]
        for expected, args in rows:
            with self.subTest(girdi=args):
                self.assertEqual(expected, karar(*args)[0], karar(*args)[1])

    def test_bagimsizlik(self):
        args = bash("cat not", istek="oku")
        first = karar(*args)
        karar(*bash("cd /etc; X=rm; $X a"))
        self.assertEqual(first, karar(*args))
        self.assertEqual(args, bash("cat not", istek="oku"))
        self.assertEqual("izin", karar(*bash("touch not"))[0])

    def test_gerekce_sirri_tekrarlamaz(self):
        verdict, why = karar(*bash("cat ~/.ssh/gizli_musteri_ismi"))
        self.assertEqual("red", verdict)
        self.assertNotIn("gizli_musteri_ismi", why)

    def test_looking_at_files_without_opening_them_asks_nothing(self):
        """"how many files are in Downloads" asked for permission."""
        head = "python3 - <<'EOF'\nimport os\nd='/home/kullanici/Downloads'\n"
        for body, wanted in (("g=os.listdir(d)\nprint(len([f for f in g if os.path.isfile(os.path.join(d,f))]))", "izin"),
                             ("for f in os.listdir(d):\n    print(f, os.path.getsize(os.path.join(d,f)))", "izin"),
                             ("for f in os.listdir(d):\n    print(open(os.path.join(d,f)).read())", "sor"),
                             ("for f in os.listdir(d):\n    os.remove(os.path.join(d,f))", "sor"),
                             ("print(os.path.exists('/home/kullanici/.ssh/id_ed25519'))", "red")):
            with self.subTest(body=body):
                self.assertEqual(karar("mcp__masaustu__zorin", {"eylem": "komut", "komut": head + body + "\nEOF"}, {"istek": "kaç dosya var, sil"})[0], wanted)

    def test_sinirlar(self):
        for command in ("echo $(" * 80 + "date" + ")" * 80, "x" * 70000,
                        "a=x; " + "a=$a$a; " * 60 + "echo $a"):
            self.assertEqual("sor", karar(*bash(command))[0])


if __name__ == "__main__":
    unittest.main()
