#!/usr/bin/env python3
"""Linter bloqueante de copy publicitario (ES y EN) de Build 08.

API publica estable:
    lint_text(text, competitor_texts=None, brand_names=None, extra_patterns=None, is_presale=False, urgency_basis=None,
              proof_strict=False, approved_claims=None)
        -> {"ok": bool, "violations": [{"rule_id", "severity": "block"|"warn", "match", "reason"}], "approved_used": [...]}
    lint_kit(kit, competitor_texts=None, brand_names=None, extra_patterns=None, is_presale=None, approved_claims=None)
        -> {"ok", "items": [{"path", "text", "ok", "violations"}], "blocked_paths", "presale", "counts", "approved_used"}
    load_approved_claims(path) -> [ {text, source} ]   afirmaciones aprobadas por el operador (source obligatorio)
    publishable_texts(kit) -> [(path, text)]     textos que salen al publico (ofertas, hooks, briefs, quiz)
    competitor_context(conn, niche_slug) -> (competitor_texts, brand_names)   desde intel.db
    load_claims_file(path) -> [ {id, pattern, reason} ]   formato --claims-file del Juez

Reglas (rule_id):
    personal_attribute   block  atributo personal en 2a persona (salud, finanzas personales, edad, religion,
                                orientacion, etc.). "tu equipo/taller/flota" NO son atributos.
    timed_result         block  resultado con plazo ("duplica tus ventas en una semana", "lose 10 lbs in 30 days")
    income_claim         block  promesa de ingresos ("gana $5000 al mes", "make $X")
    absolute_claim       block  "garantizado", "100%", "sin riesgo", "risk-free", "guaranteed results".
                                "garantia de 30 dias" / "money-back guarantee" como termino de reembolso es legitimo.
    outcome_multiplier   block  "duplica/triplica tus ventas" sin plazo (promesa de resultado sin respaldo)
    urgency_unbased      warn   escasez/urgencia sin base declarada (fecha concreta o "porque ..."). Aislado
                                (``lint_text`` sin ``urgency_basis``) no puede saber si la escasez es real: warn.
    urgency_false_in_kit block  en ``lint_kit``: la oferta NO tiene urgencia declarada por el operador
                                (``urgency.source == "operator"`` con type y real_basis) y aun asi un texto publicable
                                usa urgencia/escasez. TODA coincidencia de urgencia bloquea, aunque el texto traiga una
                                fecha o un "porque" (la justificacion dentro del copy no cuenta). Con urgencia del
                                operador, queda ``urgency_unbased`` en warn si el texto no menciona fecha ni motivo.
                                Parametro: ``urgency_basis`` (True/False/None; False = elevar; None/True = no elevar).
    proof_unsourced      warn   testimonio, cifra de resultado o prueba social sin fuente (``lint_text`` suelto; "segun",
                                "fuente:" etc. eximen)
    proof_unverified_in_kit block  con ``proof_strict=True`` (lo usan ``lint_kit`` y offer_forge): toda prueba social
                                (testimonios, casos, resenas, calificaciones, "el 87% de los clientes", "9 de cada 10",
                                "paso de 10 a 30 reservas", citas atribuidas, "mas de 200 clientes") o cifra de resultado.
                                La fuente de palabra NO exime. Unica salida: ``approved_claims`` (aparicion literal)
    presale_no_date      block  (is_presale) preventa sin fecha de entrega
    presale_no_refund    block  (is_presale) preventa sin mencion de reembolso
    html_markup          block  etiquetas HTML, "javascript:", manejadores on*= o entidades (&..;) en copy publicable
    copied_ngram         block  >= 8 palabras consecutivas compartidas con copy de competidor
    competitor_brand     warn   mencion de marca de competidor. DECISION: se queda en warn y NO bloquea, porque la
                                publicidad comparativa veraz es legitima; revisar a mano cada mencion.
    <id del claims-file> block  (o "severity" del patron si viene) patrones extra

Limitaciones: es lexico (regex sobre texto sin acentos y en minusculas), no semantico. Ver el reporte final
del agente / SKILL.md para la lista de falsos negativos conocidos.

CLI:
    python compliance_lint.py --text "..." [--presale] [--niche slug --db P] [--claims-file F] [--json]
    python compliance_lint.py --file copy.txt
Exit 0 si no bloquea, 1 si bloquea, 2 si error de uso.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from pathlib import Path
from typing import Any, Iterable

sys.path.insert(0, str(Path(__file__).resolve().parent))

NGRAM_N = 8

# --------------------------------------------------------------------------- normalizacion


def fold(text: Any) -> str:
    """Minusculas, sin acentos (conserva la n con tilde como n), comillas tipograficas a rectas,
    espacios colapsados. Los regex de reglas trabajan sobre este texto."""
    s = unicodedata.normalize("NFKD", str(text or ""))
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = s.translate(str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"', "«": '"', "»": '"'}))
    return re.sub(r"\s+", " ", s.casefold()).strip()


def words(text: Any) -> list[str]:
    """Tokens alfanumericos tras ``fold`` (ignora puntuacion)."""
    return re.findall(r"[a-z0-9]+", fold(text))


# --------------------------------------------------------------------------- lexicos

# Sustantivos de atributo personal (tras "tu/tus/your"). Salud fisica/mental, finanzas personales, edad,
# religion, orientacion/identidad, origen, antecedentes. Lista cerrada a proposito: "tu equipo", "tu taller",
# "tu flota", "tus alumnos", "tu agenda" no aparecen y por eso no disparan.
_ATTR_NOUNS_ES = (
    r"ansiedad|depresion|estres cronico|panico|deudas?|endeudamiento|sobrepeso|obesidad|diabetes|calvicie|"
    r"caida del (?:pelo|cabello)|alopecia|acne|insomnio|enfermedad(?:es)?|discapacidad|divorcio|adiccion(?:es)?|"
    r"alcoholismo|religion|fe|orientacion sexual|sexualidad|identidad de genero|edad|raza|etnia|nacionalidad|"
    r"historial crediticio|mal credito|bancarrota|quiebra|peso|kilos(?: de mas)?|menopausia|artritis|cancer|"
    r"embarazo|infertilidad|trastorno|tdah|autismo|salud mental|presion arterial|colesterol|hipertension|"
    r"antecedentes penales|situacion financiera|soltería|solteria|pobreza|desempleo"
)
_ATTR_NOUNS_EN = (
    r"anxiety|depression|panic attacks?|debts?|weight|obesity|diabetes|hair loss|baldness|acne|insomnia|"
    r"illness|disease|disability|divorce|addiction|religion|faith|sexual orientation|sexuality|gender identity|"
    r"age|race|ethnicity|nationality|credit score|bad credit|bankruptcy|menopause|arthritis|cancer|pregnancy|"
    r"infertility|disorder|adhd|autism|mental health|blood pressure|cholesterol|criminal record|"
    r"financial situation|unemployment|poverty"
)
_ATTR_ADJ_ES = (
    r"endeudad[oa]s?|deprimid[oa]s?|ansios[oa]s?|gord[oa]s?|obes[oa]s?|con sobrepeso|divorciad[oa]s?|"
    r"solter[oa]s?|calv[oa]s?|diabetic[oa]s?|en (?:la )?quiebra|en bancarrota|desemplead[oa]s?|"
    r"sin (?:trabajo|empleo|dinero|un peso|blanca)|arruinad[oa]s?|enferm[oa]s?|embarazad[oa]s?|quebrad[oa]s?|"
    r"gay|lesbiana|bisexual|trans|cristian[oa]s?|catolic[oa]s?|musulman[ae]?s?|judi[oa]s?|ate[oa]|"
    r"mayor de \d+|jubilad[oa]s?|discapacitad[oa]s?|adict[oa]s?|alcoholic[oa]s?|pobres?|"
    r"en paro|separad[oa]s?|viud[oa]s?|infertil(?:es)?"
)
_ATTR_ADJ_EN = (
    r"overweight|fat|obese|depressed|anxious|in debt|broke|divorced|single|diabetic|bald|bankrupt|"
    r"unemployed|jobless|sick|ill|pregnant|gay|lesbian|bisexual|transgender|christian|muslim|jewish|atheist|"
    r"over \d+|disabled|addicted|an alcoholic|poor|lonely|infertile|widowed"
)
_PERSONAL_PATTERNS = [
    # tu ansiedad / tus deudas / your anxiety
    (rf"\b(?:tu|tus)\s+(?:propi[oa]s?\s+)?(?:{_ATTR_NOUNS_ES})\b", "es"),
    (rf"\byour\s+(?:own\s+)?(?:{_ATTR_NOUNS_EN})\b", "en"),
    # estas endeudado / eres diabetico / sos gay / te sientes deprimido
    (rf"\b(?:estas|estais|eres|sos|sois|te sientes|te sentis|te encontras|andas|vives|vivis|seguis|sigues|continuas|"
     rf"te quedaste|quedaste)\s+(?:muy\s+|tan\s+|todavia\s+|aun\s+)?(?:{_ATTR_ADJ_ES})\b", "es"),
    # sufris de ansiedad / seguis con deudas / vivis con depresion
    (rf"\b(?:sufres|sufris|padeces|padecés|vives|vivis|seguis|sigues|andas|estas|lidias|lidiás)\s+(?:de|con|por)\s+"
     rf"(?:mucha\s+|tanta\s+|una?\s+)?(?:{_ATTR_NOUNS_ES})\b", "es"),
    # tienes/sufres/padeces + atributo
    (rf"\b(?:tienes|tenes|teneis|sufres|sufris|padeces|luchas con|lidias con|convives con|"
     rf"tienes problemas de|tenes problemas de)\s+(?:de\s+)?(?:una?\s+|mucha\s+|muchas\s+)?(?:{_ATTR_NOUNS_ES})\b", "es"),
    (r"\b(?:tienes|tenes|teneis)\s+(?:mas de\s+|menos de\s+)?\d+\s+anos\b", "es"),
    # are you overweight / you're in debt / feeling depressed
    (rf"\b(?:are you|you are|you're|youre|do you feel|you feel|feeling)\s+(?:so\s+|very\s+)?(?:{_ATTR_ADJ_EN})\b", "en"),
    (rf"\b(?:do you|you)\s+(?:have|suffer from|struggle with|battle|live with)\s+(?:a\s+|an\s+)?(?:{_ATTR_NOUNS_EN})\b", "en"),
    (r"\b(?:are you|you are|you're)\s+(?:over|under)\s+\d+\b", "en"),
]
_PERSONAL_RE = [re.compile(p) for p, _ in _PERSONAL_PATTERNS]

_NUMWORD = r"(?:\d+|un|una|uno|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez|quince|veinte|treinta|noventa|pocos|pocas|" \
           r"a|an|one|two|three|four|five|six|seven|eight|nine|ten|fifteen|twenty|thirty|ninety|a few)"
_TIMEUNIT = r"(?:minutos?|horas?|dias?|semanas?|mes(?:es)?|anos?|minutes?|hours?|days?|weeks?|months?|years?)"
_TIME_WINDOW = (
    rf"(?:\ben\s+(?:solo\s+|solamente\s+|apenas\s+|menos de\s+)?{_NUMWORD}\s+{_TIMEUNIT}\b"
    rf"|\ben\s+(?:tu|tus|el|la|su|sus)\s+primer[oa]?s?\s+(?:\d+\s+)?{_TIMEUNIT}\b"
    rf"|\bin\s+(?:just\s+|only\s+|under\s+|less than\s+)?{_NUMWORD}\s+{_TIMEUNIT}\b"
    rf"|\bin\s+(?:your|the)\s+first\s+(?:\d+\s+)?{_TIMEUNIT}\b"
    rf"|\bwithin\s+{_NUMWORD}\s+{_TIMEUNIT}\b"
    rf"|\bpara\s+(?:el|la)\s+(?:proxim[oa]|final de)\s+{_TIMEUNIT}\b"
    rf"|\b(?:esta|este|this)\s+(?:semana|mes|week|month)\b)"
)
# Verbos de resultado. Deliberadamente NO incluye verbos de accion neutros ("configura", "reserva", "make",
# "fill out", "genera tu enlace") para no bloquear "reserva en 30 segundos". La perdida de peso va aparte.
# "gan\w*" excluye "ganas de" (sustantivo: "si tenes ganas de ordenar"). "llenar/llenas" solo con un objeto de
# negocio (agenda, cupos, salas...), no "llena el formulario"; idem el estado "agenda llena".
_BIZ_OBJ = r"agenda|calendario|cupos?|salas?|turnos|reservas|local|clases|negocio|estudio|consultorio|taller|restaurante"
_RESULT_VERBS = (
    r"duplic\w*|tripli\w*|cuadrupl\w*|quintupl\w*|sextupl\w*|multiplic\w*|aument\w*|increment\w*|dispar\w*|"
    r"adelgaz\w*|baj\w* de peso|elimin\w*|logr\w*|alcanz\w*|"
    r"factur\w*|gan(?!as de\b)\w*|vend\w* mas|recuper\w*|"
    rf"llen\w*\s+(?:\w+\s+){{0,2}}(?:{_BIZ_OBJ})|(?:{_BIZ_OBJ})\s+(?:\w+\s+){{0,1}}(?:llen[oa]s?|completo|completa|repleto|repleta)|"
    r"(?:pierd\w*|perde\w*|baj\w*|lose|lost|losing|drop\w*|shed\w*)\s+(?:\w+\s+){0,2}?(?:kilos?|kg|libras|lbs?|pounds|tallas?|sizes?)|"
    r"double\w*|triple\w*|multipl\w*|boost\w*|increas\w*|grow\w*|"
    r"earn\w*|achiev\w*|get rid\w*|eliminat\w*|10x\w*|"
    r"resultados? (?:visibles|reales|concretos|medibles)"
)
# Verbos/acciones de PUESTA EN MARCHA: el plazo describe cuanto tarda empezar, no un resultado de negocio.
_SETUP_VERBS = (
    r"empez\w*|empiez\w*|comenz\w*|comienz\w*|inici(?:a|ar|alo|ala|e)\b|instal\w*|configur\w*|activ(?:a|ar|alo|ala|e)\b|"
    r"arranc\w*|prob(?:a|alo|ala|ar|e)\b|crea(?:r|lo|la)?\b|arma(?:r|lo|la)?\b|"
    r"import(?:a|ar|alo|ala|e)\b|conect(?:a|ar|alo|ala|e)\b|registr(?:a|ate|ar|alo|ala|e)\b|"
    r"descarg(?:a|ar|alo|ala|ue)\b|carg(?:a|ar|alo|ala|ue)\b|reserv(?:a|ar|alo|ala|e)\b|solicit(?:a|ar|alo|ala|e)\b|"
    r"migr(?:a|ar|alo|ala|e)\b|ingresa\w*|pone(?:r|lo)? en marcha|"
    r"start\w*|set ?up|install\w*|launch\w*|begin\w*|get started|connect\w*|sign ?up|register\w*|try"
)
_SETUP_RE = re.compile(rf"\b(?:{_SETUP_VERBS})")
_RESULT_RE = re.compile(rf"\b(?P<trig>{_RESULT_VERBS})\b(?P<gap>[^.!?\n]{{0,70}}?)(?P<win>{_TIME_WINDOW})")
_RESULT_RE_REV = re.compile(rf"(?P<win>{_TIME_WINDOW})(?P<gap>[^.!?\n]{{0,40}}?)\b(?P<trig>{_RESULT_VERBS})\b")

# Cantidad + sustantivo de resultado + plazo, sin depender del verbo: "10 clientes nuevos en 30 dias",
# "tu primer cliente en 7 dias", "en 3 semanas tenes 15 clientes".
_QTY = (r"(?:\d+(?:[.,]\d+)?|un|una|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez|quince|veinte|treinta|cincuenta|cien|"
        r"primer\w*|primeros|primeras)")
_RESULT_NOUN = (r"(?:clientes?|ventas?|reservas|pacientes?|alumnos?|leads?|ingresos?|contratos?|pedidos?|consultas|"
                r"suscriptores|seguidores|inscripciones|cuentas nuevas)")
_QTY_NOUN = rf"\b(?P<trig>{_QTY}\s+(?:\w+\s+){{0,1}}?{_RESULT_NOUN})\b"
_QTY_RE = re.compile(rf"{_QTY_NOUN}(?P<gap>[^.!?\n]{{0,30}}?)(?P<win>{_TIME_WINDOW})")
_QTY_RE_REV = re.compile(rf"(?P<win>{_TIME_WINDOW})(?P<gap>[^.!?\n]{{0,40}}?){_QTY_NOUN}")


def _setup_window(ftext: str, m: "re.Match[str]", forward: bool, qty: bool) -> bool:
    """True si el plazo es de puesta en marcha ("empeza en 5 minutos"), no de resultado. Forward: un verbo de
    arranque entre el disparador y el plazo ("duplica tus ventas: empeza en 5 minutos"); para cantidades
    ("registra tu primer cliente en 5 minutos") tambien si lo precede a <= 3 palabras."""
    if not forward:
        return False
    if _SETUP_RE.search(m.group("gap")):
        return True
    if qty:
        before = ftext[max(0, m.start("trig") - 24): m.start("trig")]
        return bool(re.search(rf"\b(?:{_SETUP_VERBS})\w*\s+(?:\w+\s+){{0,2}}$", before))
    return False


_MONEY = r"(?:[$€£]\s?\d[\d.,]*\s?(?:k|mil|m)?|\d[\d.,]*\s?(?:k\s)?(?:usd|eur|euros?|dolares|dollars|pesos|mil euros|mil dolares)\b|\d[\d.,]*\s?k\b)"
# Sin "cobra"/"al mes" sueltos: "49 EUR al mes" es un precio, no una promesa de ingresos.
_INCOME_RE = re.compile(
    rf"\b(?:gan(?!as de\b)\w*|factur\w*|ingresos?|gener\w*|embols\w*|earn\w*|make|making|made|generat\w*|bring in|"
    rf"cash in|profit\w*)\b[^.!?\n]{{0,40}}?{_MONEY}"
    rf"|{_MONEY}[^.!?\n]{{0,25}}?\b(?:de ingresos|en ingresos|en ventas|de facturacion|de beneficio|in income|"
    rf"in revenue|in sales|in profit)\b"
)
_MULT_NOUNS = (r"ventas|ingresos|clientes|facturacion|reservas|beneficios|ganancias|leads|alumnos|pacientes|consultas|pedidos|"
               r"contratos|conversiones|cobranzas|productividad|suscriptores|seguidores|inscripciones|turnos|"
               r"sales|revenue|income|clients|customers|profits?|bookings|leads|conversions")
_MULTIPLIER_RE = re.compile(
    r"\b(?:duplic\w*|tripli\w*|cuadrupl\w*|quintupl\w*|sextupl\w*|multiplic\w*(?: por \d+)?|double\w*|triple\w*|"
    r"quadruple\w*|10x|\d+x)\b"
    rf"[^.!?\n]{{0,30}}?\b(?:{_MULT_NOUNS})\b"
)
# "3 veces mas", "dos veces mas rapido": multiplicador numerico explicito.
_TIMES_RE = re.compile(r"\b(?:\d+(?:[.,]\d+)?|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez|doble|triple)\s+veces\s+(?:mas|mayor)\b"
                       r"|\b\d+\s?x\s+(?:mas|more)\b|\b\d+\s+times\s+(?:more|as)\b")

_REFUND_CTX = r"(?:reembols\w*|devoluci\w*|devolvemos|te devolvemos|refund\w*|money[- ]back|dinero de vuelta)"
_ABSOLUTE_PATTERNS = [
    (r"\bgarantizad[oa]s?\b|\bgarantiz(?:amos|a|o)\b|\bte (?:lo )?garantiz\w*", "garantizado"),
    (r"\bguarantee\s+(?:results?|success|income|sales|leads)\b|\bguaranteed\b|\bwe guarantee\b", "guaranteed"),
    (r"(?<![\d.,])100\s?%|\bcien por (?:ciento|cien)\b|\bciento por ciento\b|(?<![\d.,])100 por (?:ciento|cien|100)\b|"
     r"\bone hundred percent\b", "100%"),
    (r"\bsin (?:ningun |ningún )?riesgos?\b|\bcero riesgos?\b|\briesgo cero\b|\brisk[- ]?free\b|\bno risk\b|\bzero risk\b",
     "sin riesgo"),
    (r"\b(?:resultados?|exito|satisfaccion|ventas|clientes|ingresos|ganancias|reservas|retorno|rentabilidad)\s+"
     r"(?:totalmente\s+|100\s?%\s+)?(?:asegurad|garantizad)\w*|\bfunciona siempre\b|\bnunca falla\b|"
     r"\bworks every time\b|\bnever fails\b", "resultado asegurado"),
]
_ABSOLUTE_RE = [(re.compile(p), label) for p, label in _ABSOLUTE_PATTERNS]

_URGENCY_RE = re.compile(
    r"\bultim[oa]s?\s+(?:plazas|unidades|horas|cupos|lugares|dias|oportunidad|chance)\b|\bsolo quedan\b|\bquedan (?:solo )?\d+\b|"
    r"\bsolo (?:por )?hoy\b|\bsolo esta semana\b|\b(?:la )?oferta (?:termina|vence|acaba|expira)\b|\btermina (?:hoy|manana|pronto)\b|"
    r"\bpor tiempo limitado\b|\b(?:plazas|cupos|unidades|lugares) limitad[oa]s\b|\bantes de que se (?:acabe|agote)n?\b|"
    r"\bse agotan?\b|\bdate prisa\b|\bdaos prisa\b|\bapurate\b|\bahora o nunca\b|\bno te quedes (?:fuera|afuera|sin)\b|"
    r"\blast chance\b|\bonly \d+ (?:left|spots|seats)\b|\blimited (?:time|spots|seats|availability)\b|\bends (?:today|tonight|soon)\b|"
    r"\bhurry\b|\bact now\b|\bwhile (?:supplies|spots) last\b|\bselling out\b|"
    r"\bquedan (?:pocos|pocas|unos pocos|unas pocas)\b|\bcierra (?:hoy|manana|pronto)\b|\bpocos (?:cupos|lugares|plazas)\b"
)
_MONTHS = (r"enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|setiembre|octubre|noviembre|diciembre|"
           r"january|february|march|april|may|june|july|august|september|october|november|december")
_DATE_RE = re.compile(
    rf"\b\d{{1,2}}[/.-]\d{{1,2}}(?:[/.-]\d{{2,4}})?\b|\b\d{{4}}-\d{{2}}-\d{{2}}\b|\b\d{{1,2}}\s+(?:de\s+)?(?:{_MONTHS})\b|"
    rf"\b(?:{_MONTHS})\s+(?:de\s+)?\d{{1,4}}\b|\b(?:{_MONTHS})\s+\d{{1,2}}(?:st|nd|rd|th)?\b"
)
_URGENCY_BASIS_RE = re.compile(
    r"\bporque\b|\bya que\b|\bdebido a\b|\bbecause\b|\bsince we\b|\bcohorte\b|\bcohort\b|\bcupo de \d+\b|"
    r"\bcapacidad (?:de|para) \d+\b|\bsube (?:el precio|a)\b|\bprice (?:goes up|increases)\b"
)
_NEG = r"(?<!sin )(?<!ni )(?<!no )(?<!without )(?<!no fake )(?<!ningun )(?<!ninguna )(?<!ningunos )(?<!ningunas )"
_PROOF_SUBJ = (r"(?:clientes|clientas|usuarios|usuarias|estudios|empresas|negocios|profesionales|alumnos|alumnas|personas|pacientes|"
               r"duenos|casos|comercios|equipos|talleres|restaurantes|clinicas|gimnasios|"
               r"customers|users|businesses|companies|clients|students|people|owners|studios|teams|cases|patients)")
_PROOF_SUBJ_OLD = (r"(?:clientes|usuarios|estudios|empresas|negocios|profesionales|alumnos|personas|customers|users|businesses|"
                   r"companies|clients|students|people)")
_PROOF_NUM_ES = r"(?:\d+|un|una|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez)"
_PROOF_PATTERNS = [
    # "mas de 200 estudios", "+500 clientes", "miles de usuarios"
    r"\b(?:mas de|\+|over|more than|miles de|cientos de|thousands of|hundreds of)\s*[\d.,]*\s*k?\s*" + _PROOF_SUBJ_OLD + r"\b",
    r"\b[\d.,]+\s*k?\+?\s*(?:clientes|usuarios|estudios|empresas|negocios|customers|users|businesses|companies)\s+"
    r"(?:ya\s+)?(?:confian|usan|eligen|trust|use|choose|love)\b",
    # porcentaje de mejora ("40% mas", "30% menos", "20% de ahorro"); el contexto de precio se filtra aparte
    r"(?<![\d.,])\d{1,3}(?:[.,]\d+)?\s?%\s*(?:mas|menos|de aumento|de mejora|more|less|increase|better|fewer|de ahorro)\b",
    # porcentaje aplicado a un sujeto de clientes: "el 87% de los estudios", "87% of our customers"
    r"(?<![\d.,])\d{1,3}(?:[.,]\d+)?\s?%\s*(?:de|of)\s+(?:(?:los|las|nuestros|nuestras|mis|our|the|all)\s+)?(?:\w+\s+){0,2}?"
    + _PROOF_SUBJ + r"\b",
    # "9 de cada 10 clientes", "9 out of 10", "9 in 10 customers"
    r"\b" + _PROOF_NUM_ES + r"\s+de cada\s+(?:\d+|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez)\b",
    r"\b\d+\s+out of\s+(?:every\s+)?(?:\d+|ten|five|three|four|two)\b",
    r"\b\d+\s+in\s+(?:every\s+)?(?:\d+|ten|five|three|four|two)\s+" + _PROOF_SUBJ + r"\b",
    # resultados contados
    r"\b(?:aumentaron|incrementaron|duplicaron|triplicaron|ahorraron|increased|doubled|tripled|saved)\b[^.!?\n]{0,40}\d",
    # "pasaron de 10 a 30 reservas", "went from 10 to 30 bookings"
    r"\bpas(?:o|aron|amos)\s+de\s+\d[\d.,]*\s*(?:\w+\s+){0,2}?a\s+\d[\d.,]*",
    r"\bwent from\s+\d[\d.,]*\s*(?:\w+\s+){0,2}?to\s+\d[\d.,]*",
    # caso con nombre: "nuestro cliente Juan Perez logro ...", "a customer of ours doubled ..."
    r"\b(?:nuestr[oa]s?|un|una|mi|mis)\s+(?:cliente|clienta|alumno|alumna|usuario|usuaria|paciente|socio|socia)s?\s+"
    r"(?:\w+\s+){0,3}?(?:paso|pasaron|logro|lograron|consiguio|consiguieron|aumento|aumentaron|redujo|redujeron|ahorro|ahorraron|"
    r"duplico|duplicaron|triplico|triplicaron|facturo|facturaron|gano|ganaron|vendio|vendieron|crecio|crecieron|llego|llegaron)\b",
    r"\b(?:our|a|one of our|my)\s+(?:client|customer|user|student|patient)\s+(?:\w+\s+){0,3}?"
    r"(?:went from|increased|doubled|tripled|saved|achieved|got|reached|grew|booked|made|earned|cut|reduced)\b",
    # testimonios y sinonimos
    _NEG + r"\btestimonio\w*\b", _NEG + r"\btestimonial\w*\b",
    r"\b(?:nuestros |mis )?clientes (?:dicen|opinan|cuentan)\b", r"\bcustomers (?:say|love)\b",
    _NEG + r"\bcasos? de exito\b", _NEG + r"\bsuccess stor(?:y|ies)\b", _NEG + r"\bcase stud(?:y|ies)\b",
    _NEG + r"\bresenas\b", _NEG + r"\b(?:customer |client |user )?reviews\b", _NEG + r"\bcalificaciones\b",
    _NEG + r"\bratings\b", r"\b(?:5|five|4[.,]\d)[- ]stars?\b",
    r"\b\d(?:[.,]\d)?\s?(?:/\s?5|estrellas|stars)\b", r"\b(?:el|la) (?:n[uo]mero 1|#1)\b", r"#1\b", r"\bthe (?:#1|number one)\b",
    # cita entre comillas con atribucion a una persona (fold convierte « » y comillas curvas en ")
    r"\"[^\"\n]{4,240}\"[\s,]*[-—–~]+\s*\w+",
    r"\"[^\"\n]{4,240}\"[\s,]*(?:dice|dijo|comenta|comento|cuenta|conto|says|said|writes|wrote)\s+\w+",
    r"\b(?:dice|dijo|comenta|cuenta|says|said|writes)\s+\w+(?:\s+\w+){0,2}\s*:\s*\"[^\"\n]{4,240}\"",
]
_PROOF_RES = [re.compile(p) for p in _PROOF_PATTERNS]
# El "N% mas/menos" o "N% de ahorro" en contexto de precio/descuento/preventa es una oferta de precio, no prueba.
_PRICE_CTX_RE = re.compile(
    r"\b(?:pagas?|pagar|pagan|pagaras|pago|pagos|precio|precios|descuento|descuentos|dto|off|preventa|presale|pre-venta|"
    r"fundador|fundadores|lanzamiento|pay|pays|paying|price|prices|discount|cheaper|early[- ]bird|founders?|"
    r"ahorras|ahorra tu|ahorrar|costo|cuesta|cuotas?|suscripcion|mensualidad)\b")
_PRICE_PCT_RE = re.compile(r"\d\s?%\s*(?:mas|menos|de ahorro|more|less)\b")
_SOURCE_RE = re.compile(
    r"\bfuente\s*:|\bsource\s*:|\bsegun\b|\baccording to\b|\b(?:datos|estudio|encuesta|informe) (?:de|del|interno)\b|"
    r"\bn\s?=\s?\d+|\[\d+\]|\bverificad[oa] por\b|\bverified by\b|\bauditad[oa]\b"
)
_PRESALE_DELIVERY_RE = re.compile(
    rf"(?:{_DATE_RE.pattern})|\bentrega\w*\s+(?:el|en|a partir del?|antes del?|desde)\s+\w+|\bse entrega\w*\b|"
    rf"\bships?\s+(?:on|by|in)\b|\bdelivery\s+(?:on|by|date)\b|\bfecha de entrega\b|\bdisponible (?:el|a partir del?|desde)\b"
)
_PRESALE_REFUND_RE = re.compile(r"\breembols\w*|\bdevoluci\w*|\bdevolvemos\b|\brefund\w*|\bmoney[- ]back\b")


# Texto publicable = texto plano: sin etiquetas, esquemas ejecutables ni manejadores de eventos.
_MARKUP_RE = re.compile(r"<[^>\n]{0,200}>?|[<>]|\bjavascript\s*:|\bdata\s*:\s*text/html|\bon[a-z]{3,20}\s*=|&#?\w{1,10};", re.I)

_DEBT_WORD_RE = re.compile(r"\b(?:deudas?|debts?)\s*$")
_RECEIVABLE_AFTER = re.compile(r"^\s*(?:pendientes|por cobrar|a cobrar|impagas?|vencidas?|atrasadas?|morosas?|de (?:tus )?clientes|outstanding|overdue)")
_RECEIVABLE_BEFORE = re.compile(r"\b(?:cobra\w*|reclama\w*|recupera\w*|gestiona\w*|collect\w*|recover\w*|chase|chasing)\s+$")


def _is_receivable_debt(ftext: str, m: "re.Match[str]") -> bool:
    """'Cobra tus deudas pendientes' habla de cuentas por cobrar del negocio, no de las deudas personales del
    lector: se degrada a warn. 'Olvida tus deudas' / 'tus deudas' sin ese contexto sigue bloqueando."""
    if not _DEBT_WORD_RE.search(m.group(0)):
        return False
    if _RECEIVABLE_AFTER.search(ftext[m.end(): m.end() + 30]):
        return True
    # el verbo de cobranza precede a "tus deudas": "cobra tus deudas"
    return bool(_RECEIVABLE_BEFORE.search(ftext[max(0, m.start() - 25): m.start()]))


def _add(out: list[dict[str, str]], rule_id: str, severity: str, match: str, reason: str) -> None:
    m = (match or "").strip()[:160]
    if not any(v["rule_id"] == rule_id and v["match"] == m for v in out):
        out.append({"rule_id": rule_id, "severity": severity, "match": m, "reason": reason})


def _refund_context(ftext: str, start: int, end: int, window: int = 45) -> bool:
    return re.search(_REFUND_CTX, ftext[max(0, start - window): end + window]) is not None


def _hundred_is_refund_term(ftext: str, start: int, end: int) -> bool:
    """"100%" adyacente a un termino de reembolso ("reembolso del 100%", "te devolvemos el 100%",
    "100% refund"): describe una condicion, no promete un resultado. Ventana estrecha a proposito:
    "100% efectivo, o te devolvemos el dinero" sigue bloqueando."""
    before = ftext[max(0, start - 30): start]
    after = ftext[end: end + 25]
    return bool(
        re.search(rf"{_REFUND_CTX}\s+(?:completo\s+)?(?:de(?:l)?|of|el|al|por)?\s*(?:el|la)?\s*$", before)
        or re.match(rf"\s*(?:de\s+)?{_REFUND_CTX}", after)
    )


def _ngrams(tokens: list[str], n: int = NGRAM_N) -> set[tuple[str, ...]]:
    return {tuple(tokens[i: i + n]) for i in range(len(tokens) - n + 1)}


def _copied_spans(tokens: list[str], comp_grams: set[tuple[str, ...]], n: int = NGRAM_N) -> list[str]:
    """Spans maximos de tokens del texto que solapan n-gramas de competidores."""
    hit = [False] * len(tokens)
    for i in range(len(tokens) - n + 1):
        if tuple(tokens[i: i + n]) in comp_grams:
            for j in range(i, i + n):
                hit[j] = True
    spans, cur = [], []
    for tok, h in zip(tokens, hit):
        if h:
            cur.append(tok)
        elif cur:
            spans.append(" ".join(cur))
            cur = []
    if cur:
        spans.append(" ".join(cur))
    return spans


def normalize_extra_patterns(extra: Any) -> list[dict[str, Any]]:
    """Acepta ``{"forbidden_patterns": [...]}`` (formato --claims-file del Juez) o la lista directa."""
    if isinstance(extra, dict):
        extra = extra.get("forbidden_patterns", [])
    return [p for p in (extra or []) if isinstance(p, dict) and p.get("pattern")]


def load_claims_file(path: str | Path) -> list[dict[str, Any]]:
    return normalize_extra_patterns(json.loads(Path(path).read_text(encoding="utf-8-sig")))


def claim_text(c: Any) -> str:
    """Texto de una afirmacion aprobada (str o dict con "text")."""
    v = c.get("text") if isinstance(c, dict) else c
    return str(v).strip() if isinstance(v, str) else ""


def _approved_spans(ft: str, approved_claims: Iterable[Any] | None) -> list[tuple[int, int, str]]:
    """Rangos (inicio, fin, texto) de ``ft`` ocupados por apariciones literales (comparacion con ``fold``) de
    afirmaciones aprobadas por el operador."""
    spans: list[tuple[int, int, str]] = []
    for c in approved_claims or []:
        raw = claim_text(c)
        fc = fold(raw)
        if not fc:
            continue
        i = ft.find(fc)
        while i != -1:
            spans.append((i, i + len(fc), raw))
            i = ft.find(fc, i + 1)
    return spans


def load_approved_claims(path: str | Path) -> list[dict[str, str]]:
    """JSON: lista de ``{"text": "...", "source": "..."}``. ``source`` es obligatorio y no vacio. ValueError si no."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise ValueError(f"--approved-claims: no se pudo leer {path}: {exc}")
    if isinstance(data, dict):
        data = data.get("approved_claims", data.get("claims"))
    if not isinstance(data, list) or not data:
        raise ValueError("--approved-claims: se espera una lista JSON no vacia de {text, source}")
    out: list[dict[str, str]] = []
    for i, it in enumerate(data):
        if not isinstance(it, dict) or not claim_text(it):
            raise ValueError(f"--approved-claims: el item {i} no tiene 'text'")
        src = str(it.get("source") or "").strip()
        if not src:
            raise ValueError(f"--approved-claims: el item {i} ('{claim_text(it)[:40]}') no tiene 'source' (obligatorio y no vacio)")
        out.append({"text": claim_text(it), "source": src})
    return out


