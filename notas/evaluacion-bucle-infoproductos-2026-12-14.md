# Evaluación independiente: ¿es esto un bucle completo de infoproductos en Meta Ads?

Fecha: 2026-12-14. Rama evaluada: `build-08-opportunity-machine` (con 9 archivos modificados sin commitear).
Método: lectura del código, ejecución de todas las suites de tests, corridas offline y con IA local en carpetas temporales, pruebas dirigidas contra el score, el scorecard, el Juez y las tres plantillas con servidor, e inspección de solo lectura de `intel.db` e `intel-data/`. No se modificó nada del repo salvo este archivo.

Convención: **[V]** = verificado por mí ejecutando o leyendo el código; **[I]** = inferido (razonamiento o conocimiento general de la industria, sin dato propio); **[W]** = dato tomado hoy de documentación pública de Meta.

---

## 1. Veredicto en cinco líneas

1. Hoy el repo es un **laboratorio de investigación previa al gasto** (espiar anuncios y landings, puntuar un nicho, redactar una oferta y un plan de test) más un **auditor de campañas de solo lectura** y tres plantillas B2B. No es un bucle: es el primer tercio de uno.
2. **Nada en el repo crea, edita, pausa ni escala campañas** [V]. Tampoco produce creativos, páginas de venta, checkout, entrega del producto, emails, soporte ni reembolsos. De 19 etapas del bucle de referencia, 0 están automatizadas de punta a punta, 9 están asistidas (el software aconseja y una persona ejecuta), 6 son manuales y 4 no existen.
3. **Está optimizado para otro negocio**: software B2B vertical por suscripción vendido con demo y llamada. Los dos únicos nichos corridos en real son SaaS B2B; nunca se corrió un infoproducto, y el scorecard, tal como está, mata o deja sin decidir a un infoproducto de ticket bajo que la industria consideraría ganador [V].
4. La ingeniería de Build 08 es cuidadosa (tests, reanudación, defensa de red), pero **el ciclo de aprendizaje nunca se ejecutó una sola vez con datos reales**: 1 experimento planificado, 0 métricas cargadas, 0 aprendizajes guardados, y el Juez solo corrió sobre anuncios de ejemplo [V].
5. **Decisión recomendada**: dejar de agregar capas de investigación. Elegir explícitamente el negocio (infoproducto o SaaS B2B), y correr **un ciclo real a mano con plata real** (un producto, un checkout, una cuenta publicitaria, USD 300-1.000) antes de automatizar nada más. Lo próximo que conviene construir es medición de ventas y lectura automática de métricas, no más análisis.

---

## 2. Bucle de referencia y estado etapa por etapa

Estados: `automatizado` (corre solo), `asistido` (el software produce un borrador o un consejo y una persona ejecuta), `manual` (lo hace una persona sin ayuda del repo), `ausente` (ni software ni proceso descripto).

