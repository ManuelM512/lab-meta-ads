# 06 - Test y auditoría en Meta de un infoproducto de ticket bajo (lectura por API)

Fecha de investigación: 2026-12-14. Metas: M0, M7, M8. Lo técnico sale de documentación oficial de Meta; las reglas de decisión salen de blogs de practicantes y agencias (ninguna es un estudio controlado).

Punto de partida del repo: `machine.config.json` usa `ctr_min_pct` 1,2, `min_clicks_decide` 100, `min_impressions_decide` 5.000, presupuesto de test 100-300 USD en 48 h, `assumed_cpc_usd` 0,5 y métrica primaria `deposit_rate_pct` (B2B). El curso transcrito (`transcripts/META-ADS-con-CLAUDE-Curso-Completo...rVnDx6aTovg.md`, 2026) apaga un anuncio que gasta 150 USD sin compra o con CPA mayor a 150, y escala con 2 o más compras a CPA menor a 150. Es un negocio de CPA de 100 a 370 USD: esos números no sirven para un ticket de 10 a 40 USD.

## 1. Lo que hay que saber

1. **Versión vigente de la Marketing API: v27.0** (introducida el 4-nov-2026). v26.0 salió el 29-jul-2026, v25.0 el 18-feb-2026 (vence el 23-feb-2027), v24.0 venció el 10-nov-2026. Meta saca versiones cada unos cuatro meses y mantiene la anterior al menos 90 días. [demostrado, docs oficiales; la página de versionado y la de changelog se contradicen en detalles, ver sección 6]
2. **Desde el 12-ene-2026 la API de Insights ya no devuelve `7d_view` ni `28d_view`.** Devuelve vacío, sin error. Quedan `1d_click`, `7d_click`, `28d_click`, `1d_view` y `1d_ev` (visualización con interacción de 1 día). Los parámetros `use_unified_attribution_setting` y `action_report_time` se ignoran y la respuesta imita Ads Manager. [demostrado, blog de Meta del 16-oct-2025; Supermetrics lo confirma]. Un Juez que pida 7d_view lee ceros y no avisa.
3. **Retención en Insights:** totales hasta 37 meses; métricas únicas y desgloses por hora, 13 meses; desglose por frecuencia, 6 meses. Los datos se refrescan cada 15 minutos y se congelan a los 28 días. [demostrado, docs oficiales]
4. **Hay servidor MCP oficial de anuncios (lanzado el 16-jul-2026, `https://mcp.facebook.com/ads`)**, pero sin modo solo lectura documentado. Tiene herramientas de lectura y de escritura mezcladas (ver sección 3). Para el repo conviene una lectura directa por API con un token `ads_read`, no el MCP. [demostrado, docs oficiales]
5. **Las campañas Advantage+ Shopping y App (ASC/AAC) heredadas ya no se crean ni editan por API** (v25.0 y todas las versiones desde el 19-may-2026); Meta las reemplaza por campañas Advantage+ con automatización por defecto. Lectores de la cuenta van a ver estructuras nuevas y viejas. [demostrado]
6. **Regla de "matar" más repetida: 3x el CPA objetivo sin compras.** La repiten Bind Media (sep-2026), Page One Formula (nov-2026) y Volume Creatives; otros usan 2x o 1,5x como límite agresivo. [consenso, pero sin datos propios; todas son agencias]
7. **El umbral de aprendizaje sigue siendo ~50 eventos de optimización por semana por conjunto.** Meta lo reafirmó el 21-oct-2026 (afirma que por debajo cuestan ~28 % más por compra, sin método publicado). Hay reportes de terceros de 25 para Advantage+ que no confirmé. [consenso; el 28 % es afirmación de Meta sin metodología]
8. **Un ticket de 7 a 27 USD rara vez se paga solo con la compra inicial**; el margen sale del bump y la oferta posterior. [consenso débil, fuentes de vendedores de embudos]

## 2. Cómo lo hacen en la práctica

Estructura de test (agencias 2026, Bind Media): campaña de prueba separada con 15-20 % del presupuesto, objetivo ventas, evento de optimización Compra, de 3 a 5 anuncios por conjunto, conjuntos agrupados por concepto creativo y no por público, públicos amplios (Andromeda premia la diversidad creativa sobre la segmentación). ABO si se quiere gasto parejo entre conceptos; CBO si se acepta gasto desigual. Los anuncios ganadores pasan a una campaña de escala con creativo estable. Nada de esto está probado en ticket bajo; es la práctica general de e-commerce.

