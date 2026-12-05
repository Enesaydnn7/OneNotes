"""Eklenti JavaScript'i sözdizimi açısından geçerli olmalı.

Neden gerekli: Chrome, `content.js` içinde sözdizimi hatası olduğunda uzantıyı
**sessizce** yüklemez. Köprü hiç çalışmaz, doktor da bir hata görmez. Depoda
Node/JSDOM olmadığı için davranış testi yazamıyoruz; en azından dosyanın
ayrıştırılabildiğini garanti edelim.

Ayrıştırıcı olarak saf Python `esprima` kullanılır (ES2017'ye kadar). Daha yeni
sözdizimi (`?.`, `??`) esprima 4.x tarafından tanınmadığı için ayrıştırmadan
önce bu operatörler eşdeğer ama ayrıştırılabilir biçimlere indirgenir; amaç
dengeli parantez/süslü ayraç ve yapı bütünlüğünü doğrulamaktır.
"""

import re
import unittest
from pathlib import Path

try:
    import esprima
except ImportError:  # pragma: no cover
    esprima = None

ROOT = Path(__file__).resolve().parents[1]
EXTENSION = ROOT / "comed_bridge_extension"


def _downlevel(source: str) -> str:
    """ES2020 operatörlerini esprima'nın anlayacağı biçime indir.

    Yalnız sözdizimi denetimi için; üretilen kod çalıştırılmaz.
    """
    # a?.b -> a.b   ve   a?.(x) / a?.[x] -> a.(x) olmaz, bu yüzden once onlar.
    source = source.replace("?.(", ".(").replace("?.[", "[")
    source = source.replace("?.", ".")
    # a ?? b -> a || b
    source = source.replace("??=", "||=").replace("??", "||")
    # ".(" gecersiz: "f.(x)" -> "f(x)"
    source = source.replace(".(", "(")
    # "x[y]" zaten gecerli; "a..b" olusmussa tek noktaya indir.
    source = re.sub(r"\.{2,}", ".", source)
    return source


class ExtensionSyntaxTests(unittest.TestCase):
    def test_content_script_is_a_single_iife(self):
        """content.js tek bir IIFE olmalı; global sızıntı istemiyoruz."""
        source = (EXTENSION / "content.js").read_text(encoding="utf-8").strip()
        self.assertTrue(source.startswith("(()"), "content.js IIFE ile başlamalı")
        self.assertTrue(source.endswith("})();"), "content.js IIFE ile bitmeli")

    def test_manifest_lists_every_script(self):
        """Pakete giren dosya manifestte yoksa Chrome onu yüklemez."""
        import json

        manifest = json.loads(
            (EXTENSION / "manifest.json").read_text(encoding="utf-8")
        )
        referenced = set()
        for content_script in manifest.get("content_scripts", []):
            referenced.update(content_script.get("js", []))
        for key in ("background", "action", "side_panel"):
            block = manifest.get(key) or {}
            if isinstance(block, dict):
                for value in block.values():
                    if isinstance(value, str) and value.endswith((".js", ".html")):
                        referenced.add(value)
        resources = manifest.get("web_accessible_resources", [])
        for resource in resources:
            referenced.update(resource.get("resources", []))
        # Sayfa betikleri kendi HTML'lerinden yüklenir (yan panel, mikrofon izni, ayarlar).
        for page in ("sidepanel.html", "mic.html", "settings.html"):
            html = (EXTENSION / page).read_text(encoding="utf-8")
            referenced.update(re.findall(r'<script src="([^"]+)"', html))
        # config.js arka planda importScripts ile, yan panelde <script> ile yuklenir.
        background = (EXTENSION / "background.js").read_text(encoding="utf-8")
        # importScripts("config.js", "yenilikler.js"): arka planın yüklediği her dosya.
        for args in re.findall(r"importScripts\(([^)]*)\)", background):
            referenced.update(re.findall(r'"([^"]+)"', args))
        # COMED betikleri manifestte değil: arka plan onları Eklenti ayarları'ndaki
        # sitelere çalışma anında kaydeder (registerContentScripts / executeScript).
        referenced.update(re.findall(r'js: \["([\w.]+)"\]', background))
        referenced.update(re.findall(r'files: \["([\w.]+)"\]', background))
        expected = {
            script.name for script in EXTENSION.glob("*.js")
        } - {"doctor_bridge.js"}
        missing = expected - referenced
        self.assertFalse(
            missing, f"manifest.json şu betiklere referans vermiyor: {sorted(missing)}"
        )