| # | Etapa | Qué exige | Qué hay en el repo | Estado | Fiabilidad |
|---|---|---|---|---|---|
| 1 | Elegir tema o nicho | Lista de candidatos y criterio de entrada | Catálogo de ideas en `notas/ideas-construir-2026-12-13.md` (casi todo software B2B) | manual | No aplica |
| 2 | Voz del cliente | Dolores reales, citables, del comprador correcto | `skills/pain-hunter/scripts/radar.py`, `skills/ad-spy/scripts/objection_miner.py` | asistido | [V] corre, pero lo recolectado en real es mayormente ruido (ver 4.1) |
| 3 | Espiar competencia | Anuncios activos, longevidad, landings, precios | `skills/ad-spy/scripts/spy_meta.py`, `skills/opportunity-machine/scripts/funnel_spy.py`, `relevance.py` | asistido | [V] corrió en real en dos nichos; depende de scraping no oficial |
| 4 | Decidir el nicho | Señal que separe bueno de malo | `skills/opportunity-machine/scripts/niche_score.py` | asistido | Solo tests propios; heurística sin calibrar, con sesgos reproducidos (4.1) |
| 5 | Diseñar la oferta | Promesa, precio, garantía, escalera (bump, upsell) | `skills/opportunity-machine/scripts/offer_forge.py` | asistido | [V] con IA produce borradores razonables; sin IA produce texto de SaaS |
| 6 | Producir el producto | El curso, guía o plantilla en sí | Nada | ausente | No aplica |
| 7 | Producir creativos | Videos, imágenes, variantes listas para subir | Solo briefs y hooks en texto (`kit/concepts.json`); `teardown_video.py` analiza videos ajenos | manual | [V] no se genera ningún archivo de imagen ni video |
| 8 | Página de venta y checkout | Landing o VSL, pasarela, cobro | `templates/quiz-capi-starter/` (quiz de calificación B2B, sin cobro) | manual | [V] no hay checkout ni pasarela conectada a un infoproducto |
| 9 | Medición | Pixel + CAPI `Purchase` con valor real, deduplicación, atribución | Quiz envía `QualifiedLead`; el Command Center envía `Purchase` cuando una persona mueve un deal a GANADO | asistido (para B2B) | Nunca corrido en real (`DRY_RUN=true` por defecto) |
| 10 | Cumplimiento publicitario | Revisar copy contra políticas y ley | `skills/opportunity-machine/scripts/compliance_lint.py` | asistido | Solo tests propios; es léxico, no reemplaza la revisión de Meta |
| 11 | Lanzar campañas | Crear campaña, conjunto y anuncio; subir creativos | Nada | manual | [V] cero llamadas de escritura a la API |
| 12 | Gestión diaria | Pausar, escalar, rotar, controlar presupuesto | `skills/meta-judge/scripts/judge.py` da consejos en texto | asistido | Nunca corrido contra una cuenta real |
| 13 | Decisión del test | Matar, iterar o seguir, con criterio previo | `skills/opportunity-machine/scripts/validation_scorecard.py` (métricas cargadas a mano en JSON) | asistido | Solo tests propios; nunca recibió métricas reales |
| 14 | Entrega del producto | Acceso, área de miembros, email de bienvenida | Nada (la plantilla MCP entrega licencias de software y ni siquiera se las manda al cliente) | ausente | No aplica |
| 15 | Seguimiento y venta posterior | Email, WhatsApp, carrito abandonado, upsell | Nada (figura como "Después" en las notas) | ausente | No aplica |
| 16 | Soporte, reembolsos, contracargos | Atender, devolver, descontar de la medición | Nada | ausente | No aplica |
| 17 | Economía real | LTV neto de reembolsos, comisiones e impuestos | Fórmula `LTV x margen / 3` con LTV y margen tipeados a mano | manual | [V] no hay fuente de datos de ventas |
| 18 | Aprender y reiniciar | Lo aprendido cambia la próxima oferta o nicho | Tabla `learnings` que `offer_forge.py:245` lee; memoria JSONL del Juez, desconectada | asistido | [V] 0 filas en real; nunca se cerró una vuelta |
| 19 | Orquestación y control | Agenda, tope de gasto, aprobaciones, registro | `machine.py` (runner reanudable, se lanza a mano); sin agenda | manual | [V] no hay scheduler ni presupuesto que controlar |

Lectura rápida: las etapas 2 a 5, 10 y 13 son el corazón de lo construido. Las etapas donde se gasta y se cobra plata (7, 8, 9, 11, 12, 14 a 17) están sin tocar.

---

## 3. Evaluación técnica

### 3.1 Qué está sólido

