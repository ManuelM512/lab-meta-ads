#!/usr/bin/env node
/**
 * Build 05 — Zero-Dependency Quiz Funnel + Value-Based Selective Meta CAPI Server (Node 20+/24).
 *
 * Upgrades implementados (Dossier 08 — P0.3 & P2.9):
 *   - Never optimize Meta Ads for QuizStarted.
 *   - Compute qualification score, monthly hours/USD waste & dynamic segment LTV server-side.
 *   - Normalize phone with country code & SHA-256 hash email/phone per Meta Conversions API spec.
 *   - Send `fbc` (fb.1.<ts>.<fbclid>) and `fbp` in `user_data` for iOS-resilient attribution.
 *   - Fire Meta CAPI `QualifiedLead` ONLY when score >= minQualificationScore with `value = estimatedLtvUsd`.
 *   - Track per-question drop-off (`POST /api/quiz-step`) and forward to Build 07 Command Center.
 *
 * Run: node server.mjs
 */

import crypto from "node:crypto";
import fs from "node:fs";
import http from "node:http";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const PORT = Number(process.env.PORT || 3456);
const META_PIXEL_ID = process.env.META_PIXEL_ID || "";
const META_CAPI_TOKEN = process.env.META_CAPI_TOKEN || "";
const COMMAND_CENTER_URL = (process.env.COMMAND_CENTER_URL || "").replace(/\/$/, "");
const DRY_RUN = (process.env.DRY_RUN ?? "true").toLowerCase() !== "false";

export function loadConfig() {
  return JSON.parse(fs.readFileSync(path.join(__dirname, "quiz.config.json"), "utf8"));
}

export function sha256Norm(value = "") {
  const clean = String(value).trim().toLowerCase();
  return clean ? crypto.createHash("sha256").update(clean).digest("hex") : undefined;
}

export function normalizePhoneWithCountry(phone = "", countryCode = "") {
  const raw = String(phone || "").trim();
  if (!raw) return "";
  const hasPlus = raw.startsWith("+");
  let digits = raw.replace(/[^0-9]/g, "");
  if (!digits) return "";

  const cc = String(countryCode || "").replace(/[^0-9]/g, "");
  const stripTrunkAfterCc = (num, code) => {
    if (!code || !num.startsWith(code)) return num;
    const rest = num.slice(code.length);
    const cleaned = rest.replace(/^0+/, "");
    return rest.startsWith("0") && cleaned.length >= 7 ? `${code}${cleaned}` : num;
  };

  if (hasPlus) {
    return stripTrunkAfterCc(digits, cc);
  }
  // Prefijo internacional 00 (ej. 0054 9 11... o 0034 612...)
  if (digits.startsWith("00") && digits.length >= 10) {
    return stripTrunkAfterCc(digits.slice(2), cc);
  }
  if (!cc) return digits;
  if (digits.startsWith(cc)) {
    const rest = digits.slice(cc.length);
    const cleaned = rest.replace(/^0+/, "");
    if (cleaned.length >= 7) {
      return `${cc}${cleaned}`;
    }
  }
  digits = digits.replace(/^0+/, "");
  return `${cc}${digits}`;
}

export function parseCookie(cookieHeader = "", name = "") {
  if (!cookieHeader || !name) return "";
  const parts = String(cookieHeader).split(";");
  for (const part of parts) {
    const [k, ...rest] = part.trim().split("=");
    if (k === name) return decodeURIComponent(rest.join("="));
  }
  return "";
}

export function buildFbc(fbc = "", fbclid = "", nowMs = Date.now()) {
  if (fbc && String(fbc).trim()) return String(fbc).trim();
  const cleanClid = String(fbclid || "").trim();
  if (!cleanClid) return undefined;
  return cleanClid.startsWith("fb.") ? cleanClid : `fb.1.${nowMs}.${cleanClid}`;
}

