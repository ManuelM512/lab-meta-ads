#!/usr/bin/env node
import assert from "node:assert/strict";
import { loadConfig, evaluateQuiz, dispatchSelectiveCapi } from "./server.mjs";

const cfg = loadConfig();

// Case 1: Low-intent curious lead -> MUST NOT fire CAPI
const lowEval = evaluateQuiz(cfg, { skus: 0, frequency: 0, tool: 3, role: 2 });
assert.equal(lowEval.isQualified, false);
const lowCapi = await dispatchSelectiveCapi({
  email: "curioso@test.com",
  eventId: "evt_low_1",
  evalResult: lowEval,
  slug: cfg.slug,
});
assert.equal(lowCapi.sent, false);
assert.match(lowCapi.reason, /skipped/i);

// Case 2: Qualified B2B studio -> MUST prepare SHA-256 hashed QualifiedLead payload
const hiEval = evaluateQuiz(cfg, { skus: 2, frequency: 2, tool: 0, role: 0 });
assert.equal(hiEval.isQualified, true);
assert.ok(hiEval.hoursPerMonth >= 50);
const hiCapi = await dispatchSelectiveCapi({
  email: "Director@Estudio.com ",
  phone: "+598 99 123 456",
  eventId: "evt_hi_1",
  evalResult: hiEval,
  slug: cfg.slug,
});
assert.equal(hiCapi.dryRun, true);
assert.equal(hiCapi.payload.data[0].event_name, "QualifiedLead");
assert.equal(hiCapi.payload.data[0].event_id, "evt_hi_1");
assert.equal(hiCapi.payload.data[0].user_data.em[0].length, 64);

console.log("[PASS] Quiz scoring, ROI math, SHA-256 hashing & selective CAPI verified!");
