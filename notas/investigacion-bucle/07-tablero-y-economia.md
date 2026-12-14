# 07 - Tablero y economía del infoproducto de ticket bajo con pauta

Fecha del informe: 2026-12-14. Meta: M9 (tablero y decisiones), con insumos para M6, M7 y M8.
Advertencia de método: casi todo lo que hay en la web sobre este tema es contenido de proveedores de herramientas o de gente que vende cursos. Casi no encontré cuentas auditadas. Donde dice `[demostrado]` es porque el dato viene de una norma o documentación oficial, no de un caso de éxito.

## 1. Lo que hay que saber

1. **El embudo de ticket bajo se diseña para cubrir el gasto con el frente (precio + bump + upsell) y ganar con lo que viene después.** Referencias de proveedores: ROAS de 1,5 a 2x aceptable si el embudo busca equilibrio en el frente y ganancia atrás; precio de entrada USD 7 a 27; el bump y el upsell llevan el ingreso por cliente de USD 7-17 a unos USD 40-80. `[consenso]`, pero todas son cifras autodeclaradas (systeme.io, SegMetrics, ver Fuentes).
2. **Tasas de aceptación típicas de bump y upsell.** Bump 15-35% de compradores (rangos altos 40-50%), upsell 10-25% (altos 30-40%). Objetivos de plantilla: bump >30%, upsell >15%. Un caso reporta ticket promedio de USD 55 sobre una oferta de USD 27. `[consenso]` entre proveedores; ningún caso con gasto publicitario y tasas juntas. Una tasa de bump muy alta con ticket bajo se interpreta como precio subvaluado (SegMetrics, `[opinión]`).
3. **Lo que reporta Meta nunca coincide con lo cobrado.** Meta atribuye solo compras que le llegan y puede acreditar dentro de la ventana (por defecto 7 días clic y 1 día vista, según las fuentes citadas; hay un foro que dice 28 y no pude verificarlo en la ayuda oficial). Brechas de 15-40% sobre la tienda se consideran esperables y 40-80% sospechosas: heurística de un proveedor, no estándar de Meta. `[consenso]`.
4. **Las reglas para apagar anuncios se miden en múltiplos del costo por compra objetivo, no en días.** Lo más repetido: apagar con cero compras al gastar 3x el costo objetivo; 2x es motivo para mirar, no veredicto; no decidir antes del día 5; CPA 50% o más arriba del objetivo después del día 10 sin tendencia a la baja, apagar; CPA 10-30% arriba es zona gris (Coinis, 2026-03-16, y varias más). Son reglas de práctica, no de Meta. `[consenso]`.
5. **El riesgo de contracargos se mide por cantidad de casos sobre transacciones, así que el ticket bajo penaliza.** Visa VAMP: (alertas de fraude TC40 + disputas TC15) / transacciones liquidadas sin tarjeta presente, mensual. Comerciante "excesivo" desde 2026-04-01: 1,5% con mínimo de 1.500 casos al mes en EE.UU., Canadá, Europa, Asia-Pacífico y también Latinoamérica según una fuente (Dodo Payments). Nivel adquirente: 0,5% (por encima de lo normal) y 0,7% (excesivo). Mastercard ECM: 100-299 contracargos y 1,5-2,99% (Square, Paystack, vía buscador). `[demostrado]` en lo normativo, pero la fuente de VAMP es un proveedor de pagos; Visa y Stripe oficiales no los pude abrir.
6. **Las plataformas de venta tienen techos propios, más bajos.** Hotmart: tasa máxima de contracargos 0,9% por región (resumen de buscador de su ayuda; la página no cargó). ClickBank: tarifa de contracargo de USD 22 por debajo de 1,0% y riesgo de cierre por encima de 1% sin mejora. Kiwify: reembolso a 7 días obligatorio por ley brasileña. `[demostrado]` (documentación de cada plataforma, leída solo por resumen).
7. **Con muestras chicas, los métodos de la práctica son umbrales de gasto y de conversiones, no pruebas estadísticas.** Piso de unas 50 conversiones por conjunto por semana para salir del aprendizaje (cifra de Meta citada por terceros). Alternativa para pocas ventas: probabilidad bayesiana con a priori débil (Beta). `[consenso]` para los umbrales; `[opinión]` mía para la propuesta bayesiana, apoyada en literatura general (arXiv 2003.02769).
8. **No encontré cifras confiables de reembolso típico ni de margen que venga de la lista de correo.** Ver sección 6.

