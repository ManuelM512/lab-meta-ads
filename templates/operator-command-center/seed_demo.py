#!/usr/bin/env python3
"""
Pobla la base SQLite del Build 07 (Operator Command Center v2) con datos demo genéricos:
  - 3 ofertas estructuradas (precio, garantía, risk reversal, LTV, max_cpa)
  - 5 creativos activos + 2 en Cementerio vinculados a offer_id
  - 3 experimentos pre-registrados (GANADOR, EN_CURSO, DESCARTADO)
  - 7 días de métricas diarias + eventos del Quiz + 10 deals CRM con fbc/fbp
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path

from db import connect, init_db, log_action, utc_now

DEFAULT_DB = Path(__file__).parent / "command_center.db"


def seed_database(db_path: Path = DEFAULT_DB, reset: bool = False) -> None:
    if reset and db_path.exists():
        db_path.unlink()
    init_db(db_path)

    now = utc_now()
    with connect(db_path) as conn:
        existing = conn.execute("SELECT COUNT(*) FROM creatives").fetchone()[0]
        if existing > 0 and not reset:
            return

        offers = [
            (
                "OFFER_DIAGNOSTICO_GARANTIA",
                "Diagnóstico Gratis + Garantía de Desvío 30d",
                120.0,
                "monthly",
                "conditional",
                30,
                "Diagnóstico de planillas en 48h + onboarding guiado",
                "capacity_cap",
                "Si en 30 días no encontramos un desvío mayor a la cuota, no pagás.",
                "caso_real_anonimizado",
                1440.0,
                0.80,
                384.0,
            ),
            (
                "OFFER_DFY_MCP",
                "Setup Done-For-You + Licencia Remote MCP",
                1800.0,
                "setup_plus_monthly",
                "milestone",
                14,
                "Migración de plantillas + soporte 30d + conector local",
                "cohort_slots",
                "Pagás 50% al iniciar y 50% al correr tu primer archivo real.",
                "demo_pantalla_en_vivo",
                2400.0,
                0.75,
                600.0,
            ),
            (
                "OFFER_SELF_SERVE",
                "Licencia Self-Serve ($49/mes)",
                49.0,
                "monthly",
                "unconditional",
                14,
                "Guía de instalación en 10 min",
                "none",
                "Cancelás en 1 clic sin permanencia.",
                "video_demo",
                294.0,
                0.85,
                83.0,
            ),
        ]
        for off in offers:
            conn.execute(
                """
                INSERT INTO offers (
                    id, name, price_usd, billing, guarantee_type, guarantee_days,
                    bonus_stack, urgency_type, risk_reversal, proof_type,
                    ltv_usd, margin_pct, max_cpa_usd, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (*off, now),
            )

        creatives = [
            (
                "AD_01_GPS_OBJECCION_7S",
                "Video 7s — Objeción GPS + Reparaciones Repetidas",
                "Q4_Scaling_Vertical_Flotas",
                "scaling",
                "video_7s",
                "Objeción GPS / Reparaciones Repetidas",
                "OFFER_DIAGNOSTICO_GARANTIA",
                "En Meta Ad Library ES el 90% pauta hardware GPS. Atacamos el espacio vacío software-only con formato corto 7s.",
                "Control Position (242d) + Software Andes (242d)",
                "Tu GPS te dice dónde está el camión. ¿Quién te avisa cuando pagaste dos veces el mismo embrague en 60 días?",
                "https://www.facebook.com/ads/library/?id=2004269406706924",
                "ESCALANDO",
                "",
                "Formato corto 7s + objeción real supera 3.2x al promedio en leads calificados.",
                18,
            ),
            (
                "AD_02_DEMO_EXCEL_CATALOGO",
                "Demo Pantalla 15s — Excel a Tablero sin Plugin Caro",
                "Q4_Scaling_Vertical_InDesign",
                "scaling",
                "demo_ui",
                "Ahorro de Horas / Adiós Excel",
                "OFFER_DFY_MCP",
                "Mostrar la pantalla real transformando 200 SKUs en 12 segundos valida la Fórmula AutoCAD sin promesas abstractas.",
                "Holded ES (65d) + Fleetio US (21d)",
                "Si todavía actualizás precios a mano desde Excel, mirá estos 8 segundos.",
                "https://www.facebook.com/ads/library/?id=1331289119187838",
                "ESCALANDO",
                "",
                "Demo visual antes del segundo 5 dispara Hold Rate > 26%.",
                21,
            ),
            (
                "AD_03_ESTATICO_ANTES_DESPUES",
                "Estático Antes/Después — Planilla Rota vs. Tablero",
                "Q4_Remarketing_BOFU",
                "remarketing",
                "static",
                "Ahorro de Horas / Adiós Excel",
                "OFFER_DIAGNOSTICO_GARANTIA",
                "Pieza de remarketing para visitantes que iniciaron el Quiz pero no dejaron email ni agendaron diagnóstico.",
                "Tekmetric US (161d)",
                "Izquierda: 4 planillas rotas. Derecha: desvíos detectados en 40 segundos.",
                "",
                "ACTIVO",
                "",
                "Funciona bien en BOFU pero requiere refresco cuando Frecuencia > 3.2.",
                12,
            ),
            (
                "AD_04_UGC_SIN_GANCHO",
                "UGC Taller — Demo Carga por Voz (Hook Flojo)",
                "Q4_Lab_Testing_Talleres",
                "lab",
                "ugc",
                "Carga por Voz / Cero Papel",
                "OFFER_SELF_SERVE",
                "Probar el ángulo nativo de taller (manos engrasadas -> audio). El desarrollo retiene pero la apertura tarda demasiado.",
                "TS Sistemas (186d)",
                "Buenas, hoy les queremos mostrar cómo funciona la carga por voz...",
                "",
                "ITERAR_HOOK",
                "",
                "Hold Rate alto (27%) pero Hook Rate bajo (18%): regrabar solo los primeros 3 segundos.",
                7,
            ),
            (
                "AD_05_CARRUSEL_CALCULADORA",
                "Carrusel 4 Cards — Costo Oculto de Desvíos",
                "Q4_Lab_Testing_Flotas",
                "lab",
                "carousel",
                "Desvíos Operativos / Costo Oculto",
                "OFFER_DIAGNOSTICO_GARANTIA",
                "Educar con el dato de desvíos llevando directo a la calculadora del Quiz.",
                "Fleetio US (17d)",
                "¿Cuánto dinero se fuga por mes en desvíos que nadie ve en Excel?",
                "",
                "REVISAR_LANDING",
                "",
                "Alto CTR y buena retención, pero los clics abandonan antes de completar el Quiz.",
                9,
            ),
            (
                "AD_06_TALKING_HEAD_IA_GEN",
                "Talking Head 35s — 'La IA cambia tu industria'",
                "Q4_Lab_Testing_General",
                "lab",
                "ugc",
                "IA Genérica (Sin Dolor Concreto)",
                "OFFER_SELF_SERVE",
                "Hipótesis inicial de explicar beneficios generales de IA aplicada a pymes antes de bajar a dolores concretos.",
                "Ninguno (prueba propia)",
                "Hola, hoy te quiero contar cómo la inteligencia artificial está cambiando...",
                "",
                "DESCARTADO",
                "Quemó $138 con Hook Rate 11.8%, 0 leads calificados y 0 ventas.",
                "NUNCA abrir con discurso abstracto de IA; el tráfico frío solo frena con dolor operativo literal.",
                5,
            ),
            (
                "AD_07_STATIC_DESCUENTO_FRIO",
                "Estático Tráfico Frío — '20% OFF Primer Mes'",
                "Q4_Lab_Testing_Oferta",
                "lab",
                "static",
                "Descuento Directo (Sin Contexto)",
                "OFFER_SELF_SERVE",
                "Testear si una oferta de descuento directo convertía más barato sin pasar por diagnóstico.",
                "Quartix España (666d)",
                "20% OFF este mes en software de gestión y automatización.",
                "",
                "DESCARTADO",
                "Trajo clics baratos pero 92% no calificaba en el Quiz. Quemó $112 generando $0.",
                "En B2B el descuento en tráfico frío atrae cazadores de ofertas; usar diagnóstico/calculadora en TOFU.",
                6,
            ),
        ]

        for row in creatives:
            conn.execute(
                """
                INSERT INTO creatives (
                    ad_id, name, campaign_name, campaign_type, format, angle, offer_id,
                    hypothesis_why, competitor_ref, hook_0_3s, preview_url,
                    status, discard_reason, lesson_learned, days_active, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (*row, now, now),
            )

        experiments = [
            (
                "EXP-01 · Objeción GPS vs. Beneficio Genérico",
                "Abrir con la objeción #1 ('Ya tengo GPS') duplica la tasa de leads calificados frente a beneficio genérico.",
                "hook_0_3s",
                "AD_06_TALKING_HEAD_IA_GEN",
                "AD_01_GPS_OBJECCION_7S",
                "OFFER_DIAGNOSTICO_GARANTIA",
                120,
                "Apagar si Hook < 20% o P(CPA > max_cpa) > 80% tras 120 clics",
                "GANADOR",
                "AD_01 logró Hook 37.2%, 26 leads calificados y $2.592 en caja real vs $0 del control.",
                "Los anuncios de objeción directa vencen 3x a los anuncios de beneficio abstracto.",
            ),
            (
                "EXP-02 · Resultado Parcial Antes del Email en Quiz",
                "Mostrar el ahorro estimado antes de pedir email sube la tasa de captura del Quiz >15 puntos porcentuales.",
                "quiz_gate_position",
                "AD_05_CARRUSEL_CALCULADORA",
                "AD_02_DEMO_EXCEL_CATALOGO",
                "OFFER_DFY_MCP",
                150,
                "Revertir si la tasa de QualifiedLead cae debajo de 25% tras 150 inicios de Quiz",
                "EN_CURSO",
                "Pendiente alcanzar n=150 inicios con el nuevo layout de resultado preliminar.",
                "Medir drop-off Q3 -> Email en /api/quiz-step.",
            ),
            (
                "EXP-03 · Descuento 20% OFF en Tráfico Frío",
                "Una oferta de descuento directo baja el CPL frente al diagnóstico gratuito.",
                "offer_structure",
                "AD_01_GPS_OBJECCION_7S",
                "AD_07_STATIC_DESCUENTO_FRIO",
                "OFFER_SELF_SERVE",
                100,
                "Matar si <10% de los clics califican o gasto >= $110 con 0 ventas",
                "DESCARTADO",
                "Gastó $112 generando solo 1 lead calificado y $0 en caja.",
                "Reservar descuentos únicamente para remarketing BOFU o anual prepago.",
            ),
        ]
        for exp in experiments:
            conn.execute(
                """
                INSERT INTO experiments (
                    name, hypothesis, variable_tested, control_ad_id, variant_ad_id,
                    offer_id, min_sample_n, kill_criterion, status, result_summary, learning,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (*exp, now, now),
            )

        today = dt.date.today()
        daily_profiles = {
            "AD_01_GPS_OBJECCION_7S": (38.0, 2900, 1.4, 96, 1080, 310),
            "AD_02_DEMO_EXCEL_CATALOGO": (32.0, 2400, 1.5, 78, 860, 235),
            "AD_03_ESTATICO_ANTES_DESPUES": (18.0, 1100, 2.8, 39, 0, 0),
            "AD_04_UGC_SIN_GANCHO": (14.0, 1150, 1.2, 26, 207, 56),
            "AD_05_CARRUSEL_CALCULADORA": (15.0, 1250, 1.4, 38, 420, 98),
            "AD_06_TALKING_HEAD_IA_GEN": (27.6, 2100, 1.7, 19, 248, 28),
            "AD_07_STATIC_DESCUENTO_FRIO": (18.7, 1900, 1.9, 44, 0, 0),
        }

        for ad_id, (sp, imp, freq_base, clk, v3s, thru) in daily_profiles.items():
            days = 5 if ad_id == "AD_06_TALKING_HEAD_IA_GEN" else (6 if ad_id == "AD_07_STATIC_DESCUENTO_FRIO" else 7)
            for offset in range(days - 1, -1, -1):
                d_str = (today - dt.timedelta(days=offset)).isoformat()
                freq = round(freq_base + (days - 1 - offset) * (0.14 if ad_id == "AD_03_ESTATICO_ANTES_DESPUES" else 0.05), 2)
                conn.execute(
                    """
                    INSERT INTO daily_metrics (date, ad_id, spend, impressions, frequency, clicks, video_3s_plays, thruplays)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (d_str, ad_id, sp, imp, freq, clk, v3s, thru),
                )

        funnel_specs = {
            "AD_01_GPS_OBJECCION_7S": (145, 102, 58, 26),
            "AD_02_DEMO_EXCEL_CATALOGO": (118, 84, 46, 21),
            "AD_03_ESTATICO_ANTES_DESPUES": (52, 39, 22, 11),
            "AD_04_UGC_SIN_GANCHO": (34, 21, 11, 4),
            "AD_05_CARRUSEL_CALCULADORA": (64, 24, 10, 3),
            "AD_06_TALKING_HEAD_IA_GEN": (14, 5, 1, 0),
            "AD_07_STATIC_DESCUENTO_FRIO": (48, 22, 12, 1),
        }
        sess_idx = 1
        for ad_id, (n_start, n_q3, n_email, n_qual) in funnel_specs.items():
            for i in range(n_start):
                sid = f"sess_{sess_idx}"
                sess_idx += 1
                fbclid = f"IwAR{1700000000 + sess_idx}"
                conn.execute(
                    "INSERT INTO funnel_events (session_id, ad_id, fbclid, step, score, roi_usd_month, created_at) VALUES (?, ?, ?, 'quiz_start', 0, 0, ?)",
                    (sid, ad_id, fbclid, now),
                )
                if i < n_q3:
                    conn.execute(
                        "INSERT INTO funnel_events (session_id, ad_id, fbclid, step, score, roi_usd_month, created_at) VALUES (?, ?, ?, 'q3', 40, 600, ?)",
                        (sid, ad_id, fbclid, now),
                    )
                if i < n_email:
                    conn.execute(
                        "INSERT INTO funnel_events (session_id, ad_id, fbclid, step, score, roi_usd_month, created_at) VALUES (?, ?, ?, 'email_captured', 65, 1100, ?)",
                        (sid, ad_id, fbclid, now),
                    )
                if i < n_qual:
                    conn.execute(
                        "INSERT INTO funnel_events (session_id, ad_id, fbclid, step, score, roi_usd_month, created_at) VALUES (?, ?, ?, 'qualified_capi', 85, 1650, ?)",
                        (sid, ad_id, fbclid, now),
                    )

        deals = [
            ("Martín Pereira", "mpereira@distribuidorasur.example", "59899100001", "Distribuidora Sur (18 veh)", "AD_01_GPS_OBJECCION_7S", "IwAR1001", "fb.1.1700001001.IwAR1001", "fb.1.1700001001.8811", 92, 1920, "GANADO", 1440.0, "", "Plan anual tras diagnóstico de planillas.", 1, "deal_1"),
            ("Lucía Fernández", "lucia@logisticaeste.example", "59899100002", "Logística Este (12 veh)", "AD_01_GPS_OBJECCION_7S", "IwAR1002", "fb.1.1700001002.IwAR1002", "fb.1.1700001002.8812", 88, 1340, "GANADO", 1152.0, "", "Cerrado en 9 días; llegó por video 7s.", 1, "deal_2"),
            ("Diego Sosa", "dsosa@estudioeditorial.example", "59899100003", "Editorial Andina", "AD_02_DEMO_EXCEL_CATALOGO", "IwAR1003", "fb.1.1700001003.IwAR1003", "fb.1.1700001003.8813", 90, 2100, "GANADO", 1800.0, "", "Setup + suscripción Remote MCP.", 1, "deal_3"),
            ("Carolina Méndez", "cmendez@industrialb2b.example", "59899100004", "Catálogos Industriales", "AD_02_DEMO_EXCEL_CATALOGO", "IwAR1004", "fb.1.1700001004.IwAR1004", "fb.1.1700001004.8814", 84, 1750, "PROPUESTA", 1500.0, "", "Propuesta enviada; seguimiento el jueves.", 0, ""),
            ("Gonzalo Ruiz", "gruiz@transporteruta5.example", "59899100005", "Transporte Ruta 5 (22 veh)", "AD_01_GPS_OBJECCION_7S", "IwAR1005", "fb.1.1700001005.IwAR1005", "fb.1.1700001005.8815", 95, 2600, "DEMO_AGENDADA", 1980.0, "", "Mandó planillas; demo de devolución agendada.", 0, ""),
            ("Federico Acosta", "facosta@repartoexpress.example", "59899100006", "Reparto Express (10 veh)", "AD_03_ESTATICO_ANTES_DESPUES", "IwAR1006", "fb.1.1700001006.IwAR1006", "fb.1.1700001006.8816", 80, 980, "GANADO", 960.0, "", "Convirtió por remarketing BOFU.", 1, "deal_6"),
            ("Andrés Silva", "asilva@tallersilva.example", "59899100007", "Taller Demo (4 mec)", "AD_04_UGC_SIN_GANCHO", "IwAR1007", "fb.1.1700001007.IwAR1007", "fb.1.1700001007.8817", 72, 640, "EXCEL_RECIBIDO", 540.0, "", "Interesado en demo guiada.", 0, ""),
            ("Paula Castro", "pcastro@flotascentro.example", "59899100008", "Flotas Centro (8 veh)", "AD_05_CARRUSEL_CALCULADORA", "IwAR1008", "fb.1.1700001008.IwAR1008", "fb.1.1700001008.8818", 76, 820, "NUEVO", 768.0, "", "Completó Quiz; falta primer contacto.", 0, ""),
            ("Jorge Morales", "jmorales@fletesnorte.example", "59899100009", "Fletes Norte (6 veh)", "AD_01_GPS_OBJECCION_7S", "IwAR1009", "fb.1.1700001009.IwAR1009", "fb.1.1700001009.8819", 78, 720, "PERDIDO", 0.0, "Presupuesto congelado hasta Q1", "Pidió retomar en marzo.", 0, ""),
            ("Nicolás Vera", "nvera@autoservice.example", "59899100010", "Taller Chico (2 veh)", "AD_07_STATIC_DESCUENTO_FRIO", "IwAR1010", "fb.1.1700001010.IwAR1010", "fb.1.1700001010.8820", 35, 180, "PERDIDO", 0.0, "Fuera de perfil / buscaba gratis", "Confirmó que anuncio de descuento atrae tráfico no calificado.", 0, ""),
        ]

        for d in deals:
            conn.execute(
                """
                INSERT INTO deals (
                    lead_name, lead_email, lead_phone, company, ad_id, fbclid, fbc, fbp, quiz_score,
                    estimated_roi_usd, stage, deal_value_usd, loss_reason, notes,
                    capi_purchase_sent, capi_event_id, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (*d, now, now),
            )

        log_action(conn, "el-juez", "creative", "AD_06_TALKING_HEAD_IA_GEN", "DESCARTAR", "Apagado automático: gastó $138 sin leads calificados (Hook 11.8%).")
        log_action(conn, "el-juez", "creative", "AD_07_STATIC_DESCUENTO_FRIO", "DESCARTAR", "Apagado comercial: atrajo curiosos fuera de perfil, $0 caja.")
        log_action(conn, "operador", "creative", "AD_01_GPS_OBJECCION_7S", "ESCALAR", "Subido presupuesto +25% tras cerrar 2 ventas reales ($2.592 caja).")
        log_action(conn, "capi-offline", "deal", "1", "PURCHASE_CAPI", "Evento Purchase ($1.440) registrado para deal_1.")
        conn.commit()


if __name__ == "__main__":
    seed_database(DEFAULT_DB, reset=True)
    print(f"[OK] Demo DB seeded at {DEFAULT_DB}")