def lint_text(
    text: Any,
    competitor_texts: Iterable[str] | None = None,
    brand_names: Iterable[str] | None = None,
    extra_patterns: Any = None,
    is_presale: bool = False,
    _comp_grams: set[tuple[str, ...]] | None = None,
    urgency_basis: bool | None = None,
    proof_strict: bool = False,
    approved_claims: Iterable[Any] | None = None,
) -> dict[str, Any]:
    """Aplica todas las reglas a ``text``. ``ok`` es False si hay al menos una violacion ``block``.

    ``urgency_basis=False`` (lo pasa ``lint_kit`` cuando la oferta no declara base real de urgencia) eleva la
    urgencia sin base a ``block`` (``urgency_false_in_kit``). Con None/True sigue en ``warn``."""
    raw = str(text or "")
    ft = fold(raw)
    out: list[dict[str, str]] = []

    for m in _MARKUP_RE.finditer(raw):
        _add(out, "html_markup", "block", m.group(0),
             "Marcado HTML/JS en copy publicable: el quiz y los reportes lo insertan en paginas (XSS). Solo texto plano.")

    for rx in _PERSONAL_RE:
        for m in rx.finditer(ft):
            sev = "warn" if _is_receivable_debt(ft, m) else "block"
            _add(out, "personal_attribute", sev, m.group(0),
                 "Atributo personal en segunda persona (politica de Meta): no afirmar ni insinuar salud, finanzas "
                 "personales, edad, religion, orientacion u otros atributos del lector. Hablar del negocio o del problema."
                 + (" (Ambiguo: si son deudas de clientes del negocio, decir 'cobros pendientes de tus clientes'.)" if sev == "warn" else ""))

    for rx, fwd, qty in ((_RESULT_RE, True, False), (_RESULT_RE_REV, False, False),
                         (_QTY_RE, True, True), (_QTY_RE_REV, False, True)):
        for m in rx.finditer(ft):
            if _setup_window(ft, m, fwd, qty):
                continue
            _add(out, "timed_result", "block", m.group(0),
                 "Resultado con plazo: Meta y la nota legal prohiben prometer resultados en un tiempo dado.")
    for m in _INCOME_RE.finditer(ft):
        _add(out, "income_claim", "block", m.group(0), "Promesa de ingresos/ganancias: no permitida.")
    if not any(v["rule_id"] == "timed_result" for v in out):
        for rx in (_MULTIPLIER_RE, _TIMES_RE):
            for m in rx.finditer(ft):
                _add(out, "outcome_multiplier", "block", m.group(0),
                     "Promesa de multiplicar un resultado sin respaldo ('3 veces mas', 'duplica tus ventas'): "
                     "reformular como mecanismo o capacidad, sin cifra de mejora.")

    for rx, label in _ABSOLUTE_RE:
        for m in rx.finditer(ft):
            if label in ("garantizado", "guaranteed") and _refund_context(ft, m.start(), m.end()) \
                    and not re.search(r"result|exito|success|ventas|sales|ingres|income|clientes|leads",
                                      ft[m.start(): m.end() + 30]):
                continue  # "garantizamos la devolucion del importe" es un termino de reembolso
            if label == "100%" and _hundred_is_refund_term(ft, m.start(), m.end()):
                continue  # "reembolso del 100%" describe el termino de reembolso, no una promesa
            _add(out, "absolute_claim", "block", m.group(0),
                 f"Absoluto prohibido ({label}). Para reversion de riesgo usar un termino concreto: "
                 "'reembolso completo dentro de 30 dias si ...'.")

    urg_matches = list(_URGENCY_RE.finditer(ft))
    if urg_matches:
        if urgency_basis is False:
            # La oferta no declara urgencia (solo el operador puede declararla): una fecha o un "porque" dentro del
            # propio copy NO la justifica.
            for m in urg_matches:
                _add(out, "urgency_false_in_kit", "block", m.group(0),
                     "La oferta no declara base real de urgencia (solo el operador puede declararla con --urgency-type/"
                     "--urgency-basis): quitar la escasez/urgencia del copy. No sirve agregar una fecha o un motivo en el texto.")
        elif not (_DATE_RE.search(ft) or _URGENCY_BASIS_RE.search(ft)):
            for m in urg_matches:
                _add(out, "urgency_unbased", "warn", m.group(0),
                     "Escasez/urgencia sin base declarada: indicar fecha concreta o el motivo real (cupo operativo, cierre de cohorte).")

    approved_spans = _approved_spans(ft, approved_claims)
    used: set[str] = set()
    proof_hits: list["re.Match[str]"] = []
    for rx in _PROOF_RES:
        for m in rx.finditer(ft):
            if _PRICE_PCT_RE.search(m.group(0)) and _PRICE_CTX_RE.search(ft[max(0, m.start() - 45): m.end() + 25]):
                continue  # "pagas 30% menos en la preventa": descuento de precio, no prueba
            hit = next((a for a in approved_spans if a[0] <= m.start() and m.end() <= a[1]), None)
            if hit:
                used.add(hit[2])
                continue
            proof_hits.append(m)
    if proof_strict:
        for m in proof_hits:
            _add(out, "proof_unverified_in_kit", "block", m.group(0),
                 "Prueba social o cifra de resultado en un kit de preventa: el producto aun no tiene clientes, casos ni "
                 "resultados medidos. Quitarla (no agregar fuente ni cifra inventada); solo se admite una afirmacion "
                 "aprobada por el operador con --approved-claims.")
    elif proof_hits and not _SOURCE_RE.search(ft):
        for m in proof_hits:
            _add(out, "proof_unsourced", "warn", m.group(0),
                 "Testimonio o cifra de resultado sin fuente: citar origen verificable o quitarlo. No inventar prueba social.")

    if is_presale:
        if not _PRESALE_DELIVERY_RE.search(ft):
            _add(out, "presale_no_date", "block", "",
                 "Preventa sin fecha de entrega explicita (ej. 'entrega el 15 de febrero de 2027').")
        if not _PRESALE_REFUND_RE.search(ft):
            _add(out, "presale_no_refund", "block", "", "Preventa sin mencion explicita de reembolso.")

    tokens = words(raw)
    grams = _comp_grams if _comp_grams is not None else competitor_ngrams(competitor_texts or [])
    if grams and len(tokens) >= NGRAM_N:
        for span in _copied_spans(tokens, grams):
            _add(out, "copied_ngram", "block", span,
                 f"Copia literal de copy de competidor ({NGRAM_N}+ palabras seguidas). Analizar estructura, no copiar frases.")

    for b in brand_names or []:
        fb = fold(b)
        if len(fb) < 3:
            continue
        pat = r"(?<![a-z0-9])" + r"\s+".join(re.escape(w) for w in fb.split()) + r"(?![a-z0-9])"
        m = re.search(pat, ft)
        if m:
            _add(out, "competitor_brand", "warn", m.group(0), "Mencion de marca de competidor: riesgo legal/marcario.")

    for p in normalize_extra_patterns(extra_patterns):
        try:
            m = re.search(str(p["pattern"]), raw, flags=re.IGNORECASE) or re.search(str(p["pattern"]), ft, flags=re.IGNORECASE)
        except re.error as exc:
            _add(out, "extra_pattern_invalid", "warn", str(p.get("pattern"))[:80], f"Patron invalido: {exc}")
            continue
        if m:
            sev = p.get("severity") if p.get("severity") in ("block", "warn") else "block"
            _add(out, str(p.get("id") or "RULE"), sev, m.group(0), str(p.get("reason") or "Patron prohibido"))

    return {"ok": not any(v["severity"] == "block" for v in out), "violations": out, "approved_used": sorted(used)}


