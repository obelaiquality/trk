// Dates in free text (the next step, an event note) and the one date format of the UI.
// Pure functions: no DOM, no app state, so `node trk/ui/dates-test.mjs` tests them. The caller passes today as YYYY-MM-DD.
// View only: these functions build HTML from the stored text and never change it. Every piece of text is escaped.
// Formats found: 2026-12-03 [11:14], 3 Dec [2026] [11:14], Mon 30 Nov 11:14, Dec 3 [2026], 18:51 UTC, 11:14 SAST.
// A day with no year takes the year nearest to today (a weekday, when given, picks among the near years).
// A token that is not a real date (31 Feb, 2026-13-01, 25:10) stays plain text.
// Every pattern is linear in the input: no nested repeats, bounded digit runs.
const ESC = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ESC[c]);

export const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const MONTHS_LONG = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
export const WEEKDAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
const WEEKDAYS_LONG = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];
// zone abbreviations and their offsets from UTC in minutes (only unambiguous ones; others stay plain text)
export const ZONES = { UTC: 0, GMT: 0, SAST: 120, CAT: 120, EAT: 180, WAT: 60, CET: 60, CEST: 120, BST: 60, EST: -300, EDT: -240, PST: -480, PDT: -420 };

const MON = 'Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|Sept?(?:ember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?';
const WD = 'Mon(?:day)?|Tue(?:s(?:day)?)?|Wed(?:nesday)?|Thu(?:r(?:s(?:day)?)?)?|Fri(?:day)?|Sat(?:urday)?|Sun(?:day)?';
const TZ = Object.keys(ZONES).join('|');
const TIME = `(\\d{1,2}):(\\d{2})(?!\\d)(?::\\d{2}(?!\\d))?(?:\\s?(${TZ})\\b)?`;
const ORD = '(?:st|nd|rd|th)?';
// groups: ISO y m d hh mm tz | DMY wd d mon y hh mm tz | MDY wd mon d y hh mm tz | time hh mm tz
const RE = new RegExp([
  `\\b(\\d{4})-(\\d{2})-(\\d{2})(?!\\d)(?:[T ]${TIME})?`,
  `\\b(?:(${WD})\\.?,?\\s)?(\\d{1,2})${ORD}\\s(${MON})\\b\\.?(?:,?\\s(\\d{4})(?!\\d))?(?:,?\\s(?:at\\s)?${TIME})?`,
  `\\b(?:(${WD})\\.?,?\\s)?(${MON})\\b\\.?\\s(\\d{1,2})${ORD}(?!\\d)(?:,?\\s(\\d{4})(?!\\d))?(?:,?\\s(?:at\\s)?${TIME})?`,
  `\\b${TIME}`,
].join('|'), 'g');

const monIndex = (s) => MONTHS.indexOf(s.slice(0, 3));
const wdIndex = (s) => (s ? WEEKDAYS.indexOf(s.slice(0, 3)) : -1);
const pad = (n) => String(n).padStart(2, '0');
const isoOf = (y, m, d) => `${y}-${pad(m + 1)}-${pad(d)}`;
const realDay = (y, m, d) => m >= 0 && m < 12 && d >= 1 && d <= new Date(Date.UTC(y, m + 1, 0)).getUTCDate();
const dayNum = (iso) => Date.UTC(Number(iso.slice(0, 4)), Number(iso.slice(5, 7)) - 1, Number(iso.slice(8, 10))) / 86400000;
const dow = (iso) => new Date(iso + 'T00:00:00Z').getUTCDay();

// the year for a day given without one: the nearest to today; a weekday picks among last, this and next year when one matches
export function pickYear(m, d, today, wd = -1) {
  const ty = Number(today.slice(0, 4));
  let cands = [ty - 1, ty, ty + 1].filter((y) => realDay(y, m, d));
  if (wd >= 0) { const hit = cands.filter((y) => dow(isoOf(y, m, d)) === wd); if (hit.length) cands = hit; }
  if (!cands.length) return null;
  return cands.reduce((a, b) => (Math.abs(dayNum(isoOf(b, m, d)) - dayNum(today)) < Math.abs(dayNum(isoOf(a, m, d)) - dayNum(today)) ? b : a));
}