## 2. Cómo lo hacen en la práctica

Procedimiento reconstruido a partir de las fuentes, con números donde existen.

1. **Economía por producto antes de gastar.** Ingreso medio por comprador (AOV) = precio + (tasa bump x precio bump) + (tasa upsell x precio upsell). Costo máximo por compra (equilibrio) = AOV - comisión de plataforma - procesador - impuestos - reembolsos esperados. Retorno de equilibrio sobre el gasto = 1 / (margen de contribución por unidad de ingreso). La única fórmula de equilibrio que encontré explícita: precio - costo - comisiones = lo máximo que se puede pagar por cliente (resultado de buscador, vendedor). Ejemplo de comisión: Hotmart 9,9% con tarifa fija por venta (la fija es dudosa: USD 0,50, 1,00 o 0,10 según fuente, CartMango 2026-12-01); Gumroad 10% más procesador aparte. Una venta de USD 20 deja USD 3,38 menos en Gumroad y USD 2,98 menos en Hotmart (CartMango).
2. **Se fija un costo por compra objetivo** (de equilibrio o algo por debajo) y los presupuestos salen de él: cada conjunto con presupuesto diario de 2-3x el costo objetivo como mínimo; algunos guías piden 5x (Coinis).
3. **Prueba por anuncio**: se deja gastar hasta 1,5-3x el costo objetivo; si hay cero compras y el seguimiento está sano, se apaga. Con 1-2 compras: semáforo amarillo, gastar otro 1x. Prueba de 48-72 h o USD 50-100 por creativo antes de decidir ciertas cosas (topgrowthmarketing, groas; son resúmenes, `[opinión]`).
4. **Revisión diaria** de gasto, compras, costo por compra, frecuencia, CTR. **Decisión cada 2-3 días** sobre ventana móvil de 3-5 días (Coinis).
5. **Escalar** si el costo por compra está en objetivo o mejor 3-5 días seguidos, el conjunto salió de aprendizaje y la frecuencia es menor a 2: subas de 20-30% (Coinis).
6. **Conciliación semanal** con cuatro números: pedidos en la plataforma de venta, compras que Meta recibió, pedidos de tráfico de Meta, compras que Meta acreditó. Esperar 7 días tras cerrar el período para que entren las compras tardías; elegir una sola ventana de atribución y escribirla en el informe (Attribuly, WeltPixel).
7. **Vigilancia de reembolsos y contracargos** mensual, contra los techos de la plataforma elegida.
8. **Lo que muestran los tableros de atribución** (Triple Whale, Northbeam, Polar): primera pantalla con gasto, ingresos, ROAS combinado (MER), costo por adquisición combinado, porcentaje de clientes nuevos, CAC de clientes nuevos y beneficio neto o margen de contribución. Cuidado: Triple Whale define MER como gasto/ingresos (porcentaje) y Northbeam como ingresos/gasto (múltiplo). No pude ver pantallas reales; es lo que describen las páginas del proveedor y reseñas.

## 3. Qué se puede automatizar y qué no

| Paso | Programa solo | Programa prepara, persona decide | Solo persona |
|---|---|---|---|
| Calcular AOV, equilibrio, margen real | Sí. Necesita precios, comisiones, tasas, reembolsos en la base | | Cargar las comisiones reales de la plataforma elegida |
| Traer gasto y compras de Meta | Sí (lectura por API) | | |
| Traer ventas, bumps, reembolsos, contracargos de la plataforma | Sí si la plataforma da webhook o API | | |
| Conciliar Meta vs. cobrado (los cuatro números) | Sí | Alertar cuando la brecha pase el rango | Decidir si el seguimiento está roto |
| Regla de apagado (gasto 3x sin compras) | Calcular "alcanzó el umbral" | Recomendar apagar | Apagar en Meta (el software no toca campañas) |
| Escalar | | Recomendar subir 20-30% | Ejecutarlo |
| Matar o seguir un producto | | Sí, con evidencia | Decisión final |
| Registro de cada decisión y lección | Guardar el registro | | Escribir el porqué y la lección |
| Alertas de reembolso y contracargo | Sí | | Responder ante la plataforma |