def competitor_ngrams(competitor_texts: Iterable[str]) -> set[tuple[str, ...]]:
    grams: set[tuple[str, ...]] = set()
    for t in competitor_texts or []:
        grams |= _ngrams(words(t))
    return grams


# --------------------------------------------------------------------------- kit


def _s(v: Any) -> str:
    return v.strip() if isinstance(v, str) else ""


def offer_public_texts(offer: dict[str, Any], prefix: str = "offer") -> list[tuple[str, str]]:
    """Textos de una oferta que salen al publico. Excluye evidence/differentiation/avatar (internos)."""
    out: list[tuple[str, str]] = []
    for k in ("name", "dream_outcome", "mechanism"):
        if _s(offer.get(k)):
            out.append((f"{prefix}.{k}", offer[k]))
    g = offer.get("guarantee") or {}
    if isinstance(g, dict) and _s(g.get("terms")):
        out.append((f"{prefix}.guarantee.terms", g["terms"]))
    for i, b in enumerate(offer.get("bonuses") or []):
        t = b if isinstance(b, str) else " ".join(_s(b.get(k)) for k in ("name", "description") if isinstance(b, dict))
        if _s(t):
            out.append((f"{prefix}.bonuses[{i}]", t))
    for i, rung in enumerate(offer.get("ladder") or []):
        if isinstance(rung, dict) and _s(rung.get("name")):
            out.append((f"{prefix}.ladder[{i}].name", rung["name"]))
    u = offer.get("urgency") or {}
    if isinstance(u, dict) and (u.get("type") or "none") != "none" and _s(u.get("real_basis")):
        out.append((f"{prefix}.urgency", f"{u.get('type')}: {u.get('real_basis')}"))
    return out