- **Todas las suites pasan** [V]: las 10 de Build 08 y las 6 de los demás builds (`test_judge.py`, `test_ad_spy.py`, `test_objection_miner.py`, `test_quiz.mjs`, `test_command_center.py`, `test_server.py`), en Python 3.13 y Node 24.2.
- **El filtro de relevancia funciona en real** [V]: en el nicho de flotas excluyó 13 anunciantes homónimos o ajenos (calzado deportivo, software genérico, reclutamiento).
- **Defensa de red en `funnel_spy.py`**: IP fijada tras resolver DNS, bloqueo de destinos internos y la vía Playwright resuelta con `route`+`fulfill`. Leído y cubierto por tests propios; no lo ataqué por mi cuenta.
- **Texto no confiable aislado de la CLI con herramientas** y exclusión de `agy` para ese texto (Build 08).
- **CAPI detrás de consentimiento y `DRY_RUN=true` por defecto** en quiz y Command Center [V].
- **Runner reanudable y honesto**: las etapas que fallan quedan registradas, el kit se marca `NO_PUBLICABLE` si el CTA es un marcador, y el veredicto avisa cuando faltan datos [V en corrida temporal].
- **La memo de IA no se engaña**: en la corrida real escribió que la evidencia era "un solo testimonio transcrito" de tono promocional.

### 3.2 Defectos, con ubicación y cómo reproducirlos

Todos reproducidos por mí salvo indicación.

1. **El servidor del quiz se cae con un POST mal formado.** `templates/quiz-capi-starter/server.mjs:240` y `:263` hacen `JSON.parse` dentro de un handler asíncrono sin `try/catch`. Reproducción: `PORT=34561 node server.mjs` y `curl -X POST http://127.0.0.1:34561/api/submit-quiz -d '{not json'`. Resultado: `SyntaxError` y el proceso termina (Node v24.2.0); la siguiente petición ya no responde. Cualquier visitante o bot tira el embudo mientras corre pauta.
2. **El webhook de Stripe acepta eventos sin firma y emite licencias.** `templates/remote-mcp-starter/server/app.py:33` y `:269`: si `STRIPE_WEBHOOK_SECRET` está vacío (valor por defecto) no se valida nada. Reproducción con `TestClient`: POST a `/webhooks/stripe` con `checkout.session.completed` devuelve `200` y una `api_key` válida. Además `ADMIN_SECRET` vale `dev-admin-secret` por defecto (`:32`, también reproducido) y la clave se devuelve a Stripe en la respuesta (`:288`) pero nunca se envía al comprador.
3. **El Command Center no tiene autenticación.** `templates/operator-command-center/app.py:233` devuelve los leads con email y teléfono, y `:363` permite pasar un deal a GANADO con cualquier valor. Reproducido: `PATCH /api/deals/10` con `deal_value_usd: 99999` devuelve `200` y arma el evento `Purchase`. Con `DRY_RUN=false`, cualquiera que llegue al puerto puede inyectar compras falsas en el pixel y torcer la optimización de Meta.
4. **El Juez ignora la moneda de la cuenta.** `skills/meta-judge/scripts/judge.py:204` fija `"currency": "USD"` y los umbrales (`:809-813`) están en dólares. Reproducción offline: una cuenta en pesos con un anuncio de gasto 4.000, 8 compras e ingresos 15.200 (retorno 3,8) recibe `APAGAR`. En cualquier cuenta que no facture en dólares el consejo es incorrecto.
5. **El Juez recomienda escalar con dos compras.** Mismo archivo; reproducido: un anuncio con 35 de gasto y 2 compras recibe `ESCALAR`. Es la regla del curso de origen, pero con esa muestra es azar.
6. **El modo `--live` del Juez tiene tres problemas de lectura.** Sin paginación (`judge.py:135` y `:157`, `limit=200` y no sigue `paging.next`); usa `clicks` (todos los clics) en vez de clics en el enlace (`:124`), lo que infla el CTR frente al umbral; y no fija ventana de atribución. [V por lectura; no ejecutado en vivo por falta de token.]
7. **El Juez y los dos envíos CAPI apuntan a `v21.0`** (`judge.py:139`, `server.mjs:193`, `app.py:108`). Según el registro de cambios de Meta, Marketing API v21.0 dejó de estar disponible en septiembre de 2025 y Graph API v21.0 se retira en enero de 2027 [W]. Es probable que `--live` falle hoy; no lo pude comprobar.
8. **La memoria del Juez se duplica en cada corrida.** `judge.py:485-510` agrega sin deduplicar. Reproducido con un archivo de memoria temporal: tres corridas el mismo día dejan cada anuncio tres veces. Además nadie más lee ese archivo: está desconectado de la tabla `learnings` de Build 08.
9. **Una extracción fallida de precio sube el puntaje del nicho.** `skills/opportunity-machine/scripts/niche_score.py:303-308`. Reproducido con nichos sintéticos idénticos: con 8 landings donde no se extrajo precio ni garantía, total 68,6; con las mismas 8 landings y precio y garantía extraídos, 58,6. No encontrar el dato vale 10 puntos, y esa landing cuenta como cobertura para la confianza igual que una extracción exitosa.
10. **El componente de dolor cuenta filas, no dolor.** `niche_score.py:265-269` y el gate en `:446`. Reproducido: 10 títulos de spam dan 15/15, y un solo título cualquiera cumple el gate.
11. **El scorecard nunca falla un embudo con cero conversiones.** `validation_scorecard.py:313` y `:340-343`. Reproducido: 0 depósitos sobre 2.000 visitas a la landing con USD 250 gastados devuelve `SEGUIR_MIDIENDO`, sin ningún criterio de muerte disparado.
12. **`CONSTRUIR` se decide con tres ventas y una estimación puntual.** `validation_scorecard.py:420-431`. Reproducido: 3 preventas con USD 90 de gasto devuelven `CONSTRUIR`. El aparato bayesiano se aplica a las tasas, pero el gate económico, que es el que decide, no tiene intervalo.
13. **La caída a plantilla es silenciosa.** `offer_forge.py:1665`. En mi corrida con IA para un curso, la generación devolvió "sin candidatas" y la etapa terminó en `ok` con la plantilla offline. Llamando al mismo prompt directamente, la IA respondió bien. Falló 1 de 2 intentos; no determiné la causa.
14. **`--provider none` no es del todo offline ni aislable.** La etapa `funnel` intenta red aun en modo offline (con las fixtures falla por DNS y sigue). Y las etapas `pain` y `spy` escriben en `ad-spy-data/` y `pain-radar-data/` del repo sin respetar `--data-dir` (`machine.py:70-71`); por eso no las ejecuté.
15. **El quiz pierde leads.** Sin `COMMAND_CENTER_URL` no se guarda nada en disco y los errores de reenvío se tragan (`server.mjs:204-212`). La IP del cliente sale de `req.socket.remoteAddress` (`:283`), que detrás de un proxy es la IP del proxy. La página de resultado le muestra al visitante el JSON de CAPI y el "valor del lead": es una demo, no una página de producción.

