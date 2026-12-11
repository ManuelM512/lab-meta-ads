#!/usr/bin/env python3
"""
Pobla la base SQLite del Build 07 (Operator Command Center) con un dataset realista
de demostración que cubre:
  - 5 creativos activos (ESCALANDO, ACTIVO, ITERAR_HOOK, ITERAR_CUERPO, REVISAR_LANDING)
  - 2 creativos en el Cementerio de Descartados (P&L real + lección aprendida)
  - 7 días de métricas diarias (con curva de frecuencia/fatiga)
  - Eventos del Quiz (drop-off visible entre Q1 -> Q3 -> Email -> QualifiedLead CAPI)
  - 10 deals comerciales en distintas etapas del CRM hasta ventas cerradas ($)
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

        creatives = [
            (
                "AD_01_GPS_OBJECCION_7S",
                "Video 7s — Objeción GPS + Reparaciones Repetidas",
                "Q4_Scaling_Vertical_Flotas",
                "scaling",
                "video_7s",
                "Objeción GPS / Reparaciones Repetidas",
                "En Meta Ad Library ES el 90% pauta hardware GPS (Quartix 666d, BlackGPS 377d). Atacamos el espacio vacío software-only con formato corto 7s estilo Software Andes.",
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
                "Demo Pantalla 15s — Excel a Tablero sin EasyCatalog",
                "Q4_Scaling_Vertical_InDesign",
                "scaling",
                "demo_ui",
                "Ahorro de Horas / Adiós Excel",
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
                "Desvíos de Combustible / Costo Oculto",
                "Educar con el dato medido (3% combustible + 25% visitas repetidas) llevando directo a la calculadora del Quiz.",
                "Fleetio US (17d)",
                "¿Cuánto dinero se fuga por mes en desvíos que nadie ve en Excel?",
                "",
                "REVISAR_LANDING",
                "",
                "Alto CTR y buena retención, pero los clics abandonan en la pregunta 3 del Quiz.",
                9,
            ),
            (
                "AD_06_TALKING_HEAD_IA_GEN",
                "Talking Head 35s — 'La IA cambia tu industria'",
                "Q4_Lab_Testing_General",
                "lab",
                "ugc",
                "IA Genérica (Sin Dolor Concreto)",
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
                "Testear si una oferta de descuento directo convertía más barato sin pasar por diagnóstico.",
                "Quartix España (666d)",
                "20% OFF este mes en software de gestión y automatización.",
                "",
                "DESCARTADO",
                "Trajo clics baratos pero 92% no calificaba en el Quiz (<3 vehículos / curiosos). Quemó $112 generando $0.",
                "En B2B el descuento en tráfico frío atrae cazadores de ofertas; usar diagnóstico/calculadora en TOFU.",
                6,
            ),
        ]

        for row in creatives:
            conn.execute(
                """
                INSERT INTO creatives (
                    ad_id, name, campaign_name, campaign_type, format, angle,
                    hypothesis_why, competitor_ref, hook_0_3s, preview_url,
                    status, discard_reason, lesson_learned, days_active, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (*row, now, now),
            )

        # 7 days of daily metrics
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

        # Funnel events per creative (realistic drop-off across Q1 -> Q3 -> email -> qualified_capi)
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
                fbclid = f"fb.1.{1700000000 + sess_idx}"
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

        # Commercial CRM deals attributed to exact ads
        deals = [
            ("Martín Pereira", "mpereira@distribuidorasur.uy", "Distribuidora Sur (18 camiones)", "AD_01_GPS_OBJECCION_7S", "fb.1.1001", 92, 1920, "GANADO", 1440.0, "", "Plan anual Flota 15 veh + Boletas tras diagnóstico de Excel."),
            ("Lucía Fernández", "lucia@logisticaeste.uy", "Logística Este (12 camiones)", "AD_01_GPS_OBJECCION_7S", "fb.1.1002", 88, 1340, "GANADO", 1152.0, "", "Cerrado en 9 días; llegó por video 7s objeción GPS."),
            ("Diego Sosa", "dsosa@estudioeditorial.com", "Editorial Andina", "AD_02_DEMO_EXCEL_CATALOGO", "fb.1.1003", 90, 2100, "GANADO", 1800.0, "", "Setup + suscripción Remote MCP InDesign."),
            ("Carolina Méndez", "cmendez@industrialb2b.cl", "Catálogos Industriales CL", "AD_02_DEMO_EXCEL_CATALOGO", "fb.1.1004", 84, 1750, "PROPUESTA", 1500.0, "", "Propuesta enviada; seguimiento el jueves."),
            ("Gonzalo Ruiz", "gruiz@transporteruta5.uy", "Transporte Ruta 5 (22 veh)", "AD_01_GPS_OBJECCION_7S", "fb.1.1005", 95, 2600, "DEMO_AGENDADA", 1980.0, "", "Mandó planillas de gasoil; demo de devolución agendada."),
            ("Federico Acosta", "facosta@repartoexpress.uy", "Reparto Express (10 veh)", "AD_03_ESTATICO_ANTES_DESPUES", "fb.1.1006", 80, 980, "GANADO", 960.0, "", "Convirtió por remarketing BOFU tras iniciar Quiz 4 días antes."),
            ("Andrés Silva", "asilva@tallersilva.uy", "Taller Mecánico Silva (4 mec)", "AD_04_UGC_SIN_GANCHO", "fb.1.1007", 72, 640, "EXCEL_RECIBIDO", 540.0, "", "Interesado en carga por voz; esperando demo guiada."),
            ("Paula Castro", "pcastro@flotascentro.uy", "Flotas Centro (8 utilitarios)", "AD_05_CARRUSEL_CALCULADORA", "fb.1.1008", 76, 820, "NUEVO", 768.0, "", "Completó Quiz; falta primer contacto WhatsApp."),
            ("Jorge Morales", "jmorales@fletesnorte.uy", "Fletes Norte (6 camiones)", "AD_01_GPS_OBJECCION_7S", "fb.1.1009", 78, 720, "PERDIDO", 0.0, "Presupuesto congelado hasta Q1", "Pidió retomar en marzo."),
            ("Nicolás Vera", "nvera@autoservice.uy", "Autoservice Chico (2 veh)", "AD_07_STATIC_DESCUENTO_FRIO", "fb.1.1010", 35, 180, "PERDIDO", 0.0, "Flota muy chica (<5 veh) / buscaba gratis", "Confirmó que anuncio de descuento atrae tráfico no calificado."),
        ]

        for d in deals:
            conn.execute(
                """
                INSERT INTO deals (
                    lead_name, lead_email, company, ad_id, fbclid, quiz_score,
                    estimated_roi_usd, stage, deal_value_usd, loss_reason, notes, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (*d, now, now),
            )

        log_action(conn, "el-juez", "creative", "AD_06_TALKING_HEAD_IA_GEN", "DESCARTAR", "Apagado automático: gastó $138 sin leads calificados (Hook 11.8%).")
        log_action(conn, "el-juez", "creative", "AD_07_STATIC_DESCUENTO_FRIO", "DESCARTAR", "Apagado comercial: atrajo curiosos fuera de perfil (<5 vehículos), $0 caja.")
        log_action(conn, "operador", "creative", "AD_01_GPS_OBJECCION_7S", "ESCALAR", "Subido presupuesto +25% tras cerrar 2 ventas reales ($2.592 caja).")
        log_action(conn, "operador", "deal", "1", "GANADO", "Distribuidora Sur cerrada ($1.440) atribuida a AD_01_GPS_OBJECCION_7S.")
        conn.commit()


if __name__ == "__main__":
    seed_database(DEFAULT_DB, reset=True)
    print(f"[OK] Demo DB seeded at {DEFAULT_DB}")