def concept_public_texts(concept: dict[str, Any], prefix: str) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for i, h in enumerate(concept.get("hooks") or []):
        if _s(h):
            out.append((f"{prefix}.hooks[{i}]", h))
    brief = concept.get("brief") or {}
    for k in ("promise", "proof", "hook_0_3s", "cta", "objection_neutralized"):
        if _s(brief.get(k)):
            out.append((f"{prefix}.brief.{k}", brief[k]))
    return out


def quiz_public_texts(quiz: dict[str, Any], prefix: str = "quiz") -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for k in ("kicker", "title", "subtitle"):
        if _s(quiz.get(k)):
            out.append((f"{prefix}.{k}", quiz[k]))
    for qi, q in enumerate(quiz.get("questions") or []):
        if not isinstance(q, dict):
            continue
        if _s(q.get("text")):
            out.append((f"{prefix}.questions[{qi}].text", q["text"]))
        for oi, o in enumerate(q.get("options") or []):
            if isinstance(o, dict) and _s(o.get("label")):
                out.append((f"{prefix}.questions[{qi}].options[{oi}]", o["label"]))
    for seg in ("qualified", "standard"):
        o = ((quiz.get("offers") or {}).get(seg)) or {}
        for k in ("badge", "headline", "ctaLabel", "vslEmbedNote"):
            if _s(o.get(k)):
                out.append((f"{prefix}.offers.{seg}.{k}", o[k]))
    return out