### 3.3 Deuda estructural

- **Tamaño**: `offer_forge.py` tiene 1.979 líneas y mezcla contexto, prompts, verificación, juez, plantillas, quiz y reporte HTML. `funnel_spy.py`, 1.567.
- **Duplicación entre builds**: la invocación de IA está escrita cinco veces (`ai.py`, `ai_runtime.py`, `judge.py`, `teardown_video.py`, `objection_miner.py`) con reglas de seguridad distintas; solo Build 08 restringe herramientas. El render HTML se repite en cada script.
- **Cuatro almacenes sin puente**: `intel.db`, la base del Command Center, la de licencias y la memoria JSONL. El Juez puede empujar al Command Center, pero el scorecard no lee de ninguno.
- **Acoplamientos frágiles a Meta**: `spy_meta.py` depende de respuestas internas de la Biblioteca de Anuncios (claves como `ad_archive_id` y `snapshot`); un cambio de Meta lo rompe sin aviso. La versión de API está escrita a mano en tres archivos.
- **Calidad de dato en real**: los 73 anuncios guardados tienen `data_quality = missing`, así que ese cuarto de la confianza nunca suma.
- **Plantilla con API obsoleta**: `@app.on_event("startup")` en el Command Center.
- **Limpieza de tests**: `test_command_center.py` deja `.tmp_test_cc/test_cc.db` en Windows porque su borrado final falla en silencio (lo eliminé después de correrlo).

