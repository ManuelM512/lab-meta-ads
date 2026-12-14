#!/usr/bin/env python3
"""Comprueba que la documentación nombra cada módulo de etapa del perfil infoproducto (M10-P3).

Cada módulo de ``info_stages.STAGE_MODULES`` debe existir como archivo en esta carpeta y aparecer como ``<modulo>.py``
en ``skills/opportunity-machine/SKILL.md`` y en ``llms.txt`` (raíz del repo). Sin red y sin base de datos.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import info_stages  # noqa: E402

SKILL_MD = HERE.parent / "SKILL.md"
LLMS_TXT = HERE.parents[2] / "llms.txt"


def _mentions(text: str, module: str) -> bool:
    return re.search(rf"(?<![\w]){re.escape(module)}\.py\b", text) is not None


def main() -> int:
    skill = SKILL_MD.read_text(encoding="utf-8")
    llms = LLMS_TXT.read_text(encoding="utf-8")
    assert info_stages.STAGE_MODULES, "STAGE_MODULES vacío"
    for stage, module in sorted(info_stages.STAGE_MODULES.items()):
        assert (HERE / f"{module}.py").exists(), f"etapa {stage}: falta el archivo {module}.py"
        assert _mentions(skill, module), f"etapa {stage}: {module}.py no aparece en SKILL.md"
        assert _mentions(llms, module), f"etapa {stage}: {module}.py no aparece en llms.txt"
    print(f"OK: {len(info_stages.STAGE_MODULES)} módulos de etapa documentados en SKILL.md y llms.txt")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
