"""Clear everyday commands, judged by the real windows and sound. They must work with the model away:
SINAV=4 ASISTAN_YOL=yerel bash ../night/nest.sh /tmp/x.png 200 bash sinav.sh"""
import subprocess


def tasks(x):
    terms, wins, seen = x["terms"], x["wins"], x["seen"]
    sound = lambda: subprocess.run(["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"], capture_output=True, text=True).stdout
    start = sound()
    mini = lambda: any("mini" in m for w in terms() for m in w["marks"])
    half = lambda: terms()[0]["x"] <= 2 and 600 < terms()[0]["width"] < 800
    return [
        ("Bu pencereyi kapat.", lambda r: "önde" in r.lower() or "odakta" in r.lower()),
        ("Terminal aç", lambda r: len(terms()) == 1 and r == "Terminal açık."),
        ("Bu pencereyi ikinci ekrana taşı", lambda r: terms()[0]["ws"] == "2"),
        ("Geri al", lambda r: terms()[0]["ws"] == "1"),
        ("İkinci masaüstüne geç", lambda r: seen() == "2"),
        ("1. masaüstüne git", lambda r: seen() == "1"),
        ("Pencereyi sola al", lambda r: half()),
        ("Bu pencereyi büyüt", lambda r: terms()[0]["width"] > 1400),
        ("Geri al", lambda r: half()),
        ("Pencereyi küçült", lambda r: mini()),
        ("Geri al", lambda r: not mini()),
        ("Sesi yüzde otuza getir", lambda r: "0.30" in sound()),
        ("Geri al", lambda r: sound() == start),
        ("Sesi kapat ve bu pencereyi sağa al", lambda r: "MUTED" in sound() and terms()[0]["x"] > 600),
        ("Terminal aç", lambda r: len(terms()) == 2),
        ("Geri al", lambda r: len(terms()) == 1),
        ("Bu pencereyi kapat", lambda r: not wins()),
        ("Bana kısa bir fıkra anlat", lambda r: "ulaşamıyorum" in r.lower()),
    ]
