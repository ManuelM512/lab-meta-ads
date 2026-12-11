#!/usr/bin/env node
/**
 * Build 05 — Zero-Dependency Quiz Funnel + Selective Meta CAPI Server (Node 20+/24).
 *
 * Based on notas/quiz-funnels-y-vsl.md:
 *   - Never optimize Meta Ads for QuizStarted.
 *   - Compute qualification score & monthly hours/USD ROI server-side.
 *   - Hash email/phone (SHA-256) per Meta Conversions API spec.
 *   - Fire Meta CAPI `QualifiedLead` ONLY when score >= minQualificationScore,
 *     with shared `event_id` for browser Pixel <-> Server CAPI deduplication.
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

export function evaluateQuiz(config, answers = {}) {
  let score = 0;
  let hoursPerMonth = 0;
  for (const q of config.questions) {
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
  const headline = template.headline
    .replaceAll("{{hours}}", String(hoursPerMonth))
    .replaceAll("{{usd}}", monthlyUsdWaste.toLocaleString("en-US"));

  return {
    score,
    hoursPerMonth,
    monthlyUsdWaste,
    isQualified,
    offer: { ...template, headline },
  };
}

export function buildCapiPayload({ email, phone, eventId, sourceUrl, clientIp, userAgent, evalResult, slug }) {
  const userData = {};
  if (email) userData.em = [sha256Norm(email)];
  if (phone) userData.ph = [sha256Norm(phone.replace(/[^0-9]/g, ""))];
  if (clientIp) userData.client_ip_address = clientIp;
  if (userAgent) userData.client_user_agent = userAgent;

  return {
    data: [
      {
        event_name: "QualifiedLead",
        event_time: Math.floor(Date.now() / 1000),
        event_id: eventId,
        action_source: "website",
        event_source_url: sourceUrl || "http://localhost:3456/",
        user_data: userData,
        custom_data: {
          quiz_slug: slug,
          qualification_score: evalResult.score,
          estimated_monthly_usd_waste: evalResult.monthlyUsdWaste,
          currency: "USD",
          value: evalResult.isQualified ? 100 : 10,
        },
      },
    ],
  };
}

export async function dispatchSelectiveCapi(params) {
  if (!params.evalResult.isQualified) {
    return { sent: false, reason: "Lead below qualification threshold — CAPI skipped intentionally" };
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
    if (req.method === "POST" && url.pathname === "/api/submit-quiz") {
      let raw = "";
      for await (const chunk of req) raw += chunk;
      const body = JSON.parse(raw || "{}");
      const config = loadConfig();
      const evalResult = evaluateQuiz(config, body.answers);
      const eventId = body.eventId || `quiz_${crypto.randomUUID()}`;
      const capi = await dispatchSelectiveCapi({
        email: body.email,
        phone: body.phone,
        eventId,
        sourceUrl: body.sourceUrl,
        clientIp: req.socket.remoteAddress,
        userAgent: req.headers["user-agent"],
        evalResult,
        slug: config.slug,
      });

      let commandCenterSync = { forwarded: false };
      if (COMMAND_CENTER_URL) {
        try {
          const ccRes = await fetch(`${COMMAND_CENTER_URL}/api/ingest/quiz-event`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              session_id: eventId,
              ad_id: body.utm_content || body.ad_id || "ORGANIC_DIRECT",
              fbclid: body.fbclid || "",
              step: evalResult.isQualified ? "qualified_capi" : "email_captured",
              score: evalResult.score,
              roi_usd_month: evalResult.monthlyUsdWaste,
              lead_name: body.name || "",
              lead_email: body.email || "",
              company: body.company || "",
              is_qualified: evalResult.isQualified,
            }),
          });
          commandCenterSync = { forwarded: ccRes.ok, status: ccRes.status };
        } catch (err) {
          commandCenterSync = { forwarded: false, error: String(err) };
        }
      }

      res.writeHead(200, { "Content-Type": "application/json; charset=utf-8" });
      return res.end(JSON.stringify({ eventId, ...evalResult, capi, commandCenterSync }));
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
