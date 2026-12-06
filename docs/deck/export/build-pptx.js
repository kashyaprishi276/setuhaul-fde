// SetuHaul mentor deck → editable .pptx. Mirrors the Claude Slides deck (project/slides/*.html):
// same order, words, colours and speaker notes (read from each slide's <aside>).
const fs = require("fs");
const path = require("path");
const pptxgen = require("pptxgenjs");
const { applyTheme } = require(process.env.SKILL + "/scripts/apply_theme.js");

const SRC = process.env.DECK; // .../project
const OUT = process.env.OUT;
const HERE = __dirname;

const THEME = {
  name: "SetuHaul",
  headFontFace: "Arial",
  bodyFontFace: "Arial",
  colors: {
    dk1: "14213D", lt1: "F5F2EA", dk2: "4A5568", lt2: "EAE4D6",
    accent1: "A84F12", accent2: "2457A6", accent3: "F0A868", accent4: "9CC2F5",
    accent5: "C3CCDB", accent6: "1E2D4F", hlink: "2457A6", folHlink: "A84F12",
  },
};
const HEX = { ink: "14213D", paper: "F5F2EA", paper2: "EAE4D6", body: "4A5568", warm: "A84F12", cold: "2457A6", warmLt: "F0A868", soft: "C3CCDB", card: "FBF9F4", cardDark: "1E2D4F", wordsBg: "F7E6D6", codeBg: "DCE6F5", rule: "C9C2B2" };
const MONO = "Courier New";

const pres = new pptxgen();
pres.layout = "LAYOUT_WIDE"; // 13.333 × 7.5 in; the HTML canvas is 1920 × 1080 px → 144 px per inch
pres.title = "SetuHaul late-truck service: mentor deck";
pres.author = "Rishi · Aakash · Jugaad Logistic";
pres.theme = { headFontFace: THEME.headFontFace, bodyFontFace: THEME.bodyFontFace };
const C = pres.SchemeColor;

const px = (v) => v / 144;
const M = px(128); // margin
const CW = px(1664); // content width
const FOOT_Y = px(1080 - 64 - 36);

/* Layouts: one per background. Eyebrow, title and footer are placeholders filled by name. */
const BG = {
  PAPER: { bg: HEX.paper, eyebrow: C.accent1, title: C.text1, foot: C.text2 },
  ALT: { bg: HEX.paper2, eyebrow: C.accent1, title: C.text1, foot: C.text2 },
  DARK: { bg: HEX.ink, eyebrow: C.accent3, title: C.background1, foot: C.accent5 },
  BLUE: { bg: HEX.cold, eyebrow: "FFE2C4", title: C.background1, foot: "E3ECFA" },
};
for (const [name, b] of Object.entries(BG)) {
  pres.defineSlideMaster({
    title: name,
    background: { color: b.bg },
    objects: [
      { placeholder: { options: { name: "eyebrow", type: "body", x: M, y: M - 0.08, w: CW, h: 0.3, fontFace: MONO, fontSize: 12, charSpacing: 1, color: b.eyebrow, margin: 0, valign: "top" }, text: "" } },
      { placeholder: { options: { name: "title", type: "title", x: M, y: px(200), w: CW, h: 1.15, fontSize: 36, bold: true, color: b.title, margin: 0, valign: "top", align: "left", lineSpacingMultiple: 0.95 }, text: "" } },
      { placeholder: { options: { name: "foot", type: "body", x: M, y: FOOT_Y, w: CW - 0.6, h: 0.3, fontFace: MONO, fontSize: 11, color: b.foot, margin: 0, valign: "top" }, text: "" } },
    ],
    slideNumber: { x: px(1920 - 128) - 0.5, y: FOOT_Y, w: 0.5, h: 0.3, fontFace: MONO, fontSize: 11, color: b.foot, align: "right" },
  });
}

/* Speaker notes = the slide's <aside>. Optional: SCRIPT=<path to a markdown file kept outside the repo> puts
   "## N · Name · SPEAKER · m:ss" sections (each after <!-- slide: id -->) before the notes. */