Contra eso, el operador de contra entrega de Colombia (Andrey Rojas, ene-2025, vende una calculadora y comunidad) valida con 20 USD diarios, Advantage+, al menos 3 ángulos y compras como objetivo, con puntos de control a las 6, 24 y 48 horas, y exige 2 ventas en 48 h para escalar. Sus umbrales: CTR de enlace mínimo 2 %, tasa de visita a la página (LPV) mínima 70 %, inicio de pago sobre 8 % (revisar si baja de 5 %), conversión de referencia 3 %, CPM bajo unos 5 USD. Su ejemplo: CPM 16.757 COP, CTR 2,63 %, LPV 77,8 %, conversión 6,1 %. Son cifras suyas sin verificar.

Presupuesto mínimo que dan las agencias: 5x el CPA objetivo por día por conjunto (Bind) o 10x (Page One). Con un CPA de 20 USD eso son 100 a 200 USD diarios, incompatible con 20 USD diarios. Las dos posiciones se contradicen y ninguna muestra datos en infoproductos.

Reglas de decisión citadas (Bind Media, Page One Formula, TheOptimizer, Copyfy):
- Cero compras a 3x CPA objetivo: pausar y revisar. A 1,5x-2x: revisar gancho y CTR. Menos de 1,5x: esperar.
- CPA por encima del objetivo pero por debajo del punto de equilibrio: arreglar creativo o página, no pausar.
- Ganador protegido: pausar solo tras 3 días consecutivos sobre el equilibrio o CPA a 7 días sobre el objetivo.
- Día 10 con CPA 50 % o más sobre el objetivo: cortar.
- Fatiga: frecuencia mayor a 3,0 y CTR 30 % abajo del pico: retirar y rehacer el concepto.
- Ganador: 7 días como mínimo, 10 a 15 o más conversiones por variante, CPA igual o menor al objetivo.
- Escalar: subir 15-20 % cada 48-72 h (Copyfy); pausar un conjunto 7 días o más reinicia el aprendizaje.
- Punto de equilibrio: ROAS = 1 / margen. En digital el margen es alto, pero hay que descontar la comisión de la plataforma de cobro y los reembolsos.

Diagnóstico por tramo (Andrey Rojas, de acuerdo con el resto): CTR bajo, creativo; CPM alto, mercado o público saturado; LPV baja, velocidad de página o incongruencia anuncio-página; inicio de pago bajo, oferta o confianza; compra baja con inicio de pago alto, fricción en el cobro.

Auditoría: no encontré una rutina diaria y semanal publicada por un practicante de infoproductos con orden y ventanas explícitas. Lo común: ventana de 7 días clic y 1 día vista como base (Page One); conciliación con la plataforma de cobro usando un identificador de pedido estable como `event_id` en Pixel y servidor, para deduplicar; se considera normal una diferencia pequeña, y Meta suele informar menos ventas que el sistema de cobro (foros de Shopify, no oficial). Detalle de Hotmart no encontrado.

## 3. Qué se puede automatizar y qué no

| Paso | Quién | Dato o herramienta |
|---|---|---|
| Leer gasto, clics en enlace, visitas, inicios de pago, compras y valor, video, por anuncio y día | Programa solo | `GET /act_<id>/insights` con token `ads_read` |
| Calcular CPA, tasas por tramo, frecuencia, hook rate, ROAS de primera compra | Programa solo | Campos de Insights más moneda de la cuenta |
| Conciliar compras de Meta con ventas y reembolsos propios | Programa solo (con `event_id` o pedido) | Base propia (M6) |
| Marcar "apagar/iterar/escalar/esperar" | Programa prepara, persona decide | Reglas de la sección 4 |
| Cambiar presupuesto, pausar, duplicar | Solo persona (fuera de alcance) | Decisión del dueño |
| Declarar muerto el producto | Solo persona, con criterios fijados antes | Scorecard |
| Vigilar estado de cuenta y rechazos | Programa solo | `account_status`, `disable_reason`, `effective_status`, `review_feedback` |

Campos de Insights a pedir (nombres de la API; el detalle del campo no pude verificarlo en la referencia oficial porque la página no cargó, se conocen por uso común): `spend`, `impressions`, `reach`, `frequency`, `inline_link_clicks`, `inline_link_click_ctr`, `cost_per_inline_link_click`, `actions` y `action_values` (con `action_type` de landing_page_view, initiate_checkout y purchase), `purchase_roas`, `video_play_actions`, `video_p25_watched_actions`, `video_thruplay_watched_actions`, `account_currency`; parámetros `level=ad`, `time_increment=1`, `action_attribution_windows=["7d_click","1d_view"]`, `limit` y cursores `paging.cursors.after`. Hay que verificar los nombres exactos de `action_type` en una respuesta real antes de fijarlos.

Datos oficiales de la cuenta: los Insights se reportan en la zona horaria de la cuenta (`timezone_name`) y en su moneda (`currency`); los importes de `spend_cap` van en la unidad menor de la moneda. Reportes grandes: POST asíncrono a `/insights`, consulta del `report_run_id` (vence a los 30 días). Error 100/1487534 significa demasiados datos: acotar fechas o IDs.

