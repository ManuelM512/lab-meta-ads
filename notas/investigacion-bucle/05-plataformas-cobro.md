# 05 - Plataformas para cobrar y entregar desde Uruguay (y medir)

Fecha del informe: 2026-12-14. Tema: M6 (cobro, entrega y medición) para una guía más plantillas de ticket bajo, vendedor en Uruguay, compradores en Latinoamérica hispana (luego España y EE.UU.).

Aviso de método: varias páginas oficiales (Hotmart help, Gumroad help, developers.hotmart.com) se renderizan con JavaScript o bloquean el acceso automatizado, así que muchas cifras vienen de resúmenes de buscador o de terceros. Cada dato lleva su grado de certeza.

## 1. Lo que hay que saber

1. **Stripe no admite cuentas en Uruguay.** La página oficial de países de Stripe lista solo Brasil y México en Latinoamérica. [demostrado] (stripe.com/global, consultada 2026-12-14). Consecuencia: Stripe Managed Payments (el sucesor del merchant of record de Lemon Squeezy) tampoco sirve directo; su lista de países de vendedor es Canadá, EE.UU., 31 países europeos, Australia, Hong Kong, Japón y Singapur. [demostrado] (docs.stripe.com/payments/managed-payments/eligibility, vía resumen). Para usar Stripe habría que tener una entidad en un país soportado (por ejemplo una LLC en EE.UU.); eso es una decisión legal y fiscal, no de software.
2. **Lemon Squeezy desaparece.** Cerró altas el 2026-11-16 y deja de procesar pagos el 2027-03-31; la propia página oficial de países lo dice. [demostrado] (docs.lemonsqueezy.com, supported-countries). Aunque listaba Uruguay para retiro bancario, ya no es opción.
3. **Hotmart es la única plataforma con checkout hispano maduro con evidencia directa de medios locales.** 22 monedas, más de 40 medios de pago locales, checkout en 9 idiomas (ej. Efecty en Colombia). [demostrado] (hotmart.com/en/blog/how-international-sales-work-at-hotmart). Comisión oficial: 9,9 % + US$0,50 en comisiones mayores a US$5 [demostrado, help.hotmart.com/es/article/208298448, vía buscador]; otra página oficial da 9,9 % + US$0,10 para ofertas de US$15 o menos y otra 9,9 % + US$1 para Latam [contradicción entre páginas oficiales: hay que calcular con la calculadora de Hotmart antes de fijar precio]. Desde 2026-09-21 la tasa "Player" pasa a integrarse en la tasa fija por transacción.
4. **Gumroad es merchant of record desde 2025-01-01** (cobra y remite impuestos de venta/IVA en el mundo) y cobra 10 % + US$0,50 por venta directa, 30 % si el comprador llega por Discover. [demostrado] (gumroad.com/pricing). La búsqueda indica que la tabla de ayuda lista Uruguay con pago bancario en UYU y 2 % de comisión si se cobra por PayPal [consenso débil: 3 fuentes secundarias, no pude abrir la tabla oficial]. Es la opción de menor fricción, pero con la comisión más alta y checkout en inglés con pocos medios locales.
5. **Mercado Pago, PayPal y dLocal resuelven el cobro pero no la entrega ni el producto.** PayPal comercial en Uruguay: 5,40 % + fijo en ventas nacionales (grupo UY, tabla de PayPal con fecha de octubre 2026) [demostrado vía buscador; la tarifa para cobros internacionales no la confirmé]. Mercado Pago: no hallé tarifa oficial para Uruguay; las tarifas de Chile (3,19 % + IVA, fondos inmediatos) no se pueden extrapolar. Hay que armar entrega y webhooks a mano.
6. **Kiwify tiene la API de webhooks mejor documentada que hallé, pero su foco es Brasil.** Sus términos dicen que fuera de Brasil y EE.UU. opera Kiwify Ireland Limited. [demostrado] (kiwify.com/terms-of-use). No confirmé si acepta vendedores residentes en Uruguay ni sus tarifas internacionales (cifras de 8,99 % + R$2,49 son para Brasil, de terceros).
7. **La medición en checkout ajeno es el punto débil común.** Hotmart documenta envío de Purchase con value y currency (ISO 4217) y la opción de enviar solo ventas de pago inmediato (para no contar boletos generados). [demostrado, hotmart.com/es/blog/pixel-de-facebook-en-tus-productos] No encontré documentación que diga si deduplica con event_id contra un pixel de la landing. Sin eso, la verdad de ventas debe ser el webhook y no el evento de Meta.

