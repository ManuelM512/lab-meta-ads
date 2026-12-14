# Metas: bucle completo de infoproductos en Meta Ads

Fecha: 2026-12-14. Estado: borrador v1, previo a la investigación por meta. Punto de partida: `notas/evaluacion-bucle-infoproductos-2026-12-14.md` (de 19 etapas del ciclo, 0 automatizadas).

## Objetivo

Que el repo sea la infraestructura de un ciclo entero: detectar un infoproducto que ya se vende, trasladarlo a otro mercado u otra industria, crear el producto, generar lo necesario para validarlo con pauta, auditar las campañas y mostrar en un tablero qué pasa para que una persona decida. Todas las piezas tienen que existir antes de la primera prueba real, para probar el recorrido completo de una vez.

## Decisiones del dueño (2026-12-14)

| Tema | Decisión |
|---|---|
| Producto v1 | Guía + plantillas (PDF, planillas, plantillas listas). Generado con IA y revisado por una persona antes de vender. |
| Traslados a buscar | EE.UU. en inglés → Latinoamérica en español; Brasil → hispanohablantes; misma región, otra industria. |
| Alcance en Meta Ads | Leer y recomendar. Los anuncios los sube una persona con el kit; la máquina lee métricas, audita y muestra decisiones. No crea ni modifica campañas. |
| Orquestación | El modelo principal orquesta y aprueba; Opus diseña los planes; Sonnet y Haiku ejecutan. |
| Estimar ventas de competidores | Deseable, no prioritario al principio. |

Sin respuesta todavía: qué cuentas existen hoy (cuenta publicitaria, token de la API, plataforma de venta, dominio). Se asume que ninguna está lista y se diseña con un paso de alta guiado.

## Decisiones del orquestador (corregibles)

- "Recrear" es trasladar el modelo (formato, promesa, estructura de oferta), no el contenido. La máquina ve solo lo público y escribe contenido original; no copia ni traduce material pago ajeno.
- Cobro y entrega en una plataforma existente, no en un checkout propio.
- Una persona aprueba el producto, cada anuncio y cada promesa antes de publicar o gastar.
- El camino de software B2B queda como modo secundario, sin más inversión.
- Primera versión sin nichos de salud, ingresos prometidos ni finanzas reguladas.
- Camino de construcción: ampliar `skills/opportunity-machine` y `intel.db` con un perfil de negocio "infoproducto" y etapas nuevas, en vez de un pipeline paralelo desde cero. Lo que ya funciona (captura de anuncios y landings, filtro de relevancia, verificación de citas, linter, runner reanudable) se conserva.

## Metas

Cada meta tiene un criterio de "hecho" comprobable sin cuenta real, y otro con cuenta real.

| # | Meta | Qué tiene que poder hacer | Hecho cuando (sin cuenta real) | Hoy |
|---|---|---|---|---|
| M0 | Cimientos de infoproducto | Perfil de negocio con pago único, ticket bajo y compra directa; corregir lo que hoy decide mal (score que premia saturación y extracción fallida, scorecard que exige quiz y mata al que rinde, Juez con moneda fija y API vieja) | Los casos de la evaluación dan la decisión correcta en tests | Supuestos de suscripción B2B |
| M1 | Detectar | Encontrar en el mercado de origen infoproductos que se venden con pauta: reconocer que es un infoproducto, y extraer formato, promesa, precio, garantía, bump, temario público | Sobre capturas reales guardadas, lista de productos con su ficha y evidencia citada | Detecta anunciantes de un nicho, no productos |
| M2 | Estimar desempeño ajeno | Señales indirectas de qué tan bien vende un producto (permanencia, variantes, alcance UE, rankings públicos) con su margen de error declarado | Cada producto trae una estimación con rango y fuente, o "sin dato" | Longevidad y variantes, sin estimación |
| M3 | Trasladar | Para un producto detectado, proponer traslados (región o industria), comprobar si ya existe en el destino, adaptar precio y promesa, y ordenar las oportunidades | Ranking de traslados con hueco verificado en el destino | No existe |
| M4 | Crear el producto | Generar la guía y las plantillas originales: temario, contenido, archivos exportados, control de originalidad contra la fuente y aprobación humana | Producto exportado y un informe de control que una persona firma | No existe |
| M5 | Oferta y activos de venta | Oferta de ticket bajo (precio local, bump, garantía), página de venta, textos y piezas de anuncio listas para subir, todo pasado por el linter | Kit completo con archivos de imagen y página, publicable según el linter | Oferta y hooks en texto; sin imágenes ni página |
| M6 | Cobro, entrega y medición | Vender y entregar en una plataforma; registrar cada venta, bump y reembolso en la base propia; evento de compra con valor real hacia Meta | Ventas simuladas por webhook quedan en la base con reembolsos descontados | No existe (el quiz mide leads B2B) |
| M7 | Validar | Plan de test para un infoproducto con criterios de muerte previos, guía de subida manual, y decisión por retorno real | El scorecard decide bien los casos tipo de infoproducto | Scorecard B2B |
| M8 | Auditar campañas | Leer la cuenta publicitaria a diario, cruzar con ventas y reembolsos, y recomendar apagar, iterar o escalar por anuncio | Auditoría sobre datos de ejemplo en moneda no dólar, sin duplicar memoria | Juez de solo lectura, nunca corrido en real |
| M9 | Tablero y decisiones | Una pantalla: productos por etapa, campañas, economía real, decisiones pendientes y registro de lo decidido; lo aprendido alimenta la próxima detección | Tablero levantado sobre datos simulados de un ciclo completo | Command Center orientado a CRM B2B |
| M10 | Prueba de punta a punta | Recorrer M1 a M9 de corrido | Ciclo completo simulado sin intervención salvo las aprobaciones | Nunca se cerró una vuelta |

