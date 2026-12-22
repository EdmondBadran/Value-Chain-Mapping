/* Animated value-chain views, shared by the website and the HTML report. No dependencies.
   VC.Flow draws one chain on a canvas, as sectors or on the map. VC.panel adds controls, ratings and a table. */
(function (root) {
  "use strict";

  const OTHER = -1;
  const STEPS = ["The company", "Direct suppliers", "Their suppliers", "Third step"];
  const TAU = Math.PI * 2;
  const clamp = (x, lo, hi) => Math.min(hi, Math.max(lo, x));
  const percent = (part, whole) => (whole > 0 ? Math.round((part / whole) * 100) : 0) + "%";
  const money = (value, index) => "$" + (value / index.scale).toFixed(2);

  /** The four measures per dimension, from the main suppliers of every tier (same rule as vcmap.score). */
  function measures(chain, index) {
    const rows = [];
    for (const tier of chain.t.filter((t) => t.v > 0)) {
      for (const [sector, value] of tier.n) if (sector !== OTHER) rows.push({ sector, share: value / tier.v });
    }
    const total = rows.reduce((sum, r) => sum + r.share, 0);
    return index.dimensions.map((label, d) => {
      let cumulative = 0, maximum = 0, weighted = 0, lead = null, leadPart = 0;
      const parts = {};
      for (const { sector, share } of rows) {
        const rated = index.scores[sector][d];
        cumulative += rated;
        maximum = Math.max(maximum, rated);
        weighted += share * rated;
        parts[sector] = (parts[sector] || 0) + share * rated;
        if (parts[sector] > leadPart) { leadPart = parts[sector]; lead = sector; }
      }
      return { d, label, cumulative, maximum, weighted, average: total > 0 ? weighted / total : 0, lead };
    });
  }

  /** Split the ribbon ends so that links leave and enter each bar side by side, at true width. */
  function sankey(chain, index, width, height) {
    const top = 54, bottom = 14, gap = clamp(height * 0.045, 19, 26), bar = width < 520 ? 7 : 12;
    const left = 4, right = width - bar - 4;
    const n = chain.t.length;
    const most = Math.max(...chain.t.map((t) => t.v), 1);
    const scale = (height - top - bottom - gap * 4) / most;
    const middle = top + (height - top - bottom) / 2;
    const x = (tier) => right - (tier / n) * (right - left);
    const company = { tier: 0, sector: index.sectors.findIndex((s) => s[0] === chain.s), value: chain.t[0].v, x: right,
      y: middle - (chain.t[0].v * scale) / 2, h: chain.t[0].v * scale, w: bar };
    const columns = [[company]];
    chain.t.forEach((tier, t) => {
      const shown = tier.n.filter((node) => node[1] > 0).length;
      let y = middle - (tier.v * scale + gap * Math.max(shown - 1, 0)) / 2 + gap / 3;
      columns.push(tier.n.map(([sector, value, home]) => {
        const node = { tier: t + 1, sector, value, home: value > 0 ? home / value : 0, x: x(t + 1), y, h: value * scale, w: bar };
        if (value > 0) y += node.h + gap;
        return node;
      }));
    });
    const ribbons = [];
    chain.t.forEach((tier, t) => {
      const from = columns[t + 1], to = columns[t];
      const matrix = t === 0 ? tier.n.map((node) => node[1]) : tier.l;
      const arriving = to.map((_, j) => from.reduce((sum, _f, i) => sum + matrix[i * to.length + j], 0) * scale);
      const enter = to.map((node, j) => node.y + (node.h - arriving[j]) / 2);
      from.forEach((source, i) => {
        let leave = source.y;
        to.forEach((target, j) => {
          const w = matrix[i * to.length + j] * scale;
          if (w <= 0) return;
          ribbons.push({ tier: t + 1, source, target, w, x0: source.x + bar, y0: leave, x1: target.x, y1: enter[j] });
          leave += w;
          enter[j] += w;
        });
      });
    });
    return { columns, ribbons, scale };
  }

  class Flow {
    constructor(canvas, index) {
      this.canvas = canvas;
      this.index = index;
      this.ctx = canvas.getContext("2d");
      this.state = { chain: null, view: "sectors", upto: 3, dimension: null };
      this.shown = [0, 0, 0, 0, 0, 0, 0]; // how far each tier has faded in
      this.mapness = 0;
      this.camera = null;
      this.particles = [];
      this.still = root.matchMedia("(prefers-reduced-motion: reduce)").matches;
      this.visible = true;
      this.last = 0;
      this.focus = null; // the bar, or the index of the economy, being pointed at
      this.tip = document.createElement("div");
      this.tip.className = "vc-tip";
      this.tip.hidden = true;
      canvas.parentElement.append(this.tip);
      new ResizeObserver(() => this.resize()).observe(canvas);
      new IntersectionObserver(([entry]) => { this.visible = entry.isIntersecting; this.wake(); }).observe(canvas);
      canvas.addEventListener("pointermove", (e) => this.point(e));
      canvas.addEventListener("pointerdown", (e) => this.point(e));
      // a finger leaves as soon as it lifts, so after a tap the answer stays until the next tap or scroll
      canvas.addEventListener("pointerleave", (e) => { if (e.pointerType !== "touch") this.unpoint(); });
      root.addEventListener("scroll", () => this.unpoint(), { passive: true });
      this.resize();
    }

    set(change) {
      const fresh = change.chain && change.chain !== this.state.chain;
      Object.assign(this.state, change);
      this.unpoint();
      if (fresh) {
        this.particles = [];
        this.camera = null;
        if (!this.still) this.shown.fill(0);
        this.layout();
      }
      this.settle();
      this.wake();
    }

    pause(still) {
      this.still = still;
      this.settle();
      this.wake();
    }

    /** Without motion, jump to the end of every transition. */
    settle() {
      if (!this.still || !this.plan) return;
      this.shown = this.shown.map((_, t) => (t <= this.state.upto ? 1 : 0));
      this.mapness = this.state.view === "map" ? 1 : 0;
      this.camera = this.aim();
      this.light(1);
    }

    /** Whether a ribbon, bar or route belongs to what is pointed at. */
    near(item) {
      const { focus } = this;
      if (focus === null) return true;
      if (typeof focus === "number") return item.i === focus || item.j === focus;
      return item === focus || item.source === focus || item.target === focus ||
        this.plan.ribbons.some((r) => (r.source === focus && r.target === item) || (r.target === focus && r.source === item));
    }

    /** Fade everything that does not belong to it. */
    light(ease) {
      for (const item of [...this.plan.ribbons, ...this.plan.columns.flat(), ...this.map.flows]) {
        const lit = item.lit ?? 1;
        item.lit = lit + ((this.near(item) ? 1 : 0.18) - lit) * ease;
      }
    }

    unpoint() {
      this.tip.hidden = true;
      if (this.focus === null) return;
      this.focus = null;
      this.settle();
      this.wake();
    }

    resize() {
      const box = this.canvas.getBoundingClientRect();
      if (!box.width || !box.height) return;
      const ratio = Math.min(root.devicePixelRatio || 1, 2);
      this.width = box.width;
      this.height = box.height;
      this.canvas.width = Math.round(box.width * ratio);
      this.canvas.height = Math.round(box.height * ratio);
      this.ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
      const style = getComputedStyle(this.canvas);
      const colour = (name) => style.getPropertyValue(name).trim();
      this.look = { ink: colour("--ink"), soft: colour("--ink-soft"), home: colour("--home"), abroad: colour("--abroad"),
        ribbon: colour("--ribbon"), land: colour("--land"), water: colour("--water"), font: style.fontFamily,
        nature: [0, 1, 2, 3, 4, 5].map((i) => colour("--rate-" + i)) };
      this.particles = [];
      this.layout();
      this.camera = null;
      this.settle();
      this.wake();
    }

    layout() {
      const { chain } = this.state;
      if (!chain || !this.width) return;
      this.plan = sankey(chain, this.index, this.width, this.height);
      const code = { CN1: "CHN", CN2: "CHN", MX1: "MEX", MX2: "MEX" }[chain.e] || chain.e;
      const home = this.index.economies.findIndex((e) => e[0] === code);
      const rest = this.index.economies.findIndex((e) => e[0] === "ROW"); // no place on a map, so only in the table
      const flows = new Map(), bought = new Map();
      for (const tier of chain.t) {
        for (const [i, j, value] of tier.p) if (i !== rest && j !== rest) flows.set(i + ">" + j, { i, j, value: value + (flows.get(i + ">" + j)?.value || 0) });
        for (const [i, value] of tier.c) if (i !== home && i !== rest) bought.set(i, value + (bought.get(i) || 0));
      }
      const spot = (i) => this.index.economies[i];
      for (const f of flows.values()) f.reach = Math.hypot(spot(f.i)[2] - spot(f.j)[2], spot(f.i)[3] - spot(f.j)[3]);
      this.map = { home, flows: [...flows.values()].sort((a, b) => b.value - a.value), bought };
      const near = new Set([home, ...this.map.flows.flatMap((f) => [f.i, f.j])]);
      const spots = [...near].filter((i) => i >= 0).map((i) => this.index.economies[i]);
      this.frame = { x0: Math.min(...spots.map((s) => s[2] - s[4])), x1: Math.max(...spots.map((s) => s[2] + s[4])),
        y0: Math.min(...spots.map((s) => s[3] - s[4])), y1: Math.max(...spots.map((s) => s[3] + s[4])) };
    }

    aim() {
      if (!this.frame) return null;
      const { x0, x1, y0, y1 } = this.frame, pad = 34;
      const zoom = clamp(Math.min((this.width - pad * 2) / (x1 - x0), (this.height - pad * 2 - 20) / (y1 - y0)), 0.2, 2.6);
      return { zoom, x: this.width / 2 - ((x0 + x1) / 2) * zoom, y: this.height / 2 + 8 - ((y0 + y1) / 2) * zoom };
    }

    wake() {
      if (this.frameId || !this.state.chain || !this.plan) return;
      this.frameId = root.requestAnimationFrame((now) => this.tick(now));
    }

    tick(now) {
      this.frameId = 0;
      const step = clamp((now - this.last) / 1000, 0, 0.05);
      this.last = now;
      if (!this.still) {
        const ease = 1 - Math.exp(-step * 3.4);
        this.shown = this.shown.map((s, t) => {
          // a tier starts to appear once the one below it is mostly there
          const wanted = t <= this.state.upto && (t === 0 || this.shown[t - 1] > 0.6) ? 1 : 0;
          return s + (wanted - s) * ease;
        });
        this.mapness += ((this.state.view === "map" ? 1 : 0) - this.mapness) * ease * 1.4;
        const aim = this.aim();
        this.camera = this.camera || aim;
        for (const key of Object.keys(aim)) this.camera[key] += (aim[key] - this.camera[key]) * ease;
        this.move(step);
        this.light(1 - Math.exp(-step * 14));
      }
      this.draw();
      if (!this.still && this.visible) this.wake();
    }

    move(step) {
      const onMap = this.state.view === "map";
      this.particles = this.particles.filter((p) => (p.at += step / p.time) < 1 && p.map === onMap);
      const wanted = onMap ? 90 : clamp(this.width * 0.45, 150, 420);
      const paths = onMap ? this.map.flows.map((f) => ({ f, weight: f.value * f.reach }))
        : this.plan.ribbons.filter((r) => this.shown[r.tier] > 0.5).map((r) => ({ f: r, weight: r.w }));
      const all = paths.reduce((sum, p) => sum + p.weight, 0);
      if (!all) return;
      const births = Math.min(Math.ceil((wanted / 3) * step + Math.random() * 0.6), wanted - this.particles.length);
      for (let b = 0; b < births; b++) {
        let pick = Math.random() * all, k = 0;
        while (k < paths.length - 1 && (pick -= paths[k].weight) > 0) k++;
        const path = paths[k].f;
        this.particles.push({ map: onMap, path, at: 0, time: 2.4 + Math.random() * 1.4, off: Math.random(),
          home: !onMap && Math.random() < path.source.home, size: 1.3 + Math.random() * 1.1 });
      }
    }

    draw() {
      const { ctx } = this;
      ctx.clearRect(0, 0, this.width, this.height);
      if (this.mapness < 0.98) this.drawSectors(1 - this.mapness);
      if (this.mapness > 0.02) this.drawMap(this.mapness);
      ctx.globalAlpha = 1;
    }

    text(words, x, y, { size = 12, weight = 400, align = "left", colour = this.look.ink, halo = true } = {}) {
      const { ctx } = this;
      ctx.font = `${weight} ${size}px ${this.look.font}`;
      ctx.textAlign = align;
      if (halo) {
        ctx.strokeStyle = this.look.water;
        ctx.lineWidth = 3;
        ctx.lineJoin = "round";
        ctx.strokeText(words, x, y);
      }
      ctx.fillStyle = colour;
      ctx.fillText(words, x, y);
      return ctx.measureText(words).width;
    }

    drawSectors(alpha) {
      const { ctx, look, plan, index } = this;
      const rated = this.state.dimension;
      const small = this.width < 520;
      for (const r of plan.ribbons) {
        const fade = alpha * this.shown[r.tier];
        if (fade < 0.01) continue;
        const mid = (r.x0 + r.x1) / 2, w = Math.max(r.w, 0.4);
        ctx.globalAlpha = fade * 0.55 * (r.lit ?? 1);
        ctx.fillStyle = rated === null || r.source.sector === OTHER ? look.ribbon : look.nature[index.scores[r.source.sector][rated]];
        ctx.beginPath();
        ctx.moveTo(r.x0, r.y0);
        ctx.bezierCurveTo(mid, r.y0, mid, r.y1, r.x1, r.y1);
        ctx.lineTo(r.x1, r.y1 + w);
        ctx.bezierCurveTo(mid, r.y1 + w, mid, r.y0 + w, r.x0, r.y0 + w);
        ctx.fill();
      }
      for (const p of this.particles) {
        if (p.map) continue;
        const r = p.path, t = p.at, s = 1 - t, mid = (r.x0 + r.x1) / 2;
        const x = s * s * s * r.x0 + 3 * s * t * mid + t * t * t * r.x1;
        const y = (s * s * s + 3 * s * s * t) * r.y0 + (3 * s * t * t + t * t * t) * r.y1 + p.off * r.w;
        ctx.globalAlpha = alpha * this.shown[r.tier] * Math.min(1, t * 8, s * 8) * (r.lit ?? 1);
        ctx.fillStyle = rated !== null ? look.water : p.home ? look.home : look.abroad;
        ctx.beginPath();
        ctx.arc(x, y, p.size, 0, TAU);
        ctx.fill();
      }
      plan.columns.forEach((nodes, t) => {
        const fade = alpha * this.shown[t];
        if (fade < 0.01) return;
        ctx.globalAlpha = fade;
        for (const node of nodes) {
          if (!(node.value > 0)) continue;
          ctx.globalAlpha = fade * (0.25 + 0.75 * (node.lit ?? 1));
          const h = Math.max(node.h, 1.5);
          if (rated !== null) {
            ctx.fillStyle = node.sector === OTHER ? look.ribbon : look.nature[index.scores[node.sector][rated]];
            ctx.fillRect(node.x, node.y, node.w, h);
          } else if (t === 0) {
            ctx.fillStyle = look.ink;
            ctx.fillRect(node.x, node.y, node.w, h);
          } else {
            ctx.fillStyle = look.home;
            ctx.fillRect(node.x, node.y, node.w, h * node.home);
            ctx.fillStyle = look.abroad;
            ctx.fillRect(node.x, node.y + h * node.home, node.w, h * (1 - node.home));
          }
          const name = node.sector === OTHER ? "Other sectors" : index.sectors[node.sector][2];
          const score = rated !== null && node.sector !== OTHER ? " " + index.scores[node.sector][rated] : "";
          this.text(name + score, t === 0 ? node.x + node.w : node.x, node.y - 5,
            { size: small ? 10.5 : 13, align: t === 0 ? "right" : "left", weight: t === 0 || score ? 600 : 400 });
        }
        ctx.globalAlpha = fade;
        const head = t === 0 && small ? "Company" : STEPS[t] || "Step " + t;
        const at = t === 0 ? nodes[0].x + nodes[0].w : nodes[0].x;
        if (t > 0 || this.width > 330) this.text(head, at, t === 0 && small ? 28 : 14, { size: small ? 12 : 15, weight: 600, align: t === 0 ? "right" : "left" });
        if (t > 0) {
          const tier = this.state.chain.t[t - 1];
          if (!(tier.v > 0)) this.text("nothing bought", at, small ? 28 : 31, { size: small ? 10.5 : 13, colour: look.soft });
          else this.text(percent(tier.v - tier.f, tier.v) + (small ? " abroad" : " from abroad"), at, small ? 28 : 31,
            { size: small ? 10.5 : 13, colour: look.abroad, weight: 600 });
        }
      });
    }

    arc(flow) {
      const [, , ax, ay, ar] = this.index.economies[flow.i], [, , bx, by, br] = this.index.economies[flow.j];
      const { zoom, x, y } = this.camera;
      const x0 = ax * zoom + x, y0 = ay * zoom + y, x1 = bx * zoom + x, y1 = by * zoom + y;
      const reach = Math.hypot(x1 - x0, y1 - y0) || 1;
      const bend = Math.min(reach * 0.22, 60);
      const side = x1 >= x0 ? 1 : -1; // bow upwards
      return { x0, y0, x1, y1, cx: (x0 + x1) / 2 + ((y1 - y0) / reach) * bend * side, cy: (y0 + y1) / 2 - ((x1 - x0) / reach) * bend * side,
        from: Math.min((ar * zoom) / reach, 0.45) * 0.8, to: 1 - Math.min((br * zoom) / reach, 0.45) * 0.8 };
    }

    drawMap(alpha) {
      const { ctx, look, index, map, camera } = this;
      if (!camera) return;
      const spot = (e) => [e[2] * camera.zoom + camera.x, e[3] * camera.zoom + camera.y, e[4] * camera.zoom];
      const most = Math.max(...map.bought.values(), 1);
      index.economies.forEach((e, i) => {
        if (e[0] === "ROW") return;
        const [x, y, r] = spot(e);
        // circles fade out before the edge of the view would cut them
        const inside = clamp((Math.min(x, this.width - x, y, this.height - y) - r) / 14 + 1, 0, 1);
        if (!inside) return;
        ctx.globalAlpha = alpha * inside;
        ctx.fillStyle = i === map.home ? look.home : look.land;
        ctx.beginPath();
        ctx.arc(x, y, r, 0, TAU);
        ctx.fill();
        if (map.bought.has(i)) {
          ctx.globalAlpha = alpha * inside * (0.25 + 0.65 * (map.bought.get(i) / most));
          ctx.fillStyle = look.abroad;
          ctx.fill();
        }
      });
      const widest = Math.max(...map.flows.map((f) => f.value), 1);
      ctx.strokeStyle = look.abroad;
      for (const flow of map.flows) {
        const a = this.arc(flow);
        ctx.globalAlpha = alpha * 0.4 * (flow.lit ?? 1);
        ctx.lineWidth = 0.8 + 4.5 * Math.sqrt(flow.value / widest);
        ctx.beginPath();
        ctx.moveTo(a.x0, a.y0);
        ctx.quadraticCurveTo(a.cx, a.cy, a.x1, a.y1);
        ctx.stroke();
      }
      for (const p of this.particles) {
        if (!p.map) continue;
        const a = this.arc(p.path), t = a.from + (a.to - a.from) * p.at, s = 1 - t;
        ctx.globalAlpha = alpha * Math.min(1, p.at * 8, (1 - p.at) * 8) * (p.path.lit ?? 1);
        ctx.fillStyle = look.ink;
        ctx.beginPath();
        ctx.arc(s * s * a.x0 + 2 * s * t * a.cx + t * t * a.x1, s * s * a.y0 + 2 * s * t * a.cy + t * t * a.y1, p.size, 0, TAU);
        ctx.fill();
      }
      const named = [map.home, ...[...map.bought].sort((a, b) => b[1] - a[1]).map(([i]) => i)].slice(0, 9);
      const taken = [];
      ctx.globalAlpha = alpha;
      for (const i of named) {
        if (i < 0) continue;
        const [x, y, r] = spot(index.economies[i]);
        if (Math.min(x, this.width - x, y, this.height - y) < Math.min(r, 14)) continue; // outside the view
        const name = index.economies[i][1];
        const size = i === map.home ? 15 : 12.5;
        ctx.font = `600 ${size}px ${look.font}`;
        const half = ctx.measureText(name).width / 2;
        const lx = clamp(x, half + 4, Math.max(this.width - half - 4, half + 4));
        const tries = r > half + 3 ? [y + 4] : [y + r + 13, y - r - 5];
        const ly = tries.find((yy) => yy > 12 && yy < this.height - 3 &&
          !taken.some((b) => Math.abs(b.x - lx) < b.half + half + 4 && Math.abs(b.y - yy) < 14));
        if (ly === undefined) continue;
        taken.push({ x: lx, y: ly, half });
        this.text(name, lx, ly, { size, weight: 600, align: "center" });
      }
    }

    /** Tooltip for the bar or circle under the pointer. */
    point(event) {
      if (!this.plan) return;
      const box = this.canvas.getBoundingClientRect();
      const x = event.clientX - box.left, y = event.clientY - box.top;
      const { index } = this;
      const reach = event.pointerType === "touch" ? 20 : 8;
      let words = "", focus = null;
      if (this.state.view === "map") {
        const { zoom, x: cx, y: cy } = this.camera || this.aim();
        const i = index.economies.findIndex((e) => e[0] !== "ROW" && Math.hypot(e[2] * zoom + cx - x, e[3] * zoom + cy - y) <= Math.max(e[4] * zoom, 6));
        if (i >= 0) {
          words = index.economies[i][1];
          if (this.map.flows.some((f) => f.i === i || f.j === i)) focus = i;
          if (this.map.bought.has(i)) words += `: supplies at least ${money(this.map.bought.get(i), index)} for every $1.00 of sales`;
        }
      } else {
        for (const node of this.plan.columns.flat()) {
          if (!(node.value > 0) || this.shown[node.tier] < 0.5) continue;
          if (x < node.x - reach || x > node.x + node.w + reach || y < node.y - 16 || y > node.y + node.h + 4) continue;
          const name = node.sector === OTHER ? "All other sectors" : index.sectors[node.sector][1];
          const tier = this.state.chain.t[node.tier - 1];
          focus = node;
          words = node.tier === 0 ? `${name}: spends ${money(node.value, index)} on suppliers for every $1.00 of sales`
            : `${name}: ${percent(node.value, tier.v)} of purchases at this step. ${Math.round((1 - node.home) * 100)}% of that comes from abroad.`;
        }
      }
      if (focus !== this.focus) {
        this.focus = focus;
        this.settle();
        this.wake();
      }
      this.canvas.style.cursor = words ? "pointer" : "";
      this.tip.hidden = !words;
      if (!words) return;
      this.tip.textContent = words;
      const wide = this.tip.offsetWidth;
      this.tip.style.left = clamp(x + 12, 0, Math.max(this.width - wide, 0)) + "px";
      const room = this.height - this.tip.offsetHeight;
      // under a finger, answer in the other half of the picture
      this.tip.style.top = (event.pointerType === "touch" ? (y > this.height / 2 ? 0 : room) : clamp(y + 16, 0, room)) + "px";
    }
  }

  const make = (tag, attributes = {}, ...children) => {
    const node = document.createElement(tag);
    for (const [key, value] of Object.entries(attributes)) {
      if (key === "onclick") node.addEventListener("click", value);
      else node.setAttribute(key, value);
    }
    node.append(...children);
    return node;
  };

  /** The full explorer for one chain at a time: animated view, ratings to colour it by, and the numbers. */
  function panel(host, index) {
    const canvas = make("canvas", { role: "img" });
    const legend = make("p", { class: "vc-legend" });
    const tabs = ["sectors", "map"].map((view) => make("button", { type: "button", onclick: () => show(view) },
      view === "sectors" ? "By sector" : "On the map"));
    const pause = make("button", { type: "button", class: "vc-pause", onclick: () => { flow.pause(!flow.still); label(); } });
    const summary = make("p", { class: "vc-summary", "aria-live": "polite" });
    const ratings = make("div", { class: "vc-ratings" });
    const numbers = make("div", { class: "vc-scroll", tabindex: "0", role: "region", "aria-label": "Supplier table" });
    host.classList.add("vc-panel");
    const stage = make("div", { class: "vc-stage" }, canvas);
    const more = (title, ...inside) => make("details", {}, make("summary", {}, title), ...inside);
    host.replaceChildren(summary, make("div", { class: "vc-bar" }, make("div", { class: "vc-tabs", role: "group", "aria-label": "View" }, ...tabs), pause),
      stage, legend,
      more("Nature ratings", ratings),
      more("Full figures", numbers),
      more("How to read this", make("p", { class: "vc-note" }, "The dots are supplies moving towards the company. Taller bars and wider bands mean more money, " +
        "and every step is drawn to the same scale. Direct suppliers sell to the company. Their suppliers sell to them, and the third step supplies those in turn. " +
        "Analysts call these steps tier 1, tier 2 and tier 3.")));
    const flow = new Flow(canvas, index);
    let chain = null, dimension = null;

    const label = () => { pause.textContent = flow.still ? "Play motion" : "Pause motion"; };

    function show(view) {
      tabs.forEach((tab, i) => tab.setAttribute("aria-pressed", String((i === 1) === (view === "map"))));
      flow.set({ view });
      explain();
    }

    function rate(d) {
      dimension = dimension === d ? null : d;
      ratings.querySelectorAll("button").forEach((b) => b.setAttribute("aria-pressed", String(Number(b.dataset.d) === dimension)));
      flow.set({ dimension });
      if (dimension === null) return explain();
      show("sectors");
      // the list sits below the picture it colours, so bring the picture back when it is mostly out of sight
      const { top, height } = stage.getBoundingClientRect();
      if (top < -height * 0.3) stage.scrollIntoView({ block: "center", behavior: flow.still ? "auto" : "smooth" });
    }

    function explain() {
      const key = (colour, words) => make("span", {}, make("i", { style: `background:var(${colour})` }), words);
      if (flow.state.view === "map") {
        legend.replaceChildren(key("--home", "Home economy"), key("--abroad", "Foreign suppliers, deeper colour for larger amounts"),
          "Larger circles are larger economies. Thicker lines are larger purchases.");
      } else if (dimension !== null) {
        legend.replaceChildren(`${index.dimensions[dimension]}, rated by sector:`, key("--rate-0", "0, not rated"),
          ...[1, 2, 3, 4, 5].map((i) => key("--rate-" + i, i === 1 ? "1, very low" : i === 5 ? "5, very high" : String(i))),
          make("button", { type: "button", class: "vc-clear", onclick: () => rate(dimension) }, "Remove nature colours"));
      } else {
        legend.replaceChildren(key("--home", "From the home economy"), key("--abroad", "From abroad"), "Taller bars mean more money spent. Point at a bar to trace its links.");
      }
    }

    function set(next, name) {
      chain = next;
      dimension = null;
      const steps = chain.t.filter((t) => t.v > 0);
      const last = steps[steps.length - 1];
      const abroad = (t) => percent(t.v - t.f, t.v);
      if (!last) {
        summary.textContent = `${name} has no recorded purchases in this table, so there is no chain to show.`;
      } else {
        summary.replaceChildren(make("strong", {}, name), `: ${abroad(steps[0])} of purchases come from abroad.` +
          (steps.length > 1 ? ` At step ${steps.length}, the share is ${abroad(last)}.` : ""),
          make("small", {}, `This is the average for the industry in that country, not the purchases of one company. It spends ${money(steps[0].v, index)} on suppliers for every $1.00 of sales.`));
      }
      canvas.setAttribute("aria-label", summary.textContent + " The table under “Full figures” lists the main suppliers.");
      canvas.style.minWidth = chain.t.length > 3 ? chain.t.length * 105 + "px" : ""; // long chains scroll on a phone
      flow.set({ chain, upto: chain.t.length, dimension: null });
      fillRatings();
      fillNumbers();
      explain();
    }

    function fillRatings() {
      const found = measures(chain, index);
      const list = (title, rows) => {
        const best = rows.filter((m) => m.average > 0).sort((a, b) => b.average - a.average).slice(0, 5);
        const items = best.map((m) => {
          const bar = make("span", { class: "vc-meter" }, make("i", { style: `width:${m.average * 20}%` }));
          return make("li", {}, make("button", { type: "button", "data-d": m.d, "aria-pressed": "false", onclick: () => rate(m.d) },
            make("span", { class: "vc-name" }, m.label), make("b", {}, m.average.toFixed(1)), bar,
            make("small", {}, `Mostly through ${index.sectors[m.lead][2].toLowerCase()}, highest rating ${m.maximum}`)));
        });
        return make("section", {}, make("h3", {}, title), items.length ? make("ol", {}, ...items) : make("p", {}, "No rated suppliers."));
      };
      ratings.replaceChildren(
        make("p", { class: "vc-note" }, "Average ENCORE rating of the four largest supplier sectors at each step, 0 to 5. Select one to colour the picture by it. " + index.caveat),
        list("Strongest pressures on nature", found.slice(0, index.pressures)),
        list("Strongest dependencies on nature", found.slice(index.pressures)));
    }

    function fillNumbers() {
      const cell = (tag, words) => make(tag, tag === "th" ? { scope: "col" } : {}, words);
      const body = [];
      chain.t.forEach((tier, t) => tier.n.forEach(([sector, value, home]) => {
        if (!value) return;
        body.push(make("tr", {}, ...[String(t + 1), sector === OTHER ? "All other sectors" : index.sectors[sector][1],
          money(value, index), percent(value, tier.v), percent(value - home, value)].map((w) => cell("td", w))));
      }));
      const places = chain.t.map((tier, t) => make("li", {}, `${STEPS[t + 1] || "Step " + (t + 1)}: ` +
        (tier.c.map(([i, value]) => `${index.economies[i][1]} ${percent(value, tier.v)}`).join(", ") || "none")));
      numbers.replaceChildren(make("table", {}, make("thead", {}, make("tr", {},
        ...["Step", "Supplier sector", "Per $1.00 of sales", "Share of step", "From abroad"].map((w) => cell("th", w)))),
        make("tbody", {}, ...body)), make("h3", {}, "Where the supplies come from"), make("ul", {}, ...places));
    }

    label();
    show("sectors");
    return { set, flow };
  }

  const VC = { Flow, panel, measures, sankey, percent, money };
  if (typeof module !== "undefined" && module.exports) module.exports = VC;
  else root.VC = VC;
})(typeof window === "undefined" ? globalThis : window);