export function evaluateQuiz(config, answers = {}) {
  let score = 0;
  let maxScore = 0;
  let hoursPerMonth = 0;
  for (const q of config.questions) {
    const qMax = Math.max(0, ...q.options.map((o) => Number(o.score || 0)));
    maxScore += qMax;
    const idx = Number(answers[q.id]);
    const opt = Number.isInteger(idx) ? q.options[idx] : null;
    if (opt) {
      score += Number(opt.score || 0);
      hoursPerMonth += Number(opt.hoursPerMonth || 0);
    }
  }
  const monthlyUsdWaste = Math.round(hoursPerMonth * Number(config.hourlyCostUsd || 20));
  const isQualified = score >= Number(config.minQualificationScore || 60);
  const template = isQualified ? config.offers.qualified : config.offers.standard;
  const estimatedLtvUsd = Number(template.estimatedLtvUsd || (isQualified ? 1500 : 150));
  const closeRate = Number(template.closeRate ?? (isQualified ? 0.25 : 0.08));
  // Expected lead value for CAPI = LTV * close_rate (monthlyUsdWaste is used for copy/ROI only, never inflates CAPI value)
  const expectedLeadValueUsd = Math.max(1, Math.round(estimatedLtvUsd * closeRate));

  const headline = template.headline
    .replaceAll("{{hours}}", String(hoursPerMonth))
    .replaceAll("{{usd}}", monthlyUsdWaste.toLocaleString("en-US"));

  return {
    score,
    maxScore,
    hoursPerMonth,
    monthlyUsdWaste,
    estimatedLtvUsd,
    closeRate,
    expectedLeadValueUsd,
    isQualified,
    offer: { ...template, headline },
  };
}

export function buildCapiPayload({
  email,
  phone,
  countryCode,
  defaultCountryCode,
  fbc,
  fbclid,
  fbp,
  eventId,
  sourceUrl,
  clientIp,
  userAgent,
  evalResult,
  slug,
}) {
  const userData = {};
  if (email) userData.em = [sha256Norm(email)];
  const normPhone = normalizePhoneWithCountry(phone, countryCode || defaultCountryCode || "");
  if (normPhone) userData.ph = [sha256Norm(normPhone)];
  const resolvedFbc = buildFbc(fbc, fbclid);
  if (resolvedFbc) userData.fbc = resolvedFbc;
  if (fbp) userData.fbp = String(fbp).trim();
  if (clientIp) userData.client_ip_address = clientIp;
  if (userAgent) userData.client_user_agent = userAgent;

  return {
    data: [
      {
        event_name: "QualifiedLead",
        event_time: Math.floor(Date.now() / 1000),
        event_id: eventId,
        action_source: "website",
        event_source_url: sourceUrl || `http://127.0.0.1:${PORT}/`,
        user_data: userData,
        custom_data: {
          quiz_slug: slug,
          offer_id: evalResult.offer?.offerId || "",
          qualification_score: evalResult.score,
          estimated_monthly_usd_waste: evalResult.monthlyUsdWaste,
          estimated_ltv_usd: evalResult.estimatedLtvUsd,
          close_rate: evalResult.closeRate,
          currency: "USD",
          value: evalResult.expectedLeadValueUsd,
        },
      },
    ],
  };
}

export async function dispatchSelectiveCapi(params) {
  if (!params.evalResult.isQualified) {
    return { sent: false, reason: "Lead below qualification threshold — CAPI skipped intentionally" };
  }
  const requireConsent = params.requireCookieConsent !== false;
  if (requireConsent && params.marketingConsent !== true) {
    return {
      sent: false,
      skippedByConsent: true,
      reason: "Marketing consent not granted — Meta CAPI skipped intentionally",
    };
  }
  const payload = buildCapiPayload(params);
  if (DRY_RUN || !META_PIXEL_ID || !META_CAPI_TOKEN) {
    return { sent: false, dryRun: true, reason: "DRY_RUN active or Meta credentials unset", payload };
  }
  const url = `https://graph.facebook.com/v21.0/${META_PIXEL_ID}/events?access_token=${encodeURIComponent(META_CAPI_TOKEN)}`;
  const resp = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const body = await resp.json();
  return { sent: resp.ok, status: resp.status, response: body };
}

async function forwardToCommandCenter(eventBody) {
  if (!COMMAND_CENTER_URL) return { forwarded: false };
  try {
    const ccRes = await fetch(`${COMMAND_CENTER_URL}/api/ingest/quiz-event`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(eventBody),
    });
    return { forwarded: ccRes.ok, status: ccRes.status };
  } catch (err) {
    return { forwarded: false, error: String(err) };
  }
}