function timeOf(hh, mm, tz) {
  if (hh == null) return null;
  const h = Number(hh), mi = Number(mm);
  if (h > 23 || mi > 59) return undefined;  // not a time: the whole token is plain text
  return { hh: h, mm: mi, tz: tz || '' };
}

// all date and time tokens in the text, in order: {start, end, raw, iso (null for a time alone), time {hh, mm, tz} or null}
export function findDates(text, today) {
  const s = String(text ?? ''); const out = [];
  RE.lastIndex = 0; let m;
  while ((m = RE.exec(s))) {
    const g = m.slice(1); let iso = null, time = null;
    if (g[0]) {                                  // ISO
      const y = Number(g[0]), mo = Number(g[1]) - 1, d = Number(g[2]);
      if (!realDay(y, mo, d)) continue;
      iso = isoOf(y, mo, d); time = timeOf(g[3], g[4], g[5]);
    } else if (g[7]) {                           // day month
      const d = Number(g[7]), mo = monIndex(g[8]);
      const y = g[9] ? Number(g[9]) : pickYear(mo, d, today, wdIndex(g[6]));
      if (y == null || !realDay(y, mo, d)) continue;
      iso = isoOf(y, mo, d); time = timeOf(g[10], g[11], g[12]);
    } else if (g[14]) {                          // month day
      const d = Number(g[15]), mo = monIndex(g[14]);
      const y = g[16] ? Number(g[16]) : pickYear(mo, d, today, wdIndex(g[13]));
      if (y == null || !realDay(y, mo, d)) continue;
      iso = isoOf(y, mo, d); time = timeOf(g[17], g[18], g[19]);
    } else {                                     // a time alone
      time = timeOf(g[20], g[21], g[22]);
      if (!time) continue;
    }
    if (time === undefined) continue;
    out.push({ start: m.index, end: m.index + m[0].length, raw: m[0], iso, time });
  }
  return out;
}

// ---- the one date format of the UI: "Mon 30 Nov", with the year only when it is not this year; a time as "· 11:14 SAST"
export function fmtDay(iso, today) {
  if (!iso || !/^\d{4}-\d{2}-\d{2}/.test(iso)) return '';
  const d = iso.slice(0, 10), y = d.slice(0, 4);
  return `${WEEKDAYS[dow(d)]} ${Number(d.slice(8, 10))} ${MONTHS[Number(d.slice(5, 7)) - 1]}${today && y !== String(today).slice(0, 4) ? ' ' + y : ''}`;
}
const fmtTime = (t) => `${pad(t.hh)}:${pad(t.mm)}${t.tz ? ' ' + t.tz : ''}`;
export function fmtLong(iso) {
  const d = iso.slice(0, 10);
  return `${WEEKDAYS_LONG[dow(d)]} ${Number(d.slice(8, 10))} ${MONTHS_LONG[Number(d.slice(5, 7)) - 1]} ${d.slice(0, 4)}`;
}
// "today", "yesterday", "tomorrow", "3 days ago", "in 5 days", "about 2 months ago"
export function relDay(iso, today) {
  const n = Math.round(dayNum(iso.slice(0, 10)) - dayNum(today));
  if (n === 0) return 'today'; if (n === -1) return 'yesterday'; if (n === 1) return 'tomorrow';
  const a = Math.abs(n);
  const span = a >= 60 ? `about ${Math.round(a / 30.4)} months` : a >= 14 ? `${Math.round(a / 7)} weeks` : `${a} days`;
  return n < 0 ? `${span} ago` : `in ${span}`;
}
// a time in a named zone, shown in the viewer's zone too (offsetMin: minutes east of UTC, as -Date#getTimezoneOffset())
function localNote(t, offsetMin) {
  if (!t.tz || !(t.tz in ZONES) || offsetMin == null || ZONES[t.tz] === offsetMin) return '';
  const m = ((t.hh * 60 + t.mm - ZONES[t.tz] + offsetMin) % 1440 + 1440) % 1440;
  return ` (${pad(Math.floor(m / 60))}:${pad(m % 60)} your time)`;
}
export function tokenLabel(tok, today) {
  if (!tok.iso) return fmtTime(tok.time);
  return fmtDay(tok.iso, today) + (tok.time ? ' · ' + fmtTime(tok.time) : '');
}
export function tokenTitle(tok, today, offsetMin) {
  if (!tok.iso) return `${fmtTime(tok.time)}${localNote(tok.time, offsetMin)}, no date given`;
  return `${fmtLong(tok.iso)}${tok.time ? ', ' + fmtTime(tok.time) + localNote(tok.time, offsetMin) : ''} · ${relDay(tok.iso, today)}`;
}
export function chip(tok, today, offsetMin) {
  const dt = tok.iso ? tok.iso + (tok.time ? `T${pad(tok.time.hh)}:${pad(tok.time.mm)}` : '') : `${pad(tok.time.hh)}:${pad(tok.time.mm)}`;
  return `<time class="dchip" datetime="${esc(dt)}" title="${esc(tokenTitle(tok, today, offsetMin))}">${esc(tokenLabel(tok, today))}</time>`;
}

