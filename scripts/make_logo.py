"""OneNotes logosunu üret: yeşil zemin, beyaz konuşma balonu, içinde ses dalgası.

Haç/artı işareti YOK (kullanıcı isteği, 12 Kasım 2026). Tüm boyutlar tek
kaynaktan üretilir; logo değişecekse yalnız bu dosya düzenlenir:

    python scripts/make_logo.py
"""
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
TEAL = (1, 126, 125, 255)
WHITE = (255, 255, 255, 255)
BASE = 1024


def draw_logo(size: int = BASE, background: bool = True) -> Image.Image:
    s = BASE
    image = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(image)
    if background:
        d.rounded_rectangle((0, 0, s - 1, s - 1), radius=int(0.22 * s), fill=TEAL)
    ink = WHITE if background else TEAL
    hole = TEAL if background else WHITE
    # Konuşma balonu + sol altta kuyruk.
    d.rounded_rectangle((0.17 * s, 0.20 * s, 0.83 * s, 0.70 * s), radius=int(0.15 * s), fill=ink)
    d.polygon([(0.28 * s, 0.64 * s), (0.25 * s, 0.84 * s), (0.47 * s, 0.68 * s)], fill=ink)
    # Ses dalgası: beş yuvarlak uçlu çubuk.
    heights = [0.10, 0.22, 0.30, 0.18, 0.08]
    width, gap, cy = 0.062 * s, 0.040 * s, 0.45 * s
    total = len(heights) * width + (len(heights) - 1) * gap
    x = (s - total) / 2
    for h in heights:
        half = h * s / 2
        d.rounded_rectangle((x, cy - half, x + width, cy + half), radius=int(width / 2), fill=hole)
        x += width + gap
    return image.resize((size, size), Image.LANCZOS) if size != s else image


def main() -> None:
    master = draw_logo()
    outputs = {
        "static/onenotes-logo.png": 256,
        "static/favicon.png": 64,
        "store_assets/onenotes_logo_1024.png": 1024,
        "store_assets/store_icon_128.png": 128,
        "mobile_app/assets/onenotes-logo.png": 256,
        "mobile_app/assets/onenotes-app-icon-1024.png": 1024,
    }
    for size in (16, 32, 48, 128):
        outputs[f"comed_bridge_extension/icons/icon{size}.png"] = size
        outputs[f"store_assets/chrome_magaza_paketi/icons/icon{size}.png"] = size
    for rel, size in outputs.items():
        path = ROOT / rel
        if not path.parent.exists():
            continue
        (master if size == BASE else master.resize((size, size), Image.LANCZOS)).save(path)
        print(f"{rel} ({size}px)")


if __name__ == "__main__":
    main()
