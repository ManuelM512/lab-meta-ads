# Deep Dive Agro — Agricultura de Precisión, QGIS y Dolores Vivos (Base de Conocimiento)

> **Versión visual recomendada:** abrir [`reportes/deep-dive-agro.html`](../reportes/deep-dive-agro.html) en el navegador.

## Score: 22/25

### Evidencia Real de Software y Precios
- **Ag Leader SMS Basic:** ~$995 pago único + ~$280/año mantenimiento.
- **Ag Leader SMS Advanced:** ~$2.995 pago único + ~$815/año mantenimiento.
- **Climate FieldView (Bayer):** suscripción anual/hectárea con fuerte *lock-in* de datos al cancelar.
- **John Deere Operations Center:** gratis (hardware-driven), pero difícil exportar datos hacia otras marcas.
- **QGIS + Plugin PAT (Precision Agriculture Tools):** gratis open-source, pero curva de aprendizaje muy empinada.
- **Cono Sur (UY/AR):** Auravant (acuerdo INIA UY), SIMA GIS, contratistas manejando >60% de labores en Argentina con monitores incompatibles, y normativas locales (SNIG / Planes de Uso de Suelos MGAP en Uruguay).

### Citas Reales Verificadas
- `r/farming` (*"Alternatives to Ag Leader SMS?"*): *"I like that I can edit my boundaries in SMS but the UI is about 30 years out of date and just awful."*
- `r/farming` (*"How the heck do I create a prescription map?"*): *"So I've figured out how to coordinate all my data using PLM Viewer (New Holland), but now how do I create a simple prescription map?"*
- `r/PrecisionAg` (*"Ag Mapping Tools"*): *"get a full export out of FieldView first, shapefiles and raw as-applied, not just the PDF reports. do it while the subscription is still live, thats the leverage you lose the day you cancel."*
- `r/QGIS`: *"And shapefiles are awful, too many limitations (size, fields name limited, data stored in 4 or 5 differents files, etc.)"*

### 3 Mini-Soluciones con Claude
1. **PDF de Análisis de Suelo → Prescripción Variable (`.shp`/`ISO-XML`) validada para cabina** ($49–$99/mes).
2. **Asistente QGIS + Capas Oficiales locales (CONEAT / MGAP en UY/AR)** sobre PyQGIS/MCP.
3. **Limpiador y Reporte Post-Cosecha Multi-Marca** para contratistas rurales.
