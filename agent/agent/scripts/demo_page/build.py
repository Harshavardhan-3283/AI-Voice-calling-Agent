"""Builds the sample-calls page from make_demo_calls.py output.

    .venv/bin/python agent/scripts/demo_page/build.py <demos_dir> <site_dir>

Reads <demos_dir>/<lang>/<category>.json and .mp3; writes <site_dir>/index.html with the call data inside and
copies the audio to <site_dir>/audio/<lang>/<category>.mp3 (the paths the page plays).
"""

import json
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).parent
NATIVE = {
    "te-IN": ("తెలుగు", "Telugu"), "hi-IN": ("हिन्दी", "Hindi"), "en-IN": ("English", "English"),
    "kn-IN": ("ಕನ್ನಡ", "Kannada"), "ta-IN": ("தமிழ்", "Tamil"), "ml-IN": ("മലയാളം", "Malayalam"),
    "mr-IN": ("मराठी", "Marathi"), "bn-IN": ("বাংলা", "Bengali"), "gu-IN": ("ગુજરાતી", "Gujarati"),
    "pa-IN": ("ਪੰਜਾਬੀ", "Punjabi"), "or-IN": ("ଓଡ଼ିଆ", "Odia"),
}


def main(demos: Path, site: Path) -> None:
    data: dict = {}
    langs = []
    for code in NATIVE:
        folder = demos / code
        if not folder.is_dir():
            continue
        calls = {}
        for meta_file in sorted(folder.glob("*.json")):
            mp3 = meta_file.with_suffix(".mp3")
            if not mp3.exists():
                continue
            meta = json.loads(meta_file.read_text(encoding="utf-8"))
            target = site / "audio" / code / mp3.name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(mp3, target)
            calls[meta["category"]] = {k: meta[k] for k in ("title", "company", "duration", "turns")}
        if calls:
            data[code] = calls
            langs.append({"code": code, "native": NATIVE[code][0], "english": NATIVE[code][1]})

    def as_js(value: object) -> str:
        return json.dumps(value, ensure_ascii=False).replace("</", "<\\/")  # never closes the <script>

    page = (HERE / "template.html").read_text(encoding="utf-8")
    page = page.replace("/*DATA*/", as_js(data)).replace("/*LANGS*/", as_js(langs))
    site.mkdir(parents=True, exist_ok=True)
    (site / "index.html").write_text(page, encoding="utf-8")
    files = sorted(p.relative_to(site).as_posix() for p in (site / "audio").rglob("*.mp3"))
    size_mb = sum((site / f).stat().st_size for f in files) / 1e6
    print(json.dumps({"languages": [lang["code"] for lang in langs], "calls": len(files), "audio_mb": round(size_mb, 1)}))


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
