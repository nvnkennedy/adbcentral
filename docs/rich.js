/* ADB Central site: motion, and the sketches each page lets you try.
   Loaded after site.js on every page; each part runs only where its elements exist.
   The sketches behave like the program but are drawn for the site. Command output in the
   CLI terminal and the install replay was recorded from ADB Central 1.8.0 with a phone on
   USB; the serial and the user folder are replaced.                                  */
(function () {
  "use strict";

  var calm = window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches;
  var $ = function (s, r) { return (r || document).querySelector(s); };
  var $$ = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };
  var el = function (tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  };
  function two(n) { return (n < 10 ? "0" : "") + n; }
  function wait(ms) { return new Promise(function (ok) { setTimeout(ok, calm ? 0 : ms); }); }
  function copy(text, then) {
    try { navigator.clipboard.writeText(text).then(then || function () {}, function () {}); } catch (e) {}
  }
  var toastEl = null, toastTimer = null;
  function toast(text) {
    if (!toastEl) { toastEl = el("div", "toast"); toastEl.setAttribute("role", "status"); document.body.appendChild(toastEl); }
    toastEl.textContent = text;
    toastEl.classList.add("on");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { toastEl.classList.remove("on"); }, 1800);
  }
  /* type text into a node, a character at a time; `alive` says whether this run still counts */
  function typeInto(node, text, alive, speed) {
    if (calm) { node.textContent = text; return Promise.resolve(); }
    node.classList.add("caret");
    var i = 0;
    return new Promise(function (ok) {
      (function step() {
        if (!alive()) { node.classList.remove("caret"); return ok(); }
        node.textContent = text.slice(0, i);
        if (i++ >= text.length) { node.classList.remove("caret"); return ok(); }
        setTimeout(step, speed || 22);
      })();
    });
  }
  function onSeen(node, fn, part) {
    if (!node) return;
    if (!("IntersectionObserver" in window)) return fn();
    new IntersectionObserver(function (en, ob) {
      if (en[0].isIntersecting) { ob.disconnect(); fn(); }
    }, { threshold: part || 0.4 }).observe(node);
  }

  /* the three front-ends have an icon each: a window, a prompt, a pair of braces */
  var ICON = {
    gui: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 9h18"/><path d="M10 12.5l5.5 2-2.4 1-1 2.4z"/>',
    cli: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M7 10l3 2.5L7 15"/><path d="M12.5 15H17"/>',
    py: '<path d="M8 4c-2 0-3 1-3 3v2c0 1.5-1 2.5-2 3 1 .5 2 1.5 2 3v2c0 2 1 3 3 3"/><path d="M16 4c2 0 3 1 3 3v2c0 1.5 1 2.5 2 3-1 .5-2 1.5-2 3v2c0 2-1 3-3 3"/>'
  };
  function icon(kind) {
    var s = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    s.setAttribute("viewBox", "0 0 24 24"); s.setAttribute("class", "ic ic-" + kind); s.setAttribute("aria-hidden", "true");
    s.innerHTML = ICON[kind];
    return s;
  }

  /* GUI, CLI and Python: a card each, with its icon. The GUI steps are numbered, and the
     names of buttons and menus look like buttons. CLI and Python sit side by side when
     their lines are short enough. */
  $$(".mode").forEach(function (m) {
    var t = $(".tag", m); if (!t) return;
    var kind = t.classList.contains("gui") ? "gui" : t.classList.contains("cli") ? "cli" : t.classList.contains("py") ? "py" : "";
    m.setAttribute("data-kind", kind);
    if (!kind) return;
    m.classList.add("card");
    t.insertBefore(icon(kind), t.firstChild);
    var pre = $("pre", m);
    if (pre && Math.max.apply(null, pre.textContent.split("\n").map(function (l) { return l.length; })) > 56) m.classList.add("long");
    /* a path written as "A › B › C" becomes three button names */
    var step = kind === "gui" && $(".step", m);
    if (step && !$("b", step) && step.textContent.indexOf("›") >= 0) {
      var parts = step.textContent.split("›"); step.textContent = "";
      parts.forEach(function (p, i) {
        if (i) step.appendChild(el("s", "", "›"));
        step.appendChild(el("b", "", p.trim()));
      });
    }
  });
  $$(".mode.card").forEach(function (m) {
    if (m.parentNode.classList.contains("ways3")) return;
    var box = el("div", "ways3"), n = m, codes = 0, long = false;
    m.parentNode.insertBefore(box, m);
    while (n && n.classList && n.classList.contains("mode")) {
      var next = n.nextElementSibling;
      if (n.getAttribute("data-kind") !== "gui") { codes++; if (n.classList.contains("long")) long = true; }
      box.appendChild(n); n = next;
    }
    if (long || codes !== 2) box.classList.add("stack");
  });
  [["gui", ".dot-gui"], ["cli", ".dot-cli"], ["py", ".dot-py"]].forEach(function (p) {
    $$(p[1]).forEach(function (d) { d.parentNode.replaceChild(icon(p[0]), d); });
  });
  $$("#pad .pad-out div").forEach(function (d, i) {
    var dot = $("i", d); if (dot) dot.parentNode.replaceChild(icon(i ? "py" : "cli"), dot);
  });

  /* ══ on every page ═════════════════════════════════════════════════ */

  /* sections come in as you reach them; what is on screen at the start is left alone */
  var reveal = function () {};
  if (!calm && "IntersectionObserver" in window) {
    var spy = new IntersectionObserver(function (seen) {
      seen.forEach(function (s) { if (s.isIntersecting) { s.target.classList.add("rv-in"); spy.unobserve(s.target); } });
    }, { rootMargin: "0px 0px -8% 0px" });
    reveal = function (nodes) {
      nodes.forEach(function (n) {
        if (n.classList.contains("rv") || n.getBoundingClientRect().top < innerHeight * 0.92) return;
        n.classList.add("rv"); spy.observe(n);
      });
    };
    reveal($$(".feature, .pair, .ways-grid, .install-grid > div, .release-grid > *, .band.closing"));
  }

  /* how far down a long page you are, and a way back up */
  if (document.documentElement.scrollHeight > innerHeight * 2.2) {
    var bar = el("div", "progress"); document.body.appendChild(bar);
    var up = el("button", "totop", "Top"); up.type = "button"; up.setAttribute("aria-label", "Back to the top");
    up.addEventListener("click", function () { scrollTo({ top: 0, behavior: calm ? "auto" : "smooth" }); });
    document.body.appendChild(up);
    var tick = false;
    addEventListener("scroll", function () {
      if (tick) return; tick = true;
      requestAnimationFrame(function () {
        tick = false;
        var max = document.documentElement.scrollHeight - innerHeight;
        bar.style.width = (max > 0 ? scrollY / max * 100 : 0) + "%";
        up.classList.toggle("on", scrollY > innerHeight);
      });
    }, { passive: true });
  }

  /* every block of commands gets a Copy button */
  $$(".code").forEach(function (box) {
    if ($(".copy", box) || !$("pre", box)) return;
    var b = el("button", "copy", "Copy"); b.type = "button";
    b.addEventListener("click", function () {
      copy($("pre", box).textContent, function () {
        b.textContent = "Copied"; b.classList.add("ok");
        setTimeout(function () { b.textContent = "Copy"; b.classList.remove("ok"); }, 1400);
      });
    });
    /* in a GUI / CLI / Python card the button sits in the card's header */
    var card = box.closest(".mode.card"), head = card && $(".tag", card);
    if (head) head.appendChild(b); else box.insertBefore(b, box.firstChild);
  });

  /* the top bar's height, for what sticks under it */
  var nav = $(".nav");
  function navHeight() { if (nav) document.documentElement.style.setProperty("--navh", nav.offsetHeight + "px"); }
  navHeight(); addEventListener("resize", navHeight);

  /* ══ features: things to try ═══════════════════════════════════════ */

  /* the three shells */
  if ($("#term-out")) (function () {
    var TERM = {
      android: [["p", "V2318:/ $ "], ["c", "getprop ro.product.model\n"], ["o", "V2318\n"],
        ["p", "V2318:/ $ "], ["c", "pm list packages | findstr /i calculator\n"], ["o", "package:com.vivo.calculator\n"],
        ["rule", "connection lost 14:49:02 · reconnects when the device is back"],
        ["ok", "reconnected 14:51:40 · was away 2:38"],
        ["p", "V2318:/ $ "], ["c", ""]],
      ps: [["p", "PS C:\\Users\\you> "], ["c", "$env:ANDROID_SERIAL\n"], ["o", "R5CT30ABCDE\n"],
        ["p", "PS C:\\Users\\you> "], ["c", "adb get-state\n"], ["o", "device\n"],
        ["p", "PS C:\\Users\\you> "], ["c", ""]],
      cmd: [["p", "C:\\Users\\you> "], ["c", "echo %ANDROID_SERIAL%\n"], ["o", "R5CT30ABCDE\n"],
        ["p", "C:\\Users\\you> "], ["c", "adb get-state\n"], ["o", "device\n"],
        ["p", "C:\\Users\\you> "], ["c", ""]]
    };
    var out = $("#term-out"), run = 0;
    function play(key) {
      var mine = ++run, parts = TERM[key], n = 0;
      out.textContent = "";
      (function next() {
        if (mine !== run || n >= parts.length) return;
        var kind = parts[n][0], text = parts[n][1]; n++;
        if (kind === "rule" || kind === "ok") {
          out.appendChild(el("div", "t-rule" + (kind === "ok" ? " ok" : ""), text));
          return setTimeout(next, calm ? 0 : kind === "ok" ? 500 : 900);
        }
        var s = el("span", kind === "p" ? "t-p" : kind === "o" ? "t-o" : "");
        out.appendChild(s);
        if (kind === "c" && n === parts.length) { s.className = "caret"; return; }
        if (kind !== "c") { s.textContent = text; return setTimeout(next, calm ? 0 : kind === "o" ? 260 : 0); }
        typeInto(s, text, function () { return mine === run; }).then(function () { setTimeout(next, calm ? 0 : 160); });
      })();
    }
    $$("[data-term]").forEach(function (b) {
      b.addEventListener("click", function () {
        $$("[data-term]").forEach(function (o) { o.setAttribute("aria-selected", String(o === b)); });
        play(b.getAttribute("data-term"));
      });
    });
    onSeen(out, function () { play("android"); });
  })();

  /* the live log */
  if ($("#lc-out")) (function () {
    var LINES = [
      "I ActivityManager: Start proc 4312:com.android.car.media/u10s85 for service",
      "D CarAudioService: setGroupVolume zone 0 group 1 index 18",
      "V AudioFlinger: mixer(0xb400007a) throttle end: throttle time(11)",
      "W WifiService: Scan throttled for uid 10112",
      "D ConnectivityService: NetworkAgentInfo [WIFI () - 104] validation passed",
      "I CarPowerManagementService: Power state change: ON",
      "V CarService: onHalEvents count=3",
      "W InputDispatcher: Window 3a1f2c com.example.navigation is not responding. Waited 5001ms",
      "E ActivityManager: ANR in com.example.navigation (com.example.navigation/.MapActivity)",
      "I ActivityManager: Killing 5120:com.example.navigation/u10a141 (adj 0): user request after error",
      "D BluetoothAdapterService: getState() - state = ON",
      "I chatty: uid=1000(system) Binder:912_4 expire 14 lines",
      "W libc: Access denied finding property \"vendor.display.enable_optimal_refresh_rate\"",
      "D CarAudioService: onAudioFocusGrant usage=USAGE_MEDIA zone 0",
      "E AndroidRuntime: FATAL EXCEPTION: main",
      "E AndroidRuntime: java.lang.IllegalStateException: Fragment MapFragment not attached to a context",
      "I crash_dump64: obtaining output fd from tombstoned, type: kDebuggerdTombstoneProto",
      "E libc: Fatal signal 11 (SIGSEGV), code 1 (SEGV_MAPERR), fault addr 0x0 in tid 5188",
      "I Zygote: Process 5188 exited due to signal 11 (Segmentation fault)",
      "D WindowManager: Changing focus from Window{3a1f2c} to Window{91be07 com.android.car.carlauncher}",
      "V CarService: onHalEvents count=1"
    ];
    var LV = "VDIWE", out = $("#lc-out"), latest = $("#lc-latest"), count = $("#lc-count"), pause = $("#lc-pause"), hl = $("#lc-hl");
    var min = 0, re = null, n = 0, total = 0, missed = 0, paused = false, timer = null, pin = true;
    function stamp() {
      var d = new Date();
      return two(d.getMonth() + 1) + "-" + two(d.getDate()) + " " + two(d.getHours()) + ":" + two(d.getMinutes()) + ":" +
        two(d.getSeconds()) + "." + ("00" + d.getMilliseconds()).slice(-3);
    }
    function readRe() { try { re = hl.value.trim() ? new RegExp(hl.value.trim(), "gi") : null; } catch (e) { re = null; } }
    function paint(row) {
      var msg = row._msg, body = $(".msg", row);
      body.textContent = "";
      if (!re) { body.textContent = msg; return; }
      var last = 0, m; re.lastIndex = 0;
      while ((m = re.exec(msg)) && m[0].length) {
        body.appendChild(document.createTextNode(msg.slice(last, m.index)));
        body.appendChild(el("mark", "", m[0]));
        last = m.index + m[0].length;
      }
      body.appendChild(document.createTextNode(msg.slice(last)));
    }
    function add() {
      var raw = LINES[n++ % LINES.length], lv = raw[0];
      var row = el("span", "ln " + lv); row._msg = raw.slice(2); row._lv = LV.indexOf(lv);
      row.appendChild(el("span", "ts", stamp() + "  " + (900 + (n * 37) % 4300) + " " + lv + " "));
      row.appendChild(el("span", "msg")); paint(row);
      row.hidden = row._lv < min;
      out.appendChild(row);
      while (out.children.length > 400) out.removeChild(out.firstChild);
      total++; count.textContent = total + " lines";
      if (pin) out.scrollTop = out.scrollHeight;
      else if (!row.hidden) { missed++; latest.textContent = "↓ Latest " + missed; latest.hidden = false; }
    }
    function follow() { pin = true; missed = 0; latest.hidden = true; out.scrollTop = out.scrollHeight; }
    out.addEventListener("scroll", function () {
      if (out.scrollHeight - out.scrollTop - out.clientHeight < 12) { pin = true; missed = 0; latest.hidden = true; } else pin = false;
    });
    latest.addEventListener("click", follow);
    function loop() { if (!paused) add(); timer = setTimeout(loop, 240 + (n * 97) % 520); }
    pause.addEventListener("click", function () {
      paused = !paused; pause.setAttribute("aria-pressed", String(paused)); pause.textContent = paused ? "Resume" : "Pause";
    });
    $$("[data-lv]").forEach(function (b) {
      b.addEventListener("click", function () {
        min = +b.getAttribute("data-lv");
        $$("[data-lv]").forEach(function (o) { o.setAttribute("aria-pressed", String(o === b)); });
        $$(".ln", out).forEach(function (r) { r.hidden = r._lv < min; });
        follow();
      });
    });
    hl.addEventListener("input", function () { readRe(); $$(".ln", out).forEach(paint); });
    readRe();
    for (var k = 0; k < 12; k++) add();
    /* it streams only while it is on screen */
    if (!calm && "IntersectionObserver" in window) {
      new IntersectionObserver(function (en) {
        if (en[0].isIntersecting) { if (!timer) loop(); } else { clearTimeout(timer); timer = null; }
      }, { threshold: 0.2 }).observe(out);
    }
  })();

  /* push and pull */
  if ($("#xfer")) (function () {
    var files = {
      pc: [{ n: "adb.exe", s: "7.4 MB" }, { n: "fastboot.exe", s: "2.0 MB" }, { n: "app.apk", s: "48 MB" }],
      dev: [{ n: "01-home.png", s: "179.3 KB" }, { n: "02-read.png", s: "2.6 MB" }, { n: "binary64.bin", s: "314.6 KB" }]
    };
    var sel = null, busy = false, fresh = null;
    var push = $("#xfer-push"), pull = $("#xfer-pull"), msg = $("#xfer-msg"), prog = $("#xfer-prog");
    function draw() {
      ["pc", "dev"].forEach(function (side) {
        var ul = $('.pane[data-side="' + side + '"] ul'); ul.textContent = "";
        files[side].forEach(function (f) {
          var li = el("li", fresh === side + f.n ? "new" : ""), b = el("button"); b.type = "button";
          b.appendChild(document.createTextNode(f.n)); b.appendChild(el("small", "", f.s));
          b.setAttribute("aria-pressed", String(!!sel && sel.side === side && sel.f === f));
          b.addEventListener("click", function () {
            if (busy) return;
            sel = { side: side, f: f }; fresh = null;
            msg.textContent = f.n + (side === "pc" ? " on this PC" : " on the device");
            draw();
          });
          li.appendChild(b); ul.appendChild(li);
        });
      });
      push.disabled = busy || !sel || sel.side !== "pc";
      pull.disabled = busy || !sel || sel.side !== "dev";
    }
    function send(to) {
      var f = sel.f, t0 = Date.now(), ms = calm ? 0 : 1500;
      busy = true; draw();
      (function step() {
        var p = ms ? Math.min(1, (Date.now() - t0) / ms) : 1;
        prog.style.width = p * 100 + "%";
        msg.textContent = "Copying " + f.n + ", " + Math.round(p * 100) + " %";
        if (p < 1) return requestAnimationFrame(step);
        if (!files[to].some(function (x) { return x.n === f.n; })) files[to].push({ n: f.n, s: f.s });
        busy = false; sel = null; fresh = to + f.n;
        msg.textContent = f.n + (to === "dev" ? " is on the device." : " is on this PC.");
        setTimeout(function () { prog.style.width = "0"; }, 500);
        draw();
      })();
    }
    push.addEventListener("click", function () { send("dev"); });
    pull.addEventListener("click", function () { send("pc"); });
    draw();
  })();

  /* every control is also a command */
  if ($("#pad")) (function () {
    var cli = $("#pad-cli"), py = $("#pad-py"), run = 0;
    $$("#pad .pad-row button").forEach(function (b) {
      b.addEventListener("click", function () {
        var c = b.getAttribute("data-cli"), p = b.getAttribute("data-py"), mine = ++run;
        if (b.hasAttribute("data-toggle")) {
          var on = b.getAttribute("aria-pressed") !== "true";
          b.setAttribute("aria-pressed", String(on));
          c = b.getAttribute("data-toggle") + (on ? " on" : " off");
          p = "dev." + b.getAttribute("data-fn") + "(" + (on ? "True" : "False") + ")";
        } else { b.classList.add("hit"); setTimeout(function () { b.classList.remove("hit"); }, 500); }
        py.textContent = "";
        typeInto(cli, "adbcentral -s SERIAL " + c, function () { return mine === run; }, 12)
          .then(function () { return typeInto(py, p, function () { return mine === run; }, 12); });
      });
    });
  })();

  /* sessions side by side */
  $$("#tiles [data-n]").forEach(function (b) {
    b.addEventListener("click", function () {
      var box = $("#tiles"); box.setAttribute("data-n", b.getAttribute("data-n"));
      $$("[data-n]", box).forEach(function (o) { o.setAttribute("aria-pressed", String(o === b)); });
      $$(".tile", box).forEach(function (t) { t.style.animation = "none"; void t.offsetWidth; t.style.animation = ""; });
    });
  });

  /* ══ install ═══════════════════════════════════════════════════════ */

  /* your system: picked from the browser, and yours to change */
  if ($("#ospick")) (function () {
    var p = ((navigator.userAgentData && navigator.userAgentData.platform) || navigator.platform || "").toLowerCase();
    var guess = /win/.test(p) ? "windows" : /mac|iphone|ipad/.test(p) ? "macos" : "linux";
    var note = $("#os-note");
    function set(os, mine) {
      document.documentElement.setAttribute("data-os-now", os);
      $$("[data-os-set]").forEach(function (b) { b.setAttribute("aria-pressed", String(b.getAttribute("data-os-set") === os)); });
      $$("tr[data-os-row]").forEach(function (r) { r.classList.toggle("mine", r.getAttribute("data-os-row") === os); });
      if (note) note.textContent = mine ? "" : "picked from your browser";
    }
    $$("[data-os-set]").forEach(function (b) { b.addEventListener("click", function () { set(b.getAttribute("data-os-set"), true); }); });
    set(guess, false);
  })();

  /* download, unzip, double-click: the line fills as you reach it */
  $$(".stepline").forEach(function (s) { onSeen(s, function () { s.classList.add("run"); }, 0.6); });

  /* the first run of the Windows app, as a sketch */
  if ($("#firstrun")) (function () {
    var box = $("#firstrun"), play = $("#fr-play"), steps = $$(".fr-steps li", box), start = $(".fr-start", box), run = 0;
    function go() {
      var mine = ++run;
      box.classList.remove("done"); start.classList.remove("on");
      steps.forEach(function (s) { s.className = ""; });
      play.textContent = "Running…"; play.disabled = true;
      var chain = wait(300);
      steps.forEach(function (s) {
        chain = chain.then(function () { if (mine === run) s.className = "busy"; return wait(1100); })
          .then(function () { if (mine === run) s.className = "ok"; return wait(220); });
      });
      chain.then(function () {
        if (mine !== run) return;
        box.classList.add("done"); start.classList.add("on");
        play.textContent = "Play it again"; play.disabled = false;
      });
    }
    play.addEventListener("click", go);
    onSeen(box, go, 0.5);
  })();

  /* a first session, replayed from a real one */
  if ($("#replay-out")) (function () {
    var SESSION = [
      ["c", "pip install adbcentral"], ["o", "Successfully installed adbcentral-1.8.0"],
      ["c", "adbcentral doctor"],
      ["o", "adb      : Android Debug Bridge version 1.0.41\n           C:\\Users\\you\\.adbcentral\\tools\\platform-tools\\adb.exe\nscrcpy   : found at C:\\Users\\you\\.adbcentral\\tools\\scrcpy\\scrcpy.exe\nadbcentral : 1.8.0"],
      ["c", "adbcentral devices"], ["o", "R5CT30ABCDE  device  model=V2318"],
      ["c", "adbcentral -s R5CT30ABCDE info"],
      ["o", "model:           V2318\nbrand:           vivo\nandroid_version: 16\nkind_label:      Phone\ndisplay_size:    1080x2400"],
      ["c", "adbcentral-gui"]
    ];
    var out = $("#replay-out"), again = $("#replay-again"), run = 0;
    function play() {
      var mine = ++run, n = 0;
      out.textContent = "";
      (function next() {
        if (mine !== run || n >= SESSION.length) return;
        var kind = SESSION[n][0], text = SESSION[n][1]; n++;
        if (kind === "o") { out.appendChild(el("span", "t-o", text + "\n")); return setTimeout(next, calm ? 0 : 500); }
        out.appendChild(el("span", "t-p", "PS> "));
        var s = el("span", "t-c"); out.appendChild(s);
        typeInto(s, text, function () { return mine === run; }, 28).then(function () {
          out.appendChild(document.createTextNode("\n")); setTimeout(next, calm ? 0 : 350);
        });
      })();
    }
    again.addEventListener("click", play);
    onSeen(out, play, 0.4);
  })();

  /* ══ guide ═════════════════════════════════════════════════════════ */

  /* how is it connected? the same choice as in the app, and what it means on the CLI and in Python */
  if ($("#connect") && $(".guide-toc") && !$("#rel-all")) (function () {
    var WAYS = {
      usb: { name: "USB", gui: ["Connect a device", "USB"], cli: "adbcentral -s R5CT30ABCDE info",
        py: 'dev = ADBHandler(ADBConfig(serial="R5CT30ABCDE"))' },
      net: { name: "Network", gui: ["Connect a device", "Network", "IP and port"], cli: "adbcentral -s 192.168.1.50:5555 info",
        py: 'dev = ADBHandler(ADBConfig(host="192.168.1.50", port=5555))' },
      remote: { name: "Remote", gui: ["Connect a device", "Remote", "Scan devices there"], cli: "adbcentral --adb-host lab-pc-01 -s DEVICE info",
        py: 'dev = ADBHandler(ADBConfig(\n    adb_server_host="lab-pc-01", serial="DEVICE"))' }
    };
    var box = el("div", "con picker try"), barEl = el("div", "con-bar");
    barEl.appendChild(el("label", "", "How is it connected?"));
    var rows = el("div", "pad-out picker-out"), run = 0, outs = {};
    [["gui", "GUI", "var(--amber)"], ["cli", "CLI", "var(--green)"], ["py", "Python", "var(--blue)"]].forEach(function (r) {
      var row = el("div"), label = el("span");
      label.appendChild(icon(r[0])); label.appendChild(document.createTextNode(r[1]));
      outs[r[0]] = el("code"); row.appendChild(label); row.appendChild(outs[r[0]]); rows.appendChild(row);
    });
    function pick(key, animate) {
      var w = WAYS[key], mine = ++run;
      $$("button", barEl).forEach(function (b) { b.setAttribute("aria-pressed", String(b._key === key)); });
      outs.gui.textContent = w.gui.join(" › ");
      if (!animate) { outs.cli.textContent = w.cli; outs.py.textContent = w.py; return; }
      outs.py.textContent = "";
      typeInto(outs.cli, w.cli, function () { return mine === run; }, 12)
        .then(function () { return typeInto(outs.py, w.py, function () { return mine === run; }, 12); });
    }
    Object.keys(WAYS).forEach(function (k) {
      var b = el("button", "", WAYS[k].name); b.type = "button"; b._key = k;
      b.addEventListener("click", function () { pick(k, true); });
      barEl.appendChild(b);
    });
    box.appendChild(barEl); box.appendChild(rows);
    var desc = $("#connect .desc");
    desc.parentNode.insertBefore(box, desc.nextSibling);
    var note = el("p", "try-note", "Pick one, as in the app's Connect dialog.");
    box.parentNode.insertBefore(note, box.nextSibling);
    pick("usb", false);
  })();

  /* show one front-end only: on the guide and the features page */
  if ($(".mode .tag.cli") && $(".mode .tag.py") && $(".guide-hero") && !$("#ospick")) (function () {
    $$(".mode").forEach(function (m) {
      var t = $(".tag", m);
      m.setAttribute("data-kind", !t ? "" : t.classList.contains("gui") ? "gui" : t.classList.contains("cli") ? "cli" : t.classList.contains("py") ? "py" : "");
    });
    var strip = el("div", "filterbar"), wrap = el("div", "wrap"), seg = el("div", "seg");
    wrap.appendChild(el("span", "", "Show"));
    var saved = "all";
    try { saved = localStorage.getItem("adbc-show") || "all"; } catch (e) {}
    function set(v) {
      if (v === "all") document.body.removeAttribute("data-show"); else document.body.setAttribute("data-show", v);
      $$("button", seg).forEach(function (b) { b.setAttribute("aria-pressed", String(b._v === v)); });
      try { localStorage.setItem("adbc-show", v); } catch (e) {}
    }
    [["all", "All three", ""], ["gui", "GUI", "var(--amber)"], ["cli", "CLI", "var(--green)"], ["py", "Python", "var(--blue)"]].forEach(function (o) {
      var b = el("button"); b.type = "button"; b._v = o[0];
      if (ICON[o[0]]) b.appendChild(icon(o[0]));
      b.appendChild(document.createTextNode(o[1]));
      b.addEventListener("click", function () { set(o[0]); });
      seg.appendChild(b);
    });
    wrap.appendChild(seg); strip.appendChild(wrap);
    var hero = $(".guide-hero");
    hero.parentNode.insertBefore(strip, hero.nextSibling);
    document.body.classList.add("has-filter");
    set(saved);
  })();

  /* ══ CLI: a terminal that runs what you click ══════════════════════ */
  if ($("#cli-search")) (function () {
    var S = "R5CT30ABCDE";
    var RUNS = {
      "devices": ["adbcentral devices", S + "  device  model=V2318"],
      "state": ["adbcentral -s " + S + " state", "device"],
      "info": ["adbcentral -s " + S + " info",
        "serial:          " + S + "\nmodel:           V2318\nbrand:           vivo\nandroid_version: 16\nsdk:             36\nabi:             arm64-v8a\nautomotive:      no\nkind:            phone\nkind_label:      Phone\ntelephony:       yes\ndisplay_size:    1080x2400"],
      "health": ["adbcentral -s " + S + " health",
        "battery   100%  (full)\ntemp      30.9 °C\nmemory    3164 MB free of 7305 MB\ncpu       6%\nuptime    22:36:59 up 8 days, 21:25,  0 users,  load average: 0.33, 0.47, 0.51"],
      "displays": ["adbcentral -s " + S + " displays", "  0   1080x2400  Built-in Screen"],
      "build-info": ["adbcentral -s " + S + " build-info",
        "ro.product.manufacturer          vivo\nro.product.brand                 vivo\nro.product.model                 V2318\nro.product.cpu.abi               arm64-v8a\nro.build.version.release         16\nro.build.version.sdk             36\nro.build.version.security_patch  2026-11-01\nro.build.type                    user"],
      "call-state": ["adbcentral -s " + S + " call-state", "idle"],
      "getprop": ["adbcentral -s " + S + " getprop ro.build.version.release", "16"],
      "shell": ["adbcentral -s " + S + " shell -- getprop ro.product.model", "V2318"],
      "phone-support": ["adbcentral -s " + S + " phone-support",
        "telephony   yes\ndialler     com.android.contacts/com.android.dialer.TwelveKeyDialer\nmessages    com.google.android.apps.messaging/.ui.conversation.LaunchConversationActivity"],
      "doctor": ["adbcentral doctor",
        "adb      : Android Debug Bridge version 1.0.41\n           C:\\Users\\you\\.adbcentral\\tools\\platform-tools\\adb.exe\nscrcpy   : found at C:\\Users\\you\\.adbcentral\\tools\\scrcpy\\scrcpy.exe\nserver   : port 5037, adb 37.0.3, protocol 41\nadbcentral : 1.8.0"],
      "version": ["adbcentral version",
        "adbcentral 1.8.0     C:\\Python311\\Lib\\site-packages\\adbcentral\nadb      37.0.4    C:\\Users\\you\\.adbcentral\\tools\\platform-tools\\adb.exe   (ADB Central's tools folder)\nscrcpy   5.1       C:\\Users\\you\\.adbcentral\\tools\\scrcpy\\scrcpy.exe   (ADB Central's tools folder)"]
    };
    var input = $("#cli-search"), rows = $$("tr[data-cmd]");

    /* the drawer at the bottom of the window */
    var dock = el("div", "dock"), head = el("div", "dock-head"), title = el("b", "", "Terminal"),
      hint = el("span", "", "recorded on a phone over USB"), shut = el("button", "", "Hide"), body = el("pre", "dock-out");
    shut.type = "button";
    head.appendChild(title); head.appendChild(hint); head.appendChild(shut);
    dock.appendChild(head); dock.appendChild(body); document.body.appendChild(dock);
    var run = 0;
    function open(yes) { dock.classList.toggle("on", yes); shut.textContent = yes ? "Hide" : "Show"; }
    shut.addEventListener("click", function () { open(!dock.classList.contains("on")); });
    function exec(cmd) {
      var r = RUNS[cmd], mine = ++run;
      open(true);
      body.appendChild(el("span", "t-p", "PS> "));
      var s = el("span", "t-c"); body.appendChild(s);
      body.scrollTop = body.scrollHeight;
      typeInto(s, r[0], function () { return mine === run; }, 16).then(function () {
        s.textContent = r[0];
        body.appendChild(document.createTextNode("\n"));
        return wait(260);
      }).then(function () {
        body.appendChild(el("span", "t-o", r[1] + "\n"));
        body.scrollTop = body.scrollHeight;
      });
    }
    var withRun = 0;
    rows.forEach(function (row) {
      var cmd = row.getAttribute("data-cmd"), cell = row.cells[0], name = $("code", cell);
      if (name) {
        name.title = "Click to copy";
        name.addEventListener("click", function () {
          copy("adbcentral " + cmd, function () { toast("Copied: adbcentral " + cmd); });
        });
      }
      if (!RUNS[cmd]) return;
      withRun++;
      var b = el("button", "runbtn", "Run"); b.type = "button";
      b.setAttribute("aria-label", "Run " + cmd + " in the terminal below");
      b.addEventListener("click", function () { exec(cmd); });
      cell.appendChild(b);
    });
    var note = el("p", "cli-hint");
    note.appendChild(el("kbd", "", "/"));
    note.appendChild(document.createTextNode(" goes to the search. A click on a command's name copies it. " + withRun +
      " commands have a Run button: it plays a recorded run in the terminal at the bottom."));
    var count = $("#cli-count");
    count.parentNode.insertBefore(note, count.nextSibling);
    addEventListener("keydown", function (e) {
      if (e.key === "/" && !/^(INPUT|TEXTAREA)$/.test(document.activeElement.tagName)) { e.preventDefault(); input.focus(); input.select(); }
    });

    /* what the search found is marked in the rows */
    function unmark(row) {
      $$("mark.hit", row).forEach(function (m) { m.parentNode.replaceChild(document.createTextNode(m.textContent), m); });
      row.normalize();
    }
    function mark(row, q) {
      var walk = document.createTreeWalker(row, NodeFilter.SHOW_TEXT, null), nodes = [], n;
      while ((n = walk.nextNode())) if (n.parentNode.tagName !== "BUTTON") nodes.push(n);
      nodes.forEach(function (t) {
        var at = t.nodeValue.toLowerCase().indexOf(q);
        if (at < 0) return;
        var hit = t.splitText(at); hit.splitText(q.length);
        var m = el("mark", "hit", hit.nodeValue); hit.parentNode.replaceChild(m, hit);
      });
    }
    input.addEventListener("input", function () {
      var q = input.value.trim().toLowerCase();
      rows.forEach(function (row) { unmark(row); if (q.length > 1) mark(row, q); });
    });
    /* it shows itself once, so the terminal is not a secret */
    setTimeout(function () { exec("devices"); }, calm ? 0 : 1200);
  })();

  /* ══ releases ══════════════════════════════════════════════════════ */
  function releasesReady(list) {
    var all = $("#rel-all");
    if (!all || !list || !list.length) return;
    function ver(r) { return r.tag_name.replace(/^v/, ""); }
    function idOf(r) { return "v" + ver(r).replace(/\./g, "-"); }
    function jump(r) {
      var d = document.getElementById(idOf(r)); if (!d) return;
      d.hidden = false; d.open = true; d.classList.remove("flash"); void d.offsetWidth; d.classList.add("flash");
      d.scrollIntoView({ behavior: calm ? "auto" : "smooth", block: "start" });
    }

    /* how many things each release added, changed and fixed */
    list.forEach(function (r) {
      var d = document.getElementById(idOf(r)); if (!d || $(".counts", d)) return;
      var counts = { Added: 0, Changed: 0, Fixed: 0 }, at = null;
      String(r.body || "").split("\n").forEach(function (line) {
        var h = /^#{1,6}\s+(\w+)/.exec(line);
        if (h) { at = counts.hasOwnProperty(h[1]) ? h[1] : null; return; }
        if (at && /^[-*]\s+/.test(line)) counts[at]++;
      });
      var box = el("span", "counts");
      Object.keys(counts).forEach(function (k) {
        if (counts[k]) box.appendChild(el("i", "c-" + k.toLowerCase(), counts[k] + " " + k.toLowerCase()));
      });
      $("summary", d).appendChild(box);
    });
    reveal($$(".rel", all));

    /* all of them on one line of time */
    var line = $("#rel-time");
    if (line) {
      line.textContent = "";
      var times = list.map(function (r) { return new Date(r.published_at).getTime(); });
      var lo = Math.min.apply(null, times), hi = Math.max.apply(null, times), span = Math.max(1, hi - lo);
      var dayOf = function (t) { var d = new Date(t); return d.getFullYear() + "-" + d.getMonth() + "-" + d.getDate(); };
      var x = function (t) { var d = new Date(t); d.setHours(12, 0, 0, 0); return 2 + 96 * Math.min(1, Math.max(0, (d.getTime() - lo) / span)); };
      line.appendChild(el("div", "axis"));
      var stack = {}, lastTick = -99, width = line.clientWidth || 900;
      list.slice().reverse().forEach(function (r, i) {
        var t = new Date(r.published_at).getTime(), key = dayOf(t), k = stack[key] = (stack[key] || 0) + 1, left = x(t);
        if (k === 1 && (left - lastTick) / 100 * width > 58) {
          var tk = el("span", "tick", new Date(t).toLocaleDateString("en-GB", { day: "numeric", month: "short" }));
          tk.style.left = left + "%"; line.appendChild(tk); lastTick = left;
        }
        var b = el("button", /\.0$/.test(ver(r)) ? "big" : ""); b.type = "button";
        if (r === list[0]) b.classList.add("newest");
        b.style.left = left + "%"; b.style.bottom = (20 + (k - 1) * 24) + "px";
        b.style.animationDelay = (calm ? 0 : 0.5 + i * 0.07) + "s";
        b.setAttribute("aria-label", "Release " + ver(r));
        b.appendChild(el("span", "tip", ver(r)));
        b.addEventListener("click", function () { jump(r); });
        line.appendChild(b);
      });
    }

    /* a search through all the notes */
    var find = $("#rel-find input"), found = $("#rel-find span");
    if (find && !find._on) {
      find._on = true;
      find.addEventListener("input", function () {
        var q = find.value.trim().toLowerCase(), n = 0, items = $$(".rel", all);
        items.forEach(function (d) {
          var hit = !q || d.textContent.toLowerCase().indexOf(q) >= 0;
          d.hidden = !hit; d.classList.add("rv-in");
          if (hit) n++;
        });
        found.textContent = q ? n + " of " + items.length + " releases mention it" : "";
      });
    }

    /* the app's own way to a new version: the chip in the status bar */
    var chip = $("#upd-chip");
    if (chip && !chip._on) {
      chip._on = true;
      var newest = ver(list[0]), before = list[1] ? ver(list[1]) : newest;
      var have = $("#upd-ver"), msg = $("#upd-msg"), act = $("#upd-act"), fill = $("#upd-fill"), state = "old";
      have.textContent = before;
      function say(t) { msg.textContent = t; }
      chip.addEventListener("click", function () {
        if (state === "busy") return;
        var was = state; state = "busy"; act.hidden = true;
        say("Checking GitHub Releases…");
        wait(900).then(function () {
          if (was === "new") { state = "new"; return say("ADB Central " + newest + " is the newest release."); }
          state = "old"; say("ADB Central " + newest + " is out."); act.hidden = false;
        });
      });
      act.addEventListener("click", function () {
        state = "busy"; act.hidden = true; fill.style.width = "0";
        say("Updating ADB Central…");
        wait(60).then(function () { fill.style.width = "55%"; return wait(1000); })
          .then(function () { say("Refreshing adb and scrcpy…"); fill.style.width = "90%"; return wait(900); })
          .then(function () { say("Restarting…"); fill.style.width = "100%"; return wait(700); })
          .then(function () {
            have.textContent = newest; chip.classList.add("fresh"); fill.style.width = "0"; state = "new";
            say("Connected. ADB Central " + newest + " runs.");
          });
      });
    }
  }
  if (window.adbcReleases) releasesReady(window.adbcReleases);
  document.addEventListener("adbc:releases", function (e) { releasesReady(e.detail); });
})();
