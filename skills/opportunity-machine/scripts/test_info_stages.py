#!/usr/bin/env python3
"""Tests de info_stages (script plano con assert; sin red)."""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import info_stages as S  # noqa: E402

TMP = HERE / ".tmp_test_info_stages"


def main() -> None:
    assert S.INFO_STAGES == ["spy", "ingest", "relevance", "funnel", "detect", "estimate", "transfer", "create", "offer",
                             "plan_test", "sales", "audit", "board"]
    assert set(S.STAGE_MODULES) == set(S.INFO_STAGES) - set(S.REUSED_STAGES)
    assert S.STAGE_MODULES["detect"] == "product_detect" and S.STAGE_MODULES["board"] == "board"
    shutil.rmtree(TMP, ignore_errors=True)
    TMP.mkdir()
    orig_modules, orig_path = dict(S.STAGE_MODULES), list(sys.path)
    try:
        sys.path.insert(0, str(TMP))
        # modulo ausente -> None
        S.STAGE_MODULES["detect"] = "_info_stage_ausente_xyz"
        assert S.resolve("detect") is None
        # modulo presente -> el modulo
        (TMP / "_info_stage_ok_xyz.py").write_text("def run_stage(ctx):\n    return {'status': 'ok'}\n", encoding="utf-8")
        S.STAGE_MODULES["estimate"] = "_info_stage_ok_xyz"
        assert S.resolve("estimate").run_stage(None) == {"status": "ok"}
        # modulo presente que falla por OTRA dependencia ausente -> se propaga (no se confunde con "falta el modulo")
        (TMP / "_info_stage_dep_xyz.py").write_text("import _dependencia_inexistente_xyz\n", encoding="utf-8")
        S.STAGE_MODULES["transfer"] = "_info_stage_dep_xyz"
        try:
            S.resolve("transfer")
            raise AssertionError("debio propagar ModuleNotFoundError de la dependencia")
        except ModuleNotFoundError as exc:
            assert exc.name == "_dependencia_inexistente_xyz", exc.name
        # otro error de import/sintaxis tambien se propaga
        (TMP / "_info_stage_bad_xyz.py").write_text("raise ImportError('roto')\n", encoding="utf-8")
        S.STAGE_MODULES["create"] = "_info_stage_bad_xyz"
        try:
            S.resolve("create")
            raise AssertionError("debio propagar ImportError")
        except ImportError as exc:
            assert "roto" in str(exc)
        print("test_info_stages OK")
    finally:
        S.STAGE_MODULES.clear()
        S.STAGE_MODULES.update(orig_modules)
        sys.path[:] = orig_path
        for k in [k for k in sys.modules if k.startswith("_info_stage_")]:
            sys.modules.pop(k, None)
        shutil.rmtree(TMP, ignore_errors=True)


if __name__ == "__main__":
    main()