---

## 4. Evaluación de negocio

### 4.1 ¿El score distingue un nicho bueno de uno malo?

No de forma confiable. Evidencia:

- **Premia la saturación** [V]. Un mercado sintético con 40 anunciantes escalando da 79 y `ATACAR`; uno con 3 anunciantes, dolores reales y ofertas claras da 29,5 y `DESCARTAR`. La demanda satura en 8 anunciantes y no hay ningún componente que mida si el mercado ya está tomado. Es "hay actividad", no "hay hueco".
- **Mide otros mercados** [V]. El nicho real de flotas estaba definido para un país chico de la región, pero todos los anuncios ingestados son de país `ALL` o `US`. La demanda dio 30/30 con anunciantes que no compiten ahí, e incluye "adyacentes" como un taller que anuncia revisión de frenos a particulares.
- **El dolor real era ruido** [V]. Los 27 "dolores" son títulos de foros: códigos de error de un auto particular, una serie de unos ocho posts sobre reparación de excavadoras, boletines y autopromoción de software, varios duplicados. Resultado: dolor 15/15 y gate cumplido.
- **Hueco de oferta invertido** [V]: ver defecto 9. En el nicho real, 4 de 5 landings quedaron "sin precio visible"; son en su mayoría páginas de demo o contacto, lo normal en B2B, no una oportunidad.
- **Rango útil estrecho** [V]: con los mismos datos el nicho real pasó de `ATACAR` a `INVESTIGAR` al agregarse una regla de confianza. Hoy los dos nichos reales están en `INVESTIGAR`. Un veredicto que casi siempre dice "investigar" no decide.

Conclusión: el filtro de relevancia agrega valor; el número total es, por ahora, teatro bien documentado. Los autores lo declaran "v0 sin calibrar", lo cual es honesto, pero no hay ningún resultado real contra el cual calibrarlo.

### 4.2 ¿La oferta y el kit son vendibles?

- **Los hooks sirven como punto de partida** [V]: "El vehículo ya salió del taller. Ahora falta encontrar la boleta." es específico y utilizable.
- **La "evidencia verificada" no respalda la oferta** [V]. La verificación es que la cita exista textualmente, no que tenga que ver. La oferta ganadora real (historial de órdenes de taller) quedó respaldada por un título en inglés sobre flotas mixtas de taxi y logística. El propio juez de IA le puso evidencia 3/10 y escribió que las citas "no hablan de boletas en papel". Igual quedó `evidence_ok`, "voz de cliente" y publicable.
- **El juez casi no discrimina** [V]: seis candidatas con 62, 60, 60, 60, 60 y 54.
- **Los precios son inventados** [V]: 49 al mes, 99 al mes más alta, 3 por orden, 990 al año, sin relación con el precio real del producto. Además, de las 9 ofertas observadas entre los dos nichos solo 4 traían precio: no hay base de precios de mercado sobre la cual apoyarse.
- **Para un infoproducto, sin IA el kit sale mal** [V]. Brief: curso grabado de yoga, pago único de 47. Resultado: `billing: monthly`, modelo "suscripcion", garantía "tras completar la configuración inicial", hook "Del proceso a mano al panel", CTA "Ver la demo y reservar una llamada", y un quiz que pregunta cuántas horas al mes se podrían automatizar.
- **Con IA, el prompt sí se adapta** [V]: pago único, bump de 12, garantía incondicional de 14 días, bonos de plantillas. El generador sirve con ajustes; la plantilla, el quiz y los valores por defecto no.
- En ningún caso el kit incluye un creativo, una página o un checkout: es texto.

### 4.3 ¿El plan de validación es pagable y decide bien para un infoproducto?

Pagable sí (tope USD 100-300, 5.000 impresiones, 100 clics). Decidir bien, no:

- **Exige quiz** [V]. Un infoproducto con checkout directo, 40 ventas, CPA 7,5 y LTV/CPA 6,3 queda en `SEGUIR_MIDIENDO` porque el gate del quiz no tiene datos. El embudo dominante de ticket bajo no se puede evaluar.
- **Mata al que rinde** [V]. Ticket 47, CPA 25, retorno 1,88 sobre la primera compra: `MATAR`, por exigir LTV/CPA de 3 y 5 % de conversión sobre visitas. [I] En ticket bajo lo habitual es apuntar a recuperar el gasto en la primera venta y ganar con bump, upsell y lista; una página fría que convierte 1-3 % es normal.
- **Tres ventas no son una decisión** (defecto 12) y **cero ventas tampoco** (defecto 11).
- **Supuestos sin respaldo**: CPC de USD 0,50 y "60 % de los clics inicia el quiz" (`validation_scorecard.py:239` y `:248`).
- [I] Según la ayuda de Meta, tal como la citan fuentes de terceros, un conjunto de anuncios sale de aprendizaje con unos 50 resultados por semana. Un test de USD 100-300 en 48 horas optimizado a compra no llega: lo que se mide es entrega inestable. Sirve para descartar un creativo que nadie mira, no para aprobar una oferta.

### 4.4 Economía supuesta frente a un infoproducto típico

| Supuesto en `machine.config.json` | Forma de negocio que describe | Infoproducto típico [I] |
|---|---|---|
| Precio 49, facturación mensual, LTV de 6 meses | Suscripción de software | Pago único; el LTV viene de bump, upsell y recompra |
| Tasa de cierre 0,2 y valor del lead = LTV x cierre | Venta con llamada | Compra directa; solo ticket alto usa llamada |
| Costo por hora para calcular "ahorro" | Argumento de productividad B2B | Promesa de transformación o habilidad |
| CPA máximo = LTV x margen / 3 | Recupero largo, retención alta | Recupero en la primera compra o en días |
| Sin reembolsos, comisiones ni impuestos | — | Reembolsos, comisión de plataforma e impuestos se comen buena parte del margen |

El Juez es la excepción: su lógica por compras y su CPA por defecto vienen de un negocio de infoproducto y encajan mejor, una vez arreglada la moneda.

### 4.5 Lo caro del negocio que sigue sin tocar

[I] En infoproductos el costo y el riesgo están en: producir creativos que funcionen semana tras semana, el gasto publicitario mismo, mantener la cuenta publicitaria viva, la conversión de la página y el checkout, y los reembolsos y el soporte. El repo abarata la investigación previa, que es la parte más barata y la que una persona con criterio resuelve en una tarde. No toca ninguna de las otras.

---

## 5. Qué falta para cerrar el bucle, por impacto

