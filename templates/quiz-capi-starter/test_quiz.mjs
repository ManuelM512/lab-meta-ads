import assert from "node:assert/strict";
import {
  buildCapiPayload,
  buildFbc,
  dispatchSelectiveCapi,
  evaluateQuiz,
  loadConfig,
  normalizePhoneWithCountry,
  sha256Norm,
} from "./server.mjs";

const cfg = loadConfig();

// 1. Low-score lead must NOT fire Meta CAPI
const lowEval = evaluateQuiz(cfg, { skus: 0, frequency: 0, tool: 3, role: 2 });
assert.equal(lowEval.isQualified, false);
assert.equal(lowEval.maxScore, 120);
const lowCapi = await dispatchSelectiveCapi({
  email: "curioso@example.com",
  phone: "099111222",
  countryCode: "598",
  eventId: "evt_low",
  evalResult: lowEval,
  slug: cfg.slug,
});
assert.equal(lowCapi.sent, false);
assert.match(lowCapi.reason, /below qualification/i);

// 2. Explicit E.164 phone normalization (never silently corrupt ES/AR numbers with 598)
assert.equal(normalizePhoneWithCountry("099 123-456", "598"), "59899123456");
assert.equal(normalizePhoneWithCountry("612 345 678", "34"), "34612345678");
assert.equal(normalizePhoneWithCountry("+54 9 11 5555-6666", "598"), "5491155556666");
assert.equal(normalizePhoneWithCountry("612 345 678", ""), "612345678");
const builtFbc = buildFbc("", "IwAR12345XYZ", 1700000000000);
assert.equal(builtFbc, "fb.1.1700000000000.IwAR12345XYZ");

// 3. Qualified lead builds realistic value = LTV * close_rate ($1800 * 0.25 = $450), NOT inflated monthlyWaste*2
const hiEval = evaluateQuiz(cfg, { skus: 3, frequency: 2, tool: 0, role: 0 });
assert.equal(hiEval.isQualified, true);
assert.equal(hiEval.estimatedLtvUsd, 1800);
assert.equal(hiEval.closeRate, 0.25);
assert.equal(hiEval.expectedLeadValueUsd, 450);

const payload = buildCapiPayload({
  email: "Director@Estudio.com",
  phone: "612 345 678",
  countryCode: "34",
  fbclid: "IwAR999",
  fbp: "fb.1.1700000000.555444",
  eventId: "evt_hi",
  sourceUrl: "https://quiz.example.com/",
  evalResult: hiEval,
  slug: cfg.slug,
});
const ev = payload.data[0];
assert.equal(ev.event_name, "QualifiedLead");
assert.equal(ev.event_id, "evt_hi");
assert.equal(ev.user_data.em[0], sha256Norm("director@estudio.com"));
assert.equal(ev.user_data.ph[0], sha256Norm("34612345678"));
assert.ok(ev.user_data.fbc.startsWith("fb.1.") && ev.user_data.fbc.endsWith(".IwAR999"));
assert.equal(ev.user_data.fbp, "fb.1.1700000000.555444");
assert.equal(ev.custom_data.value, 450);

console.log(
  `[PASS] Quiz v2 verified: maxScore=${hiEval.maxScore}, expectedLeadValue=$${hiEval.expectedLeadValueUsd} (LTV $${hiEval.estimatedLtvUsd} x ${hiEval.closeRate}), E.164 & fbc/fbp!`
);