Orden previsto: M0 → M1 → M3 → M4 → M5 → M6 → M7 → M8 → M9 → M10, con M2 al final. M6 a M9 dependen de cuentas reales para la prueba definitiva, no para construirse.

## Investigación por meta

Carpeta `notas/investigacion-bucle/`. Un informe por tema, con fuentes:

| Archivo | Tema | Metas |
|---|---|---|
| `01-detectar-productos.md` | Cómo se encuentran infoproductos ganadores y cómo se estima lo que venden | M1, M2 |
| `02-trasladar-mercados.md` | Traslado entre regiones e industrias: qué se transfiere, precios, localización | M3 |
| `03-crear-guias-plantillas.md` | Producir guías y plantillas de ticket bajo con IA: estructura, calidad, límites legales | M4 |
| `04-oferta-y-creativos.md` | Embudo de ticket bajo, página de venta, piezas de anuncio y políticas | M5 |
| `05-plataformas-cobro.md` | Plataformas para cobrar y entregar desde Uruguay y Latam, y su medición | M6 |
| `06-test-y-auditoria-meta.md` | Cómo se testea y audita un infoproducto en Meta hoy; lectura por API | M0, M7, M8 |
| `07-tablero-y-economia.md` | Indicadores, economía real y rutina de decisiones | M9 |

Después de la investigación: síntesis de qué construir por meta, planes de Opus, ejecución con Sonnet y Haiku.

## Estado al cierre de la construcción (2026-12-14)

- Los 36 paquetes de `notas/planes-bucle/` están ejecutados, más seis rondas de integración. Perfil nuevo: `python machine.py run --profile infoproducto` (13 etapas; ver `skills/opportunity-machine/SKILL.md`, sección "Perfil infoproducto").
- Aceptación: `python run_all_info_tests.py` (42 tests, 42 OK) y `python cycle_sim.py --report --out DIR` (ciclo simulado profundo, sin red ni IA; 8 de 9 metas `ok`, estimar queda `pendiente` por falta de señales en los datos de ejemplo).
- Resultado fijado del ciclo simulado: 3.710,00 MXN gastados, 11 pedidos netos, 337,27 MXN por compra frente a un equilibrio de 249,45, recomendación `REVISAR_CHECKOUT`, 4 recomendaciones del auditor.
- **Nada está probado contra el mundo real**: ninguna cuenta de Meta, Hotmart ni Gumroad; nombres de campos de webhooks, versión de la API y eventos de Meta, umbrales y plazos legales siguen sin confirmar. La lista de lo que el dueño debe cerrar antes de gastar es la sección 6 de `planes-bucle/00-plan-maestro.md`.
- Lección de método: varios defectos (tipo de cambio invertido, dos cuentas del mismo número, temario del competidor copiado sin IA) pasaban todos los tests y solo aparecieron al abrir las salidas generadas. Verificar mirando el HTML y la base, no solo el exit code.
- Sin IA (`--provider none`) el producto es un esqueleto de plantilla, no un producto vendible.
