# Build 04 — Remote MCP Server Starter (Anti-Copia)

Plantilla reutilizable basada en la arquitectura **Puente Tonto Local + Cerebro en la Nube** (`notas/como-evitar-que-copien-skills-y-productos.md`).

## Qué incluye
- `server/app.py` — Servidor MCP Streamable HTTP (`POST /mcp`) con autenticación Bearer, cuotas mensuales en SQLite, *rate-limiting* por minuto y webhook de Stripe (`/webhooks/stripe`) para activar/revocar licencias en tiempo real.
- `local_bridge/bridge.py` — Ejemplo de **Puente Tonto Local** (cero fórmulas ni reglas secretas; compilable a binario único con `pyinstaller --onefile`).
- `test_server.py` — Test automático que valida rechazo `401`, alta por Stripe, ejecución de tools, descuento de cuota y revocación `403`.
- `Dockerfile` — Listo para deploy en **Railway** / Render / Fly.io.

## Cómo probarlo ya mismo
```powershell
cd templates/remote-mcp-starter
python test_server.py

# Para levantarlo en vivo:
uvicorn server.app:app --reload --port 8787
```