Límites: acceso limitado (por defecto) tiene puntaje máximo 60 y bloqueo de 300 s; acceso completo, 9.000 y 60 s (se pide con 500 llamadas en 15 días y menos de 15 % de error). Lectura cuenta 1 punto. Límite por hora de `ads_insights`: 600 + 400 x anuncios activos (limitado) y 190.000 + 400 x anuncios activos (completo). Encabezados `X-Business-Use-Case`, `X-Ad-Account-Usage` y `X-FB-Ads-Insights-Throttle`. Error 4 y 17 piden retroceso exponencial.

Permiso y token para solo lectura de la cuenta propia: `ads_read` con acceso estándar, sin revisión de la app, cuando la app maneja solo la cuenta propia (docs de autorización). Token de usuario del sistema creado en Business Settings, con vencimiento "nunca" o de 60 días (se puede elegir). Para una cuenta ajena hace falta acceso avanzado. Mantener el token con solo `ads_read` evita que una filtración permita modificar campañas.

**MCP oficial:** exige `ads_mcp_management` más `ads_read` o `ads_management`; con tokens de usuario del sistema solo funciona el rol Empleado. Expone 17 herramientas de lectura (`ads_get_ad_entities` es la de reportes, además de creativos, audiencias, `ads_library_search`) y 11 de escritura (crear campañas, anuncios, activar, actualizar, borrar audiencias). Además cubre señales y datasets, pruebas A/B y registro de actividad. La documentación no dice si `ads_read` bloquea las herramientas de escritura. El acceso a las cuentas se está habilitando gradualmente. Meta CLI (`meta ads insights get`) pide `ads_management` entre sus permisos, así que tampoco sirve para solo lectura.

## 4. Reglas y números para el software

Derivadas por mí a partir de lo anterior; confiabilidad media a baja hasta probarlas en una cuenta real.

- Si el ROAS de primera compra es menor a 1 / margen por compra después de comisión y reembolsos, entonces el producto no se paga solo; evaluar con bump (confiabilidad media, aritmética).
- Si un anuncio gastó 3x el CPA objetivo sin compras, entonces sugerir apagar (consenso agencias). Si gastó entre 1,5x y 3x, entonces sugerir revisar gancho y CTR. Valor por defecto del CPA objetivo: precio neto menos margen deseado.
- Si CTR de enlace es menor a 1 %-1,2 % tras 5.000 impresiones, entonces el creativo falla (el repo ya usa 1,2; Andrey exige 2; sin fuente independiente).
- Si LPV / clics en enlace es menor a 70 %, entonces página lenta o incoherente (Andrey, una sola fuente; un benchmark de terceros sitúa 80-85 % como normal).
- Si inicios de pago / LPV es menor a 5 %, entonces oferta o confianza; si el inicio de pago es sano y la compra baja, entonces fricción de cobro.
- Si la frecuencia pasa de 3 y el CTR cayó más de 30 % del pico, entonces retirar por fatiga (Bind Media).
- Si hay 7 días y 10 a 15 o más compras por variante con CPA menor o igual al objetivo, entonces candidato a ganador. Escalar a pasos de 15-20 % cada 48-72 h (Copyfy).
- Si el conjunto tiene menos de ~50 compras semanales, entonces marcar "aprendizaje limitado" y no sacar conclusiones fuertes por anuncio.
- Si el Insights devuelve vacío para una ventana pedida, entonces avisar y no leerlo como cero.
- Si `account_status` no es 1 o `disable_reason` distinto de 0, entonces alerta máxima.
- El Juez debe usar moneda de la cuenta, `time_increment=1` y fechas en la zona de la cuenta.

## 5. Riesgos

- La cuenta puede restringirse por rechazos repetidos; la política de Meta dice que un anuncio rechazado puede llevar a restringir la cuenta comercial. La revisión se pide desde Calidad de la cuenta (Account Quality), cuya lectura por API no confirmé.
- Se puede leer por API: `account_status` (1 activa, 2 deshabilitada, 3 impaga, 7 revisión de riesgo, 8 liquidación pendiente, 9 período de gracia, 100/101 cierre), `disable_reason` (15 códigos, por ejemplo 1 integridad de anuncios, 3 riesgo de pago, 15 cuenta comprometida) y, por anuncio, `effective_status` y `review_feedback`. Existe un webhook `with_issues_ad_objects`.
- Un token con permisos de escritura filtrado es riesgo real. La afirmación de que usar la API con agentes provoca bloqueos no tiene fuente oficial.
- Errores típicos: pedir ventanas retiradas, comparar ventas de Meta con las del cobro sin deduplicar, juzgar con menos de 7 días, borrar campañas (el curso aconseja pausar), y copiar umbrales de negocios de CPA alto.

