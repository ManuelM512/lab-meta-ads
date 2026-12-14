#!/usr/bin/env python3
"""Tests de ai.py (script plano con assert). No invoca CLIs reales ni red."""
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ai  # noqa: E402


def main() -> None:
    ej = ai.extract_json
    assert ej('{"a": 1}') == {"a": 1}
    assert ej('Claro, aqui va:\n```json\n{"a": [1, 2], "b": "x"}\n```\nEspero que sirva') == {"a": [1, 2], "b": "x"}
    assert ej('```\n[{"k": 1}]\n```') == [{"k": 1}]
    assert ej('Texto previo {"a": {"b": "}"}, "c": 2} texto posterior {"z": 9}') == {"a": {"b": "}"}, "c": 2}
    assert ej('lista [1] y luego {"real": true}') == {"real": True}
    assert ej('{"a": 1, "b": [1,2,],}') == {"a": 1, "b": [1, 2]}
    assert ej('prefijo "{" suelto {"ok": "a\\"}b"}') == {"ok": 'a"}b'}
    assert ej("sin json aqui") is None and ej("") is None and ej(None) is None and ej("{roto") is None
    assert ej("```json\n{\"x\": 1}") == {"x": 1}  # fence sin cerrar: balanceado igual

    # modo none: no invoca nada
    called = []
    orig = ai._runtime
    ai._runtime = lambda: called.append(1) or (_ for _ in ()).throw(AssertionError("no debe cargarse"))
    try:
        r = ai.run_text("hola", provider="none")
        assert r == {"ok": False, "provider": "none", "error": r["error"]}
        os.environ["MACHINE_AI_PROVIDER"] = "none"
        r = ai.run_text("hola")
        assert not r["ok"] and r["provider"] == "none"
        rj = ai.run_json("hola")
        assert not rj["ok"] and rj["provider"] == "none" and rj["raw"] == "" and "error" in rj
    finally:
        ai._runtime = orig
        os.environ.pop("MACHINE_AI_PROVIDER", None)
    assert not called

    # runtime falso: modelo solo con claude-cli, excepciones capturadas
    class FakeRT:
        calls = []
        mode = "ok"

        @staticmethod
        def detect_ai_runtime():
            return {"preferred": FakeRT.preferred}

        @staticmethod
        def run_ai_prompt(prompt, provider="auto", timeout_s=90, model=""):
            FakeRT.calls.append((provider, model))
            if FakeRT.mode == "timeout":
                raise subprocess.TimeoutExpired("claude", timeout_s)
            if FakeRT.mode == "net":
                raise OSError("network down")
            if FakeRT.mode == "fail":
                return {"ok": False, "provider": provider, "error": "boom"}
            if FakeRT.mode == "badjson" and len(FakeRT.calls) == 1:
                return {"ok": True, "provider": provider, "text": "no hay json"}
            return {"ok": True, "provider": provider, "text": 'ok ```json\n{"v": 1}\n```'}

    ai._runtime = lambda: FakeRT
    os.environ.pop("MACHINE_MODEL_FAST", None)
    os.environ.pop("MACHINE_MODEL_SMART", None)
    try:
        FakeRT.preferred = "claude-cli"
        r = ai.run_text("p", tier="fast")
        assert r["ok"] and r["provider"] == "claude-cli" and FakeRT.calls[-1] == ("claude-cli", "haiku")
        ai.run_text("p", tier="smart")
        assert FakeRT.calls[-1] == ("claude-cli", "sonnet")
        os.environ["MACHINE_MODEL_SMART"] = "opus"
        ai.run_text("p", tier="smart")
        assert FakeRT.calls[-1][1] == "opus"
        os.environ.pop("MACHINE_MODEL_SMART")
        ai.run_text("p", tier="smart", model="modelo-x")
        assert FakeRT.calls[-1] == ("claude-cli", "modelo-x")
        ai.run_json("p", tier="fast", model="modelo-y")
        assert FakeRT.calls[-1] == ("claude-cli", "modelo-y")
        ai.run_text("p", tier="fast", model="")
        assert FakeRT.calls[-1] == ("claude-cli", "haiku")
        FakeRT.preferred = "agy-cli"
        ai.run_text("p", tier="fast", model="modelo-x")
        assert FakeRT.calls[-1] == ("agy-cli", "")  # el modelo solo aplica a claude-cli
        ai.run_text("p", tier="fast")
        ai.run_text("p", tier="fast")
        assert FakeRT.calls[-1] == ("agy-cli", ""), FakeRT.calls[-1]
        ai.run_text("p", tier="fast", provider="anthropic-api")
        assert FakeRT.calls[-1] == ("anthropic-api", "")
        FakeRT.preferred = "none"
        r = ai.run_text("p")
        assert not r["ok"] and r["provider"] == "none"

        FakeRT.preferred = "claude-cli"
        j = ai.run_json("p")
        assert j["ok"] and j["data"] == {"v": 1} and "raw" in j
        FakeRT.calls.clear(); FakeRT.mode = "badjson"
        j = ai.run_json("p", retries=1)
        assert j["ok"] and len(FakeRT.calls) == 2
        FakeRT.calls.clear()
        j = ai.run_json("p", retries=0)
        assert not j["ok"] and j["raw"] == "no hay json" and len(FakeRT.calls) == 1
        for mode in ("timeout", "net", "fail"):
            FakeRT.mode = mode
            r = ai.run_text("p")
            assert r["ok"] is False and r["error"], (mode, r)
            j = ai.run_json("p")
            assert j["ok"] is False and "raw" in j, (mode, j)
        FakeRT.mode = "timeout"
        assert "TimeoutExpired" in ai.run_text("p")["error"]
    finally:
        ai._runtime = orig

    d = ai.detect()
    assert "preferred" in d
    print("test_ai OK")


if __name__ == "__main__":
    main()
