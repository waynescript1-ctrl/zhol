/* QR-код итога занятия — свой кодировщик, без библиотек и без сети.
   Байтовый режим (UTF-8), уровень коррекции M, версии 1–15 (выбирается наименьшая подходящая),
   все 8 масок со штрафами по стандарту ISO/IEC 18004.
   window.JolQR.encode(text) → { size, version, mask, get(x, y) } или null, если текст длиннее 412 байт;
   window.JolQR.summaryText(rc) / card(rc) — текст итога занятия (сокращается, пока не влезет) и карточка;
   window.JolQR.svg(qr, opts) — SVG-элемент с белым полем 4 модуля (тихая зона). */
(function () {
  "use strict";

  /* Версия → [кодовых слов всего, коррекции на блок, [[блоков, данных в блоке], …]] — уровень M. */
  const M_TABLE = [null,
    [26, 10, [[1, 16]]], [44, 16, [[1, 28]]], [70, 26, [[1, 44]]], [100, 18, [[2, 32]]],
    [134, 24, [[2, 43]]], [172, 16, [[4, 27]]], [196, 18, [[4, 31]]], [242, 22, [[2, 38], [2, 39]]],
    [292, 22, [[3, 36], [2, 37]]], [346, 26, [[4, 43], [1, 44]]], [404, 30, [[1, 50], [4, 51]]],
    [466, 22, [[6, 36], [2, 37]]], [532, 22, [[8, 37], [1, 38]]], [581, 24, [[4, 40], [5, 41]]], [655, 24, [[5, 41], [5, 42]]]];
  const ALIGN = [null, [], [6, 18], [6, 22], [6, 26], [6, 30], [6, 34], [6, 22, 38], [6, 24, 42], [6, 26, 46], [6, 28, 50],
    [6, 30, 54], [6, 32, 58], [6, 34, 62], [6, 26, 46, 66], [6, 26, 48, 70]];
  /* До 15-й версии (412 байт, 77 модулей): занятие из 3–5 задач с выводами ученика в 10-ю версию
     (213 байт, это ≈100 букв кириллицы) не помещается. 77 + 8 модулей поля × 4 px = 340 px — код
     читается камерой телефона с экрана 1280; длиннее — текст сокращается (summaryText). */
  const MAX_VERSION = 15;

  /* ---------- GF(256), полином 0x11D */
  const EXP = new Array(512), LOG = new Array(256);
  for (let i = 0, x = 1; i < 255; i++) { EXP[i] = x; LOG[x] = i; x <<= 1; if (x & 256) x ^= 0x11D; }
  for (let i = 255; i < 512; i++) EXP[i] = EXP[i - 255];
  const mul = (a, b) => (a && b ? EXP[LOG[a] + LOG[b]] : 0);

  function rsGenerator(n) {
    let g = [1];
    for (let i = 0; i < n; i++) {
      const next = new Array(g.length + 1).fill(0);
      for (let j = 0; j < g.length; j++) { next[j] ^= g[j]; next[j + 1] ^= mul(g[j], EXP[i]); }
      g = next;
    }
    return g;
  }
  function rsRemainder(data, n) {
    const gen = rsGenerator(n);
    const res = new Array(n).fill(0);
    for (const b of data) {
      const f = b ^ res.shift();
      res.push(0);
      for (let i = 0; i < n; i++) res[i] ^= mul(gen[i + 1], f);
    }
    return res;
  }

  function utf8(text) { return Array.from(new TextEncoder().encode(text)); }

  const dataCap = (v) => M_TABLE[v][2].reduce((a, [n, k]) => a + n * k, 0);
  const byteCap = (v) => Math.floor((dataCap(v) * 8 - 4 - (v < 10 ? 8 : 16)) / 8);

  /* ---------- кодовые слова: данные + коррекция, с перемежением блоков */
  function codewords(bytes, v) {
    const bits = [];
    const put = (val, len) => { for (let i = len - 1; i >= 0; i--) bits.push((val >>> i) & 1); };
    put(0b0100, 4);
    put(bytes.length, v < 10 ? 8 : 16);
    bytes.forEach((b) => put(b, 8));
    const cap = dataCap(v) * 8;
    put(0, Math.min(4, cap - bits.length));
    while (bits.length % 8) bits.push(0);
    const data = [];
    for (let i = 0; i < bits.length; i += 8) data.push(parseInt(bits.slice(i, i + 8).join(""), 2));
    for (let pad = 0xEC; data.length < dataCap(v); pad ^= 0xEC ^ 0x11) data.push(pad);

    const ecLen = M_TABLE[v][1];
    const blocks = [];
    let pos = 0;
    M_TABLE[v][2].forEach(([n, k]) => { for (let i = 0; i < n; i++) { const d = data.slice(pos, pos + k); pos += k; blocks.push({ d, e: rsRemainder(d, ecLen) }); } });
    const out = [];
    const maxD = Math.max(...blocks.map((b) => b.d.length));
    for (let i = 0; i < maxD; i++) blocks.forEach((b) => { if (i < b.d.length) out.push(b.d[i]); });
    for (let i = 0; i < ecLen; i++) blocks.forEach((b) => out.push(b.e[i]));
    return out;
  }

  /* ---------- матрица */
  function bch(value, poly, polyLen) {
    let v = value << (polyLen - 1);
    for (let i = 31; i >= polyLen - 1; i--) if ((v >>> i) & 1) v ^= poly << (i - polyLen + 1);
    return v;
  }

  function build(v, cw, mask) {
    const size = 17 + 4 * v;
    const m = Array.from({ length: size }, () => new Array(size).fill(0));
    const fn = Array.from({ length: size }, () => new Array(size).fill(false));
    const set = (x, y, dark) => { m[y][x] = dark ? 1 : 0; fn[y][x] = true; };

    const finder = (cx, cy) => {
      for (let dy = -4; dy <= 4; dy++) for (let dx = -4; dx <= 4; dx++) {
        const x = cx + dx, y = cy + dy;
        if (x < 0 || y < 0 || x >= size || y >= size) continue;
        const d = Math.max(Math.abs(dx), Math.abs(dy));
        set(x, y, d !== 2 && d !== 4);
      }
    };
    finder(3, 3); finder(size - 4, 3); finder(3, size - 4);
    for (let i = 8; i < size - 8; i++) { set(i, 6, i % 2 === 0); set(6, i, i % 2 === 0); }
    const al = ALIGN[v];
    const last = al.length - 1;
    al.forEach((cy, i) => al.forEach((cx, j) => {
      if ((i === 0 && j === 0) || (i === 0 && j === last) || (i === last && j === 0)) return; // углы с поисковыми узорами
      for (let dy = -2; dy <= 2; dy++) for (let dx = -2; dx <= 2; dx++) set(cx + dx, cy + dy, Math.max(Math.abs(dx), Math.abs(dy)) !== 1);
    }));
    // резерв под формат и тёмный модуль
    for (let i = 0; i < 9; i++) { if (!fn[8][i]) set(i, 8, false); if (!fn[i][8]) set(8, i, false); }
    for (let i = 0; i < 8; i++) { set(size - 1 - i, 8, false); set(8, size - 1 - i, false); }
    set(8, size - 8, true);
    // версия (7+)
    if (v >= 7) {
      const bits = (v << 12) | bch(v, 0x1F25, 13);
      for (let i = 0; i < 18; i++) {
        const dark = (bits >>> i) & 1, a = size - 11 + (i % 3), b = Math.floor(i / 3);
        set(a, b, dark); set(b, a, dark);
      }
    }

    // данные: зигзаг снизу вверх парами столбцов справа налево
    const bitsOf = [];
    cw.forEach((b) => { for (let i = 7; i >= 0; i--) bitsOf.push((b >>> i) & 1); });
    let k = 0;
    for (let right = size - 1; right >= 1; right -= 2) {
      if (right === 6) right = 5;
      for (let vert = 0; vert < size; vert++) {
        for (let j = 0; j < 2; j++) {
          const x = right - j;
          const up = ((right + 1) & 2) === 0;
          const y = up ? size - 1 - vert : vert;
          if (fn[y][x]) continue;
          m[y][x] = k < bitsOf.length ? bitsOf[k] : 0;
          k++;
        }
      }
    }

    // маска
    const MASKS = [
      (x, y) => (x + y) % 2 === 0, (x, y) => y % 2 === 0, (x) => x % 3 === 0, (x, y) => (x + y) % 3 === 0,
      (x, y) => (Math.floor(y / 2) + Math.floor(x / 3)) % 2 === 0, (x, y) => ((x * y) % 2) + ((x * y) % 3) === 0,
      (x, y) => (((x * y) % 2) + ((x * y) % 3)) % 2 === 0, (x, y) => (((x + y) % 2) + ((x * y) % 3)) % 2 === 0];
    for (let y = 0; y < size; y++) for (let x = 0; x < size; x++) if (!fn[y][x] && MASKS[mask](x, y)) m[y][x] ^= 1;

    // формат: уровень M = 00
    const fmtData = (0b00 << 3) | mask;
    const fmt = ((fmtData << 10) | bch(fmtData, 0x537, 11)) ^ 0x5412;
    const fb = (i) => (fmt >>> i) & 1;
    for (let i = 0; i <= 5; i++) m[i][8] = fb(i);
    m[7][8] = fb(6); m[8][8] = fb(7); m[8][7] = fb(8);
    for (let i = 9; i < 15; i++) m[8][14 - i] = fb(i);
    for (let i = 0; i < 8; i++) m[8][size - 1 - i] = fb(i);
    for (let i = 8; i < 15; i++) m[size - 15 + i][8] = fb(i);
    m[size - 8][8] = 1;
    return m;
  }

  function penalty(m) {
    const n = m.length;
    let p = 0;
    // 1: серии из 5+ одинаковых
    for (let pass = 0; pass < 2; pass++) {
      for (let a = 0; a < n; a++) {
        let run = 1;
        for (let b = 1; b < n; b++) {
          const cur = pass ? m[b][a] : m[a][b], prev = pass ? m[b - 1][a] : m[a][b - 1];
          if (cur === prev) { run++; if (run === 5) p += 3; else if (run > 5) p++; } else run = 1;
        }
      }
    }
    // 2: квадраты 2×2
    for (let y = 0; y < n - 1; y++) for (let x = 0; x < n - 1; x++) {
      const c = m[y][x];
      if (c === m[y][x + 1] && c === m[y + 1][x] && c === m[y + 1][x + 1]) p += 3;
    }
    // 3: узор 1011101 с четырьмя светлыми с одной стороны
    const P1 = [1, 0, 1, 1, 1, 0, 1, 0, 0, 0, 0], P2 = [0, 0, 0, 0, 1, 0, 1, 1, 1, 0, 1];
    for (let y = 0; y < n; y++) for (let x = 0; x <= n - 11; x++) {
      let h1 = true, h2 = true, v1 = true, v2 = true;
      for (let i = 0; i < 11; i++) {
        if (m[y][x + i] !== P1[i]) h1 = false;
        if (m[y][x + i] !== P2[i]) h2 = false;
        if (m[x + i][y] !== P1[i]) v1 = false;
        if (m[x + i][y] !== P2[i]) v2 = false;
      }
      p += 40 * (h1 + h2 + v1 + v2);
    }
    // 4: доля тёмных
    let dark = 0;
    m.forEach((row) => row.forEach((c) => { dark += c; }));
    p += Math.floor(Math.abs(dark * 20 - n * n * 10) / (n * n)) * 10;
    return p;
  }

  function encode(text) {
    const bytes = utf8(text);
    let v = 1;
    while (v <= MAX_VERSION && byteCap(v) < bytes.length) v++;
    if (v > MAX_VERSION) return null;
    const cw = codewords(bytes, v);
    let best = null, bestP = Infinity, bestMask = 0;
    for (let mask = 0; mask < 8; mask++) {
      const m = build(v, cw, mask);
      const p = penalty(m);
      if (p < bestP) { bestP = p; best = m; bestMask = mask; }
    }
    return { size: best.length, version: v, mask: bestMask, bytes: bytes.length, get: (x, y) => best[y][x] === 1 };
  }

  /* SVG: тёмные модули — один path; белое поле 4 модуля. Цвета фиксированные (не тема):
     сканеру нужен тёмный узор на светлом фоне и в тёмной теме. */
  function svg(qr, opts) {
    const o = opts || {};
    const q = 4, n = qr.size + q * 2;
    const NS = "http://www.w3.org/2000/svg";
    const root = document.createElementNS(NS, "svg");
    root.setAttribute("viewBox", `0 0 ${n} ${n}`);
    root.setAttribute("shape-rendering", "crispEdges");
    if (o.label) { root.setAttribute("role", "img"); root.setAttribute("aria-label", o.label); } else root.setAttribute("aria-hidden", "true");
    const bg = document.createElementNS(NS, "rect");
    bg.setAttribute("width", n); bg.setAttribute("height", n); bg.setAttribute("fill", "#fff");
    root.append(bg);
    let d = "";
    for (let y = 0; y < qr.size; y++) for (let x = 0; x < qr.size; x++) if (qr.get(x, y)) d += `M${x + q} ${y + q}h1v1h-1z`;
    const path = document.createElementNS(NS, "path");
    path.setAttribute("d", d); path.setAttribute("fill", "#000");
    root.append(path);
    return root;
  }

  /* ---------- карточка «Итог в QR-коде» для экрана «Итог занятия»
     rc — данные итога из app.js (только факты занятия; вывод ученика уже очищен от верных ответов).
     Текст собирается по уровням сокращения, пока код не влезет в версию 10. */
  const cut = (s, n) => { s = String(s || ""); return n <= 0 ? "" : s.length > n ? s.slice(0, Math.max(1, n - 1)).trimEnd() + "…" : s; };
  const LEVELS = [
    { topic: 40, take: 60, tasks: 99 }, { topic: 32, take: 36, tasks: 99 }, { topic: 26, take: 20, tasks: 99 },
    { topic: 26, take: 0, tasks: 99 }, { topic: 18, take: 0, tasks: 99 }];
  function lines(rc, lv) {
    const L = window.UI[rc.ui];
    const who = [rc.name, rc.group].filter(Boolean).join(", ");
    const out = [L.qrHead, [who, rc.date].filter(Boolean).join(" · ")];
    const shown = rc.tasks.slice(0, lv.tasks);
    shown.forEach((x) => {
      let s = `${x.n}. ${cut(x.topic, lv.topic)}: ${L.qrStatus[x.status] || x.status}, ${L.qrAttempts(x.attempts)}`;
      if (x.similarOf) s += `, ${L.qrSimilar}`;
      const take = cut(x.takeaway, lv.take);
      if (take) s += `. «${take}»`;
      out.push(s);
    });
    if (rc.tasks.length > shown.length) out.push(L.qrMore(rc.tasks.length - shown.length));
    return out.filter(Boolean).join("\n");
  }
  function summaryText(rc) {
    const levels = LEVELS.slice();
    for (let k = rc.tasks.length - 1; k >= 1; k--) levels.push({ topic: 18, take: 0, tasks: k });
    for (let i = 0; i < levels.length; i++) {
      const text = lines(rc, levels[i]);
      const qr = encode(text);
      if (qr) return { text, qr, short: i > 0 };
    }
    return null;
  }

  function card(rc) {
    const L = window.UI[rc.ui];
    const res = summaryText(rc);
    if (!res) return null;
    const mk = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = text; return n; };
    const box = mk("section", "jqr");
    const code = mk("div", "jqr-code");
    code.style.setProperty("--mods", String(res.qr.size + 8));
    code.append(svg(res.qr, { label: L.qrTitle }));
    const info = mk("div", "jqr-info");
    info.append(mk("h3", null, L.qrTitle), mk("p", "jqr-scan", L.qrScan), mk("p", "jqr-note", L.qrNote));
    if (res.short) info.append(mk("p", "jqr-note", L.qrShort));
    const det = mk("details", "jqr-details");
    det.append(mk("summary", null, L.qrText), mk("pre", "jqr-pre", res.text));
    info.append(det);
    box.append(code, info);
    box.dataset.qrVersion = String(res.qr.version);
    return box;
  }

  window.JolQR = { encode, svg, byteCap, MAX_VERSION, summaryText, card };
})();
