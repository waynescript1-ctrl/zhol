/* «Живое облако» за заголовком баннера: синий светящийся туман, который медленно перетекает,
   дышит и тянется к курсору (на телефоне — к точке касания); по клику/тапу — лёгкая волна.
   Свой код, без библиотек и сети. WebGL (фрагментный шейдер: fbm-шум с искривлением координат),
   при ошибке — тихий откат на Canvas2D (несколько размытых пятен).
   Где: .hero (главная, баннер строит app.js), окно приветствия #onboarding, .page-hero (тренажёр и кабинет учителя, слабее).
   Бережно: буфер ≈ половина размера, dpr ≤ 1,5, кадр не чаще 30 fps, стоп при скрытой вкладке
   и когда баннер вне экрана; prefers-reduced-motion → один статичный кадр. Шейдер собирается
   в фоне (KHR_parallel_shader_compile), главный поток его не ждёт. Первые кадры замеряются
   (вместе с работой видеокарты): если медиана кадра больше 8 мс (слабый ПК, программный WebGL),
   анимация останавливается на текущем кадре до конца сессии вкладки.
   window.ZholGlow.attach(el, {target, gain, size, light}) — для других страниц (слайды). */
(function () {
  "use strict";
  if (window.ZholGlow) return;

  var root = document.documentElement;
  var mqReduce = window.matchMedia ? matchMedia("(prefers-reduced-motion: reduce)") : null;
  var mqDark = window.matchMedia ? matchMedia("(prefers-color-scheme: dark)") : null;
  var instances = [];
  var t0 = performance.now();

  function reduced() { return !!(mqReduce && mqReduce.matches); }
  function isDark() {
    var th = root.getAttribute("data-theme");
    if (th === "dark") return true;
    if (th === "light") return false;
    return !!(mqDark && mqDark.matches);
  }
  function isProjector() { return root.classList.contains("projector"); }
  function lerp(a, b, k) { return a + (b - a) * k; }

  /* ---------------------------------------------------------------- шейдер */
  var VS = "attribute vec2 a;void main(){gl_Position=vec4(a,0.,1.);}";
  var FS = [
    "precision mediump float;",
    "uniform vec2 uRes;",      // размер буфера, px
    "uniform float uK;",       // px буфера на 1 css px
    "uniform float uT;",       // время, с
    "uniform vec2 uC;",        // центр облака, css px (y вниз)
    "uniform float uR;",       // радиус облака, css px
    "uniform vec3 uM;",        // курсор: x, y (css px), сила 0..1
    "uniform vec3 uW;",        // волна: x, y, возраст 0..1 (≥1 — нет)
    "uniform float uGain;",    // общая яркость (дыхание, тема)
    "uniform float uVein;",    // белые прожилки 0..1
    "float h(vec2 p){p=fract(p*vec2(123.34,456.21));p+=dot(p,p+45.32);return fract(p.x*p.y);}",
    "float n(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);",
    "return mix(mix(h(i),h(i+vec2(1,0)),f.x),mix(h(i+vec2(0,1)),h(i+vec2(1,1)),f.x),f.y);}",
    "const mat2 RM=mat2(1.6,1.2,-1.2,1.6);",
    "float fbm(vec2 p){float s=0.,a=.5;for(int i=0;i<5;i++){s+=a*n(p);p=RM*p;a*=.5;}return s;}",
    "void main(){",
    "  vec2 px=vec2(gl_FragCoord.x,uRes.y-gl_FragCoord.y)/uK;",   // css px, y вниз
    "  float t=uT;",
    // волна от клика: радиальный сдвиг координат кольцом
    "  vec2 wd=px-uW.xy; float wl=length(wd);",
    "  if(uW.z<1.){float ring=uW.z*uR*2.4; float e=exp(-pow((wl-ring)/(uR*.22),2.))*(1.-uW.z);",
    "    px-=normalize(wd+1e-4)*e*uR*.12;}",
    "  vec2 p=(px-uC)/uR;",
    "  vec2 m=(uM.xy-uC)/uR;",
    // курсор: туман тянется к нему (с затуханием по расстоянию)
    "  vec2 dm=m-p; float pull=uM.z*exp(-dot(dm,dm)*.9);",
    "  p+=dm*pull*.3;",
    "  vec2 q=vec2(fbm(p*1.4+vec2(0.,t*.045)),fbm(p*1.4+vec2(5.2,1.3)-vec2(t*.04,0.)));",
    "  vec2 r=vec2(fbm(p*1.7+2.8*q+vec2(1.7,9.2)+t*.06),fbm(p*1.7+2.8*q+vec2(8.3,2.8)-t*.05));",
    "  float f=fbm(p*2.1+2.4*r);",
    // форма: вытянутая клякса с рваными краями, края рвёт тот же шум
    "  vec2 pw=p+(r-.5)*.75;",
    "  float d=length(pw*vec2(.6,1.2));",
    "  float body=smoothstep(1.05,.05,d+(f-.5)*.55);",
    // оторвавшийся сгусток справа, медленно плавает
    "  vec2 cp=p-vec2(1.62+.06*sin(t*.31),-.42+.05*cos(t*.27));",
    "  float dc=length((cp+(q-.5)*.35)*vec2(1.,1.2));",
    "  float clump=smoothstep(.36,.0,dc+(f-.5)*.18)*.85;",
    // волокна по краям: тонкие вытянутые нити
    "  float fib=fbm(vec2(p.x*1.1+r.x*1.6,p.y*4.2+r.y*1.2)+t*.03);",
    "  float fibers=smoothstep(.55,.75,fib)*smoothstep(1.35,.55,d)*(1.-body)*.55;",
    "  float dens=body*(.35+.95*f)+clump*(.75+.7*f)+fibers;",
    "  dens+=pull*.16*smoothstep(1.4,.2,d);",                    // гуще у курсора
    "  dens=clamp(dens,0.,1.2);",
    // цвет: глубокий синий → голубой → почти белые прожилки
    "  vec3 deep=vec3(.118,.302,1.);",
    "  vec3 lite=vec3(.561,.706,1.);",
    "  vec3 mid=vec3(.25,.45,1.);",
    "  float ld=dens*(.75+.5*r.y);",
    "  vec3 col=mix(mix(deep,mid,smoothstep(.15,.6,ld)),lite,smoothstep(.65,1.15,ld));",
    "  float vein=1.-abs(2.*fbm(p*2.6+3.*r+vec2(0.,t*.05))-1.);",
    "  vein=pow(vein,7.)*smoothstep(.45,1.,dens)*uVein;",
    "  col=mix(col,vec3(.93,.96,1.),clamp(vein*1.2,0.,.6));",
    "  float a=(1.-exp(-dens*2.))*uGain;",
    "  a=clamp(a,0.,.9);",
    "  gl_FragColor=vec4(col*a,a);",                               // премультиплицированная альфа
    "}"
  ].join("\n");

  function makeGL(canvas) {
    var gl;
    try {
      var o = { alpha: true, premultipliedAlpha: true, antialias: false, depth: false, stencil: false,
        preserveDrawingBuffer: false, powerPreference: "low-power" };
      gl = canvas.getContext("webgl", o) || canvas.getContext("experimental-webgl", o);
    } catch (e) { gl = null; }
    if (!gl) return null;
    function sh(type, src) {
      var s = gl.createShader(type); gl.shaderSource(s, src); gl.compileShader(s);
      return s;
    }
    var u = {}, pr, vs, fs, ok = false;
    /* Проверка компиляции и сборки — синхронный запрос к видеокарте: программный WebGL отвечает
       секундами. С KHR_parallel_shader_compile статус спрашиваем, только когда сборка готова. */
    var par = gl.getExtension("KHR_parallel_shader_compile");
    function finish() {
      if (!gl.getProgramParameter(pr, gl.LINK_STATUS)) {
        if (!gl.getShaderParameter(vs, gl.COMPILE_STATUS) || !gl.getShaderParameter(fs, gl.COMPILE_STATUS)) throw new Error("shader");
        throw new Error("link");
      }
      gl.useProgram(pr);
      var b = gl.createBuffer();
      gl.bindBuffer(gl.ARRAY_BUFFER, b);
      gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
      var loc = gl.getAttribLocation(pr, "a");
      gl.enableVertexAttribArray(loc);
      gl.vertexAttribPointer(loc, 2, gl.FLOAT, false, 0, 0);
      ["uRes", "uK", "uT", "uC", "uR", "uM", "uW", "uGain", "uVein"].forEach(function (k) { u[k] = gl.getUniformLocation(pr, k); });
      gl.clearColor(0, 0, 0, 0);
      ok = true;
    }
    var px = new Uint8Array(4);
    try {
      pr = gl.createProgram();
      vs = sh(gl.VERTEX_SHADER, VS); fs = sh(gl.FRAGMENT_SHADER, FS);
      gl.attachShader(pr, vs); gl.attachShader(pr, fs);
      gl.linkProgram(pr);
      if (!par) finish();
      return {
        /* true — можно рисовать; false — шейдер ещё собирается; исключение — сборка не удалась */
        ready: function () {
          if (!ok && gl.getProgramParameter(pr, par.COMPLETION_STATUS_KHR)) finish();
          return ok;
        },
        draw: function (s) {
          gl.viewport(0, 0, s.bw, s.bh);
          gl.uniform2f(u.uRes, s.bw, s.bh); gl.uniform1f(u.uK, s.k); gl.uniform1f(u.uT, s.t);
          gl.uniform2f(u.uC, s.cx, s.cy); gl.uniform1f(u.uR, s.r);
          gl.uniform3f(u.uM, s.mx, s.my, s.mp); gl.uniform3f(u.uW, s.wx, s.wy, s.wa);
          gl.uniform1f(u.uGain, s.gain); gl.uniform1f(u.uVein, s.vein);
          gl.clear(gl.COLOR_BUFFER_BIT);
          gl.drawArrays(gl.TRIANGLES, 0, 3);
        },
        /* ждём, пока видеокарта дорисует кадр (чтение одного пикселя): только для замера первых кадров */
        sync: function () { gl.readPixels(0, 0, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, px); },
        lost: function () { return gl.isContextLost(); },
        free: function () { var x = gl.getExtension("WEBGL_lose_context"); if (x) x.loseContext(); }
      };
    } catch (e) { return null; }
  }

  /* запасной вариант: несколько мягких радиальных пятен, плывущих по своим орбитам */
  function make2D(canvas) {
    var c = canvas.getContext("2d");
    if (!c) return null;
    var blobs = [
      [0, 0, 1.0, "30,77,255", .55, .11], [-.45, .1, .7, "60,110,255", .45, .09],
      [.5, -.08, .65, "143,180,255", .4, .13], [.1, .2, .55, "120,160,255", .35, .07],
      [1.62, -.42, .3, "100,145,255", .5, .1]
    ];
    return {
      draw: function (s) {
        c.setTransform(1, 0, 0, 1, 0, 0);
        c.clearRect(0, 0, s.bw, s.bh);
        c.setTransform(s.k, 0, 0, s.k, 0, 0);
        c.globalCompositeOperation = "lighter";
        blobs.forEach(function (b, i) {
          var x = s.cx + (b[0] + .08 * Math.sin(s.t * b[5] * 6.28 + i)) * s.r;
          var y = s.cy + (b[1] + .06 * Math.cos(s.t * b[5] * 5.1 + i)) * s.r;
          x = lerp(x, s.mx, s.mp * .12); y = lerp(y, s.my, s.mp * .12);
          var rr = b[2] * s.r * (1 + .05 * Math.sin(s.t * .6 + i));
          var g = c.createRadialGradient(x, y, 0, x, y, rr);
          var a = Math.min(1, b[4] * s.gain);
          g.addColorStop(0, "rgba(" + b[3] + "," + a + ")");
          g.addColorStop(1, "rgba(" + b[3] + ",0)");
          c.fillStyle = g;
          c.beginPath(); c.ellipse(x, y, rr * 1.5, rr, 0, 0, 6.2832); c.fill();
        });
        c.globalCompositeOperation = "source-over";
      },
      ready: function () { return true; },
      sync: function () {},
      lost: function () { return false; },
      free: function () {}
    };
  }

  /* ---------------------------------------------------------------- фоновый поток */
  /* Создание WebGL-контекста и сборка шейдера — синхронные запросы к видеокарте. Программный WebGL
     (видеокарты нет или браузер её не использует) отвечает на них секундами, и всё это время страница
     не откликается. Поэтому холст передаётся в Worker (OffscreenCanvas): контекст создаётся и кадры
     рисуются там, а главный поток только считает положение облака и отправляет его. Код потока —
     те же makeGL/make2D, переданные адресом data: (отдельного файла и сети не нужно). Нет OffscreenCanvas
     или поток не запустился — рисуем на странице, как раньше. */
  function workerMain() {
    var cv = null, rnd = null;
    self.onmessage = function (e) {
      var d = e.data;
      if (d.canvas) {
        cv = d.canvas;
        var mode = "webgl";
        try { rnd = makeGL(cv); } catch (x) { rnd = null; }
        if (!rnd) { mode = "2d"; try { rnd = make2D(cv); } catch (x) { rnd = null; } }
        if (!rnd) { self.postMessage({ fail: true }); return; }
        (function poll() {
          var ok;
          try { ok = rnd.ready(); } catch (x) { self.postMessage({ fail: true }); return; }
          if (ok) self.postMessage({ ready: mode }); else setTimeout(poll, 30);
        })();
        return;
      }
      if (!rnd) return;
      if (rnd.lost()) { self.postMessage({ lost: true }); return; }
      var s = d.st, a = performance.now();
      if (cv.width !== s.bw) cv.width = s.bw;
      if (cv.height !== s.bh) cv.height = s.bh;
      rnd.draw(s);
      if (d.measure) rnd.sync();
      self.postMessage({ done: true, cost: d.measure ? performance.now() - a : -1 });
    };
  }
  var workerURL = "";
  function remote(canvas, inst) {
    if (!window.Worker || !canvas.transferControlToOffscreen) return null;
    var w = null;
    try {
      /* адрес Blob в Playwright так и остаётся «загружается» — страница не доходит до networkidle */
      if (!workerURL) workerURL = "data:text/javascript;charset=utf-8," + encodeURIComponent('"use strict";var VS=' +
        JSON.stringify(VS) + ",FS=" + JSON.stringify(FS) + ";\n" + lerp + "\n" + makeGL + "\n" + make2D +
        "\n(" + workerMain + ")();");
      w = new Worker(workerURL);
      var off = canvas.transferControlToOffscreen();
      w.postMessage({ canvas: off }, [off]);
    } catch (e) { if (w) w.terminate(); return null; }
    var ok = false, fail = false, gone = false, busy = false;
    w.onmessage = function (e) {
      var d = e.data;
      if (d.done) { busy = false; if (d.cost >= 0 && !probed) sample(d.cost); }
      else if (d.ready) { ok = true; inst.canvas.setAttribute("data-mode", d.ready); wake(true); }
      else if (d.lost) { gone = true; wake(true); }
      else if (d.fail) { fail = true; wake(true); }
    };
    w.onerror = function (e) { if (e && e.preventDefault) e.preventDefault(); fail = true; wake(true); };
    inst.canvas.setAttribute("data-thread", "worker");
    return {
      remote: true,
      ready: function () { if (fail) throw new Error("worker"); return ok; },
      busy: function () { return busy; },
      draw: function (s, measure) { busy = true; w.postMessage({ st: s, measure: measure }); return -1; },
      lost: function () { return gone; },
      free: function () { w.terminate(); }
    };
  }

  /* ---------------------------------------------------------------- экземпляр */
  function attach(host, opt) {
    opt = opt || {};
    if (!host || host.getAttribute("data-glow")) return null;
    host.setAttribute("data-glow", "1");
    var canvas = document.createElement("canvas");
    canvas.className = "glow-canvas";
    canvas.setAttribute("aria-hidden", "true");
    host.insertBefore(canvas, host.firstChild);
    var inst = { host: host, canvas: canvas }, rnd = null;

    /* новый холст на месте старого: старый уже отдан потоку или занят контекстом WebGL */
    function fresh() {
      var c2 = canvas.cloneNode(false);
      c2.removeAttribute("data-thread"); c2.removeAttribute("data-mode");
      host.replaceChild(c2, canvas); canvas = inst.canvas = c2;
    }
    /* рисование на странице: WebGL, при ошибке — Canvas2D */
    function useLocal(tryGL) {
      var c = canvas, r = tryGL ? makeGL(c) : null, mode = "webgl";
      if (!r) { if (tryGL) { fresh(); c = canvas; } r = make2D(c); mode = "2d"; }
      if (!r) { rnd = null; return false; }
      c.setAttribute("data-mode", mode);
      rnd = { remote: false, ready: r.ready, lost: r.lost, free: r.free,
        busy: function () { return false; },
        draw: function (s, measure) {
          var a = performance.now();
          if (c.width !== s.bw) c.width = s.bw;
          if (c.height !== s.bh) c.height = s.bh;
          r.draw(s);
          if (measure) r.sync();
          return measure ? performance.now() - a : -1;
        } };
      return true;
    }
    rnd = remote(canvas, inst);
    if (!rnd) {
      fresh();
      if (!useLocal(true)) { canvas.remove(); return null; }
    }
    if (still) canvas.setAttribute("data-still", "1");

    var st = { w: 0, h: 0, bw: 0, bh: 0, k: 1, t: 0, cx: 0, cy: 0, r: 100, mx: 0, my: 0, mp: 0,
      wx: 0, wy: 0, wa: 1, gain: 1, vein: 1 };
    var aim = { x: 0, y: 0, p: 0 };     // куда тянется облако (цель для lerp)
    var visible = true, waveStart = -1;

    function measure() {
      var rc = host.getBoundingClientRect();
      st.w = Math.max(1, rc.width); st.h = Math.max(1, rc.height);
      var dpr = Math.min(window.devicePixelRatio || 1, 1.5);
      var k = dpr * 0.5;
      if (st.w * k > 960) k = 960 / st.w;            // потолок буфера на очень широких экранах
      st.k = k;
      // размер буфера холста меняет тот, кто рисует (страница или поток), перед кадром
      st.bw = Math.max(1, Math.round(st.w * k)); st.bh = Math.max(1, Math.round(st.h * k));
      var tg = opt.target ? (typeof opt.target === "string" ? host.querySelector(opt.target) : opt.target) : null;
      if (tg) {
        var tr = tg.getBoundingClientRect();
        st.cx = tr.left - rc.left + tr.width / 2; st.cy = tr.top - rc.top + tr.height / 2;
        st.r = Math.max(tr.height * 2.1, tr.width * 0.95);
      } else { st.cx = st.w / 2; st.cy = st.h * 0.4; st.r = st.h * 0.4; }
      st.r = Math.min(st.r, st.h * 0.62, st.w * 0.36) * (opt.size || 1) * (isProjector() ? 1.12 : 1);
      if (!aim.p) { st.mx = aim.x = st.cx; st.my = aim.y = st.cy; }
    }

    function theme() {
      var dark = opt.light ? false : isDark();
      var g = (opt.gain || 1) * (dark ? 1.05 : 0.8) * (isProjector() ? 1.12 : 1);
      st.baseGain = g; st.vein = dark ? 1 : 0;
      host.classList.toggle("glow-dark", dark);
    }

    /* Кадр. Возвращает время кадра в мс, если оно замерено здесь же (рисование на странице), иначе −1:
       поток пришлёт своё время сам. Остановленное облако (still) перерисовывается только при смене темы
       или размера: тот же момент времени, тот же курсор — картинка не меняется. */
    function frame(now, probing) {
      if (reduced()) { st.t = 6; st.gain = st.baseGain; }
      else {
        if (!still || !st.t) st.t = still ? 6 : (now - t0) / 1000;
        // дыхание: период ≈ 11 с
        st.gain = st.baseGain * (0.9 + 0.1 * Math.sin(st.t * 0.571));
      }
      if (!still) {
        // курсор с инерцией
        st.mx = lerp(st.mx, aim.x, 0.06); st.my = lerp(st.my, aim.y, 0.06); st.mp = lerp(st.mp, aim.p, 0.05);
        st.wa = waveStart < 0 ? 1 : Math.min(1, (now - waveStart) / 1400);
      }
      return rnd.draw(st, probing);
    }
    /* можно ли рисовать; поток не запустился или шейдер не собрался — переход на страницу / Canvas2D */
    function ready() {
      if (!rnd) return false;
      try { return rnd.ready(); } catch (e) {
        var gl = rnd.remote;
        rnd.free(); fresh();
        return useLocal(gl) && ready();
      }
    }

    function local(e) {
      var rc = host.getBoundingClientRect();
      return { x: e.clientX - rc.left, y: e.clientY - rc.top };
    }
    function onMove(e) { var p = local(e); aim.x = p.x; aim.y = p.y; aim.p = 1; wake(); }
    function onLeave() { aim.x = st.cx; aim.y = st.cy; aim.p = 0; }
    function onDown(e) {
      var p = local(e); aim.x = p.x; aim.y = p.y; aim.p = 1;
      st.wx = p.x; st.wy = p.y; waveStart = performance.now(); wake();
    }
    if (!reduced()) {
      host.addEventListener("pointermove", onMove, { passive: true });
      host.addEventListener("pointerleave", onLeave, { passive: true });
      host.addEventListener("pointercancel", onLeave, { passive: true });
      host.addEventListener("pointerdown", onDown, { passive: true });
      host.addEventListener("pointerup", function (e) { if (e.pointerType !== "mouse") onLeave(); }, { passive: true });
    }

    var io = null;
    if (window.IntersectionObserver) {
      // неподвижный кадр тоже дорисовываем, когда баннер впервые попал на экран
      io = new IntersectionObserver(function (es) { visible = es[es.length - 1].isIntersecting; wake(true); });
      io.observe(host);
    }
    var ro = null;
    if (window.ResizeObserver) { ro = new ResizeObserver(function () { measure(); wake(true); }); ro.observe(host); }

    inst.frame = frame; inst.measure = measure; inst.theme = theme; inst.ready = ready;
    inst.busy = function () { return !!rnd && rnd.busy(); };
    inst.active = function () { return visible && !document.hidden; };
    inst.free = function () { if (io) io.disconnect(); if (ro) ro.disconnect(); if (rnd) rnd.free(); };
    inst.lost = function () { return !rnd || rnd.lost(); };
    theme(); measure();
    instances.push(inst);
    wake(true);
    return inst;
  }

  /* ---------------------------------------------------------------- общий цикл */
  /* Не чаще 30 fps: на экране 60 Гц — каждый второй вызов requestAnimationFrame, на 120 Гц — каждый
     четвёртый (запас 4 мс на неровный шаг кадров). */
  var FRAME_MS = 1000 / 30 - 4;
  /* Замер кадра вместе с работой видеокарты (чтение одного пикселя ждёт конца рисования). Первые
     3 кадра не считаем (первый показ, загрузка шейдера), дальше — до 30 кадров. Медиана больше 8 мс
     (слабый ПК, программный WebGL) — облако останавливается на текущем кадре до конца сессии вкладки;
     если уже по 10 кадрам медиана больше 16 мс — сразу. */
  var SKIP = 3, PROBE = 30, EARLY = 10, SLOW_MS = 8, KEY = "zhol.glow.still";
  var still = false, probe = [], probed = false;
  try { still = sessionStorage.getItem(KEY) === "1"; } catch (e) { /* без хранилища — замер на каждой странице */ }
  if (still) probed = true;

  function median(a) { var b = a.slice().sort(function (x, y) { return x - y; }); return b[b.length >> 1]; }
  function sample(ms) {
    if (probed) return;
    probe.push(ms);
    var n = probe.length - SKIP;
    if (n < EARLY) return;
    var m = median(probe.slice(SKIP));
    if (m > SLOW_MS * 2 || (n >= PROBE && m > SLOW_MS)) stop();
    else if (n >= PROBE) probed = true;
  }
  function stop() {
    still = true; probed = true;
    try { sessionStorage.setItem(KEY, "1"); } catch (e) { /* тогда только на этой странице */ }
    instances.forEach(function (it) { it.canvas.setAttribute("data-still", "1"); });
  }
  function animating() { return !reduced() && !still; }

  var raf = 0, last = 0;
  function loop(now) {
    raf = 0;
    if (now - last < FRAME_MS) { raf = requestAnimationFrame(loop); return; }
    last = now;
    var any = false, wait = false, cost = 0, timed = false, probing = animating() && !probed;
    for (var i = instances.length - 1; i >= 0; i--) {
      var it = instances[i];
      if (!it.host.isConnected || !it.canvas.isConnected || it.lost()) {
        it.free(); instances.splice(i, 1);
        if (it.host.isConnected) { it.host.removeAttribute("data-glow"); scan(); }
        continue;
      }
      if (!it.active()) continue;
      // поток ещё собирает шейдер или рисует прошлый кадр — новый не шлём, ждём
      if (!it.ready() || it.busy()) { wait = true; continue; }
      var c = it.frame(now, probing);
      // первый кадр готов — холст проявляется (переход в glow.css), без вспышки
      if (!it.canvas.hasAttribute("data-shown")) it.canvas.setAttribute("data-shown", "1");
      if (c >= 0) { cost += c; timed = true; }
      any = true;
    }
    if (timed) sample(cost);
    if (wait || (any && animating())) raf = requestAnimationFrame(loop);
  }
  function wake(force) {
    if (raf) return;
    if (!animating() && !force) return;
    raf = requestAnimationFrame(loop);
  }
  function redrawStatic() { instances.forEach(function (it) { it.theme(); it.measure(); }); last = 0; wake(true); }

  document.addEventListener("visibilitychange", function () { if (!document.hidden) wake(); });
  new MutationObserver(redrawStatic).observe(root, { attributes: true, attributeFilter: ["data-theme", "class"] });
  if (mqDark && mqDark.addEventListener) mqDark.addEventListener("change", redrawStatic);
  if (mqReduce && mqReduce.addEventListener) mqReduce.addEventListener("change", function () { redrawStatic(); });

  /* ---------------------------------------------------------------- автоподключение */
  var pending = 0;
  function scan() {
    pending = 0;
    var hs = document.querySelectorAll(".hero:not([data-glow])");
    for (var i = 0; i < hs.length; i++) attach(hs[i], { target: ".hero-name" });
    var ph = document.querySelectorAll(".page-hero:not([data-glow])");
    for (var j = 0; j < ph.length; j++) attach(ph[j], { target: "h1", gain: 0.7, size: 0.75 });
    // окно приветствия на главной: то же облако за заголовком (пока окно закрыто, холст не рисует)
    var ob = document.getElementById("onboarding");
    if (ob && !ob.hasAttribute("data-glow")) attach(ob, { target: "h2", gain: 0.7, size: 0.7 });
  }
  function soon() { if (!pending) pending = requestAnimationFrame(scan); }
  function start() {
    scan();
    if (document.body) new MutationObserver(soon).observe(document.body, { childList: true, subtree: true });
  }
  /* Холст подключается после события load: первый показ страницы и DOMContentLoaded его не ждут. */
  function later() { setTimeout(start, 0); }
  if (!window.ZHOL_GLOW_MANUAL) {
    if (document.readyState === "complete") start();
    else window.addEventListener("load", later);
  }

  window.ZholGlow = { attach: attach };
})();