def publishable_texts(kit: dict[str, Any]) -> list[tuple[str, str]]:
    """``kit`` = ``{"offer": {...}, "concepts": [...], "quiz": {...}}`` (claves opcionales)."""
    out: list[tuple[str, str]] = []
    if isinstance(kit.get("offer"), dict):
        out += offer_public_texts(kit["offer"])
    for i, c in enumerate(kit.get("concepts") or []):
        if isinstance(c, dict):
            out += concept_public_texts(c, f"concepts[{i}]:{c.get('concept_id', i)}")
    if isinstance(kit.get("quiz"), dict):
        out += quiz_public_texts(kit["quiz"])
    for i, t in enumerate(kit.get("texts") or []):
        if _s(t):
            out.append((f"texts[{i}]", t))
    return out


def kit_urgency_basis(kit: dict[str, Any]) -> bool | None:
    """True si el OPERADOR declaro una base real de urgencia (``urgency.source == "operator"`` con type y real_basis);
    False si no (type vacio/none, sin real_basis o sin source=operator); None si el kit no trae oferta."""
    offer = kit.get("offer") if isinstance(kit, dict) else None
    if not isinstance(offer, dict):
        return None
    u = offer.get("urgency")
    if not isinstance(u, dict):
        return False
    typ = _s(u.get("type")).lower()
    # Solo cuenta la urgencia declarada por el operador: lo que escribe el modelo (o un kit viejo sin "source") no.
    return bool(_s(u.get("source")).lower() == "operator" and typ and typ != "none" and _s(u.get("real_basis")))