## 4. Reglas y números para el software

Todos son valores por defecto editables, no verdades. Confiabilidad: A = norma o documentación, B = práctica repetida por varias fuentes, C = una fuente o heurística.

- Si gasto del anuncio >= 3x costo objetivo y compras = 0 y el seguimiento está sano, entonces recomendar apagar. (B; Coinis, bir.ch, otros). Cuando hay 1.5x-2x, solo marcar "mirar" (B).
- Si tiene 2 compras, entonces amarillo y recomendar gastar otro 1x costo objetivo antes de decidir. (C)
- Si pasaron menos de 5 días desde el lanzamiento, entonces no recomendar apagar salvo error de seguimiento o regla 3x. (B; Coinis)
- Si costo por compra > objetivo +50% desde el día 10 y sin tendencia a la baja, entonces recomendar apagar el conjunto. Si +10% a +30%, esperar 3 días más. (B)
- Si costo por compra <= objetivo 3-5 días seguidos, frecuencia < 2 y no está en "aprendizaje limitado", entonces recomendar escalar +20-30%. (B)
- Si frecuencia > 3 y CTR cayó >30% desde su pico, entonces recomendar rotar creativo, no apagar. (C)
- Si compras de Meta / pedidos reales > 1,40 (misma ventana), entonces alerta de seguimiento. Si entre 1,15 y 1,40, normal. (C; proveedor)
- Mostrar siempre dos números lado a lado: lo que dice Meta y lo cobrado neto de reembolsos. Decidir sobre lo cobrado. (B)
- Retorno del frente: ingreso del primer pedido (precio + bump + upsell) / gasto. Umbral por defecto de equilibrio calculado, no fijo; si el modelo lo permite 1,5-2x es la referencia citada para embudos de equilibrio en frente. (C)
- Alerta de tasa de bump: <15% revisar página de pago; >50% revisar si el precio es bajo (C).
- Alerta de reembolso: no hay umbral confiable por producto. Usar el que el dueño fije por producto, y guardar la garantía (7 días mínimo en Brasil por ley; ver abajo).
- Alerta de contracargos: calcular (disputas + alertas de fraude) / transacciones en el mes. Aviso a 0,5% (nivel "por encima de lo normal" para adquirente), alarma a 0,9% (techo de Hotmart), crítico a 1,0% (ClickBank) y 1,5% (VAMP excesivo, con mínimo de casos). (A para los techos; el aviso de 0,5% es mi elección.)
- Con ventas escasas (menos de ~30 compras por concepto), mostrar rango y no un solo número: ratio con intervalo (Beta con a priori débil) y la probabilidad de que supere el equilibrio; no mostrar "ganador" con menos de ~0,95 y mínimo de gasto. (C; propuesta mía.)
- Fecha: no decidir sobre días con ventas todavía dentro de la ventana de reembolso; marcar la cifra como "provisoria" hasta que pase la garantía.

Cartera de productos (poca evidencia, ver sección 6): propongo etapas Detectado, En prueba, Validado, Escalando, Abandonado, con criterio de salida de "En prueba" a Validado = retorno del frente sobre equilibrio con compras suficientes y reembolso dentro del límite, y a Abandonado = regla 3x sin compras repetida en N creativos. Los N y el presupuesto por producto los define el dueño; no encontré fuente.

## 5. Riesgos

- **Cierre de cuenta por contracargos**: el ticket bajo sube la tasa porque el umbral se mide por cantidad. Las disputas por "no reconozco la compra" son más comunes en digital sin envío (Dodo Payments, proveedor). Descriptor de cobro claro y garantía visible reducen disputas (`[opinión]`, Hotmart lo recomienda).
- **Medir sobre lo que dice Meta**: es el error más citado; un producto parece rentable y no lo es.
- **Apagar por azar**: apagar antes del día 5 o con menos de 2x el costo objetivo gastado. **Escalar por azar**: subir fuerte con 2-3 compras.
- **Atribución y seguimiento roto** hacen parecer fracaso un producto sano; revisar el seguimiento antes de matar.
- **Comisiones que cambian** (Hotmart cambió su tarifa fija en 2026 según una fuente): mantener la tabla editable y con fecha.
- **Cifras de reembolso y backend de gurús**: marketing, no datos.
- Mastercard reemplazará su programa ACM por GMAP desde 2027-04-01, umbrales sin publicar (Chargeflow).