## 2. Cómo lo hacen en la práctica

- El vendedor hispano de ticket bajo usa Hotmart como checkout con landing propia o la página de Hotmart; el recorrido típico es anuncio, landing, checkout con order bump, entrega por correo o área de miembros. Esto es [opinión]: la evidencia son blogs de Hotmart y comparativas con interés comercial, no datos de uso.
- Quejas repetidas sobre Hotmart: bloqueos de cuenta, soporte automático, problemas de verificación y 9,9 % caro al escalar (Trustpilot 2,2/5 con ~2.000 reseñas, citado por una guía de terceros). [opinión, fuente con sesgo]
- Quejas sobre Gumroad: cuentas en revisión o retenidas y primeros pagos saltados durante la revisión (cita de una web de alternativas, con interés propio). [opinión]
- Plazos y mínimos Hotmart: retiro mínimo US$50 para cuentas internacionales con tarifa variable (en euros €3,00 a €7,50); cuentas brasileñas US$20 + US$1,99; Wise no se acepta para retiros; Pix y boleto liberan a 2 días. Otra página oficial dice transferencia automática mensual sin costo en monedas no brasileñas [datos oficiales parcialmente contradictorios: verificar en el alta].
- Alta Hotmart: gratis; persona física exige documento oficial con foto y validación facial biométrica; el producto se puede crear pero solo se aprueba para vender con documentos validados. No hallé el documento aceptado para residentes uruguayos (la cédula sería lo esperable, sin confirmar).

## 3. Qué se puede automatizar y qué no

| Paso | Programa solo | Programa prepara, persona decide | Solo persona |
|---|---|---|---|
| Alta, KYC, cuenta bancaria, impuestos | No | Lista guiada de pasos | Sí (biometría, banco, contador) |
| Crear producto, precio, bump, garantía | No (no hallé API pública de creación en Hotmart; Kiwify y Whop tienen API) | Ficha con valores a cargar | Sí, carga manual |
| Recibir ventas, reembolsos, contracargos | Sí, por webhook | - | - |
| Reconciliar ventas contra Meta | Sí, con datos de la base | Alerta de discrepancia | - |
| Enviar Purchase a Meta (CAPI) | Posible desde la base propia | Aprobación inicial del pixel | - |
| Decidir apagar o escalar | No | Recomendación | Sí |

## 4. Reglas y números para el software

- Si el evento es compra aprobada, entonces registrar venta con id de transacción como clave de idempotencia; Hotmart puede disparar el mismo webhook dos veces (fuente: guía de Cativa, tercero, confianza media) y Whop entrega "al menos una vez" (oficial, alta).
- Si llega reembolso o contracargo, entonces restar de la venta original y no contar como nueva fila. Eventos: Hotmart PURCHASE_APPROVED, PURCHASE_CANCELED, PURCHASE_REFUNDED, PURCHASE_CHARGEBACK (nombres de un tercero, confianza media; la ayuda oficial usa etiquetas como "compra aprobada", "reembolso solicitado", "compra vencida"). Kiwify triggers oficiales: boleto_gerado, pix_gerado, carrinho_abandonado, compra_recusada, compra_aprovada, compra_reembolsada, chargeback, subscription_* (docs.kiwify.com.br, confianza alta).
- Verificación de firma por plataforma:
  - Lemon Squeezy: cabecera X-Signature, HMAC-SHA256 hexadecimal del cuerpo crudo (oficial, ya irrelevante por el cierre).
  - Whop: estándar Standard Webhooks; cabeceras webhook-id, webhook-timestamp, webhook-signature (v1,base64); firmar `id.timestamp.cuerpo`, HMAC-SHA256, rechazar si el sello supera 5 minutos; responder 2xx en menos de 5 s; reintentos unas 12 veces en ~71 h; campos id, type, api_version, timestamp, account_id, data (oficial, alta).
  - Hotmart: token fijo "hottok" por cuenta, copiado de la pestaña Autenticación del webhook; no es HMAC del cuerpo (fuentes: blog oficial y guía de Nemu; esquema del payload no verificado). Comparar en tiempo constante y exigir HTTPS.
  - Kiwify: el campo `token` existe al crear el webhook pero la documentación no explica cómo se valida; hay botón "Test Webhook", logs y reenvío manual (help.kiwify.com).
  - Gumroad: webhook "ping" con campos de venta (sale id, product id, precio, moneda, indicadores de reembolso y disputa) y verificación; no pude leer el detalle (gumroad.com/ping).
