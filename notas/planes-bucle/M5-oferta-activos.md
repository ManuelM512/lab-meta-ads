# M5 — Oferta y activos de venta

**Objetivo.** A partir del producto firmado, armar una oferta de ticket bajo: precio local, bump, garantía legal y de plataforma. Generar textos e imágenes de anuncio, una página de venta fija y una guía de subida. Todo pasa por el linter y cada promesa y cada pieza queda aprobada. **v1:** P1 oferta, promesas, textos y gates; P2 imágenes; P3 página, kit y publicabilidad. **No incluye:** subir anuncios, video, constructor de landings (una sola plantilla fija, como pide la evaluación), upsell ni testimonios.

## Configuración (sección `offer`)

| Clave | Valor | Fuente |
|---|---|---|
| `bump_ratio_range` | [0.10, 0.40] | B, vendors |
| `bump_ratio_default` | 0.30 | opinion |
| `bump_enabled` | true | dueño |
| `upsell_enabled` | false | dueño |
| `guarantee_days_default` | 30 | dueño |
| `platform_guarantee_options` | `{"hotmart":[7,15,21,30],"gumroad":[0,30]}` | A / C |
| `legal_withdrawal_days` | `{"BR":7,"AR":10,"CL":10,"UY":10,"MX":5,"CO":5,"ES":null}` | BR B (CDC art. 49); AR y CL A por resumen; UY A con vigencia sin confirmar; MX y CO C sin confirmar |
| `ad_primary_text_chars` | [50, 150] | A, Ads Guide |
| `ad_headline_max` | 27 | A |
| `copies_per_offer` | 3 | opinion |
| `angles` | `["dolor","resultado","mecanismo"]` | opinion |
| `image_sizes` | [[1440,1800],[1440,1440],[1440,2560]] | 4:5 A; resto C |
| `safe_zone_top_px` | 250 | C |
| `safe_zone_bottom_px` | 340 | C |
| `price_in_image` | false | opinion |
| `uy_withdrawal_button` | true | A, vigencia por verificar |

## M5-P1 — Oferta, promesas, textos y gates (`info_offer.py`)

```python
build_offer(conn, product_id, info_cfg, provider="none") -> int
guarantee_days(country, platform, info_cfg) -> int
make_copies(offer, product, info_cfg, provider) -> list[dict]   # {"angle","primary","headline","description"}
claims_from(texts: list[tuple[str, str]]) -> list[dict]          # (campo, texto) -> {"kind","text"}
set_checkout(conn, offer_id, url, by) -> None
map_platform_product(conn, offer_id, platform, external_id, role) -> None
run_stage(ctx) -> dict
```

**Reglas de la oferta:**
- **Precio y moneda.** Vienen del traslado.
- **Plataforma.** `sales.platform`.
- **Bump.** Solo si la versión firmada tiene un archivo `kind: "bump"`. Precio = `bump_ratio_default × precio`, redondeado a un final de `transfer.charm_endings` y dentro de `bump_ratio_range`. Si no hay bump, avisar: "sin bump: AOV = precio".
- **Garantía.** Se calcula `m = max(legal del país, guarantee_days_default)` y se elige el menor valor de `platform_guarantee_options[plataforma]` que sea ≥ m. Si ninguno alcanza, `ValueError`. Si el país vale `null`, avisar "plazo legal sin dato".
- **Economía.** `info_economics.unit_economics`, que se guarda en `offer_json.economics`.

**Textos.**
- Sin IA: una plantilla por ángulo en el `locale`, con voseo o tuteo según `transfer.target_markets`.
- Con IA: `ai.run_json(tier="smart")` con las reglas de `offer_forge.COPY_RULES`.
- Se valida el largo con `ad_primary_text_chars` y `ad_headline_max`. Si no entra, se recorta y se avisa.

**Linter.** Cada texto público pasa por `compliance_lint.lint_text(text, competitor_texts=<textos de origen>, proof_strict=True, urgency_basis=False)`.
- Si un texto bloquea, se reescribe una vez (con IA) o se descarta (plantilla).
- Si un asset queda bloqueado, va a `status='bloqueada_lint'`.

**Promesas.** `claims_from` toma:
- `promesa`: titular, subtítulo y la primera oración del texto principal.
- `garantia`: la línea de garantía.
- `cifra`: cualquier oración con dígitos que no sean el precio.

Cada una se guarda en `info_claims`.

**Assets.** Cada texto de anuncio es un `info_assets` con `kind='ad_copy'`, `text_json` y `asset_code = f"A{id}"`.

**Aprobaciones.**
- `aprobar_promesa` por promesa, con snapshot `{text, kind, offer_id}`.
- `aprobar_pieza` por asset, con snapshot `{asset_code, text_json, sha256}`.

**`run_stage`.**
- Recorre los productos con `lifecycle='listo'` que no tienen oferta y crea la oferta.
- Devuelve `blocked` mientras haya aprobaciones pendientes de la oferta.
- Devuelve `ok` cuando todo está decidido y hay al menos 1 texto aprobado.

**CLI:**
- `--offer ID`
- `--set-checkout ID --url U --by X`
- `--map ID --platform hotmart --external-id P --role principal|bump`

**`test_info_offer.py`:**
- Precio 17 USD con bump → bump entre 1,7 y 6,8.
- UY con Hotmart → garantía ≥ 10, eligiendo 15 de las opciones.
- Gumroad para UY → 30.
- Ninguna opción cumple → `ValueError`.
- Un texto "duplicá tus ventas en 7 días" no queda en ningún asset aprobable.
- Los titulares tienen ≤ 27 caracteres.
- Se crean promesas y piezas con aprobaciones pendientes, y la etapa queda `blocked`.
- Después de aprobar todo, la etapa da `ok`.
- Repetir la corrida no duplica (`UNIQUE(offer_id, text)`).