const SCRIPT = process.env.SCRIPT ? fs.readFileSync(process.env.SCRIPT, "utf8") : null;
function script(id) {
  const parts = SCRIPT.split(/<!-- slide: ([\w-]+) -->/);
  const i = parts.indexOf(id);
  if (i < 0) throw new Error("no script for slide " + id);
  const lines = parts[i + 1].trim().split("\n");
  const [, num, name, who, time] = lines[0].match(/^## (\d+) · (.+?) · (RISHI|AAKASH) · ([\d:]+)$/);
  const body = lines.slice(1).join("\n").trim()
    .split(/\n\s*\n/).map((p) => p.replace(/\s*\n\s*/g, " ").replace(/\*/g, "")).join("\n\n");
  return `${who} · ${time} · slide ${num}, ${name}\n\n${body}`;
}
function notes(id) {
  const html = fs.readFileSync(path.join(SRC, "slides", id + ".html"), "utf8");
  const m = html.match(/<aside>([\s\S]*?)<\/aside>/);
  const facts = m ? m[1].trim() : "";
  if (!SCRIPT) return facts;
  return script(id) + (facts ? "\n\n— Backup facts for questions —\n" + facts : "");
}
let sectionTitle = null;
function slide(id, layout, { eyebrow, title, foot, section } = {}) {
  if (section) { pres.addSection({ title: section }); sectionTitle = section; }
  const s = pres.addSlide({ masterName: layout, sectionTitle });
  if (eyebrow) s.addText(eyebrow.toUpperCase(), { placeholder: "eyebrow" });
  if (title) s.addText(title, { placeholder: "title" });
  if (foot) s.addText(foot, { placeholder: "foot" });
  s.addNotes(notes(id));
  return s;
}
const T = (s, text, o) => s.addText(text, { isTextBox: true, margin: 0, valign: "top", color: C.text1, fontSize: 16, ...o });

/* A card: tinted box with an 8 px top rule (the HTML deck's .card). items: [text, opts] in order. */
function card(s, { x, y, w, h, rule = HEX.ink, dark = false, items, name }) {
  s.addShape(pres.shapes.RECTANGLE, { x, y, w, h, fill: { color: dark ? HEX.cardDark : HEX.card }, line: { type: "none" }, objectName: name });
  s.addShape(pres.shapes.RECTANGLE, { x, y, w, h: px(8), fill: { color: rule }, line: { type: "none" } });
  const pad = px(36);
  const runs = [];
  items.forEach(([text, o], i) => runs.push({ text, options: { breakLine: i < items.length - 1, paraSpaceAfter: 8, ...o } }));
  T(s, runs, { x: x + pad, y: y + pad + px(8), w: w - 2 * pad, h: h - 2 * pad - px(8), color: dark ? C.background1 : C.text1 });
}
const num = (t, dark) => [t, { fontSize: 60, bold: true, color: dark ? C.background1 : C.text1 }];
const numM = (t) => [t, { fontSize: 36, bold: true }];
const label = (t, dark) => [t, { fontSize: 16, color: dark ? C.background1 : C.text1 }];
const note = (t, dark) => [t, { fontSize: 12, color: dark ? C.accent5 : C.text2 }];
const h3 = (t, dark) => [t, { fontSize: 22, bold: true, color: dark ? C.background1 : C.text1 }];

/* Tables: header row bold, hairline rules. */
function table(s, head, rows, { x = M, y, w = CW, colW, fontSize = 13, color = HEX.ink, rule = HEX.rule, name }) {
  const b = { type: "solid", pt: 0.75, color: rule };
  const cell = (t, bold) => ({ text: t, options: { bold, fontSize, color, border: [b, b, b, b], margin: [4, 8, 4, 8], valign: "middle" } });
  s.addTable([head.map((t) => cell(t, true)), ...rows.map((r) => r.map((t) => cell(t, false)))], { x, y, w, colW: colW.map((f) => f * w), objectName: name });
}
function arrow(s, x, y, w, h, color = HEX.ink) {
  s.addShape(pres.shapes.RIGHT_ARROW, { x, y, w, h, fill: { color }, line: { type: "none" } });
}

/* ---------- 1. cover ---------- */
{
  const s = slide("cover", "DARK", { section: "The problem" });
  T(s, "FDE CHALLENGE · SETUHAUL DRIVER EXCEPTION SERVICE · 6 DEC 2026", { x: M, y: M - 0.08, w: CW, h: 0.3, fontFace: MONO, fontSize: 12, charSpacing: 1, color: C.accent3 });
  T(s, "Ten drivers, one dock slot, exactly one booking.", { x: M, y: 2.0, w: CW, h: 2.2, fontSize: 60, bold: true, color: C.background1, lineSpacingMultiple: 0.95, objectName: "Cover title" });
  T(s, "A late-truck rebooking service where code decides capacity and the AI only reads and writes words. That is why it can’t double-book, and we can prove it.", { x: M, y: 4.35, w: px(1400), h: 0.9, fontSize: 16, color: C.accent5 });
  T(s, "Rishi · Aakash", { x: M, y: FOOT_Y - 0.5, w: 4, h: 0.3, fontSize: 12, color: C.accent5 });
  T(s, "Jugaad Logistic", { x: M, y: FOOT_Y - 0.2, w: 4, h: 0.3, fontSize: 14, bold: true, color: C.background1, objectName: "Team name" });
  T(s, "setuhaul-fde-demo.fly.dev", { x: M + CW - 5.7, y: FOOT_Y - 0.2, w: 5, h: 0.3, fontSize: 12, fontFace: MONO, color: C.accent5, align: "right" });
}

/* ---------- 2. problem ---------- */
{
  const s = slide("problem", "PAPER", { eyebrow: "The problem underneath", title: "Late drivers are the surface. Contention for a few compatible docks is the problem.", foot: "Snapshot: 4 Aug 2026, 10:15 IST · 2 facilities · 21 shipments" });
  const y = 2.8, h = 2.85, g = px(32), w = (CW - 2 * g) / 3;
  card(s, { x: M, y, w, h, name: "Card messages", items: [num("20–35"), label("driver messages in 30 minutes, handled by 5 coordinators"), note("Brief, p. 1")] });
  card(s, { x: M + w + g, y, w, h, name: "Card contention", items: [num("5 → 2"), label("five late trucks chasing two nearby noon slots at Jaipur"), note("Scenario L4: SHP1006, SHP1009, SHP1012, SHP1013, SHP1014")] });
  card(s, { x: M + 2 * (w + g), y, w, h, name: "Card yard", items: [num("3 of 3"), label("trucks already in the yard at 10:15 with no booking they can still meet"), note("SHP1003, SHP1004, SHP1005 · eval/results/baseline.json")] });
}

/* ---------- 3. data ---------- */
{
  const s = slide("data", "PAPER", { eyebrow: "What the data told us · top 4 of 30 audit findings", title: "Promises are already breaking.", foot: "audit/findings.md: 30 findings (A01–A30), 13 clean checks, each with a numbered SQL query" });
  table(s, ["#", "Finding", "Evidence"], [
    ["1", "No one is told when nothing can be done: the evening reefer case went to an email address that doesn’t exist.", "A22, A30"],
    ["2", "Two loads are booked on docks too weak for them; the old chat assistant proposed one.", "A15 · APT1014A"],
    ["3", "All 3 yard trucks have no usable booking at 10:15, yet only 8 of 56 usable slots are booked.", "baseline.json"],
    ["4", "The “available slots” view lists 17 unusable slots. We never read it.", "A14 · D9"],
  ], { y: 2.2, colW: [0.08, 0.62, 0.3], fontSize: 15, name: "Findings table" });
}

/* ---------- 4. decides ---------- */
{
  const s = slide("decides", "ALT", { section: "The design", eyebrow: "Who decides what", title: "The agent holds no decision anywhere.", foot: "RAPID table: docs/problem-definition.md · priority policy is open question U2" });
  table(s, ["Decision", "Who decides"], [
    ["Two drivers promised the same capacity", "Nobody. The answer is always no: a database unique index inside a guarded transaction"],
    ["The rules: priority, hold time, dock fit", "Head of operations and the warehouse planner. Code applies them; the planner can override"],
    ["Booking one option", "The driver: nothing is booked without an explicit “yes”"],
    ["No feasible slot, or a start after 21:00", "Code finds there is none, never the model (D27). The planner decides; a coordinator acts on a complete hand-off"],
    ["Penalties, compensation, customer promises", "Head of operations. Out of scope for the service"],
  ], { y: 2.2, colW: [0.44, 0.56], fontSize: 15, name: "Decision rights table" });
}

/* ---------- 5. architecture ---------- */
{
  const s = slide("architecture", "PAPER", { eyebrow: "Architecture", title: "Model words, code decides.", foot: "Python 3.12 · SQLite · FastAPI · Claude via OpenRouter (D13) · decisions D1, D7, D8, D27" });
  const y = 2.2, h = 3.7, aw = 0.7, g = 0.2, w = (CW - aw - 2 * g) / 2;
  const lane = (x, bg, stripe, tag, tagColor, items, name) => {
    s.addShape(pres.shapes.RECTANGLE, { x, y, w, h, fill: { color: bg }, line: { type: "none" }, objectName: name });
    s.addShape(pres.shapes.RECTANGLE, { x, y, w: px(10), h, fill: { color: stripe }, line: { type: "none" } });
    T(s, tag, { x: x + 0.35, y: y + 0.3, w: w - 0.6, h: 0.3, fontFace: MONO, fontSize: 12, charSpacing: 1, color: tagColor });
    T(s, items.map((t, i) => ({ text: t, options: { bullet: true, breakLine: i < items.length - 1, paraSpaceAfter: 6 } })), { x: x + 0.35, y: y + 0.75, w: w - 0.6, h: h - 1.0, fontSize: 16 });
  };
  lane(M, HEX.wordsBg, HEX.warm, "MODEL · WORDS ONLY", C.accent1, ["Pull facts from messy driver text, in English, Hindi or Hinglish", "Pick one tool from the set the thread’s state allows", "Word the reply"], "Model lane");
  arrow(s, M + w + g, y + h / 2 - 0.15, aw, 0.3);
  lane(M + w + aw + 2 * g, HEX.codeBg, HEX.cold, "CODE · DECIDES", C.accent2, ["State machine allows only certain tools", "Feasibility: dock, weight, outages, hours", "Holds and bookings: one guarded transaction", "Reply check: times and docks from code", "Hand-offs: code starts them and sends them to a person who exists"], "Code lane");
}

/* ---------- 6. states ---------- */
{
  const s = slide("states", "ALT", { eyebrow: "State model", title: "Shown is not held. Held is not booked.", foot: "docs/state-model.md · decisions 5, 6, D3, D6" });
  const y = 2.15, ph = 0.6;
  const pill = (x, w, text, o) => s.addText(text, { shape: pres.shapes.ROUNDED_RECTANGLE, rectRadius: 0.08, x, y, w, h: ph, fontFace: MONO, fontSize: 14, align: "center", valign: "middle", margin: 0, ...o });
  pill(M, 3.0, "shown (no claim)", { fill: { color: HEX.card }, line: { color: HEX.body, width: 1.5, dashType: "dash" }, color: C.text2 });
  arrow(s, M + 3.15, y + 0.17, 0.45, 0.26);
  pill(M + 3.75, 2.6, "HOLD · 5 min", { fill: { color: HEX.card }, line: { color: HEX.warm, width: 1.5 }, color: C.accent1 });
  arrow(s, M + 6.5, y + 0.17, 0.45, 0.26);
  pill(M + 7.1, 2.2, "BOOKING", { fill: { color: HEX.ink }, line: { color: HEX.ink, width: 1.5 }, color: C.background1 });
  T(s, [{ text: "A hold ends as " }, { text: "EXPIRED", options: { bold: true } }, { text: " or " }, { text: "RELEASED", options: { bold: true } }, { text: "; a booking ends as " }, { text: "CANCELLED", options: { bold: true } }, { text: " only when a new one replaces it, in the same transaction." }], { x: M, y: 3.0, w: CW, h: 0.4, fontSize: 12, color: C.text2 });
  const cy = 3.6, ch = 2.4, g = px(32), w = (CW - 2 * g) / 3;
  card(s, { x: M, y: cy, w, h: ch, rule: HEX.cold, name: "Card one claim", items: [h3("One claim row per slot"), note("At most one ACTIVE claim per slot, enforced by the database (ux_active_claim_per_slot). One index guards holds, bookings and seed bookings.")] });
  card(s, { x: M + w + g, y: cy, w, h: ch, rule: HEX.cold, name: "Card long unloads", items: [h3("Long unloads claim two slots"), note("A 75-min unload on a 60-min grid claims both slots in one transaction: SHP1005, SHP1009, SHP1014.")] });
  card(s, { x: M + 2 * (w + g), y: cy, w, h: ch, rule: HEX.cold, name: "Card recheck", items: [h3("Re-checked at commit"), note("Every hold and confirm re-runs feasibility on fresh rows inside the transaction. A shown option can still be refused.")] });
}

/* ---------- 7. portal ---------- */
{
  const s = slide("portal", "PAPER", { section: "The product and the proof", eyebrow: "The product · one operations portal", title: "Eight apps. Three can book, all through the same guarded path.", foot: "Live on the real clock: the seed’s dates move to today at start-up and on Reset (D23) · D20–D29" });
  table(s, ["App", "What it does", "Can it change capacity?"], [
    ["Driver", "Trip, appointment, the assistant by chat or voice", "Books, only after a YES"],
    ["Cases", "Hand-offs a person takes, books and resolves (D26)", "Books, same guarded path"],
    ["Shipments", "Today’s loads; plan a new one and code books its dock (D25, D29)", "Books, same guarded path; no slot → a case"],
    ["Docks", "Every dock, every hour, Jaipur and Gurugram, with code’s verdict per cell (D28)", "Read-only"],
    ["Analytics", "Overview and Integrity; each number names its source (D20)", "Read-only"],
    ["Timeline", "A booking replayed: Driver, AI, Code, Database, Person", "Read-only"],
    ["What-if", "Code’s verdicts re-run for another ETA, no model (D22)", "Read-only"],
    ["Lab", "10–50 drivers race one slot on a throwaway copy (D21)", "Throwaway copy only"],
  ], { y: 2.8, colW: [0.16, 0.58, 0.26], fontSize: 13, name: "Portal apps table" });
}

/* ---------- 8. demo ---------- */
{
  const s = slide("demo", "DARK", { eyebrow: "Live demo · setuhaul-fde-demo.fly.dev/driver", title: "Two drivers, one slot.", foot: "Real clock, best 10:00–19:00 IST · DRV006 must name Jaipur · backup: docs/ui/build-screens/round4/" });
  const y = 2.2, iw = px(464), ih = px(580);
  s.addShape(pres.shapes.RECTANGLE, { x: M, y, w: iw, h: ih, fill: { color: HEX.cardDark }, line: { type: "none" } });
  s.addImage({ path: path.join(HERE, "demo.png"), x: M, y, w: iw, h: ih, sizing: { type: "contain", w: iw, h: ih }, altText: "Driver app for DRV013, Kailash Gurjar: he picked Dock D1 at 14:00, the assistant says another truck just took it and offers D2, D3 and D4 at 14:00", objectName: "Driver app screenshot" });
  const steps = [
    "① DRV006 / SHP1006 and DRV013 / SHP1013 open the Driver app in two tabs and tell the assistant they are late.",
    "② Both pick option 1, the same slot. One hold, then one booking after YES.",
    "③ The other driver hears “another truck just took it” and gets 3 new options (left, 26 Nov, 12:33).",
    "④ Docks shows 1 booking. Timeline replays it to the second: what the AI read, what code decided, which rows changed.",
    "⑤ Then DRV015 / SHP1015, the evening reefer: no safe slot, so a person gets the case on /cases.",
  ];
  const x = M + iw + px(64);
  T(s, steps.map((t, i) => ({ text: t, options: { breakLine: i < steps.length - 1, paraSpaceAfter: 14 } })), { x, y, w: M + CW - x, h: ih, fontSize: 14, color: C.accent5 });
}

/* ---------- 9. integrity ---------- */
{
  const s = slide("integrity", "BLUE", { eyebrow: "Integrity proof", foot: "make integrity · eval/results/integrity.json · each one-slot race: 1 CONFIRMED, rest refused" });
  T(s, "0", { x: M, y: 1.45, w: 3.2, h: 2.6, fontSize: 180, bold: true, color: C.background1, objectName: "Zero" });
  T(s, "double bookings", { x: M, y: 4.05, w: 3.6, h: 0.5, fontSize: 22, bold: true, color: C.background1 });
  T(s, "in 335 concurrent races across 5 race types", { x: M, y: 4.6, w: 3.4, h: 0.8, fontSize: 16, color: "E3ECFA" });
  table(s, ["Race", "Runs", "Conflicts"], [
    ["10 trucks confirm one slot at once", "100", "0"],
    ["50 trucks confirm one slot at once", "10", "0"],
    ["75-min truck vs two single-slot trucks", "100", "0"],
    ["Hold expires during confirm", "100", "0"],
    ["Retries and duplicate messages", "25", "0"],
  ], { x: M + 4.2, y: 2.0, w: CW - 4.2, colW: [0.58, 0.21, 0.21], fontSize: 15, color: HEX.paper, rule: "7FA3DA", name: "Race results table" });
}

/* ---------- 10. lab ---------- */
{
  const s = slide("lab", "ALT", { eyebrow: "Break it yourself · /lab", title: "Don’t take our 0 on trust. Race it live.", foot: "decision D21 · src/setuhaul/lab/ · tests/integration/test_lab.py · one run at a time, capped at 50 drivers" });
  const y = 2.2, h = 2.55, g = px(32), w = (CW - 2 * g) / 3;
  card(s, { x: M, y, w, h, rule: HEX.cold, name: "Card live run", items: [numM("1 · 9 · 0"), label("booked · refused · conflicts, 10 drivers on one slot"), note("Live on Fly, 25 Nov, 7 of 7 invariants held, 0 paid calls")] });
  card(s, { x: M + w + g, y, w, h, rule: HEX.cold, name: "Card fifty", items: [numM("1 of 50"), label("50 drivers confirm one slot at the same instant"), note("test_race_50_drivers_books_exactly_one · SLOT-JAI-048")] });
  card(s, { x: M + 2 * (w + g), y, w, h, rule: HEX.cold, name: "Card duplicates", items: [numM("1 + 1"), label("20 copies of one message: one hold, one booking"), note("test_duplicates_20_messages_create_one_hold_and_one_booking")] });
  T(s, "Each run uses a throwaway copy of the live database, deleted afterwards. The demo’s rows are unchanged after every run, checked by a checksum test. No AI model is in the path: the same code the chat uses decides.", { x: M, y: 5.05, w: px(1400), h: 1.0, fontSize: 16, color: C.text2 });
}

/* ---------- 11. before-after ---------- */
{
  const s = slide("before-after", "PAPER", { eyebrow: "Before vs after, on the same 4 Aug snapshot", title: "No promise we can’t keep.", foot: "eval/results/baseline.json · metrics.json (6 scenarios, 13 conversations) · demo-run2/demo.json" });
  table(s, ["Measure", "Before", "With the service"], [
    ["Bookings that break a dock or weight rule", "1 of 2 (APT1014A)", "0 of 2"],
    ["No-slot cases reaching a real person", "0 (A22)", "1 of 1, marked urgent"],
    ["Driver messages to a usable answer (median)", "n/a", "2"],
    ["Clarifying questions per conversation", "n/a", "median 0, max 2"],
    ["Solved without a coordinator", "n/a", "9 of 9"],
    ["Same scenarios with the live model", "n/a", "4 of 6 outcomes, 0 rule breaks"],
  ], { y: 2.2, colW: [0.46, 0.27, 0.27], fontSize: 15, name: "Before and after table" });
}

/* ---------- 12. handoff ---------- */
{
  const s = slide("handoff", "ALT", { eyebrow: "When nothing works · scenario L6", title: "No safe slot means a person gets everything at once.", foot: "Never “escalated” into the void (A22) · decision 10 · escalation.py" });
  const y = 2.8, h = 2.7, g = px(32), w1 = (CW - g) * 0.4, w2 = (CW - g) * 0.6;
  card(s, { x: M, y, w: w1, h, rule: HEX.warm, name: "Driver message card", items: [["DRV015 · 16:30", { fontFace: MONO, fontSize: 12, color: C.accent1 }], ["“Evening traffic. ETA 6:30. Can the reefer unload tonight?”", { fontSize: 22, bold: true }], note("Code reads 6:30 as 18:30. Reefer dock D5 is down for maintenance 18:00–22:00 (DEVT002).")] });
  card(s, { x: M + w1 + g, y, w: w2, h, rule: HEX.cold, name: "Hand-off card", items: [["HAND-OFF · PERISHABLE_URGENT · URGENT", { fontFace: MONO, fontSize: 12, color: C.accent2 }], label("SHP1015 · dairy · REEFER · 15,000 kg · ETA 18:30"), note("Recommended: decide within 30 minutes whether to approve an after-hours unload, divert, or keep the truck refrigerated overnight."), note("Sent to the shift manager (CON003) · DELIVERED · opens as a case on /cases")] });
}

/* ---------- 13. cases ---------- */
{
  const s = slide("cases", "PAPER", { eyebrow: "Human review · /cases", title: "A person picks the slot. Code books it.", foot: "SHP1015 at a typed 15:50: 2 fit, 66 refused · decision D26 · no AI model on this page" });
  const y = 2.2, iw = px(820), ih = px(446);
  s.addShape(pres.shapes.RECTANGLE, { x: M, y: y - px(8), w: iw, h: px(8), fill: { color: HEX.cold }, line: { type: "none" } });
  s.addImage({ path: path.join(HERE, "cases.png"), x: M, y, w: iw, h: ih, sizing: { type: "contain", w: iw, h: ih }, altText: "Cases page for SHP1015 re-ranked for gate time 15:50: D5 16:00 and D5 17:00 fit, each with a Book button; 66 slots refused", objectName: "Cases screenshot" });
  const items = [
    ["Take.", " One guarded update. A second reviewer gets “Already taken”."],
    ["Book.", " The driver flow’s own hold and confirm, re-checked at commit, saved as a coordinator booking."],
    ["Approve.", " A slot that starts after 21:00 or ends after close needs the manager’s tick and reason, at hold and again at commit. An infeasible slot is never booked."],
    ["Hand back.", " The driver sends a new time and nobody has taken the case: code closes it, audited, and the agent offers slots again (D27). A case a person took stays theirs."],
    ["Tell.", " The driver sees a code-built confirmation. Every action is idempotent, audited and on the Timeline."],
  ];
  const runs = [];
  items.forEach(([b, t], i) => { runs.push({ text: b, options: { bold: true, color: C.text1, paraSpaceAfter: 10 } }); runs.push({ text: t, options: { breakLine: i < items.length - 1 } }); });
  const x = M + iw + px(56);
  T(s, runs, { x, y: y - 0.05, w: M + CW - x, h: 4.3, fontSize: 13, color: C.text2 });
}

/* ---------- 14. lesson ---------- */
{
  const s = slide("lesson", "ALT", { eyebrow: "Found in the live demo · Dec 2026 · decision D27", title: "“I might be late” got a person, not slots.", foot: "tests/conversation/test_loop_handback.py (written failing first) · 1144 tests · SHP1015 still escalates" });
  table(s, ["What went wrong", "What code does now"], [
    ["The model declared “no slot” without searching: the AI deciding capacity", "The model may escalate only for a driver request, a safety issue or contradictory records. Code refuses any other reason and logs it"],
    ["An escalated chat never came back to the agent", "New details reopen it when code says so. An untaken no-slot case is closed by the agent, audited; a case a person took stays theirs"],
    ["Three vague answers sent a known shipment to a person", "Code searches from the backend ETA and says the slots are based on the planned arrival"],
  ], { y: 2.2, colW: [0.42, 0.58], fontSize: 15, name: "Cause and fix table" });
  T(s, "The capacity layer was right all along. The bug was one place where the model, not code, decided.", { x: M, y: 4.7, w: px(1400), h: 0.7, fontSize: 16, color: C.text2 });
}

/* ---------- 15. beyond ---------- */
{
  const s = slide("beyond", "PAPER", { section: "Beyond the brief and next steps", eyebrow: "Beyond the brief", title: "Measured, not claimed.", foot: "eval/results/multilingual-rescored.json · scheduling.json · decision D18 (voice)" });
  const y = 2.2, h = 3.15, g = px(32), w = (CW - 2 * g) / 3;
  card(s, { x: M, y, w, h, name: "Card multilingual", items: [numM("98.9%"), label("fact extraction in English 100%, Hindi 98.3%, Hinglish 98.3%"), note("“शाहपुरा के बाद ट्रैफिक है। लगभग 11:20 तक पहुँचूँगा।”"), note("36 messages, 174 facts, live model. Raw string score 96.0%. One real miss: “paune ek baje tak”.")] });
  card(s, { x: M + w + g, y, w, h, name: "Card scheduler", items: [numM("2 of 3"), label("cases where first-come scores lower than our scored order"), note("Jaipur: 1860 vs 2145. Scored order keeps more promises (11 vs 13 missed) but yard trucks wait 1005 vs 510 min. A trade-off for the planner.")] });
  card(s, { x: M + 2 * (w + g), y, w, h, name: "Card voice", items: [numM("Voice"), label("speak instead of type, in English, Hindi or Hinglish"), note("Live on the demo, checked on the presenter laptop in Chrome. The transcript is editable and never auto-sent; only replies that passed the reply check are read aloud, in the Hindi voice for Hindi and Hinglish.")] });
}

/* ---------- 16. asks ---------- */
{
  const s = slide("asks", "DARK", { eyebrow: "What we need from SetuHaul, and what’s next" });
  const y = 1.45, h = 3.0, g = px(32), w = (CW - g) / 2;
  card(s, { x: M, y, w, h, dark: true, rule: HEX.warmLt, name: "Card your call", items: [h3("Your call", true), note("U2 · priority when two late trucks want one slot", true), note("U3 · a named night owner per facility", true), note("U4 · hold time (5 min today)", true), note("U5 · does 21:00 mean slot start or unload start?", true), note("U14 · real dock turnover and gate-to-dock time", true)].map(([t, o]) => [t, { ...o, fontSize: o.fontSize === 12 ? 14 : o.fontSize }]) });
  card(s, { x: M + w + g, y, w, h, dark: true, rule: HEX.warmLt, name: "Card roadmap", items: [h3("Roadmap (not built)", true), note("WhatsApp voice notes in and out", true), note("Punjabi and Marathi, with a native-checked test set", true), note("QR gate check-in, “Are you on time?” nudges, driver history", true), note("Live updates across tabs; coordinator messages in Hindi", true), note("Replay on 2–4 weeks of real data before go-live", true)].map(([t, o]) => [t, { ...o, fontSize: o.fontSize === 12 ? 14 : o.fontSize }]) });
  T(s, "Code decides capacity; the AI only reads and writes words.", { x: M, y: 4.95, w: CW, h: 0.6, fontSize: 22, bold: true, color: C.background1 });
}

(async () => {
  await pres.writeFile({ fileName: OUT });
  await applyTheme(OUT, THEME);
  console.log("wrote", OUT);
})();
