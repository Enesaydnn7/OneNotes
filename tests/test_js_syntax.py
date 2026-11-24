"""Bütün tarayıcı JavaScript dosyaları sözdizimi açısından geçerli olmalı.

24 Kasım 2026: report_view.js içindeki bir düzenli ifade gerçek satır sonuna
dönüşmüştü; Python testleri geçti ama tarayıcı dosyayı hiç çalıştıramadı ve
doktor/yönetici panelinde kayıtlar ~20 dakika "Yükleniyor…"da kaldı.
tree-sitter modern JS'i (?. ?? şablon metinleri) ayrıştırır; kurulu değilse atlanır:
  pip install tree-sitter tree-sitter-javascript
"""
from pathlib import Path

import pytest

ts = pytest.importorskip("tree_sitter")
tsj = pytest.importorskip("tree_sitter_javascript")

ROOT = Path(__file__).resolve().parents[1]
FILES = sorted(ROOT.glob("static/*.js")) + sorted(ROOT.glob("comed_bridge_extension/*.js"))
PARSER = ts.Parser(ts.Language(tsj.language()))


def _errors(code: bytes) -> list[str]:
    found = []

    def walk(node):
        if node.type == "ERROR" or node.is_missing:
            found.append(f"satır {node.start_point[0] + 1}")
        for child in node.children:
            walk(child)
    walk(PARSER.parse(code).root_node)
    return found


def test_there_are_js_files():
    assert len(FILES) >= 10


@pytest.mark.parametrize("path", FILES, ids=lambda p: str(p.relative_to(ROOT)))
def test_js_parses(path):
    assert _errors(path.read_bytes()) == []


def test_parser_catches_broken_regex():
    broken = ("const h = x.replace(/" + chr(10) + "/g, 1);").encode()
    assert _errors(broken)