def lint_kit(
    kit: dict[str, Any],
    competitor_texts: Iterable[str] | None = None,
    brand_names: Iterable[str] | None = None,
    extra_patterns: Any = None,
    is_presale: bool | None = None,
    approved_claims: Iterable[Any] | None = None,
) -> dict[str, Any]:
    """Linta cada texto publicable por separado (con ``proof_strict``: prueba social = block). La regla de preventa se evalua UNA vez sobre el conjunto
    (fecha y reembolso pueden estar en la garantia, el quiz o el brief, no en cada hook)."""
    grams = competitor_ngrams(competitor_texts or [])
    brands = list(brand_names or [])
    basis = kit_urgency_basis(kit)
    items = []
    approved = list(approved_claims or [])
    used: set[str] = set()
    for path, text in publishable_texts(kit):
        r = lint_text(text, brand_names=brands, extra_patterns=extra_patterns, _comp_grams=grams, urgency_basis=basis,
                      proof_strict=True, approved_claims=approved)
        used.update(r["approved_used"])
        items.append({"path": path, "text": text, "ok": r["ok"], "violations": r["violations"]})
    presale = bool(kit.get("presale")) if is_presale is None else bool(is_presale)
    presale_res = None
    if presale:
        blob = "\n".join(t for _, t in publishable_texts(kit))
        g = ((kit.get("offer") or {}).get("guarantee") or {})
        blob += "\n" + " ".join(str(x) for x in (g.get("terms"), kit.get("delivery_date"), (kit.get("offer") or {}).get("delivery_date")) if x)
        pv = [v for v in lint_text(blob, is_presale=True)["violations"] if v["rule_id"].startswith("presale_")]
        presale_res = {"ok": not pv, "violations": pv}
    blocked = [it["path"] for it in items if not it["ok"]]
    counts = {"texts": len(items), "blocked": len(blocked),
              "warnings": sum(1 for it in items for v in it["violations"] if v["severity"] == "warn")}
    ok = not blocked and (presale_res is None or presale_res["ok"])
    return {"ok": ok, "items": items, "blocked_paths": blocked, "presale": presale_res, "counts": counts,
            "approved_used": sorted(used)}


