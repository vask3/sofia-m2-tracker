// Sofia M2 tracker - Cloudflare Worker
// Връща къде са влаковете на М2 в момента (по официалното GTFS разписание).
//
//   GET /          -> 78 hex символа = 13 LED x RRGGBB (LED1 = Обеля ... LED13 = Витоша)
//   GET /?debug=1  -> JSON с часа, типа ден и позициите на влаковете

import m2 from "./m2.json";

const TZ = "Europe/Sofia";
const N = 13;

const COLORS = {
  V: [0, 90, 255],   // влак към Витоша - синьо
  O: [255, 110, 0],  // влак към Обеля  - кехлибарено
};
const OVERLAP_INTERVAL_MS = 5000;

const fmt = new Intl.DateTimeFormat("en-GB", {
  timeZone: TZ, year: "numeric", month: "2-digit", day: "2-digit",
  hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23",
});

function sofiaNow(ms) {
  const p = Object.fromEntries(fmt.formatToParts(new Date(ms)).map(x => [x.type, x.value]));
  return {
    y: +p.year, m: +p.month, d: +p.day,
    secs: +p.hour * 3600 + +p.minute * 60 + +p.second,
  };
}

const pad = n => String(n).padStart(2, "0");
const ymd = (y, m, d) => `${y}${pad(m)}${pad(d)}`;

function addDays(y, m, d, k) {
  const t = new Date(Date.UTC(y, m - 1, d + k));
  return { y: t.getUTCFullYear(), m: t.getUTCMonth() + 1, d: t.getUTCDate() };
}

// Кой шаблон важи за дадена дата (ако датата липсва в GTFS -> делник/уикенд по ден от седмицата)
function patternFor({ y, m, d }) {
  const key = ymd(y, m, d);
  let name = m2.dates[key];
  if (!name) {
    const wd = new Date(Date.UTC(y, m - 1, d)).getUTCDay(); // 0 = неделя
    name = (wd === 0 || wd === 6) ? "weekend" : "weekday";
  }
  return { name, data: m2.patterns[name] };
}

// Влаковете, които са на линията в секунда t спрямо началото на дадения ден на шаблона.
// pos е 0..12 по линията, 0 = Обеля, 12 = Витоша.
function activeTrains(pattern, t) {
  const out = [];
  for (const dir of ["V", "O"]) {
    const off = m2.travel[dir];
    const last = off[N - 1];
    for (const dep of pattern.data[dir]) {
      const e = t - dep;
      if (e < 0 || e > last) continue;
      let i = 0;
      while (i < N - 2 && off[i + 1] <= e) i++;
      const frac = (e - off[i]) / (off[i + 1] - off[i]);
      const p = i + frac;
      // курсовете към Обеля са подредени от Витоша към Обеля
      out.push({ dir, pos: dir === "V" ? p : (N - 1) - p });
    }
  }
  return out;
}

function trainsNow(ms) {
  const now = sofiaNow(ms);
  const today = { y: now.y, m: now.m, d: now.d };
  const yest = addDays(now.y, now.m, now.d, -1);
  const trains = [
    ...activeTrains(patternFor(today), now.secs),
    // курсове, тръгнали вчера преди полунощ и още пътуващи (времената в GTFS стигат до ~24:42)
    ...activeTrains(patternFor(yest), now.secs + 86400),
  ];
  return { now, trains, pattern: patternFor(today).name };
}

function render(trains, nowMs) {
  const led = Array.from({ length: N }, () => ({ V: 0, O: 0 }));
  const alternatingDir = Math.floor(nowMs / OVERLAP_INTERVAL_MS) % 2 === 0 ? "V" : "O";

  for (const t of trains) {
    const lo = Math.floor(t.pos);
    const hi = Math.min(N - 1, lo + 1);
    const w = t.pos - lo;
    led[lo][t.dir] += 1 - w;
    if (hi !== lo) led[hi][t.dir] += w;
  }

  return led.map(({ V, O }) => {
    const dir = V > 0 && O > 0 ? alternatingDir : V > 0 ? "V" : O > 0 ? "O" : null;
    if (!dir) return [0, 0, 0];

    const brightness = Math.min(1, dir === "V" ? V : O);
    return COLORS[dir].map(channel => Math.round(channel * brightness));
  });
}

const hex = led => led.map(rgb => rgb.map(v => v.toString(16).padStart(2, "0")).join("")).join("");

export default {
  async fetch(request) {
    const url = new URL(request.url);
    const nowMs = Date.now();
    const { now, trains, pattern } = trainsNow(nowMs);
    const led = render(trains, nowMs);

    if (url.searchParams.has("debug")) {
      return Response.json({
        sofia_time: `${ymd(now.y, now.m, now.d)} ${pad(Math.floor(now.secs / 3600))}:${pad(Math.floor(now.secs % 3600 / 60))}:${pad(now.secs % 60)}`,
        pattern,
        trains: trains.map(t => ({ dir: t.dir === "V" ? "към Витоша" : "към Обеля", pos: +t.pos.toFixed(2) })),
        hex: hex(led),
      }, { headers: { "cache-control": "no-store" } });
    }

    return new Response(hex(led) + "\n", {
      headers: { "content-type": "text/plain; charset=utf-8", "cache-control": "no-store" },
    });
  },
};