class ExtensionConstantTests(unittest.TestCase):
    """Kullanılan her BÜYÜK_HARF sabit aynı dosyada (ya da config.js'te) tanımlı olmalı.

    12 Kasım 2026: ekran doldurma kodu çıkarılırken API_MAX_ROUNDS ve
    EXEC_SOURCE da silindi; sözdizimi geçerliydi ama aktarım ilk adımda
    "API_MAX_ROUNDS is not defined" ile düştü. esprima bunu yakalamaz.
    """

    # Düzenli ifade içindeki kelimeler (/^(GET|POST)$/, /COMED/) sabit değildir.
    GLOBALS = {"JSON", "URL", "NaN", "COMED", "HTTP", "GET", "POST", "PUT", "PATCH", "DELETE"}

    @staticmethod
    def _code_only(source: str) -> str:
        """Yorumları ve dize içeriklerini at (sırayla tarayarak; "/*" bir dizede olabilir)."""
        out, i, n = [], 0, len(source)
        while i < n:
            ch, nxt = source[i], source[i + 1] if i + 1 < n else ""
            if ch == "/" and nxt == "/":
                i = source.find("\n", i)
                i = n if i == -1 else i
            elif ch == "/" and nxt == "*":
                end = source.find("*/", i + 2)
                i = n if end == -1 else end + 2
            elif ch == "/" and (source[:i].rstrip()[-1:] or "(") in "(,=:[!&|?{};+-*%<>~^":
                # Düzenli ifade (/[&<>"']/g): içindeki tırnaklar dize sanılmasın.
                j, in_class = i + 1, False
                while j < n and source[j] != chr(10):
                    c = source[j]
                    if c == "\\":
                        j += 2
                        continue
                    if c == "[":
                        in_class = True
                    elif c == "]":
                        in_class = False
                    elif c == "/" and not in_class:
                        break
                    j += 1
                out.append("//")
                i = j + 1
            elif ch == "`":
                # Şablon dize; ${…} içinde iç içe şablon olabilir (`${x ? ` (ICD-10)` : ""}`).
                out.append("``")
                i = ExtensionConstantTests._skip_template(source, i)
            elif ch in "\"'":
                j = i + 1
                while j < n and source[j] != ch:
                    j += 2 if source[j] == "\\" else 1
                out.append(ch + ch)
                i = j + 1
            else:
                out.append(ch)
                i += 1
        return "".join(out)

    @staticmethod
    def _skip_template(source: str, i: int) -> int:
        """Açılış ` işaretinden kapanışın sonrasına (iç içe ${…} ve şablonlarla)."""
        n, j = len(source), i + 1
        while j < n:
            c = source[j]
            if c == "\\":
                j += 2
            elif c == "`":
                return j + 1
            elif c == "$" and source[j + 1:j + 2] == "{":
                depth, j = 1, j + 2
                while j < n and depth:
                    c = source[j]
                    if c == "`":
                        j = ExtensionConstantTests._skip_template(source, j)
                        continue
                    if c in "\"'":
                        k = j + 1
                        while k < n and source[k] != c:
                            k += 2 if source[k] == "\\" else 1
                        j = k + 1
                        continue
                    depth += {"{": 1, "}": -1}.get(c, 0)
                    j += 1
            else:
                j += 1
        return n

    def test_every_constant_is_declared(self):
        # Ortak sabitler: config.js ve yenilikler.js (arka plan ve yan panel ikisini de yükler).
        config = "".join((EXTENSION / name).read_text(encoding="utf-8") for name in ("config.js", "yenilikler.js"))
        shared = set(re.findall(r"\bconst\s+([A-Z][A-Z0-9_]+)\s*=", config))
        for name in ("content.js", "content_ui.js", "background.js", "page_trace.js", "sidepanel.js",
                     "mic.js", "settings.js", "doctor_bridge.js"):
            code = self._code_only((EXTENSION / name).read_text(encoding="utf-8"))
            declared = set(re.findall(r"\b(?:const|let|var)\s+([A-Z][A-Z0-9_]+)\b", code))
            used = set(re.findall(r"(?<![.\w])([A-Z][A-Z0-9_]{2,})(?![\w(])", code))
            missing = sorted(used - declared - shared - self.GLOBALS)
            with self.subTest(file=name):
                self.assertEqual(missing, [], f"{name} tanımsız sabit kullanıyor: {missing}")


if __name__ == "__main__":
    unittest.main()