# --------------------------------------------------------------------------- intel.db


def competitor_context(conn: Any, niche_slug: str) -> tuple[list[str], list[str]]:
    """Textos de competidores (titulo/cuerpo de anuncios, transcripts y hooks de teardowns, promesas de
    ofertas observadas) y nombres de marca (``competitors.page_name``) del nicho."""
    texts: list[str] = []
    for r in conn.execute("SELECT title, body FROM ads WHERE niche_slug=?", (niche_slug,)):
        texts += [t for t in (r[0], r[1]) if t and str(t).strip()]
    for r in conn.execute("SELECT hook_0_3s, transcript FROM ad_teardowns WHERE niche_slug=?", (niche_slug,)):
        texts += [t for t in (r[0], r[1]) if t and str(t).strip()]
    for r in conn.execute(
            "SELECT o.promise FROM observed_offers o JOIN landings l ON l.id=o.landing_id WHERE l.niche_slug=?", (niche_slug,)):
        if r[0] and str(r[0]).strip():
            texts.append(r[0])
    for r in conn.execute("SELECT text FROM hooks WHERE niche_slug=? AND source='competitor'", (niche_slug,)):
        if r[0] and str(r[0]).strip():
            texts.append(r[0])
    brands = sorted({r[0] for r in conn.execute("SELECT page_name FROM competitors WHERE niche_slug=?", (niche_slug,))
                     if r[0] and str(r[0]).strip()})
    return list(dict.fromkeys(texts)), brands