- Si la plataforma no ofrece sandbox, entonces el software debe incluir un generador de eventos simulados con la misma forma que el payload real; Kiwify y Hotmart permiten envío de prueba desde el panel (no hay sandbox de dinero). Confianza media.
- Si hay Pix, boleto o pagos con efectivo, entonces contar el ingreso solo en la aprobación, no en la generación; Hotmart advierte que enviar Purchase al generarse un boleto infla las conversiones.
- Por defecto: tratar el webhook como fuente de verdad de ingresos y el evento a Meta como señal de optimización; guardar el event_id en la landing para poder deduplicar si el checkout lo permite.
- Margen neto de partida para el tablero: Hotmart 9,9 % + US$0,50; Gumroad 10 % + US$0,50 (más 2 % si cobra por PayPal); descontar reembolsos. Con ticket de US$7, la tarifa fija de US$0,50 pesa 7 puntos más: la comisión efectiva queda cerca de 17 %.

## 5. Riesgos

- Suspensión o retención de cuenta nueva en Hotmart y Gumroad (quejas reiteradas, fuentes con sesgo; sin cifras).
- Promesas de ingresos o salud en los anuncios pueden causar rechazo de producto en la plataforma además de en Meta.
- Si la plataforma no es merchant of record (Hotmart actúa "como agente" del productor según su blog; en Colombia el productor se ocupa de sus impuestos), el vendedor es quien debe regularse; consultar contador uruguayo sobre exportación de servicios digitales.
- Dependencia de una sola plataforma: el cierre de Lemon Squeezy muestra que conviene exportar la lista de compradores y mantener los webhooks detrás de una capa que los normalice.
- Checkout en dominio ajeno: se pierde control del pixel, se depende de la integración nativa y la deduplicación puede fallar.

## 6. Lo que no encontré o no pude confirmar

- Si Hotmart, Kiwify, Eduzz y Stan aceptan expresamente vendedores residentes en Uruguay y con qué documento. Stan, Eduzz, Shopify y dLocal no los verifiqué.
- Tarifas oficiales de Kiwify para ventas internacionales y si paga en dólares (un publirreportaje de Forbes Brasil dice que sí; un comparativo dice que no).
- Esquema de payload oficial de Hotmart (versión 2.0.0), eventos de carrito abandonado y cómo se verifica algo más que el hottok.
- Medios de pago por país (tarjetas locales, cuotas, efectivo, transferencias) más allá del ejemplo de Colombia en Hotmart.
- Deduplicación y event_id en las integraciones CAPI de Hotmart, Kiwify, Gumroad y Whop; Pix en Whop.
- Tarifa de Mercado Pago en Uruguay; costo de retiro de PayPal a banco uruguayo; tabla oficial de Gumroad con Uruguay; páginas de Paddle (sus docs hablan de ventas, no de retiros de vendedores; no confirmé Uruguay).
- Funciones por plataforma (bump, upsell en un clic, cupones, afiliados, recuperación de carrito, área de miembros, garantía): no hice la comparación detallada.