| # | Qué | Por qué en ese orden | Esfuerzo aprox. | Dependencias | Riesgo de automatizarlo |
|---|---|---|---|---|---|
| 1 | Un ciclo real hecho a mano: un producto, una página, un checkout, tres a cinco anuncios, USD 300-1.000 | Sin un resultado real no se puede calibrar nada de lo ya construido | 1-2 semanas de trabajo humano, casi sin código | Cuenta publicitaria y negocio verificados, dominio, pixel, pasarela, producto mínimo | Bajo: es manual |
| 2 | Venta medida: pasarela → evento `Purchase` con valor y moneda reales, deduplicado, y reembolsos descontados | Sin compra medida, ni Meta optimiza ni el scorecard decide | 3-5 días (menos si la plataforma de venta ya integra CAPI) | Pasarela o plataforma de infoproductos, token CAPI, consentimiento | Doble conteo; datos personales; evento falso si el webhook no valida firma |
| 3 | Lectura automática de métricas hacia el Juez y el scorecard, con agenda diaria | Convierte dos herramientas de carga manual en un tablero que se actualiza solo; solo lectura, riesgo mínimo | 3-5 días, incluidos moneda, paginación, versión de API y clics en enlace | Token de sistema con permiso de lectura | Bajo; límites de tasa |
| 4 | Scorecard para infoproducto: embudo con checkout directo, retorno sobre primera compra, reembolsos y comisiones, muerte por cero ventas | Hoy da la decisión equivocada (4.3) | 2-3 días | Punto 2 | Ninguno operativo; el riesgo es seguir decidiendo con tres ventas |
| 5 | Lanzar y gestionar campañas con aprobación humana | Es el paso que convierte consejo en acción | 1-2 semanas con barandas | Permiso de gestión de anuncios o el servidor MCP oficial de Meta, que según su documentación crea y edita campañas, conjuntos y anuncios [W] | Alto: gasto sin control, suspensión de cuenta, rechazos. Exige anuncios creados en pausa, tope diario fijo, lista blanca de cuenta, registro e interruptor |
| 6 | Producción de creativos | Es el cuello de botella real del canal | 1-3 semanas más trabajo humano continuo | Material real grabado, herramientas de edición o generación, revisión de políticas | Medio-alto: testimonios o resultados fabricados violan políticas y ley |
| 7 | Entrega y seguimiento: acceso, bienvenida, carrito abandonado, upsell | Parte importante del margen en ticket bajo | 2-4 días si se usa una plataforma; es configuración | Plataforma de cursos o de email, consentimiento | Bajo-medio: spam, bajas |
| 8 | Soporte y reembolsos con retorno a la medición | Cierra la economía real | 2-3 días | Puntos 2 y 7 | Bajo; no automatizar la negativa de un reembolso |
| 9 | Unificar el aprendizaje: una sola memoria, por nicho y entre nichos | Solo vale cuando haya resultados que recordar | 2 días | Puntos 1 a 4 | Bajo; aprender reglas falsas de muestras chicas |

Sobre el punto 5 [W]: gestionar la cuenta propia por API requiere el permiso de gestión de anuncios y acceso estándar; el nivel superior exige revisión de la app. No pude confirmar en la documentación oficial si el servidor MCP de Meta pausa o cambia presupuestos, ni si crea los anuncios en pausa.

---

## 6. Qué no construir y qué sobra

**No construir ahora:**
- Más componentes o reglas del score. Sin resultados no se puede calibrar; cada regla nueva es otra opinión.
- Un cliente propio de la API de campañas, si el servidor oficial de Meta cubre el caso. Primero probarlo a mano.
- Asignador de portafolio, simulador de precios, runner nocturno, detector de fatiga, más espionaje. Están en la lista "Después" y todos presuponen datos que no existen.
- Generador de landings propio. Una plataforma de checkout resuelve página, cobro, entrega y reembolso en una tarde.

**Sobra o conviene simplificar:**
- El gate de evidencia por coincidencia textual: da una garantía que no existe. O se exige relevancia (el juez ya la evalúa: usar su criterio como gate) o se rebaja la etiqueta a "cita existente".
- El subcomponente "sin precio" del hueco de oferta y el conteo bruto de dolores.
- El juez de ofertas con cinco criterios que devuelve 60 a casi todas.
- La maquinaria bayesiana del scorecard sobre tasas, mientras la decisión final se toma con tres ventas.
- Las cinco invocaciones de IA: dejar una.
- Para un negocio de infoproductos, `templates/remote-mcp-starter/` y el flujo de CRM por etapas del Command Center son de otro negocio.

---

## 7. Dónde tiene que quedar una persona

- **Aprobar gasto y cambios de presupuesto.** Un error de regla o de moneda (defecto 4) gasta plata real en horas.
- **Aprobar cada creativo y cada promesa antes de publicar.** Las políticas de Meta restringen resultados poco realistas y afirmaciones sobre atributos personales, y sus ejemplos incluyen promesas de ingresos concretos [W]. El linter es léxico. La cuenta publicitaria es el activo más difícil de reponer.
- **Decidir el producto y el precio.** El sistema no sabe qué puede entregar bien el equipo, y sus precios son inventados (4.2).
- **Prueba social, testimonios y urgencia.** Solo una persona puede certificar que son reales. Bien resuelto en el diseño actual: la urgencia solo la declara el operador.
- **Reembolsos, quejas y contracargos.** Hay obligaciones de consumo y reputación en juego.
- **Matar o seguir con muestras chicas.** Con menos de unas decenas de ventas el número no decide; decide el criterio.
- **Scraping.** La recolección automatizada va contra los términos de Meta (el repo lo documenta como riesgo asumido). Alguien tiene que decidir cuánto y desde qué cuenta o IP.