## 6. Lo que no encontré o no pude confirmar

- Rutina diaria y semanal de auditoría de un practicante de infoproductos con números propios.
- Benchmarks de ticket bajo digital en CTR, LPV, inicio de pago y compra; solo hay de e-commerce y de un negocio de contra entrega.
- Tasa de aprendizaje de 25 eventos (reportada por terceros, Meta mantiene 50).
- Referencia oficial de campos de Insights y nombres de `action_type`: la página no cargó.
- Si `ads_read` bloquea herramientas de escritura del MCP; inventario completo de herramientas de reporte y de señales.
- Calendario de retiro de v26 y v27: figura "TBD". La página de versionado dice v27 como vigente; el changelog indexado por el buscador mostraba versiones anteriores. Usé la tabla del changelog obtenida hoy.
- Lectura por API de la "calidad de cuenta" y del feedback score.
- Conciliación específica con Hotmart, Stripe o plataformas de Latinoamérica.

## 7. Fuentes

- https://developers.facebook.com/documentation/ads-commerce/marketing-api/marketing-api-changelog - Meta, tabla de versiones, consultada 2026-12-14. Oficial.
- https://developers.facebook.com/documentation/ads-commerce/marketing-api/overview/versioning - Meta, regla de 90 días, dice v27 vigente. Oficial.
- https://developers.facebook.com/blog/post/2025/10/16/ads-insights-api-metric-availability-updates/ - Meta, 16-oct-2025. Oficial.
- https://developers.facebook.com/documentation/ads-commerce/marketing-api/insights/best-practices - Meta, asíncronos, zona horaria, frescura. Oficial.
- https://developers.facebook.com/documentation/ads-commerce/marketing-api/overview/rate-limiting - Meta, límites. Oficial.
- https://developers.facebook.com/documentation/ads-commerce/marketing-api/get-started/authorization - Meta, permisos y niveles de acceso. Oficial.
- https://developers.facebook.com/documentation/ads-commerce/marketing-api/reference/ad-account.md - Meta, estados y motivos de deshabilitación. Oficial.
- https://developers.facebook.com/blog/post/2026/02/13/asc-and-aac-deprecation-mapi-v25/ - Meta, retiro de ASC/AAC. Oficial.
- https://developers.facebook.com/blog/post/2026/07/16/meta-ads-mcp-server/ y las páginas `ads-mcp-server-overview`, `-get-started`, `-tools-ad-creation-and-management` - Meta, jul-2026. Oficial.
- https://developers.facebook.com/documentation/ads-commerce/ads-ai-connectors/ads-cli/setup/get-started - Meta, Ads CLI. Oficial.
- https://developers.facebook.com/documentation/ads-commerce/ads-webhooks/with-issues-ad-objects (vista en resultados de búsqueda) - Meta. Oficial.
- https://bind.media/insights/meta-ads-creative-testing-the-2026-account-structure - Liv Campbell, 1-sep-2026. Agencia, sin datos propios.
- https://pageoneformula.com/when-to-turn-off-a-meta-ad-kill-rules-that-dont-kill-winners/ - Michael Wu, 24-nov-2026. Ejemplo hipotético, sin datos.
- https://ppc.land/meta-says-ad-sets-under-50-weekly-conversions-cost-28-more-per-purchase/ - Luís Rijo, 25-oct-2026. Prensa, reporta post de Meta del 21-oct-2026.
- https://www.andreybusiness.com/blog/testeo-productos-facebook-ads-metodologia - Andrey Rojas, 1-ene-2025. Muestra un caso propio, vende comunidad; no es infoproducto.
- https://www.copyfy.io/es/blog/escalar-campanas-meta-ads, https://theoptimizer.io/es/pujas-meta-ads-2026-cost-cap-vs-bid-cap, https://foundr.com/pages/ad-testing-engine - blogs de herramientas; reglas de escalado y CPA, sin datos.
- https://www.roaspy.com/blog/how-to-build-and-scale-a-tripwire-funnel-with-facebook-ads-in-2026 y https://theartofonlinebusiness.com/why-your-self-liquidating-offer-isnt-paying-for-itself-yet/ - embudos de ticket bajo; vendedores, sin datos verificables.
- https://docs.supermetrics.com/docs/facebook-ads-new-historical-limitations-attribution-window-and-metric-removals-january-12-2026 - Supermetrics, confirma el retiro de ventanas. Tercero técnico fiable.
- `transcripts/META-ADS-con-CLAUDE-Curso-Completo-en-Español-(2026)_rVnDx6aTovg.md` - curso en YouTube, módulos 4 y 9; vende curso, negocio de ticket alto.