## Recomendación (con las limitaciones anteriores)

- **Principal: Hotmart**, porque es el único con evidencia directa de checkout multilingüe, decenas de medios locales, webhooks y retiro a cuenta internacional. Se pierde: 9,9 % más tarifa fija, riesgo de bloqueo y soporte lento, retiro mínimo US$50 con tarifa, y mala documentación técnica pública (hay que probar los payloads con el envío de prueba del panel).
- **Alternativa: Gumroad**, por alta rápida, merchant of record e impuestos resueltos, API simple. Se pierde: 10 % + US$0,50, casi sin medios de pago locales (cuotas, efectivo, Pix), checkout menos adaptado a la región, y fricción de revisión de cuenta.
- Antes de construir: abrir cuenta real en ambas y capturar un payload real de compra, reembolso y contracargo para fijar los esquemas.

## 7. Fuentes

- https://stripe.com/global - Stripe, consultada 2026-12-14. Oficial; Uruguay ausente.
- https://docs.stripe.com/payments/managed-payments/eligibility - Stripe, 2026. Oficial, vía resumen.
- https://docs.lemonsqueezy.com/help/getting-started/supported-countries - Lemon Squeezy, 2026. Oficial; cierre al 2027-03-31.
- https://docs.lemonsqueezy.com/help/webhooks/signing-requests - Lemon Squeezy. Oficial; firma HMAC.
- https://checkoutpage.com/blog/lemon-squeezy-shutting-down - checkoutpage, 2026-11. Tercero; tarifa de migración 1,5 %.
- https://help.hotmart.com/es/article/208298448 - Hotmart, 2026. Oficial; tarifas y cambio del 2026-09-21 (vía buscador).
- https://help.hotmart.com/es/article/216440207 - Hotmart. Oficial; retiros.
- https://help.hotmart.com/es/article/216440217 - Hotmart. Oficial; documentos y biometría.
- https://hotmart.com/en/blog/how-international-sales-work-at-hotmart - Hotmart. Oficial pero comercial.
- https://hotmart.com/es/blog/pixel-de-facebook-en-tus-productos - Hotmart. Oficial; eventos y parámetros.
- https://help.hotmart.com/en/article/360001491352 - Hotmart. Oficial; webhook y hottok (no se pudo leer completo).
- https://docs.cativa.digital/en/guides/grant-access-via-purchase - Cativa. Tercero; nombres de eventos y consejo de idempotencia.
- https://gumroad.com/pricing - Gumroad. Oficial; tarifas y merchant of record.
- https://gumroad.com/ping - Gumroad. Oficial; contenido resumido.
- https://docs.kiwify.com.br/api-reference/webhooks/create - Kiwify. Oficial; triggers y campos.
- https://help.kiwify.com/en/article/understanding-webhook-functionality-15to8j/ - Kiwify. Oficial; pruebas y reenvío.
- https://kiwify.com/terms-of-use - Kiwify. Oficial; entidades por región.
- https://docs.whop.com/developer/guides/webhooks - Whop. Oficial; firma, reintentos, campos.
- https://docs.whop.com/fees - Whop. Oficial (vía buscador); retiros 4 % + US$2,50.
- https://www.paypalobjects.com/marketing/ua/OA/merchant-fees/es-ROW-102826.pdf - PayPal, octubre 2026. Oficial; Uruguay 5,40 % + fijo nacional.
- https://help.stan.store/article/83-stan-stripes-transaction-fees - Stan. Oficial; sin dato de Uruguay.
- https://checkoutpage.com/blog/payhip-pricing y https://dodopayments.com/blogs/whop-fees-explained - terceros, uno de ellos competidor; Payhip no es merchant of record fuera de UE, Reino Unido, EE.UU. y Canadá.
- https://developers.facebook.com/documentation/ads-commerce/conversions-api/deduplicate-pixel-and-server-events - Meta. Oficial; deduplicación por event_id.