export function createServer() {
  const indexHtml = fs.readFileSync(path.join(__dirname, "public", "index.html"), "utf8");
  const themeCssPath = path.resolve(__dirname, "..", "..", "reportes", "theme.css");
  const themeCss = fs.existsSync(themeCssPath) ? fs.readFileSync(themeCssPath, "utf8") : "";

  return http.createServer(async (req, res) => {
    const url = new URL(req.url || "/", `http://${req.headers.host || "localhost"}`);

    if (req.method === "GET" && url.pathname === "/") {
      res.writeHead(200, { "Content-Type": "text/html; charset=utf-8" });
      return res.end(indexHtml);
    }
    if (req.method === "GET" && url.pathname === "/theme.css") {
      res.writeHead(200, { "Content-Type": "text/css; charset=utf-8" });
      return res.end(themeCss);
    }
    if (req.method === "GET" && url.pathname === "/api/config") {
      res.writeHead(200, { "Content-Type": "application/json; charset=utf-8" });
      return res.end(JSON.stringify(loadConfig()));
    }
    if (req.method === "POST" && url.pathname === "/api/quiz-step") {
      let raw = "";
      for await (const chunk of req) raw += chunk;
      const body = JSON.parse(raw || "{}");
      const config = loadConfig();
      const requireConsent = config.requireCookieConsent !== false;
      const hasConsent = !requireConsent || body.marketingConsent === true;
      const fbc = hasConsent ? buildFbc(body.fbc || parseCookie(req.headers.cookie, "_fbc"), body.fbclid) : "";
      const fbp = hasConsent ? (body.fbp || parseCookie(req.headers.cookie, "_fbp") || "") : "";
      const sync = await forwardToCommandCenter({
        session_id: body.sessionId || `step_${Date.now()}`,
        ad_id: body.utm_content || body.ad_id || "ORGANIC_DIRECT",
        fbclid: hasConsent ? (body.fbclid || "") : "",
        fbc: fbc || "",
        fbp,
        step: body.step || "quiz_start",
        score: Number(body.score || 0),
        roi_usd_month: Number(body.roi_usd_month || 0),
        is_qualified: false,
      });
      res.writeHead(200, { "Content-Type": "application/json; charset=utf-8" });
      return res.end(JSON.stringify({ ok: true, step: body.step, commandCenterSync: sync }));
    }
    if (req.method === "POST" && url.pathname === "/api/submit-quiz") {
      let raw = "";
      for await (const chunk of req) raw += chunk;
      const body = JSON.parse(raw || "{}");
      const config = loadConfig();
      const evalResult = evaluateQuiz(config, body.answers);
      const eventId = body.eventId || `quiz_${crypto.randomUUID()}`;
      const requireConsent = config.requireCookieConsent !== false;
      const hasConsent = !requireConsent || body.marketingConsent === true;
      const fbc = hasConsent ? buildFbc(body.fbc || parseCookie(req.headers.cookie, "_fbc"), body.fbclid) : undefined;
      const fbp = hasConsent ? (body.fbp || parseCookie(req.headers.cookie, "_fbp") || "") : "";
      const effCountry = body.countryCode ?? config.defaultCountryCode ?? "";
      const normPhone = normalizePhoneWithCountry(body.phone, effCountry);

      const capi = await dispatchSelectiveCapi({
        email: body.email,
        phone: body.phone,
        countryCode: effCountry,
        fbc,
        fbclid: hasConsent ? body.fbclid : "",
        fbp,
        eventId,
        sourceUrl: body.sourceUrl,
        clientIp: req.socket.remoteAddress,
        userAgent: req.headers["user-agent"],
        evalResult,
        slug: config.slug,
        requireCookieConsent: requireConsent,
        marketingConsent: hasConsent,
      });

      const commandCenterSync = await forwardToCommandCenter({
        session_id: body.sessionId || eventId,
        ad_id: body.utm_content || body.ad_id || "ORGANIC_DIRECT",
        fbclid: hasConsent ? (body.fbclid || "") : "",
        fbc: fbc || "",
        fbp,
        step: evalResult.isQualified ? "qualified_capi" : "email_captured",
        score: evalResult.score,
        roi_usd_month: evalResult.monthlyUsdWaste,
        lead_name: body.name || "",
        lead_email: body.email || "",
        lead_phone: normPhone,
        company: body.company || "",
        is_qualified: evalResult.isQualified,
      });

      res.writeHead(200, { "Content-Type": "application/json; charset=utf-8" });
      return res.end(JSON.stringify({ eventId, ...evalResult, fbc, fbp, capi, commandCenterSync }));
    }

    res.writeHead(404, { "Content-Type": "text/plain" });
    res.end("Not found");
  });
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const srv = createServer();
  srv.listen(PORT, () => {
    console.log(`[Quiz+CAPI] Running at http://127.0.0.1:${PORT} (DRY_RUN=${DRY_RUN})`);
  });
}