// the text as HTML with each date token as one chip; the rest escaped, line breaks kept (the CSS shows them).
// plainAt: the start of a token that already shows as the chip of its list row; it shows as plain formatted text
export function datesHtml(text, today, offsetMin, plainAt = -1) {
  const s = String(text ?? ''); let h = '', at = 0;
  for (const t of findDates(s, today)) {
    h += esc(s.slice(at, t.start)) + (t.start === plainAt ? `<span class="dref" title="${esc(tokenTitle(t, today, offsetMin))}">${esc(tokenLabel(t, today))}</span>` : chip(t, today, offsetMin));
    at = t.end;
  }
  return h + esc(s.slice(at));
}

// ---- index: split the text into clauses and group them by date
// A clause ends at a line break, or after . ; ! ? and a space. A clause with a date starts an entry; a clause with no date
// joins the entry before it (or the lead text, before the first date). Two or more dated entries make a list, newest first.
export function splitClauses(text) {
  return String(text ?? '').split(/\n+|(?<=[.;!?])\s+/).map((c) => c.trim()).filter(Boolean);
}
const LEAD = /^(?:[-*\u2022]\s*)?/;
export function datedEntries(text, today) {
  const lead = [], entries = [];
  for (const c of splitClauses(text)) {
    const tok = findDates(c, today).find((t) => t.iso);
    if (tok) {
      const pre = c.match(LEAD)[0].length;
      let body = c, at = tok.start;
      // a date at the start of the clause moves to the date column with its separator ("30 Nov: X", "- 1 Dec - Y");
      // a date inside the clause stays in the words (at: where it is), and the row shows it as plain text, not a second chip
      if (tok.start === pre) { body = c.slice(tok.end).replace(/^\s*[:\u2013\u2014,-]?\s*/, ''); at = -1; }
      entries.push({ tok, at, key: tok.iso + (tok.time ? `T${pad(tok.time.hh)}:${pad(tok.time.mm)}` : ''), parts: [body], src: [c], i: entries.length });
    } else if (entries.length) { entries[entries.length - 1].parts.push(c); entries[entries.length - 1].src.push(c); }
    else lead.push(c);
  }
  if (entries.length < 2) return null;
  entries.sort((a, b) => (a.key < b.key ? 1 : a.key > b.key ? -1 : a.i - b.i));
  return { lead: lead.join(' '), entries: entries.map((e) => ({ tok: e.tok, at: e.at, key: e.key, src: e.src.join(' '), text: e.parts.filter(Boolean).join(' ').replace(/\s*[;,]$/, '') })) };
}

// the next step in view mode: a dated list when the text has two or more dated clauses, else the text with date chips
export function nextStepHtml(text, today, offsetMin) {
  const idx = datedEntries(text, today);
  if (!idx) return `<div class="nv-text">${datesHtml(text, today, offsetMin)}</div>`;
  return (idx.lead ? `<div class="nv-text">${datesHtml(idx.lead, today, offsetMin)}</div>` : '') +
    `<ol class="dlist" aria-label="Dated steps, newest first">${idx.entries.map((e) => `<li><span class="dl-d">${chip(e.tok, today, offsetMin)}</span><span class="dl-t">${datesHtml(e.text, today, offsetMin, e.at)}</span></li>`).join('')}</ol>`;
}
