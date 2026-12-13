// Kiln's drawing of the Neptune 4 Max's TJC screen (kiln_screen/web.py).
// Polls "state" (it waits until something changes), draws the current
// page, and in the emulator sends clicks back as the screen's touches.
// Text from the printer (file names) only ever goes in as textContent.
"use strict";

const SVG = "http://www.w3.org/2000/svg";
const $ = (id) => document.getElementById(id);
let state = null;
let version = null;
let drawings = true;

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

function el(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined && text !== null) e.textContent = text;
  return e;
}

function fit() {
  const s = Math.min(window.innerWidth / 272, window.innerHeight / 514);
  const box = $("device");
  box.style.transform = "scale(" + s + ")";
  box.style.left = (window.innerWidth - 272 * s) / 2 + "px";
  box.style.top = (window.innerHeight - 514 * s) / 2 + "px";
}

// What the host draws near the top (the printer's name on the home page)
// would sit on the first rows: start the rows below it
function reserveTop(s) {
  let top = 0;
  if (drawings) {
    for (const op of s.draw) {
      if (op.y < 120 && op.w * op.h < 272 * 480 / 2) {
        top = Math.max(top, op.y + op.h);
      }
    }
  }
  $("content").style.paddingTop = (top + 8) + "px";
}

async function send(body) {
  if (!state || !state.touch) return;
  try {
    await fetch("touch", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
  } catch (e) {
    // the next poll shows the connection state
  }
}

function svg(tag, attrs) {
  const e = document.createElementNS(SVG, tag);
  for (const k in attrs) e.setAttribute(k, attrs[k]);
  return e;
}

function drawOps(s) {
  const pad = $("draw");
  while (pad.firstChild) pad.removeChild(pad.firstChild);
  if (!drawings) return;
  // what the host drew takes clicks (as positions) once it asked for them
  const hit = s.touch && s.sendxy ? "hit" : "";
  for (const op of s.draw) {
    if (op.op === "fill") {
      pad.appendChild(svg("rect", { x: op.x, y: op.y, width: op.w,
        height: op.h, fill: op.color, class: hit }));
    } else if (op.op === "pic") {
      pad.appendChild(svg("rect", { x: op.x, y: op.y, width: op.w,
        height: op.h, fill: "none", stroke: "#4c566a" }));
    } else if (op.op === "text") {
      if (op.fill) {
        pad.appendChild(svg("rect", { x: op.x, y: op.y, width: op.w,
          height: op.h, fill: op.bg, class: hit }));
      }
      const anchor = ["start", "middle", "end"][op.xcen] || "start";
      const x = op.xcen === 1 ? op.x + op.w / 2
        : op.xcen === 2 ? op.x + op.w : op.x;
      const size = Math.max(9, Math.min(16, op.h * 0.7));
      const y = op.ycen === 0 ? op.y + size
        : op.ycen === 2 ? op.y + op.h - 2 : op.y + op.h / 2 + size / 3;
      const t = svg("text", { x: x, y: y, fill: op.color,
        "font-size": size, "text-anchor": anchor, class: hit });
      t.textContent = op.text;
      pad.appendChild(t);
    }
  }
  // display_connector's own touch areas (it acts on their x, y)
  for (const h of s.hotspots) {
    const r = svg("rect", { x: h.x0, y: h.y0, width: h.x1 - h.x0,
      height: h.y1 - h.y0, class: "hotspot" + (s.touch ? " hit" : "") });
    const title = svg("title", {});
    title.textContent = h.label;
    r.appendChild(title);
    if (s.touch) {
      r.addEventListener("click", () => send({ type: "xy",
        x: Math.round((h.x0 + h.x1) / 2), y: Math.round((h.y0 + h.y1) / 2) }));
    }
    pad.appendChild(r);
  }
}

function render(s) {
  document.body.classList.toggle("viewonly", !s.touch);
  $("title").textContent = s.title;
  $("badge").textContent = s.mode === "mirror" ? "Mirror, view only"
    : "Emulator";
  const fields = $("fields");
  fields.replaceChildren();
  let bar = null;
  for (const f of s.fields) {
    if (f.hidden || f.text === null) continue;
    if (f.bar !== null) bar = f.bar;
    const row = el("div", "field");
    row.appendChild(el("span", "label", f.label));
    row.appendChild(el("span", "value", f.text === "" ? "-" : f.text));
    fields.appendChild(row);
  }
  $("bar").hidden = bar === null;
  if (bar !== null) $("bar-fill").style.width = bar + "%";
  const buttons = $("buttons");
  buttons.replaceChildren();
  for (const b of s.buttons) {
    const btn = el("button", null, b.label);
    btn.type = "button";
    btn.title = b.action;
    btn.disabled = !b.enabled;
    if (b.selected) btn.classList.add("selected");
    if (s.touch) {
      btn.addEventListener("click", () => send({ type: "touch",
        page_id: b.page_id, comp: b.comp }));
    }
    buttons.appendChild(btn);
  }
  const inputs = $("inputs");
  inputs.replaceChildren();
  for (const i of s.inputs) {
    const row = el("div", "input");
    row.appendChild(el("span", null, i.label));
    const box = el("input");
    box.type = "number";
    box.min = 0;
    box.max = 65535;
    box.disabled = !s.touch;
    const btn = el("button", null, "Set");
    btn.type = "button";
    btn.disabled = !s.touch;
    btn.addEventListener("click", () => {
      const v = parseInt(box.value, 10);
      if (v >= 0 && v <= 65535) {
        send({ type: "number", page_id: i.page_id, comp: i.comp, value: v });
      }
    });
    row.append(box, btn);
    inputs.appendChild(row);
  }
  let note = "";
  if (!s.page) note = "Waiting for display_connector.";
  else if (!s.known_page) note = "A page this view doesn't know.";
  if (s.thumbnail) note += " A thumbnail was sent (not shown here).";
  $("note").textContent = note.trim();
  $("asleep").hidden = !s.sleeping;
  drawOps(s);
  reserveTop(s);
  details(s);
}

function details(s) {
  const facts = $("facts");
  facts.replaceChildren();
  const add = (k, v) => facts.append(el("dt", null, k), el("dd", null, v));
  add("Page", (s.page || "-") + " (id " + s.page_id + ")");
  add("Page from", s.page_source === "panel" ? "a touch on the screen"
    : s.page_source === "host" ? "display_connector" : "-");
  add("Instructions", String(s.counts.host));
  add("Screen packets", String(s.counts.panel));
  if (s.last_touch) {
    add("Last touch", "page " + s.last_touch.page_id + ", component " +
      s.last_touch.comp);
  }
  const comps = $("comps");
  comps.replaceChildren();
  for (const f of s.fields) {
    const tr = el("tr");
    tr.append(el("td", null, f.comp), el("td", null,
      JSON.stringify(f.attrs)));
    comps.appendChild(tr);
  }
  const log = $("log");
  log.replaceChildren();
  for (const [, dir, text] of s.log.slice().reverse()) {
    log.appendChild(el("li", dir === "<" ? "in" : null, dir + " " + text));
  }
}

// A click on something the host drew: its position, as the screen sends
// it with sendxy=1 (display_connector's own touch areas use it)
$("draw").addEventListener("click", (ev) => {
  if (!state || !state.touch || !state.sendxy) return;
  if (ev.target.classList && ev.target.classList.contains("hotspot")) return;
  const r = $("screen").getBoundingClientRect();
  const x = Math.round((ev.clientX - r.left) * 272 / r.width);
  const y = Math.round((ev.clientY - r.top) * 480 / r.height);
  send({ type: "xy", x: x, y: y });
});

$("more").addEventListener("click", () => { $("details").hidden = false; });
$("close").addEventListener("click", () => { $("details").hidden = true; });
$("drawings").addEventListener("change", (ev) => {
  drawings = ev.target.checked;
  if (state) {
    drawOps(state);
    reserveTop(state);
  }
});
window.addEventListener("resize", fit);
fit();

(async function poll() {
  for (;;) {
    try {
      const url = version === null ? "state" : "state?v=" + version;
      const r = await fetch(url, { cache: "no-store" });
      if (!r.ok) throw new Error("HTTP " + r.status);
      state = await r.json();
      version = state.version;
      $("offline").hidden = true;
      render(state);
      await sleep(150);
    } catch (e) {
      $("offline").hidden = false;
      version = null;
      await sleep(2000);
    }
  }
})();
