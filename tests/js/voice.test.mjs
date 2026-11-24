// Pure helpers of src/setuhaul/web/static/js/voice.js (decision D18). Node's built-in test runner,
// no npm packages: `node --test tests/js/` (run from make test via tests/unit/test_voice_js.py).
import { test } from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const V = require("../../src/setuhaul/web/static/js/voice.js");

const voice = (name, lang, localService = false) => ({ name, lang, localService });

test("speakable: only replies that passed the D8 check", () => {
  for (const ok of ["passed", "reworded", "template"]) {
    assert.equal(V.speakable({ reply_check: { result: ok, problems: [] } }), true, ok);
  }
  for (const no of ["not_worded", "PASSED", "", undefined, null, "unknown"]) {
    assert.equal(V.speakable({ reply_check: { result: no } }), false, String(no));
  }
  assert.equal(V.speakable(undefined), false);
  assert.equal(V.speakable(null), false);
  assert.equal(V.speakable({}), false); // trace without reply_check
  assert.equal(V.speakable({ reply_check: null }), false);
});

test("replyLang maps DriverFacts.language to a speech tag", () => {
  assert.equal(V.replyLang("en"), "en-IN");
  assert.equal(V.replyLang("hi"), "hi-IN");
  assert.equal(V.replyLang("hinglish"), V.HINGLISH_TTS);
  assert.equal(V.HINGLISH_TTS, "hi-IN"); // laptop check 2026-11-24: Google हिन्दी reads Latin Hinglish well
  assert.equal(V.replyLang(undefined), "en-IN"); // trace facts omit the default "en"
  assert.equal(V.replyLang("pa"), null); // not a supported reply language: never guess
  assert.equal(V.replyLang("bho"), null);
});

test("LANGS lists English and Hindi/Hinglish", () => {
  assert.deepEqual(
    V.LANGS.map((l) => l.code),
    ["en-IN", "hi-IN"],
  );
});

test("pickVoice matches the full tag first", () => {
  const voices = [voice("Hindi generic", "hi"), voice("Google हिन्दी", "hi-IN"), voice("UK", "en-GB")];
  assert.equal(V.pickVoice(voices, "hi-IN").name, "Google हिन्दी");
  assert.equal(V.pickVoice(voices, "HI-in").name, "Google हिन्दी"); // case-insensitive
  assert.equal(V.pickVoice([voice("Android", "hi_IN")], "hi-IN").name, "Android");
});

test("pickVoice falls back to the primary subtag", () => {
  const voices = [voice("US", "en-US"), voice("Lekha", "hi-IN")];
  assert.equal(V.pickVoice(voices, "en-IN").name, "US");
  assert.equal(V.pickVoice([voice("Hindi", "hi")], "hi-IN").name, "Hindi");
});

test("pickVoice never falls back to another language", () => {
  const english = [voice("US", "en-US", true), voice("Rishi", "en-IN", true)];
  assert.equal(V.pickVoice(english, "hi-IN"), null);
  assert.equal(V.pickVoice(english, "pa-IN"), null);
  assert.equal(V.pickVoice([], "en-IN"), null);
  assert.equal(V.pickVoice(undefined, "en-IN"), null);
  assert.equal(V.pickVoice(english, ""), null);
  assert.equal(V.pickVoice([voice("Hindi", "hi-IN")], "h"), null); // "h" is not "hi"
});

test("pickVoice prefers localService on a tie, else list order", () => {
  const net = voice("Google हिन्दी", "hi-IN", false);
  const local = voice("Lekha", "hi-IN", true);
  assert.equal(V.pickVoice([net, local], "hi-IN").name, "Lekha");
  assert.equal(V.pickVoice([net, voice("Other", "hi-IN", false)], "hi-IN").name, "Google हिन्दी");
  // an exact-tag network voice still beats a primary-subtag local voice
  assert.equal(V.pickVoice([voice("Hindi", "hi", true), net], "hi-IN").name, "Google हिन्दी");
});

test("cleanForSpeech keeps digits, times, docks and words", () => {
  assert.equal(
    V.cleanForSpeech("Dock D2 · Gate 11:50 · Unload 12:00"),
    "Dock D2 Gate 11:50 Unload 12:00",
  );
  const hi = "डॉक D2 बुक हो गया। गेट पर 11:50 तक पहुँचें। अनलोडिंग 12:00 बजे शुरू होगी।";
  assert.equal(V.cleanForSpeech(hi), hi);
  assert.equal(
    V.cleanForSpeech("Reply 1, 2 or 3. SHP1006 → D4 13:00"),
    "Reply 1, 2 or 3. SHP1006 D4 13:00",
  );
});

test("cleanForSpeech strips emoji and read-aloud symbols", () => {
  assert.equal(V.cleanForSpeech("✅ Booked! 🚚 D2 at 12:00 👍🏽"), "Booked! D2 at 12:00");
  assert.equal(V.cleanForSpeech("• *Dock* D1  →  _13:00_ 🔊"), "Dock D1 13:00");
  assert.equal(V.cleanForSpeech("👨‍👩‍👧 hi ❤️"), "hi");
  assert.equal(V.cleanForSpeech(""), "");
  assert.equal(V.cleanForSpeech(undefined), "");
});

test("errorText has a line for every recognition error code", () => {
  const codes = [
    "not-allowed",
    "service-not-allowed",
    "no-speech",
    "audio-capture",
    "network",
    "aborted",
    "language-not-supported",
    "unsupported",
  ];
  const fallback = V.errorText("something-new");
  assert.match(fallback, /type instead/i);
  for (const code of codes) {
    const line = V.errorText(code);
    assert.equal(typeof line, "string");
    assert.notEqual(line, fallback, code);
    assert.match(line, /type instead/i, code);
  }
  assert.equal(
    V.errorText("not-allowed"),
    "Microphone blocked. Allow it in the address bar, or type instead.",
  );
  assert.equal(V.errorText("service-not-allowed"), V.errorText("not-allowed"));
  assert.match(V.errorText("network"), /internet/);
  assert.equal(V.errorText(undefined), fallback);
});