# --------------------------------------------------------------------------- CLI


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Linter bloqueante de copy (Meta + anti-copia)")
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--text")
    src.add_argument("--file", help="archivo de texto (o .json de kit con offer/concepts/quiz)")
    ap.add_argument("--niche", help="carga textos y marcas de competidores desde intel.db")
    ap.add_argument("--db")
    ap.add_argument("--presale", action="store_true")
    ap.add_argument("--claims-file", help="JSON {forbidden_patterns:[{id, pattern, reason}]} (formato del Juez)")
    ap.add_argument("--json", action="store_true", help="salida JSON")
    ap.add_argument("--approved-claims", help="JSON [{text, source}] de afirmaciones aprobadas por el operador")
    ap.add_argument("--proof-strict", action="store_true", help="prueba social = block (siempre activo con un kit .json)")
    a = ap.parse_args(argv)
    approved = None
    if a.approved_claims:
        try:
            approved = load_approved_claims(a.approved_claims)
        except ValueError as exc:
            print(f"[ERROR] {exc}", file=sys.stderr)
            return 2

    comp_texts: list[str] = []
    brands: list[str] = []
    if a.niche:
        import intel_db
        conn = intel_db.connect(a.db)
        try:
            comp_texts, brands = competitor_context(conn, a.niche)
        finally:
            conn.close()
    extra = load_claims_file(a.claims_file) if a.claims_file else None

    if a.file:
        p = Path(a.file)
        if not p.exists():
            print(f"[ERROR] No existe {p}", file=sys.stderr)
            return 2
        content = p.read_text(encoding="utf-8-sig")
        kit = None
        if p.suffix.lower() == ".json":
            try:
                kit = json.loads(content)
            except ValueError:
                kit = None
        if isinstance(kit, dict):
            res = lint_kit(kit, comp_texts, brands, extra, is_presale=a.presale or None, approved_claims=approved)
            if a.json:
                print(json.dumps(res, ensure_ascii=False, indent=2))
            else:
                for it in res["items"]:
                    for v in it["violations"]:
                        print(f"[{v['severity'].upper()}] {it['path']} {v['rule_id']}: '{v['match']}' -> {v['reason']}")
                if res.get("presale") and not res["presale"]["ok"]:
                    for v in res["presale"]["violations"]:
                        print(f"[BLOCK] kit {v['rule_id']}: {v['reason']}")
                print("OK" if res["ok"] else "BLOQUEADO")
            return 0 if res["ok"] else 1
        text = content
    else:
        text = a.text
    res = lint_text(text, comp_texts, brands, extra, is_presale=a.presale, proof_strict=a.proof_strict, approved_claims=approved)
    if a.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        for v in res["violations"]:
            print(f"[{v['severity'].upper()}] {v['rule_id']}: '{v['match']}' -> {v['reason']}")
        print("OK" if res["ok"] else "BLOQUEADO")
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