## 6. Lo que no encontré o no pude confirmar

- Tasa de reembolso típica en infoproductos de ticket bajo: ninguna fuente con datos. Hay que medirla propia.
- Qué parte del margen viene de lista de correo y productos siguientes: solo un caso anecdótico (EUR 1,12 por suscriptor al mes, EUR 950 mensuales con ~847 suscriptores) y objetivos de plantilla (ingreso medio por lead > USD 3,50). Sin datos verificables.
- Páginas oficiales de Visa, Stripe, Hotmart y Meta (aprendizaje) no cargaron con la herramienta; los umbrales vienen de terceros y de resúmenes. Verificar antes de codificar.
- Tarifas de Kiwify y comisión fija actual de Hotmart.
- Ejemplos reales de tableros propios o planillas de quienes venden infoproductos; solo vi descripciones de herramientas de ecommerce.
- Cómo llevan la cartera de varios productos (presupuesto, etapas, abandono): no hay fuente buena.
- Qué registran de cada decisión y cómo lo reutilizan: sin fuentes; la base del repo (Cementerio con motivo y lección en el Command Center actual) ya cubre la idea.
- Cuántas ventas hacen falta para confiar: no hay cifra única; solo la regla de ~50 por semana y los umbrales de gasto.
- Estado de hoy del repo: `templates/operator-command-center/README.md` describe un tablero B2B (embudo del quiz, CRM, Cementerio, ROAS de caja real por anuncio). Sirve de base, pero no tiene ventas con bump, reembolsos, comisión ni etapas de producto.

## 7. Fuentes

- Coinis, "When to Kill a Meta Ad and When to Give It More Time", 2026-03-16, https://coinis.com/blog/when-to-kill-meta-ads-decision-framework. Umbrales concretos; es blog de agencia.
- Dodo Payments, "Visa VAMP Explained", 2026, https://dodopayments.com/blogs/visa-vamp-explained. Fórmula y umbrales VAMP; procesador, tercero.
- Búsqueda sobre Mastercard ECM: Square https://squareup.com/help/us/en/article/7580 y Paystack https://support.paystack.com/en/articles/2123714; Stripe https://docs.stripe.com/disputes/monitoring-programs (no leída entera). Chargeflow https://www.chargeflow.io/blog/chargeback-thresholds.md (vendedor de servicio).
- Hotmart ayuda https://help.hotmart.com/en/article/208294658/ (0,9%, solo por resumen); Kiwify https://help.kiwify.com/en/article/how-do-i-request-a-refund-for-my-purchase-10kw1k9/; ClickBank https://support.clickbank.com/en/articles/10535249. Oficiales de cada plataforma.
- CartMango, "Gumroad vs Hotmart", 2026-12-01, https://cartmango.com/gumroad-vs-hotmart/. Comisiones; comparador, internamente inconsistente.
- systeme.io (calculadora de ROI de embudo y guías) https://systeme.io/free-tools/funnel-roi-calculator/ y https://systeme.io/learn/tripwire-funnel/; SegMetrics playbooks https://segmetrics.io/wp-content/uploads/Playbook-Sales-Funnel-Order-Bump.pdf. Vendedores de herramientas, cifras autodeclaradas.
- Attribuly https://attribuly.com/blogs/shopify-order-reconciliation-checklist-meta-7d-click-1d-view/ y WeltPixel https://weltpixel.com/blogs/news/meta-ads-manager-shows-fewer-purchases-than-shopify-causes-and-the-fix. Conciliación; proveedores de seguimiento.
- Triple Whale https://www.triplewhale.com/blog/marketing-efficiency-ratio y Northbeam https://www.northbeam.io/blog/marketing-efficiency-ratio-mer-roas. Definiciones de MER que se contradicen.
- Bayesian A/B testing for business decisions, arXiv 2003.02769 https://arxiv.org/pdf/2003.02769. Académica; no es específica de anuncios.
- Resúmenes de reglas de pausa: bir.ch, groas.com, topgrowthmarketing.com, leadenforce.com (blogs de herramientas; consenso, no prueba).
