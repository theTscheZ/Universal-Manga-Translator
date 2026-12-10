"""Fetch the pinned OCR profiles, runtime and fonts into the local asset directory."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
from urllib.request import urlopen


ROOT = Path(__file__).resolve().parents[1] / ".assets"
TESSERACT = "https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/4.1.0/"
BERGAMOT = "https://github.com/mozilla/bergamot-translator/releases/download/v0.4.4/"
FONT = "https://raw.githubusercontent.com/google/fonts/6b14a9ece26ffab0a37c9a697faf75b36f31f883/ofl/comicneue/"
OCR = {
    "eng": "7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2",
    "jpn": "1f5de9236d2e85f5fdf4b3c500f2d4926f8d9449f28f5394472d9e8d83b91b4d",
    "jpn_vert": "bf1e2640954691797e2dc14f38533e601b59ee37958698ae0f0b81dc6f09c71b",
    "kor": "6b85e11d9bbf07863b97b3523b1b112844c43e713df8b66418a081fd1060b3b2",
    "kor_vert": "c28f19dee36927baba5215fb793a3c00fff3ef2cfbcaa100122401d8f4374869",
    "chi_sim": "a5fcb6f0db1e1d6d8522f39db4e848f05984669172e584e8d76b6b3141e1f730",
    "chi_sim_vert": "20590de84725bab69cde93bd6e8ed360a13cc5421a7e7364ddeb93e9af53d6da",
    "chi_tra": "529c5b5797d64b126065cd55f2bb4c7fd7b15790798091b1ff259941a829330b",
    "chi_tra_vert": "1df02a4b210e5c217b783819538b63e9dfe6904e2b5e53b62664f1b9f7a989d0",
}
FONTS = {
    "ComicNeue-Regular.ttf": "a0ee5a37c8b27c4db0700137d928598b1e23b0089e1546a8961909176b779360",
    "ComicNeue-Bold.ttf": "3e7e5fccfd7e0788f317b43312151c1bd5cf058c9697a8d83eac3939050bd61e",
    "ComicNeue-Italic.ttf": "e06bfd1552f5c9464c5665733ffd69239b0593885dbb9e059688a5900f78cf98",
    "ComicNeue-BoldItalic.ttf": "5c312c2a2fa64eee82f3b87fcfab8f3b12a5e59b043124401d322eb323cfbf16",
    "OFL.txt": "7c38a22e5878e60fe423360553e63dd7be23d29f1f60336034935dbfc96e8320",
}


def fetch(spec):
    url, relative, digest = spec
    path = ROOT / relative
    if path.exists() and sha256(path.read_bytes()).hexdigest() == digest:
        return
    with urlopen(url, timeout=60) as response:
        payload = response.read()
    if sha256(payload).hexdigest() != digest:
        raise ValueError(f"SHA-256 stimmt nicht überein: {url}")
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".part")
    temporary.write_bytes(payload)
    temporary.replace(path)
    print(relative, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skip-bergamot", action="store_true")
    args = parser.parse_args()
    files = [
        (TESSERACT + f"{lang}.traineddata", f"tessdata/{lang}.traineddata", digest)
        for lang, digest in OCR.items()
    ]
    files.extend((FONT + name, f"fonts/{name}", digest) for name, digest in FONTS.items())
    if not args.skip_bergamot:
        release = BERGAMOT + "bergamot-translator-worker-without-wormhole."
        files.extend([
            (release + "js", "bergamot/runtime.js", "5351f9fd20eb212756d7fddd4a07a47bd080b4b7067b2d4ae64115a70847fce5"),
            (release + "wasm", "bergamot/runtime.wasm", "dad40ec05e6e26f6df56aa37f0d3a208adcd5d35d3347e0f9a8a267c89d4f947"),
        ])
    with ThreadPoolExecutor(max_workers=5) as pool:
        list(pool.map(fetch, files))


if __name__ == "__main__":
    main()