## M5-P2 — Imágenes de anuncio (`ad_images.py`)

```python
render_html(kind: str, size: tuple[int, int], texts: dict, info_cfg) -> str
png_size(path) -> tuple[int, int]                    # cabecera IHDR con struct
render_assets(conn, offer_id, info_cfg, out_dir) -> list[int]
```

- **Tres plantillas:** `portada` (título, viñetas de lo que incluye, mockup CSS de las hojas), `checklist` (vista previa de ítems) y `texto` (titular sobre fondo liso).
- **Contenido.** Solo texto de promesas aprobadas o pendientes de la misma oferta, más el nombre del producto. Sin precio si `price_in_image=false`. Todo escapado.
- **Zonas seguras en 9:16.** Ningún texto crítico en los primeros `safe_zone_top_px` ni en los últimos `safe_zone_bottom_px`. Se verifica con `page.evaluate` y `getBoundingClientRect` y, si falla, se ajusta el padding.
- **Render.** Playwright: `set_viewport_size`, `set_content`, `screenshot`. Cada PNG es un asset `kind='ad_image'` con `spec_json {w, h, template}` y su propio `aprobar_pieza`.
- **Sin Chromium.** Se guarda el HTML y el asset queda en `status='pendiente_render'`.
- **Etiqueta de IA.** No hay imágenes generadas con IA, así que no aplica la etiqueta "AI info".

**`test_ad_images.py`:**
- `png_size` lee un PNG armado en el test con `zlib` y `struct`.
- El HTML escapa `<script>`.
- Con Chromium (si no, `SKIP`): las 3 medidas exactas y los rectángulos de 9:16 dentro de la zona segura.
- Sin Chromium: `pendiente_render`.

## M5-P3 — Página de venta, kit y publicabilidad (`info_kit.py`)

```python
build_sales_page(conn, offer_id, info_cfg, out_dir) -> int
tracking_url(checkout_url, asset_code, info_cfg) -> str
build_kit(conn, offer_id, info_cfg, data_dir, reports_dir, allow_simulated=False) -> dict
# -> {"publishable","blockers","dir","report"}
```

**Página.** Plantilla fija con estas secciones (informe 04):
- promesa y subtítulo;
- imagen del producto;
- CTA arriba;
- qué incluye;
- para quién es y para quién no;
- garantía en días;
- preguntas frecuentes;
- CTA repetido;
- pie legal: plazo de arrepentimiento, enlace "Botón de arrepentimiento" si el país es UY y `uy_withdrawal_button`, y soporte.

Es un asset `kind='sales_page'` con su propio gate.

**`tracking_url`.** Agrega `utm_source=meta`, `utm_campaign=o<offer_id>` y `utm_content=<asset_code>`. Para Hotmart también agrega `<sales.hotmart.tracking_param>=<asset_code>` (C, por verificar).

**Kit** en `data_dir/info-kit/<offer_id>/`:
- `ads/` con los PNG y `copies.json`;
- `page/index.html`;
- `kit.json`, con los assets, códigos y URL de seguimiento;
- `upload-guide.html`, con estos pasos:
  - objetivo Ventas, evento Compra;
  - nombre del anuncio `<producto> [A<n>]`, obligatorio para la auditoría;
  - de 3 a 5 anuncios por conjunto, público amplio (B, agencias);
  - no lanzar antes de que esté aprobado `aprobar_plan_test`.

Más el reporte `reportes/kit-info-<offer_id>.html`.

**Publicable** solo si se cumple todo esto:
- el checkout es real (`not offer_forge.is_placeholder_url`);
- todas las promesas están aprobadas;
- hay al menos 1 texto y 1 imagen aprobados;
- la página está aprobada;
- el linter da ok;
- la garantía es ≥ el plazo legal;
- ninguna aprobación es simulada, salvo `allow_simulated`.

Cada condición que falla agrega su motivo a `blockers`. Al final de `info_offer.run_stage`, si los módulos existen, se llama a `ad_images.render_assets` y a `info_kit.build_kit` a través de `_try`. Así P2 y P3 no editan P1.

**`test_info_kit.py`:**
- La URL de ejemplo bloquea.
- Las aprobaciones simuladas bloquean salvo `allow_simulated`.
- La página contiene los días de garantía y la URL con `utm_content`.
- UY muestra el botón de arrepentimiento.
- La guía lista cada `asset_code`.
- El HTML escapa la promesa.

## Dependencias

- P1 necesita M4-P1 y M0.
- P2 y P3 van en paralelo en la Tanda 2.
- M7 exige piezas aprobadas.
- M8 usa `asset_code`.

## Aceptación

```powershell
cd skills/opportunity-machine/scripts
python test_info_offer.py; python test_ad_images.py; python test_info_kit.py; python test_compliance_lint.py
```

El orquestador abre `kit-info-<id>.html` y `upload-guide.html`, y comprueba que el kit simulado diga "no publicable: aprobaciones simuladas".

## Persona

- Carga la URL de checkout real y mapea los productos de la plataforma.
- Aprueba cada promesa (`aprobar_promesa`) y cada pieza (`aprobar_pieza`), o las rechaza con una nota.
- Sube los anuncios a mano siguiendo la guía.
