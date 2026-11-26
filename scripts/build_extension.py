"""Günlük (geliştirme) eklentisinden Chrome Web Store paketini üret.

Geliştirme kopyası yerel sunucuya bağlanır ve kendini diskten yeniler. Mağaza
paketi aynı kodun canlı ayarlı hâlidir:

  - config.js: canlı adres (https://comed.onenotes.ai), geliştirme kapalı
  - manifest: ad "OneNotes", localhost izinleri ve eşleşmeleri yok
  - README gibi kod dışı dosyalar pakete girmez

Test paketi (--test) aynı kodun test ortamına (comed-test.onenotes.ai) bağlı
hâlidir; adı "OneNotes TEST", mağazaya gönderilmez, "Paketlenmemiş öğe yükle"
ile kurulur (store_assets/test_paketi).

Kullanım:
    python scripts/build_extension.py            # klasör + zip
    python scripts/build_extension.py --check    # mağaza klasörü güncel mi
    python scripts/build_extension.py --test     # test ortamı paketi (klasör)
"""
import argparse
import json
import re
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DAILY = ROOT / "comed_bridge_extension"
STORE = ROOT / "store_assets" / "chrome_magaza_paketi"
TEST_PACKAGE = ROOT / "store_assets" / "test_paketi"
ARTIFACTS = ROOT / "build_artifacts"
LIVE_API = "https://comed.onenotes.ai"
TEST_API = "https://comed-test.onenotes.ai"
LOCAL = re.compile(r"^https?://(localhost|127\.0\.0\.1)(:\d+)?/")
PACKAGED = (".js", ".json", ".html", ".css", ".png")

LIVE_CONFIG = f"""/* OneNotes eklenti ayarı (canlı paket — scripts/build_extension.py üretir). */
const ONENOTES_API = "{LIVE_API}";
const ONENOTES_DEV = false;
"""


def live_manifest(manifest: dict) -> dict:
    manifest = json.loads(json.dumps(manifest))
    manifest["name"] = "OneNotes"
    manifest["host_permissions"] = [
        host for host in manifest.get("host_permissions", []) if not LOCAL.match(host)
    ]
    for block in manifest.get("content_scripts", []):
        block["matches"] = [match for match in block["matches"] if not LOCAL.match(match)]
    return manifest


def strip_comments(text: str, suffix: str) -> str:
    """Mağaza paketinde iç açıklamalar olmasın (paket herkese açık okunur).

    Bilerek temkinli: yalnız satırın kendisi yorumsa (// … ya da /* … */
    satır başında) silinir; satır içi yorumlara ve dizgelere dokunulmaz, kod
    davranışı değişmez. HTML'de <!-- … --> blokları silinir."""
    if suffix == ".html":
        return re.sub(r"[ \t]*<!--.*?-->[ \t]*\n?", "", text, flags=re.S)
    if suffix not in {".js", ".css"}:
        return text
    out, in_block = [], False
    for line in text.splitlines():
        stripped = line.lstrip()
        if in_block:
            end = line.find("*/")
            if end < 0:
                continue
            in_block = False
            rest = line[end + 2:]
            if rest.strip():
                out.append(rest)
            continue
        if suffix == ".js" and stripped.startswith("//"):
            continue
        if stripped.startswith("/*"):
            end = stripped.find("*/", 2)
            if end < 0:
                in_block = True
                continue
            rest = stripped[end + 2:]
            if rest.strip():
                out.append(line[: len(line) - len(stripped)] + rest.lstrip())
            continue
        out.append(line)
    cleaned = "\n".join(out)
    return re.sub(r"\n{3,}", "\n\n", cleaned).strip() + "\n"


def test_manifest(manifest: dict) -> dict:
    """Canlı paketin test ortamına bağlı kopyası: ad ve OneNotes adresi değişir."""
    text = json.dumps(live_manifest(manifest), ensure_ascii=False).replace(LIVE_API, TEST_API)
    manifest = json.loads(text)
    manifest["name"] = "OneNotes TEST"
    return manifest


def build(out_dir: Path, test: bool = False) -> Path:
    if out_dir.exists():
        shutil.rmtree(out_dir)
    for path in sorted(DAILY.rglob("*")):
        if path.is_file() and path.suffix in PACKAGED:
            target = out_dir / path.relative_to(DAILY)
            target.parent.mkdir(parents=True, exist_ok=True)
            if path.suffix in {".js", ".css", ".html"}:
                text = path.read_text(encoding="utf-8").replace("\r\n", "\n")
                target.write_text(strip_comments(text, path.suffix), encoding="utf-8", newline="\n")
            else:
                shutil.copyfile(path, target)
    config = LIVE_CONFIG.replace(LIVE_API, TEST_API).replace("canlı paket", "TEST paketi") if test else LIVE_CONFIG
    (out_dir / "config.js").write_text(config, encoding="utf-8", newline="\n")
    manifest = json.loads((DAILY / "manifest.json").read_text(encoding="utf-8"))
    manifest = test_manifest(manifest) if test else live_manifest(manifest)
    (out_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8", newline="\n",
    )
    return out_dir


def package(out_dir: Path) -> Path:
    version = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))["version"]
    ARTIFACTS.mkdir(exist_ok=True)
    for old in ARTIFACTS.glob("onenotes-comed-bridge-v*.zip"):
        old.unlink()
    zip_path = ARTIFACTS / f"onenotes-comed-bridge-v{version}.zip"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(out_dir.rglob("*")):
            if path.is_file():
                archive.write(path, path.relative_to(out_dir).as_posix())
    return zip_path


def _normal(path: Path) -> bytes:
    return path.read_bytes().replace(bytes([13, 10]), bytes([10]))


def differences(left: Path, right: Path) -> list[str]:
    names = {p.relative_to(left).as_posix() for p in left.rglob("*") if p.is_file()}
    names |= {p.relative_to(right).as_posix() for p in right.rglob("*") if p.is_file()}
    diff = []
    for name in sorted(names):
        a, b = left / name, right / name
        # Git Windows'ta metin dosyalarının satır sonunu CRLF yapabiliyor; içerik aynıdır.
        if not a.is_file() or not b.is_file() or _normal(a) != _normal(b):
            diff.append(name)
    return diff


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="mağaza klasörü güncel mi")
    parser.add_argument("--test", action="store_true", help="test ortamı paketi")
    args = parser.parse_args()
    if args.test:
        build(TEST_PACKAGE, test=True)
        print(f"Test paketi: {TEST_PACKAGE}")
        return 0
    if args.check:
        with tempfile.TemporaryDirectory() as tmp:
            diff = differences(build(Path(tmp) / "pkg"), STORE)
        if diff:
            print("Mağaza paketi eski; şunlar farklı:", ", ".join(diff))
            return 1
        print("Mağaza paketi güncel.")
        return 0
    build(STORE)
    zip_path = package(STORE)
    print(f"Mağaza klasörü: {STORE.relative_to(ROOT)}")
    print(f"Zip: {zip_path.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
