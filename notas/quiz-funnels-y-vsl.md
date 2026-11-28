# Quiz Funnels vs. VSL Funnels en Meta Ads

Guía práctica sobre cuándo usar un **Quiz Funnel**, cuándo usar una **VSL (Video Sales Letter)** y cómo combinarlos (**Quiz → VSL híbrido**) para vender infoproductos, skills/MCPs verticales, micro-apps y consultoría de IA.

---

## 1. Cómo funciona cada uno

### A. Quiz Funnel (Diagnóstico interactivo)
- **Flujo:** Anuncio en Meta → Quiz corto de 5 a 10 preguntas diagnósticas → Pedido de email/WhatsApp para ver el resultado personalizado → Página de resultados segmentada (con oferta o agenda acorde al perfil).
- **Psicología:** Usa curiosidad + **micro-compromisos** (efecto *sunk cost* positivo): el usuario invierte 60–90 segundos diagnosticando su propio dolor, lo que dispara la conversión cuando le mostrás el diagnóstico y la solución exacta.
- **Superpoder oculto:** Te da **segmentación automática** (podés mandar a un perfil junior a un kit de $49 y a una empresa grande a una auditoría/setup de $3.000) y enriquece al lead antes de hablar con él.

### B. VSL Funnel (Carta de ventas en video)
- **Flujo:** Anuncio en Meta → Landing limpia con titular + video de ventas (3–6 min para low-ticket/micro-apps; 10–15 min para high-ticket/consultoría) → Botón de compra o agenda.
- **Psicología:** Narrativa, agitación del problema, demostración del **mecanismo único**, prueba real y destrucción de objeciones.
- **Superpoder oculto:** Quien mira 5–10 minutos de tu VSL llega **ultra calificado** y convencido; el volumen de leads es menor que en un quiz, pero la intención de compra es muchísimo más alta.

### C. El Híbrido Ganador (Quiz → Mini-VSL personalizada)
Una de las estructuras que mejor convierte en 2025/2026:
1. El anuncio invita a un **diagnóstico/calculadora rápida de 60 segundos** (baja el costo por clic y sube el CTR).
2. El quiz califica rubro, tamaño y dolor principal.
3. En la página de resultados, en vez de solo texto, aparece una **Mini-VSL de 3 a 5 minutos** específica para ese perfil + demo real del sistema + CTA a compra o llamada.

---

## 2. Benchmarks de conversión en Meta Ads

| Métrica | Quiz Funnel | VSL Funnel |
| :--- | :--- | :--- |
| **CTR del anuncio** | **Alto (1.5% – 3.0%+)** *(ganchos interactivos generan mucha curiosidad)* | **Moderado (0.8% – 1.6%)** *(depende mucho del hook de los primeros 3s)* |
| **Tasa de inicio / consumo** | **70% – 80%** inician la primera pregunta | **20% – 45%** miran/se registran *(la fricción está al principio)* |
| **Captura de lead (Opt-in)** | **35% – 55%** del tráfico total | **15% – 30%** (si pide email antes) |
| **Calidad / Intención final** | **Media-Alta** *(hay curiosos que solo quieren ver el resultado; requiere filtro)* | **Muy Alta** *(menor volumen, pero compradores mucho más decididos)* |

---

## 3. Estructura exacta que convierte

### Anatomía de una buena VSL (versión corta 4–7 min para skills / micro-apps / low-ticket)
1. **Hook (0:00–0:25):** Callout al perfil + promesa concreta sin humo (*"Si hacés planos en AutoCAD / conciliaciones en Excel y perdés 8 horas por semana en X, mirá esto"*).
2. **Agitación del flujo actual (0:25–1:15):** Mostrar el proceso viejo y tedioso que hoy sufren (empatía inmediata).
3. **Mecanismo único (1:15–2:00):** Por qué lo tradicional (y usar ChatGPT suelto en el navegador) no resuelve esto, y cómo funciona conectar Claude directamente adentro de su software.
4. **Demo en vivo sin cortes (2:00–4:00):** El punto más fuerte de tus soluciones técnicas — mostrar la pantalla con Claude dibujando el plano, conciliando los PDFs o armando el catálogo en tiempo real.
5. **Oferta + Stack + Garantía + CTA (4:00–5:30):** Qué incluye exactamente, cuánto ahorra en horas/dinero, garantía simple y botón directo.

### Anatomía de un buen Quiz Funnel (6–8 preguntas)
- **Preguntas 1–2 (Fáciles / rompehielo):** Rubro o software principal que usan hoy (*"¿Qué programa usás todos los días?"*).
- **Preguntas 3–5 (Diagnóstico del dolor):** Horas perdidas por semana, tamaño del equipo, cuello de botella principal.
- **Pregunta 6 (Calificación / presupuesto o urgencia):** *"¿Cuál es tu prioridad este mes?"* (permite separar clientes low-ticket de B2B high-ticket).
- **Pantalla de captura:** *"Calculamos cuántas horas por mes podés ahorrar + el plan exacto: ¿a qué email te enviamos tu diagnóstico?"*.
- **Resultado personalizado:** Número concreto (ej. *"Estás perdiendo ~28 horas/mes = ~$X USD en trabajo mecánico"*) + Mini-VSL / demo + botón a compra o agenda.

---

## 4. Reglas críticas de tracking en Meta Ads (para no quemar plata)

1. **Nunca optimices un Quiz para `QuizStarted` o `ViewContent`:** Meta te va a llenar de gente aburrida que hace tests gratis y no compra nada.
2. **Optimizá por eventos con valor real:**
   - Low-ticket / Infoproducto / Skill: optimizar por **`Purchase`** (o **`Lead`** al completar el quiz solo en fase de volumen inicial).
   - B2B / Setup / Consultoría: disparar un evento **`QualifiedLead` / `SQL` vía Conversions API (CAPI)** *únicamente* cuando las respuestas del quiz cumplen el criterio de cliente ideal (ej. empresa >X personas o dolor alto).
3. **Ventaja técnica propia:** En lugar de pagar $99–$200/mes por herramientas como Perspective, ScoreApp o Typeform, podés construir quizzes/calculadoras ultrarrápidas en **Next.js / React** en pocas horas, con control total del diseño, lógica condicional y disparo exacto de eventos de Pixel + CAPI.

---

## 5. Qué conviene usar en cada veta del proyecto

| Veta | Funnel recomendado | Ejemplo concreto |
| :--- | :--- | :--- |
| **Infoproductos ($19–$67)** | **Quiz → Oferta personalizada** o **Mini-VSL (3–5 min)** directa a checkout + Order Bump | Quiz: *"Descubrí tu cuello de botella en [nicho] en 60s"* → resultado + checkout con tripwire. |
| **Skills / MCPs en software de industria** | **Mini-VSL de Demo en vivo (3–5 min)** *(o Quiz de ahorro de horas → Demo)* | Video mostrando en vivo a Claude operando adentro de AutoCAD / Excel / InDesign + botón a licencia o setup. |
| **Micro-apps / Web apps** | **Quiz/Calculadora interactiva → Trial / LTD** o **Demo VSL de 90s** | Calculadora interactiva que ya entrega valor en 1 minuto y ofrece destrabar la app completa. |
| **Consultoría / Setup Productizado B2B** | **Quiz de Auditoría IA → Mini-VSL + Agenda filtrada** | *"Calculá cuántas horas/mes pierde tu estudio en tareas repetitivas"* → solo perfiles calificados ven el calendario. |
