"""1 Aralık: sayfa güvenlik kuralı (CSP) satır içi betiğe izin vermez.

Sayfaya bir yolla <script> ya da onclick="" sızdırılsa bile tarayıcı çalıştırmaz.
Bu yüzden hiçbir şablonda satır içi betik/olay özniteliği olmamalı."""
import re
from pathlib import Path

from fastapi.testclient import TestClient

import main

ROOT = Path(main.__file__).resolve().parent


def test_csp_blocks_inline_scripts():
    csp = TestClient(main.app).get("/giris").headers["content-security-policy"]
    script_src = next(p for p in csp.split(";") if p.strip().startswith("script-src "))
    assert "'unsafe-inline'" not in script_src and "'unsafe-eval'" not in script_src
    assert "script-src-attr 'none'" in csp
    assert "frame-ancestors 'none'" in csp and "object-src 'none'" in csp


def test_no_inline_script_or_handlers_in_templates_and_js():
    for path in list((ROOT / "templates").glob("*.html")) + list((ROOT / "static").glob("*.js")):
        text = path.read_text(encoding="utf-8")
        assert not re.search(r"<script(?![^>]*\bsrc=)[^>]*>", text), path.name
        assert not re.search(r"""\son[a-z]+\s*=\s*["'{$]""", text), path.name
