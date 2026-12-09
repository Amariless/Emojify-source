import ast
import json
import re
from pathlib import Path

import pytest

from emojify import i18n

PKG = Path(__file__).parent.parent / "emojify"


def source_ids() -> set[str]:
    ids = set()
    for f in PKG.rglob("*.py"):
        for n in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if (isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in ("_", "N_") and n.args
                    and isinstance(n.args[0], ast.Constant) and isinstance(n.args[0].value, str)):
                ids.add(n.args[0].value)
    return ids


@pytest.mark.parametrize("code", [c for c in i18n.UI_LANGUAGES if c != i18n.SOURCE])
def test_catalog_complete(code):
    catalog = json.loads((PKG / "locales" / f"{code}.json").read_text(encoding="utf-8"))
    missing = source_ids() - catalog.keys()
    assert not missing, f"{code}: sin traducir: {sorted(missing)[:5]}"
    for src, dst in catalog.items():
        assert sorted(re.findall(r"{\w*}", src)) == sorted(re.findall(r"{\w*}", dst)), (code, src)


def test_translate_and_fallback():
    i18n.set_language("en")
    assert i18n._("Recientes") == "Recent"
    assert i18n._("texto que no existe") == "texto que no existe"
    i18n.set_language("es")
    assert i18n._("Recientes") == "Recientes"


def test_default_search_languages():
    assert i18n.default_search_languages("es_CO") == ["es", "es-419", "en"]
    assert i18n.default_search_languages("es_ES") == ["es", "en"]
    assert i18n.default_search_languages("en_US") == ["en"]
    assert i18n.default_search_languages("pt_BR") == ["pt", "en"]
    assert i18n.default_search_languages("de_DE") == ["de", "en"]
