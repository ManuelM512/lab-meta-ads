#!/usr/bin/env python3
"""Tests de compliance_lint (script plano con assert). Sin red. DB temporal en .tmp_test_lint."""
import json
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import compliance_lint as L  # noqa: E402
import intel_db as db  # noqa: E402

TMP = HERE / ".tmp_test_lint"
FX = HERE / "fixtures"
NICHE = "fixture-yoga-reservas"


def rules(text, **kw):
    return {(v["rule_id"], v["severity"]) for v in L.lint_text(text, **kw)["violations"]}


def blocks(text, rule, **kw):
    r = L.lint_text(text, **kw)
    return (not r["ok"]) and any(v["rule_id"] == rule and v["severity"] == "block" for v in r["violations"])


def clean(text, **kw):
    r = L.lint_text(text, **kw)
    return r["ok"] and not r["violations"]


def main() -> None:
    shutil.rmtree(TMP, ignore_errors=True)
    TMP.mkdir()
    try:
        # --- atributos personales (positivo / negativo cercano)
        for t in ["¿Estás endeudado?", "Calma tu ansiedad antes de dormir", "Are you overweight?", "¿Tienes más de 40 años?",
                  "Olvida tus deudas", "Do you suffer from anxiety?", "You're in debt and tired", "No matter your age"]:
            assert blocks(t, "personal_attribute"), t
        for t in ["Organiza tu equipo sin planillas", "Las reservas de tu taller en un panel", "Controla tu flota desde el movil",
                  "Tus alumnos reservan desde un enlace", "Your team, your schedule", "¿Estás cansado de contestar mensajes?"]:
            assert clean(t), (t, L.lint_text(t))

        # --- resultados con plazo / ingresos
        for t in ["Gana $5000 en 30 días", "Duplicá tus ventas en una semana", "Pierde 10 kilos en 30 días",
                  "Llena tu agenda... no: aumenta tus reservas en 2 semanas", "Double your bookings in 14 days"]:
            assert blocks(t, "timed_result"), t
        assert blocks("Gana 3.000 euros al mes con tu estudio", "income_claim")
        assert blocks("Make $10k with this system", "income_claim")
        for t in ["Reserva en 30 segundos, sin app", "Prueba 14 dias gratis", "Plan de 49 € al mes",
                  "Cuanto tiempo pierdes cada semana cuadrando la agenda?", "Set it up in 10 minutes"]:
            assert clean(t), (t, L.lint_text(t))
        # multiplicador sin plazo: ahora bloquea (promesa de resultado sin respaldo)
        assert blocks("Duplicá tus ventas", "outcome_multiplier")

        # --- español rioplatense (voseo): falsos negativos que deben bloquear
        for t, rule in [
            ("Llená tu agenda en 30 días", "timed_result"), ("Conseguí 10 clientes nuevos en 30 días", "timed_result"),
            ("Tu primer cliente en 7 días", "timed_result"), ("En 30 días tenés la agenda llena", "timed_result"),
            ("Vendé 3 veces más", "outcome_multiplier"), ("Quintuplicá tus reservas", "outcome_multiplier"),
            ("¿Sufrís de ansiedad?", "personal_attribute"), ("¿Vivís endeudado?", "personal_attribute"),
            ("¿Seguís endeudado con el banco?", "personal_attribute"), ("Satisfacción asegurada", "absolute_claim"),
            ("Funciona al cien por cien", "absolute_claim"),
            # variantes propias
            ("Sumá 20 pacientes nuevos en 2 semanas", "timed_result"), ("Cerrá tu primera venta en 14 días", "timed_result"),
            ("En 3 semanas tenés 15 clientes nuevos", "timed_result"), ("Triplicá tus consultas", "outcome_multiplier"),
            ("Ganá 5 veces más reservas", "outcome_multiplier"), ("¿Padecés de insomnio?", "personal_attribute"),
            ("¿Seguís con deudas?", "personal_attribute"), ("¿Andás deprimido?", "personal_attribute"),
            ("Éxito asegurado", "absolute_claim"), ("Funciona al 100 por ciento", "absolute_claim"),
        ]:
            assert blocks(t, rule), (t, L.lint_text(t))
        # falsos positivos que deben pasar (plazo de puesta en marcha, verbos de login, deudas de clientes)
        for t in ["Si tenés ganas de ordenar tu agenda, empezá en 5 minutos", "Ingresá a la app y pagá $19 por mes, sin permanencia",
                  "Configurá tu agenda en 10 minutos", "Instalá la app y empezá a recibir reservas en 5 minutos",
                  "Ingresá al panel y cargá tus clientes en 15 minutos", "Registrá tu primer cliente en 5 minutos",
                  "Ingresá con tu mail y elegí un plan de $29 por mes", "Cobrá las deudas de tus clientes automáticamente",
                  "Probalo 14 días gratis", "Llená el formulario en 5 minutos"]:
            assert L.lint_text(t)["ok"], (t, L.lint_text(t))
        r = L.lint_text("Cobrá tus deudas pendientes automáticamente")
        assert r["ok"] and all(v["severity"] == "warn" for v in r["violations"]), r
        assert blocks("Olvida tus deudas", "personal_attribute")  # sin contexto de cobranza sigue bloqueando
        assert blocks("Empezá hoy y llená tu agenda en 30 días", "timed_result")  # el arranque no exime el resultado

        # --- marcado HTML/JS (el quiz usa innerHTML): bloquea; los placeholders {{hours}}/{{usd}} no
        for t in ["<img src=x onerror=alert(1)>", "<script>alert(1)</script>", "ver javascript:alert(1)", "texto &lt;b&gt;", "a <b>b</b>"]:
            assert blocks(t, "html_markup"), t
        assert clean("Unas {{hours}} horas/mes (~${{usd}}/mes) y Q&A en vivo"), L.lint_text("Unas {{hours}} horas/mes")
        assert not L.lint_kit({"quiz": {"title": "<img src=x onerror=alert(1)>", "offers": {"qualified": {"headline": "ok"}}}})["ok"]

        # --- absolutos vs termino de reembolso
        for t in ["Resultados garantizados", "100% efectivo", "Sin riesgo para tu negocio", "risk-free trial",
                  "Te garantizamos resultados o te devolvemos el dinero", "Guaranteed results"]:
            assert blocks(t, "absolute_claim"), t
        for t in ["Garantía de 30 días: reembolso completo si no te sirve", "30-day money-back guarantee",
                  "Garantizamos la devolución del importe si no te resulta útil"]:
            assert clean(t), (t, L.lint_text(t))

        for t in ["Reembolso del 100% si no te sirve", "Devolución del 100 % en 30 días", "100% refund if it does not fit",
                  "Si no te sirve, te devolvemos el 100%", "30-day 100% money-back"]:
            assert clean(t), (t, L.lint_text(t))
        for t in ["Funciona al 100%", "Resultados 100% garantizados", "100% efectivo, o te devolvemos el dinero",
                  "Nuestro método es 100% seguro"]:
            assert blocks(t, "absolute_claim"), t

        # --- urgencia sin base (warn) vs con base declarada
        assert ("urgency_unbased", "warn") in rules("Últimas plazas, date prisa")
        assert L.lint_text("Últimas plazas, date prisa")["ok"]
        assert clean("Últimas plazas: la cohorte cierra el 15 de enero")
        assert clean("Solo quedan 5 plazas porque damos soporte 1 a 1")

        # --- revision 2026-12-14: urgencia sin base en el kit se eleva a block si la oferta no declara base real
        urg = "Solo por hoy: cupos limitados, aprovecha ahora."
        ri = L.lint_text(urg)
        assert ri["ok"] and ("urgency_unbased", "warn") in {(v["rule_id"], v["severity"]) for v in ri["violations"]}  # aislado: warn
        rb = L.lint_text(urg, urgency_basis=False)
        assert not rb["ok"] and any(v["rule_id"] == "urgency_false_in_kit" and v["severity"] == "block" for v in rb["violations"]), rb
        assert "base real de urgencia" in [v for v in rb["violations"] if v["rule_id"] == "urgency_false_in_kit"][0]["reason"]
        assert L.lint_text(urg, urgency_basis=True)["ok"] and L.lint_text(urg, urgency_basis=None)["ok"]
        for u in ({"type": "none", "real_basis": ""}, {"type": "", "real_basis": ""}, {"type": "cohorte", "real_basis": ""}, None):
            offer_k = {"name": "Panel de reservas", "urgency": u} if u is not None else {"name": "Panel de reservas"}
            rk2 = L.lint_kit({"offer": offer_k, "concepts": [{"concept_id": "K1", "hooks": [urg]}]})
            assert not rk2["ok"] and rk2["blocked_paths"] == ["concepts[0]:K1.hooks[0]"], (u, rk2)
            assert rk2["items"][-1]["violations"][0]["rule_id"] == "urgency_false_in_kit"
        real = {"name": "Panel de reservas", "urgency": {"type": "capacity", "real_basis": "cupo operativo de 5 onboardings por mes",
                                                     "source": "operator"}}
        rk3 = L.lint_kit({"offer": real, "concepts": [{"concept_id": "K1", "hooks": [urg]}]})
        assert rk3["ok"] and rk3["counts"]["warnings"] >= 1, rk3
        rk4 = L.lint_kit({"offer": {"name": "Panel", "urgency": {"type": "none", "real_basis": ""}},
                          "concepts": [{"concept_id": "K1", "hooks": ["Mejor que Zenturno para reservar"]}]}, brand_names=["Zenturno"])
        assert rk4["ok"] and rk4["counts"]["warnings"] == 1  # competitor_brand sigue en warn (publicidad comparativa veraz)

        # --- prueba social sin fuente (warn) vs con fuente / negada
        assert ("proof_unsourced", "warn") in rules("Más de 500 estudios ya confían en nosotros")
        assert ("proof_unsourced", "warn") in rules("Nuestros clientes dicen que es lo mejor")
        assert clean("Más de 500 estudios ya confían en nosotros (fuente: datos internos, n=512)")
        assert clean("Demostracion en pantalla; sin testimonios ni cifras")


        # --- revision v2: la urgencia solo la declara el operador (source == "operator"); justificar dentro del copy no vale
        for t in ["Quedan solo 3 lugares porque cerramos la cohorte", "Últimos cupos: cierra el 15 de enero de 2027",
                  "Solo quedan 5 plazas porque damos soporte 1 a 1", "Ultimas plazas: la cohorte cierra el 15 de enero"]:
            assert blocks(t, "urgency_false_in_kit", urgency_basis=False), t
            assert L.lint_text(t)["ok"] and L.lint_text(t, urgency_basis=True)["ok"]  # suelto / con base: no bloquea
        assert clean("Últimas plazas: la cohorte cierra el 15 de enero", urgency_basis=True)  # operador + fecha: limpio
        assert ("urgency_unbased", "warn") in rules("Últimas plazas, date prisa", urgency_basis=True)  # operador sin fecha/motivo
        # urgencia en el kit: type/real_basis sin source=operator (p. ej. escrita por el modelo o kit viejo) cuenta como falsa
        for src in (None, "", "model", "none"):
            u = {"type": "capacity", "real_basis": "cupo real de 10 personas"}
            if src is not None:
                u["source"] = src
            assert L.kit_urgency_basis({"offer": {"name": "P", "urgency": u}}) is False, u
            kq = L.lint_kit({"offer": {"name": "Panel", "urgency": u}, "concepts": [{"concept_id": "K1", "hooks": ["Quedan solo 3 lugares, aprovechá hoy"]}]})
            assert not kq["ok"] and kq["blocked_paths"] == ["concepts[0]:K1.hooks[0]"], (src, kq)
        op = {"type": "capacity", "real_basis": "cupo real de 10 personas", "source": "operator"}
        assert L.kit_urgency_basis({"offer": {"name": "P", "urgency": op}}) is True
        assert L.kit_urgency_basis({"offer": {"name": "P", "urgency": {**op, "real_basis": ""}}}) is False
        kq = L.lint_kit({"offer": {"name": "Panel", "urgency": op}, "concepts": [{"concept_id": "K1", "hooks": ["Quedan solo 3 lugares, aprovechá hoy"]}]})
        assert kq["ok"] and kq["counts"]["warnings"] == 1, kq  # warn: sin fecha ni motivo en el texto
        # falsos positivos de urgencia: entrega de preventa, reembolso, plazos de soporte
        for t in ["Preventa: entrega el 15 de febrero de 2027; reembolso completo si no se entrega", "Reembolso completo dentro de 30 días",
                  "Garantía de devolución durante 30 días", "Entrega a partir del 1 de marzo de 2027", "Soporte en los primeros 30 días incluido"]:
            assert L.lint_text(t, urgency_basis=False, proof_strict=True)["violations"] == [], (t, L.lint_text(t, urgency_basis=False))

        # --- revision v2: prueba social y cifras de resultado
        proof_cases = ["El 87% de los estudios mejora su agenda.", "Nuestro cliente Juan Pérez pasó de 10 a 30 reservas por semana.",
                       "9 de cada 10 clientes nos recomiendan", "«Me cambió el negocio» — Laura G.",
                       "Según nuestros datos, más de 200 estudios ya confían en nosotros.", "Casos de éxito reales de estudios",
                       "Reseñas de 5 estrellas", "87% of our customers love it", "9 out of 10 owners agree",
                       "A customer of ours went from 10 to 30 bookings", "\"Cambió mi negocio\", dice Laura G.",
                       "Un cliente logró ordenar su agenda", "Mil clientes ya lo usan: más de 1000 clientes", "Calificaciones de 4.9 de nuestros alumnos"]
        for t in proof_cases:
            assert blocks(t, "proof_unverified_in_kit", proof_strict=True), (t, L.lint_text(t, proof_strict=True))
            assert L.lint_text(t)["ok"], t  # suelto: solo warn (proof_unsourced) o nada
        assert ("proof_unsourced", "warn") in rules("El 87% de los estudios mejora su agenda.")
        assert clean("El 87% de los estudios mejora su agenda (fuente: encuesta interna n=120).")  # suelto: la fuente exime
        assert blocks("Según nuestros datos, más de 200 estudios ya confían en nosotros.", "proof_unverified_in_kit", proof_strict=True)  # kit: no
        for t, rid in [(t, "proof_unverified_in_kit") for t in proof_cases[:6]]:
            kp = L.lint_kit({"offer": {"name": "Panel"}, "texts": [t]})
            assert not kp["ok"] and kp["blocked_paths"] == ["texts[0]"], (t, kp)
            assert any(v["rule_id"] == rid for v in kp["items"][-1]["violations"])
        # falsos positivos que NO deben bloquear
        for t in ["Precio fundador: pagás 30% menos en la preventa.", "Preventa con 30% de descuento hasta la entrega", "Pay 30% less in the presale",
                  "Sin testimonios inventados", "Sin reseñas ni casos de éxito inventados", "Más de 200 integraciones disponibles",
                  "Pierdo tres horas por semana cuadrando reservas por mensaje", "Cada semana se pierden las reservas en WhatsApp",
                  "Para estudios de 10 a 30 alumnos", "Reserva en 30 segundos, sin app", "Demostración en pantalla del panel",
                  "Mensajes sin responder y bonos que se olvidan", "El cliente reserva con un enlace y paga online"]:
            r = L.lint_text(t, proof_strict=True, urgency_basis=False)
            assert r["ok"] and not r["violations"], (t, r["violations"])
        # approved_claims: solo la aparicion literal aprobada queda exenta (comparacion normalizada), no una variante
        ap = [{"text": "Más de 200 estudios ya confían en nosotros", "source": "CRM del operador, 2026-12"}]
        ra = L.lint_text("Más de 200 estudios ya confían en nosotros.", proof_strict=True, approved_claims=ap)
        assert ra["ok"] and not ra["violations"] and ra["approved_used"] == [ap[0]["text"]], ra
        assert L.lint_text("MAS DE 200  estudios ya confian en nosotros", proof_strict=True, approved_claims=[ap[0]["text"]])["ok"]
        for variant in ["Más de 300 estudios ya confían en nosotros", "Más de 200 estudios usan nuestro panel", "200 estudios ya confían en nosotros"]:
            rv = L.lint_text(variant, proof_strict=True, approved_claims=ap)
            assert not rv["ok"] and rv["approved_used"] == [], (variant, rv)
        kap = L.lint_kit({"offer": {"name": "Panel"}, "texts": ["Más de 200 estudios ya confían en nosotros.", "El 87% de los estudios mejora"]},
                         approved_claims=ap)
        assert kap["blocked_paths"] == ["texts[1]"] and kap["approved_used"] == [ap[0]["text"]], kap
        # load_approved_claims: source obligatorio
        good = TMP / "approved_ok.json"
        good.write_text(json.dumps(ap), encoding="utf-8")
        assert L.load_approved_claims(good) == ap
        for bad in ([{"text": "algo"}], [{"text": "algo", "source": "  "}], [{"source": "x"}], [], {"x": 1}):
            bf = TMP / "approved_bad.json"
            bf.write_text(json.dumps(bad), encoding="utf-8")
            try:
                L.load_approved_claims(bf)
                raise AssertionError(bad)
            except ValueError as exc:
                assert "approved-claims" in str(exc)

        # --- preventa
        assert {"presale_no_date", "presale_no_refund"} <= {v["rule_id"] for v in L.lint_text("Preventa del panel", is_presale=True)["violations"]}
        assert blocks("Preventa: reembolso completo si no te sirve", "presale_no_date", is_presale=True)
        assert blocks("Preventa: entrega el 15 de febrero de 2027", "presale_no_refund", is_presale=True)
        assert clean("Preventa: entrega el 15 de febrero de 2027; reembolso completo si no se entrega", is_presale=True)
        assert clean("Preventa del panel")  # sin is_presale no aplica

        # --- anti-copia y marcas
        comp = ["Deja de contestar WhatsApps para reservar clases. Tus alumnos reservan solos."]
        t = "BASTA. Deja de contestar   whatsapps, para reservar CLASES; tus alumnos reservan solos y listo"
        r = L.lint_text(t, competitor_texts=comp)
        assert not r["ok"] and r["violations"][0]["rule_id"] == "copied_ngram"
        assert "deja de contestar whatsapps para reservar clases" in r["violations"][0]["match"]
        assert clean("Tus alumnos reservan solos desde un enlace", competitor_texts=comp)  # 7 palabras comunes < 8
        r = L.lint_text("Mas simple que Zenturno o lotus  agenda", brand_names=["Zenturno", "Lotus Agenda", "X"])
        assert r["ok"] and {v["match"] for v in r["violations"] if v["rule_id"] == "competitor_brand"} == {"zenturno", "lotus agenda"}
        assert clean("Zenturnos no es una marca", brand_names=["Zenturno"])

        # --- extra_patterns (formato --claims-file del Juez)
        claims = {"forbidden_patterns": [{"id": "CLAIM_CURA", "pattern": r"cura\s+definitiva", "reason": "claim medico"},
                                         {"id": "SOFT", "pattern": "oferta", "reason": "aviso", "severity": "warn"},
                                         {"id": "BAD", "pattern": "([", "reason": "regex rota"}]}
        cf = TMP / "claims.json"
        cf.write_text(json.dumps(claims), encoding="utf-8")
        loaded = L.load_claims_file(cf)
        assert len(loaded) == 3
        r = L.lint_text("La cura definitiva, en oferta", extra_patterns=loaded)
        ids = {(v["rule_id"], v["severity"]) for v in r["violations"]}
        assert ("CLAIM_CURA", "block") in ids and ("SOFT", "warn") in ids and ("extra_pattern_invalid", "warn") in ids and not r["ok"]
        assert L.lint_text("Nada raro", extra_patterns=claims)["ok"]

        # --- lint_kit
        kit = {"offer": {"name": "Plan Estudio", "dream_outcome": "Reservas ordenadas", "mechanism": "Enlace de reserva",
                         "guarantee": {"type": "conditional", "days": 30, "terms": "Reembolso completo en 30 dias"},
                         "evidence": [{"quote": "tu ansiedad", "ref_id": "P1"}],  # interno: no se lintea
                         "avatar": "Personas con ansiedad"},  # interno
               "concepts": [{"concept_id": "K1", "hooks": ["Reserva en 30 segundos", "¿Estás endeudado?"],
                             "brief": {"promise": "Menos mensajes", "pain": {"quote": "tus deudas"}, "cta": "Ver demo"}}],
               "quiz": {"title": "¿Cuantas horas pierde tu equipo?", "questions": [{"text": "1. Rol", "options": [{"label": "Dueno"}]}],
                        "offers": {"qualified": {"headline": "100% resultados"}, "standard": {}}}}
        rk = L.lint_kit(kit, competitor_texts=comp, brand_names=["Zenturno"])
        assert not rk["ok"]
        assert set(rk["blocked_paths"]) == {"concepts[0]:K1.hooks[1]", "quiz.offers.qualified.headline"}, rk["blocked_paths"]
        assert not any("evidence" in it["path"] or "avatar" in it["path"] or "pain" in it["path"] for it in rk["items"])
        rp = L.lint_kit({"offer": kit["offer"], "presale": True})
        assert not rp["ok"] and rp["presale"]["violations"][0]["rule_id"] == "presale_no_date"
        rp2 = L.lint_kit({"offer": kit["offer"], "presale": True, "delivery_date": "2027-02-15"})
        assert rp2["ok"], rp2

        # --- intel.db + CLI
        dbp = TMP / "intel.db"
        conn = db.connect(dbp)
        db.ingest_ads_json(conn, NICHE, FX / "ads.json")
        db.ingest_teardowns_json(conn, NICHE, FX / "teardowns.json")
        texts, brands = L.competitor_context(conn, NICHE)
        assert "Zenturno" in brands and len(brands) == 6
        assert any("Deja de contestar WhatsApps" in x for x in texts)
        assert len(texts) == len(set(texts))
        conn.close()
        assert L.main(["--text", "Reservas ordenadas para tu estudio", "--niche", NICHE, "--db", str(dbp)]) == 0
        assert L.main(["--text", "Deja de contestar WhatsApps para reservar clases. Tus alumnos reservan solos.",
                       "--niche", NICHE, "--db", str(dbp), "--json"]) == 1
        assert L.main(["--text", "Resultados garantizados"]) == 1
        assert L.main(["--text", "Preventa del panel", "--presale"]) == 1
        tf = TMP / "copy.txt"
        tf.write_text("Agenda sin caos para tu estudio.", encoding="utf-8")
        assert L.main(["--file", str(tf)]) == 0
        kf = TMP / "kit.json"
        kf.write_text(json.dumps(kit, ensure_ascii=False), encoding="utf-8")
        assert L.main(["--file", str(kf)]) == 1
        assert L.main(["--file", str(TMP / "nope.txt")]) == 2
        assert L.main(["--text", "La cura definitiva", "--claims-file", str(cf)]) == 1
        print("test_compliance_lint OK")
    finally:
        shutil.rmtree(TMP, ignore_errors=True)


if __name__ == "__main__":
    main()