---

## 8. Notas

| Dimensión | Nota | Justificación |
|---|---|---|
| Solidez técnica | 6 | Build 08 está bien testeado y es reanudable; las plantillas tienen una caída trivial y nada corrió con datos reales de campaña. |
| Seguridad | 5 | Defensa de red y aislamiento de texto no confiable por encima de la media; webhook sin firma, secreto por defecto y CRM con datos personales sin autenticación. |
| Encaje con infoproductos | 3 | Supuestos, plantillas, quiz y gates son de SaaS B2B; solo el Juez y el prompt con IA se adaptan. |
| Valor de negocio de las salidas | 4 | Filtro de relevancia y hooks útiles; el score no discrimina, la evidencia no respalda y los precios son inventados. |
| Cobertura del bucle | 2 | Cubre investigación y borrador de oferta; nada de producir, publicar, cobrar, entregar ni medir solo. |
| Mantenibilidad | 5 | Módulos razonables y tests como scripts simples; un archivo de 2.000 líneas, IA duplicada cinco veces, cuatro almacenes sin puente. |

---

## 9. Lo que no pude verificar

- **Nada contra una cuenta real de Meta**: ni el modo `--live` del Juez, ni un envío CAPI real, ni si `v21.0` todavía responde. No tenía token ni correspondía usarlo.
- **Scraping en vivo** (`spy_meta.py`, `radar.py`, `objection_miner.py`): no los ejecuté porque escriben dentro del repo. Me basé en sus tests y en los datos que dejaron las corridas reales.
- **La robustez real de la defensa contra SSRF y rebinding**: leí el código y pasaron sus tests; no hice pruebas de ataque propias.
- **Por qué falló una de las dos generaciones con IA** (defecto 13).
- **Si la extracción de precio de una landing real es errónea**: vi un valor de 500 en euros para un anunciante cuyo anuncio habla de un precio mensual mucho menor; no lo contrasté con la captura.
- **Si el servidor MCP oficial de Meta pausa, cambia presupuestos o crea en pausa**: la página general solo dice "crear y editar".
- **Umbrales de acceso a la API de marketing**: las páginas oficiales dan cifras distintas entre sí; hay que mirarlas en el panel de la app.
- **Las cifras de "infoproducto típico"** (conversión, reembolsos, retorno de primera compra) son conocimiento general de la industria, no datos medidos aquí.
- **Los reportes HTML de `reportes/`**: los ubiqué pero no los revisé uno por uno; evalué los JSON y la base que los originan.
- **Riesgo de privacidad pendiente**: la nota privada de contexto de negocio en `notas/` está sin seguimiento y **no** figura en `.gitignore`; un `git add notas/` la subiría. No la toqué.

Fuentes externas consultadas hoy (búsquedas genéricas):
- Servidor MCP de anuncios de Meta: https://developers.facebook.com/documentation/ads-commerce/ads-ai-connectors/ads-mcp-server/ads-mcp-server-overview
- Autorización y niveles de acceso de Marketing API: https://developers.facebook.com/docs/marketing-api/get-started/authorization
- Registro de cambios de la versión 21.0: https://developers.facebook.com/documentation/ads-commerce/marketing-api/marketing-api-changelog/version21.0
- Política de resultados poco realistas: https://transparency.meta.com/policies/ad-standards/deceptive-content/unrealistic-outcomes
- Política de atributos personales: https://transparency.meta.com/policies/ad-standards/objectionable-content/personal-attributes
