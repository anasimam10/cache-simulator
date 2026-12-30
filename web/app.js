/* CacheLab — Simplified, Assignment-Focused Frontend */

const state = {
  catalog: [],
  mode: "workload",
  lastResult: null,
  lastMeta: null,
  stepIndex: 0,
  playTimer: null,
  experiments: null,
  traces: [],
  activeTraceFile: null,
  lastCompare: null,
};

const WORKLOAD_COLORS = {
  "matrix_mult:ijk": "#f43f5e",
  "matrix_mult:ikj": "#10b981",
  "sorting:merge_sort": "#3b82f6",
  "sorting:quick_sort": "#a855f7",
  "array_vs_list:array": "#0ea5e9",
  "array_vs_list:linked_list": "#f59e0b",
  "search:linear_search": "#14b8a6",
  "search:binary_search": "#ec4899",
};

const WORKLOAD_LABELS = {
  "matrix_mult:ijk": "MatMul ijk",
  "matrix_mult:ikj": "MatMul ikj",
  "sorting:merge_sort": "Merge Sort",
  "sorting:quick_sort": "Quick Sort",
  "array_vs_list:array": "Array",
  "array_vs_list:linked_list": "Linked List",
  "search:linear_search": "Linear Search",
  "search:binary_search": "Binary Search",
};

const $ = (id) => document.getElementById(id);

function setStatus(text, busy = false) {
  const el = $("statusBadge");
  el.textContent = text;
  el.classList.toggle("busy", busy);
}

function fmtNum(n) {
  return Number(n).toLocaleString("en-US");
}

function fmtBytes(b) {
  if (b >= 1024) return `${b / 1024} KB`;
  return `${b} B`;
}

function getConfig() {
  const cap = Number($("cfgCapacity").value);
  let blk = Number($("cfgBlockSize").value);
  if (blk > cap) {
    blk = cap;
    $("cfgBlockSize").value = String(blk);
  }
  const numLines = cap / blk;
  let assocVal = $("cfgAssoc").value;
  if (assocVal !== "fully" && Number(assocVal) > numLines) {
    assocVal = "fully";
    $("cfgAssoc").value = "fully";
  }
  return {
    capacity_bytes: cap,
    block_size_bytes: blk,
    associativity: assocVal === "fully" ? "fully" : Number(assocVal),
    replacement_policy: $("cfgPolicy").value,
    address_bits: 32,
    random_seed: 42,
  };
}

function updateSidebarGeometry() {
  const cfg = getConfig();
  const numLines = cfg.capacity_bytes / cfg.block_size_bytes;
  const assoc = cfg.associativity === "fully" ? numLines : cfg.associativity;
  const numSets = numLines / assoc;
  const offBits = Math.log2(cfg.block_size_bytes);
  const idxBits = numSets > 1 ? Math.log2(numSets) : 0;
  const tagBits = cfg.address_bits - idxBits - offBits;

  $("miniTagBits").textContent = `${tagBits}b`;
  $("miniIdxBits").textContent = `${idxBits}b`;
  $("miniOffBits").textContent = `${offBits}b`;
  $("sidebarGeoSummary").textContent = `${numLines} lines · ${numSets} sets · ${assoc} way${assoc > 1 ? "s" : ""}/set`;

  const isDM = assoc === 1;
  $("cfgPolicy").disabled = isDM;
  $("policyNote").classList.toggle("hidden", !isDM);

  renderBitBar({ tag_bits: tagBits, index_bits: idxBits, offset_bits: offBits, address_bits: cfg.address_bits });
}

function renderBitBar(cfg) {
  const bar = $("bitFieldBar");
  const total = cfg.address_bits;
  const tPct = (cfg.tag_bits / total) * 100;
  const iPct = (cfg.index_bits / total) * 100;
  const oPct = (cfg.offset_bits / total) * 100;
  bar.innerHTML = `
    <div class="bit-seg tag" style="width:${tPct}%">Tag (${cfg.tag_bits}b)</div>
    ${cfg.index_bits > 0 ? `<div class="bit-seg idx" style="width:${Math.max(iPct, 10)}%">Index (${cfg.index_bits}b)</div>` : ""}
    <div class="bit-seg off" style="width:${Math.max(oPct, 10)}%">Offset (${cfg.offset_bits}b)</div>
  `;
}

function getThemeColors() {
  const light = document.documentElement.getAttribute("data-theme") === "light";
  return {
    text: light ? "#334155" : "#cbd5e1",
    muted: light ? "#64748b" : "#94a3b8",
    grid: light ? "rgba(148,163,184,0.32)" : "rgba(148,163,184,0.16)",
  };
}

function setupCanvas(canvas, height) {
  const dpr = window.devicePixelRatio || 1;
  const rect = canvas.parentElement.getBoundingClientRect();
  const w = Math.max(260, Math.floor(rect.width));
  canvas.width = w * dpr;
  canvas.height = height * dpr;
  canvas.style.width = `${w}px`;
  canvas.style.height = `${height}px`;
  const ctx = canvas.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, w, height);
  return { ctx, w, h: height };
}

function showTooltip(e, html) {
  const tip = $("chartTooltip");
  tip.innerHTML = html;
  tip.classList.remove("hidden");
  tip.style.left = `${Math.min(window.innerWidth - tip.offsetWidth - 12, e.clientX + 12)}px`;
  tip.style.top = `${Math.max(12, e.clientY - tip.offsetHeight - 10)}px`;
}

function hideTooltip() {
  $("chartTooltip").classList.add("hidden");
}

function drawLineChart(canvas, { xLabels, series, yMin = 0, yMax = 100, yUnit = "%", height = 240, showLegend = true }) {
  const { ctx, w, h } = setupCanvas(canvas, height);
  const c = getThemeColors();
  const pad = { top: showLegend ? 32 : 16, right: 18, bottom: 32, left: 46 };
  const pw = w - pad.left - pad.right;
  const ph = h - pad.top - pad.bottom;

  ctx.font = "11px ui-monospace, Consolas, monospace";
  ctx.textAlign = "right";
  ctx.textBaseline = "middle";
  for (let i = 0; i <= 4; i++) {
    const val = yMin + ((yMax - yMin) * i) / 4;
    const y = pad.top + ph - (ph * i) / 4;
    ctx.strokeStyle = c.grid;
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(pad.left, y);
    ctx.lineTo(pad.left + pw, y);
    ctx.stroke();
    ctx.fillStyle = c.muted;
    ctx.fillText(`${Math.round(val * 10) / 10}${yUnit}`, pad.left - 6, y);
  }

  ctx.textAlign = "center";
  ctx.textBaseline = "top";
  const xStep = xLabels.length > 1 ? pw / (xLabels.length - 1) : 0;
  const labelStride = Math.max(1, Math.ceil(xLabels.length / 8));
  xLabels.forEach((lbl, i) => {
    if (i % labelStride !== 0 && i !== xLabels.length - 1) return;
    const x = xLabels.length > 1 ? pad.left + i * xStep : pad.left + pw / 2;
    ctx.fillStyle = c.muted;
    ctx.fillText(lbl, x, pad.top + ph + 8);
  });

  if (showLegend && series.length > 0) {
    let lx = pad.left;
    const ly = 11;
    ctx.font = "11px -apple-system, Segoe UI, sans-serif";
    ctx.textAlign = "left";
    ctx.textBaseline = "middle";
    for (const s of series) {
      const tw = ctx.measureText(s.label).width + 22;
      if (lx + tw > w - 10) break;
      ctx.fillStyle = s.color;
      ctx.fillRect(lx, ly - 4, 10, 8);
      ctx.fillStyle = c.text;
      ctx.fillText(s.label, lx + 14, ly);
      lx += tw + 6;
    }
  }

  const hoverPoints = [];
  for (const s of series) {
    ctx.strokeStyle = s.color;
    ctx.lineWidth = s.width || 2.3;
    ctx.beginPath();
    s.values.forEach((v, i) => {
      const x = xLabels.length > 1 ? pad.left + i * xStep : pad.left + pw / 2;
      const y = pad.top + ph - ((v - yMin) / Math.max(1e-6, yMax - yMin)) * ph;
      if (i === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
      hoverPoints.push({ x, y, label: s.label, xLbl: xLabels[i], val: v, color: s.color });
    });
    ctx.stroke();

    if (s.values.length <= 12) {
      ctx.fillStyle = s.color;
      s.values.forEach((v, i) => {
        const x = xLabels.length > 1 ? pad.left + i * xStep : pad.left + pw / 2;
        const y = pad.top + ph - ((v - yMin) / Math.max(1e-6, yMax - yMin)) * ph;
        ctx.beginPath();
        ctx.arc(x, y, 3.8, 0, Math.PI * 2);
        ctx.fill();
      });
    }
  }

  canvas.onmousemove = (e) => {
    const rect = canvas.getBoundingClientRect();
    const mx = e.clientX - rect.left;
    const my = e.clientY - rect.top;
    let best = null;
    let bestDist = 28;
    for (const p of hoverPoints) {
      const d = Math.hypot(p.x - mx, p.y - my);
      if (d < bestDist) {
        bestDist = d;
        best = p;
      }
    }
    if (best) {
      showTooltip(e, `<span style="color:${best.color}">●</span> <strong>${best.label}</strong><br/>${best.xLbl}: ${best.val.toFixed(2)}${yUnit}`);
    } else hideTooltip();
  };
  canvas.onmouseleave = hideTooltip;
}

function drawBarChart(canvas, { categories, groups, yMax = 100, yUnit = "%", height = 250 }) {
  const { ctx, w, h } = setupCanvas(canvas, height);
  const c = getThemeColors();
  const pad = { top: 30, right: 16, bottom: 48, left: 46 };
  const pw = w - pad.left - pad.right;
  const ph = h - pad.top - pad.bottom;

  ctx.font = "11px ui-monospace, Consolas, monospace";
  ctx.textAlign = "right";
  ctx.textBaseline = "middle";
  for (let i = 0; i <= 4; i++) {
    const val = (yMax * i) / 4;
    const y = pad.top + ph - (ph * i) / 4;
    ctx.strokeStyle = c.grid;
    ctx.beginPath();
    ctx.moveTo(pad.left, y);
    ctx.lineTo(pad.left + pw, y);
    ctx.stroke();
    ctx.fillStyle = c.muted;
    ctx.fillText(`${Math.round(val)}${yUnit}`, pad.left - 6, y);
  }

  let lx = pad.left;
  ctx.font = "11px -apple-system, Segoe UI, sans-serif";
  ctx.textAlign = "left";
  for (const g of groups) {
    ctx.fillStyle = g.color;
    ctx.fillRect(lx, 7, 10, 8);
    ctx.fillStyle = c.text;
    ctx.fillText(g.label, lx + 14, 11);
    lx += ctx.measureText(g.label).width + 32;
  }

  const slotW = pw / Math.max(1, categories.length);
  const groupW = slotW * 0.72;
  const barW = Math.max(8, groupW / Math.max(1, groups.length) - 2);
  const rects = [];

  categories.forEach((cat, ci) => {
    const baseX = pad.left + ci * slotW + (slotW - groupW) / 2;
    groups.forEach((g, gi) => {
      const val = g.values[ci] || 0;
      const bh = (val / Math.max(1e-6, yMax)) * ph;
      const x = baseX + gi * (barW + 2);
      const y = pad.top + ph - bh;
      ctx.fillStyle = g.color;
      ctx.fillRect(x, y, barW, bh);
      rects.push({ x, y, w: barW, h: bh, cat, gLabel: g.label, val, color: g.color });
    });

    ctx.save();
    ctx.translate(pad.left + ci * slotW + slotW / 2, pad.top + ph + 8);
    if (categories.length > 5) ctx.rotate(-0.3);
    ctx.textAlign = categories.length > 5 ? "right" : "center";
    ctx.textBaseline = "top";
    ctx.fillStyle = c.muted;
    ctx.font = "10.5px -apple-system, Segoe UI, sans-serif";
    ctx.fillText(cat, 0, 0);
    ctx.restore();
  });

  canvas.onmousemove = (e) => {
    const rect = canvas.getBoundingClientRect();
    const mx = e.clientX - rect.left;
    const my = e.clientY - rect.top;
    const hit = rects.find((r) => mx >= r.x && mx <= r.x + r.w && my >= r.y && my <= r.y + r.h);
    if (hit) {
      showTooltip(e, `<span style="color:${hit.color}">■</span> <strong>${hit.gLabel}</strong><br/>${hit.cat}: ${hit.val.toFixed(2)}${yUnit}`);
    } else hideTooltip();
  };
  canvas.onmouseleave = hideTooltip;
}

/* ---------------- Simulator ---------------- */
async function runSimulation() {
  stopPlayback();
  setStatus("Simulating…", true);
  const payload = {
    mode: state.mode,
    config: getConfig(),
    compute_3c: false,
    event_limit: 150,
  };
  if (state.mode === "custom") {
    payload.custom_trace = $("customTraceInput").value;
  } else {
    payload.workload_id = $("selWorkload").value;
    payload.variant_id = $("selVariant").value;
    if ($("selSize").value === "custom") {
      payload.size_id = "small";
      payload.custom_size = Number($("selCustomSize").value);
    } else {
      payload.size_id = $("selSize").value;
    }
  }

  try {
    const res = await fetch("/api/simulate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "Simulation failed");

    state.lastResult = data.result;
    state.lastMeta = data.metadata;
    state.stepIndex = 0;
    renderSimulationResult();
    setStatus("Ready");
  } catch (err) {
    setStatus("Error", true);
    alert(`Simulation error: ${err.message}`);
  }
}

function renderSimulationResult() {
  const r = state.lastResult;
  const m = state.lastMeta;
  if (!r) return;

  $("simTitle").textContent = `${m.workload_name} — ${m.variant_name}`;
  $("simSubtitle").textContent = `${m.size_label} · ${r.config.organization} · ${fmtBytes(r.config.capacity_bytes)} / ${r.config.block_size_bytes} B block · ${r.config.effective_policy}`;
  $("simBadges").innerHTML = `
    <span class="badge">${r.config.num_lines} lines</span>
    <span class="badge">${r.config.num_sets} sets</span>
  `;

  $("kpiTotal").textContent = fmtNum(r.total_accesses);
  $("kpiRW").textContent = `R: ${fmtNum(r.reads)} · W: ${fmtNum(r.writes)}`;
  $("kpiHits").textContent = fmtNum(r.hits);
  $("kpiMisses").textContent = fmtNum(r.misses);
  $("kpiHitRate").textContent = `${(r.hit_rate * 100).toFixed(2)}%`;
  $("kpiMissRate").textContent = `${(r.miss_rate * 100).toFixed(2)}%`;

  renderBitBar(r.config);

  drawLineChart($("timelineCanvas"), {
    xLabels: r.timeline.map((t) => `${Math.round(t.progress_pct)}%`),
    series: [
      { label: "Cumulative Hit Rate", color: "#38bdf8", values: r.timeline.map((t) => t.cumulative_hit_rate * 100) },
      { label: "Rolling Window", color: "#10b981", values: r.timeline.map((t) => t.window_hit_rate * 100), width: 1.8 },
    ],
    yMin: 0,
    yMax: 100,
    height: 210,
    showLegend: false,
  });

  const events = r.events || [];
  $("stepMaxLabel").textContent = events.length;
  $("stepFeed").innerHTML = events.map((ev, i) => {
    const cls = ev.hit ? "tag-hit" : (ev.evicted_tag !== null ? "tag-evict" : "tag-miss");
    const statusTxt = ev.hit ? "HIT" : (ev.evicted_tag !== null ? "EVICT" : "MISS");
    return `<div class="feed-item" data-idx="${i}">
      <span class="muted">#${ev.step}</span>
      <span>${ev.op}</span>
      <span>${ev.address_hex}</span>
      <span class="${cls}">${statusTxt}</span>
    </div>`;
  }).join("");

  document.querySelectorAll(".feed-item").forEach((el) => {
    el.addEventListener("click", () => {
      stopPlayback();
      state.stepIndex = Number(el.dataset.idx);
      renderStepState();
    });
  });

  renderStepState();
}

function renderStepState() {
  const events = state.lastResult?.events || [];
  if (!events.length) {
    $("stepCounter").textContent = "0 / 0";
    $("waysGrid").innerHTML = "";
    return;
  }
  const ev = events[state.stepIndex];
  $("stepCounter").textContent = `${state.stepIndex + 1} / ${events.length}`;

  $("activeAddrHex").textContent = `Step #${ev.step}: ${ev.op} ${ev.address_hex}`;
  $("valTag").textContent = `${ev.tag_hex} (${ev.tag})`;
  $("valIdx").textContent = `${ev.set_index}`;
  $("valOff").textContent = `${ev.offset} B`;
  $("valBlk").textContent = `${ev.block_address}`;

  document.querySelectorAll(".feed-item").forEach((el, i) => {
    el.classList.toggle("active", i === state.stepIndex);
    if (i === state.stepIndex) el.scrollIntoView({ block: "nearest" });
  });

  const banner = $("stepBanner");
  banner.className = `step-banner ${ev.hit ? "is-hit" : "is-miss"}`;
  const evictTxt = ev.evicted_tag_hex ? ` · Evicted ${ev.evicted_tag_hex}` : "";
  banner.innerHTML = `<strong>${ev.hit ? "CACHE HIT" : "CACHE MISS"}</strong> — ${ev.op} ${ev.address_hex} → Set <strong>${ev.set_index}</strong>, Way <strong>${ev.way_index}</strong>, Tag <strong>${ev.tag_hex}</strong>${evictTxt}`;

  const numWays = state.lastResult.config.associativity;
  const maxShow = Math.min(numWays, 64);
  const byWay = new Map();
  ev.set_state.forEach((s) => byWay.set(s.way, s));

  let html = "";
  for (let w = 0; w < maxShow; w++) {
    const slot = byWay.get(w);
    const activeCls = slot && slot.is_active ? (ev.hit ? "active-hit" : "active-miss") : "";
    const orderLbl = slot ? (state.lastResult.config.effective_policy.includes("FIXED") ? "DM" : `Order #${slot.order}`) : "Empty";
    html += `<div class="way-box ${activeCls}">
      <div class="way-head"><span>Way ${w}</span><span>${orderLbl}</span></div>
      <div class="way-tag">${slot ? slot.tag_hex : "— EMPTY —"}</div>
    </div>`;
  }
  $("waysGrid").innerHTML = html;
}

function stopPlayback() {
  if (state.playTimer) {
    clearInterval(state.playTimer);
    state.playTimer = null;
    $("stepPlayBtn").textContent = "▶ Play";
  }
}

/* ---------------- Compare (Direct Selector) ---------------- */
function updateCompareSizes() {
  const spec = state.catalog.find((w) => w.id === $("cmpWorkload").value);
  if (!spec) return;
  $("cmpSize").innerHTML =
    spec.sizes.map((s) => `<option value="${s.id}">${s.label}</option>`).join("") +
    `<option value="custom">Custom Size…</option>`;
  toggleCompareCustomSize();
}

function toggleCompareCustomSize() {
  const spec = state.catalog.find((w) => w.id === $("cmpWorkload").value);
  const isCustom = $("cmpSize").value === "custom";
  $("cmpCustomSizeWrap").classList.toggle("hidden", !isCustom);
  if (isCustom && spec?.custom_size) {
    const cm = spec.custom_size;
    $("cmpCustomSizeLabel").textContent = cm.label;
    $("cmpCustomSize").min = cm.min;
    $("cmpCustomSize").max = cm.max;
    $("cmpCustomSize").step = cm.step || 1;
    $("cmpCustomSize").value = cm.default;
  }
}

async function runCompare() {
  const wid = $("cmpWorkload").value;
  const spec = state.catalog.find((w) => w.id === wid);
  if (!spec || spec.variants.length < 2) return;
  setStatus("Comparing…", true);
  try {
    const cmpPayload = {
      workload_id: wid,
      size_id: $("cmpSize").value === "custom" ? "small" : $("cmpSize").value,
      variant_a: spec.variants[0].id,
      variant_b: spec.variants[1].id,
      config: getConfig(),
    };
    if ($("cmpSize").value === "custom") {
      cmpPayload.custom_size = Number($("cmpCustomSize").value);
    }
    const res = await fetch("/api/compare", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(cmpPayload),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error);
    state.lastCompare = data;
    renderCompare(data);
    setStatus("Ready");
  } catch (err) {
    setStatus("Error", true);
    alert(err.message);
  }
}

function renderCompare(data) {
  $("compareContent").classList.remove("hidden");

  const renderCard = (el, side) => {
    const r = side.result;
    const m = side.metadata;
    el.innerHTML = `
      <div class="card-header">
        <div><h3>${m.variant_name}</h3><span class="muted small">${m.workload_name} · ${m.size_label}</span></div>
        <span class="badge">${(r.hit_rate * 100).toFixed(2)}% hit</span>
      </div>
      <div class="cmp-stat-grid">
        <div class="cmp-stat"><div class="lbl">Total Accesses</div><div class="val">${fmtNum(r.total_accesses)}</div></div>
        <div class="cmp-stat"><div class="lbl">Hits / Misses</div><div class="val" style="font-size:13.5px">${fmtNum(r.hits)} / ${fmtNum(r.misses)}</div></div>
        <div class="cmp-stat"><div class="lbl">Hit Rate</div><div class="val" style="color:var(--hit)">${(r.hit_rate * 100).toFixed(2)}%</div></div>
        <div class="cmp-stat"><div class="lbl">Miss Rate</div><div class="val" style="color:var(--miss)">${(r.miss_rate * 100).toFixed(2)}%</div></div>
      </div>
      <p class="small muted" style="margin:10px 0 0">${m.expected_locality}</p>
    `;
  };
  renderCard($("cmpCardA"), data.a);
  renderCard($("cmpCardB"), data.b);

  const delta = (data.b.result.hit_rate - data.a.result.hit_rate) * 100;
  const winner = delta > 0.01 ? data.b.metadata.variant_name : (delta < -0.01 ? data.a.metadata.variant_name : "Tie");
  $("cmpWinnerBadge").innerHTML = `${winner}<br/><span class="mono">+${Math.abs(delta).toFixed(2)}%</span>`;

  drawBarChart($("cmpBarCanvas"), {
    categories: ["Hit Rate (%)", "Miss Rate (%)"],
    groups: [
      { label: data.a.metadata.variant_name, color: "#f43f5e", values: [data.a.result.hit_rate * 100, data.a.result.miss_rate * 100] },
      { label: data.b.metadata.variant_name, color: "#10b981", values: [data.b.result.hit_rate * 100, data.b.result.miss_rate * 100] },
    ],
    yMax: 100,
    yUnit: "%",
    height: 250,
  });
}

/* ---------------- Experiments ---------------- */
async function loadExperiments() {
  if (!state.experiments) {
    const res = await fetch("/api/experiments");
    if (!res.ok) return;
    state.experiments = await res.json();
  }
  renderExperiments();
}

function renderExperiments() {
  const exp = state.experiments;
  if (!exp) return;
  const sz = $("expSizeFilter").value;
  const keys = Object.keys(WORKLOAD_COLORS);

  // 1. Capacity
  const capRows = exp.sweeps.capacity;
  drawLineChart($("expCapCanvas"), {
    xLabels: exp.capacities.map(fmtBytes),
    series: keys.map((k) => {
      const [w, v] = k.split(":");
      return {
        label: WORKLOAD_LABELS[k],
        color: WORKLOAD_COLORS[k],
        values: exp.capacities.map((c) => {
          const row = capRows.find((r) => r.workload_id === w && r.variant_id === v && r.size_id === sz && r.capacity_bytes === c);
          return row ? row.miss_rate_pct : 0;
        }),
      };
    }),
    yMax: 100,
    height: 250,
  });

  // 2. Block size
  const blkRows = exp.sweeps.block_size;
  drawLineChart($("expBlkCanvas"), {
    xLabels: exp.block_sizes.map((b) => `${b} B`),
    series: keys.map((k) => {
      const [w, v] = k.split(":");
      return {
        label: WORKLOAD_LABELS[k],
        color: WORKLOAD_COLORS[k],
        values: exp.block_sizes.map((b) => {
          const row = blkRows.find((r) => r.workload_id === w && r.variant_id === v && r.size_id === sz && r.block_size_bytes === b);
          return row ? row.miss_rate_pct : 0;
        }),
      };
    }),
    yMax: 100,
    height: 250,
  });

  // 3. Associativity
  const assocRows = exp.sweeps.associativity;
  drawLineChart($("expAssocCanvas"), {
    xLabels: ["DM (1)", "2-way", "4-way", "8-way", "Fully"],
    series: keys.map((k) => {
      const [w, v] = k.split(":");
      return {
        label: WORKLOAD_LABELS[k],
        color: WORKLOAD_COLORS[k],
        values: [1, 2, 4, 8, 64].map((a) => {
          const row = assocRows.find((r) => r.workload_id === w && r.variant_id === v && r.size_id === sz && r.associativity === a);
          return row ? row.miss_rate_pct : 0;
        }),
      };
    }),
    yMax: 100,
    height: 250,
  });

  // 4. Replacement Policy
  const polRows = exp.sweeps.replacement_policy;
  drawBarChart($("expPolCanvas"), {
    categories: keys.map((k) => WORKLOAD_LABELS[k]),
    groups: [
      { label: "LRU", color: "#0ea5e9" },
      { label: "FIFO", color: "#f59e0b" },
      { label: "RANDOM", color: "#8b5cf6" },
    ].map((g) => ({
      ...g,
      values: keys.map((k) => {
        const [w, v] = k.split(":");
        const row = polRows.find((r) => r.workload_id === w && r.variant_id === v && r.size_id === sz && r.policy_key === g.label);
        return row ? row.hit_rate_pct : 0;
      }),
    })),
    yMax: 100,
    height: 250,
  });

  // Unexpected result chart (large input, 4 KB, 64 B, LRU)
  drawLineChart($("expUnexpectedCanvas"), {
    xLabels: ["DM (1-way)", "2-way", "4-way", "8-way", "Fully Assoc."],
    series: [
      {
        label: "MatMul ijk (miss %)",
        color: "#f43f5e",
        values: [1, 2, 4, 8, 64].map((a) => {
          const r = assocRows.find((x) => x.workload_id === "matrix_mult" && x.variant_id === "ijk" && x.size_id === "large" && x.associativity === a);
          return r ? r.miss_rate_pct : 0;
        }),
      },
      {
        label: "Quick Sort (miss %)",
        color: "#a855f7",
        values: [1, 2, 4, 8, 64].map((a) => {
          const r = assocRows.find((x) => x.workload_id === "sorting" && x.variant_id === "quick_sort" && x.size_id === "large" && x.associativity === a);
          return r ? r.miss_rate_pct : 0;
        }),
      },
    ],
    yMin: 0,
    yMax: 40,
    height: 210,
  });

  renderExpTable();
}

function renderExpTable() {
  const exp = state.experiments;
  if (!exp) return;
  const tbl = $("expDataTable");
  const sweepKey = $("expTableFilter").value;
  const sz = $("expSizeFilter").value;
  const rows = exp.sweeps[sweepKey].filter((r) => r.size_id === sz);
  tbl.innerHTML = `
    <thead><tr>
      <th>Workload</th><th>Capacity</th><th>Block</th><th>Organization</th><th>Policy</th>
      <th>Accesses</th><th>Hits</th><th>Misses</th><th>Hit %</th><th>Miss %</th>
    </tr></thead>
    <tbody>${rows.map((r) => `<tr>
      <td><strong>${r.variant_label}</strong></td>
      <td class="mono">${fmtBytes(r.capacity_bytes)}</td>
      <td class="mono">${r.block_size_bytes} B</td>
      <td>${r.organization}</td>
      <td>${r.replacement_policy}</td>
      <td class="mono">${fmtNum(r.total_accesses)}</td>
      <td class="mono">${fmtNum(r.hits)}</td>
      <td class="mono">${fmtNum(r.misses)}</td>
      <td class="mono tag-hit">${r.hit_rate_pct.toFixed(2)}%</td>
      <td class="mono tag-miss">${r.miss_rate_pct.toFixed(2)}%</td>
    </tr>`).join("")}</tbody>
  `;
}

/* ---------------- Traces ---------------- */
async function loadTraceList() {
  if (state.traces.length) return;
  const res = await fetch("/api/traces");
  const data = await res.json();
  // Show only core assignment workloads (Category A & B)
  state.traces = (data.traces || []).filter((t) => t.category !== "Anomaly");
  $("traceFileList").innerHTML = state.traces.map((t) => `
    <div class="trace-item" data-file="${t.filename}">
      <strong>${t.workload_name} — ${t.variant_name}</strong>
      <span>${t.size_label} · ${fmtNum(t.trace_length)} accesses</span>
    </div>
  `).join("");
  document.querySelectorAll(".trace-item").forEach((el) => {
    el.addEventListener("click", () => selectTrace(el.dataset.file));
  });
  if (state.traces.length) selectTrace(state.traces[0].filename);
}

async function selectTrace(filename, offset = 0, limit = 100) {
  state.activeTraceFile = filename;
  document.querySelectorAll(".trace-item").forEach((el) => el.classList.toggle("active", el.dataset.file === filename));
  const res = await fetch(`/api/traces/${encodeURIComponent(filename)}?offset=${offset}&limit=${limit}&source=full`);
  const data = await res.json();
  const m = data.metadata || {};
  const counts = data.counts || {};
  const totalLines = Number(data.total_lines || m.trace_length || data.total_lines_in_file || 0);
  const savedInFile = Number(counts.saved_lines_in_file || data.total_lines_in_file || 0);
  const rangeStart = data.preview.length ? data.preview[0].index : 0;
  const rangeEnd = data.preview.length ? data.preview[data.preview.length - 1].index : 0;
  $("traceDetailTitle").textContent = filename;
  $("traceDetailSub").textContent = `Showing #${fmtNum(rangeStart)}–#${fmtNum(rangeEnd)} of ${fmtNum(totalLines)} total logical accesses (saved on disk: ${fmtNum(savedInFile)})`;
  const dl = $("traceDownloadBtn");
  dl.href = `/api/traces/${encodeURIComponent(filename)}?download=1`;
  dl.classList.remove("hidden");

  $("traceMetaBox").innerHTML = [
    ["Workload", m.workload_name || "—"],
    ["Variant", m.variant_name || "—"],
    ["Input Size", m.size_label || "—"],
    ["Full Logical Accesses", fmtNum(counts.expected_total_accesses || totalLines)],
    ["Full R / W", `${fmtNum(counts.expected_reads ?? m.reads ?? 0)} / ${fmtNum(counts.expected_writes ?? m.writes ?? 0)}`],
  ].map(([k, v]) => `<div class="cmp-stat"><div class="lbl">${k}</div><div class="val" style="font-size:13px">${v}</div></div>`).join("");

  const cfg = getConfig();
  const numLines = cfg.capacity_bytes / cfg.block_size_bytes;
  const assoc = cfg.associativity === "fully" ? numLines : cfg.associativity;
  const numSets = numLines / assoc;
  const offBits = Math.log2(cfg.block_size_bytes);
  const idxBits = numSets > 1 ? Math.log2(numSets) : 0;

  $("tracePreviewTable").innerHTML = `
    <thead><tr><th>#</th><th>Op</th><th>Byte Address</th><th>Tag (Hex)</th><th>Set Index</th><th>Offset</th></tr></thead>
    <tbody>${data.preview.map((row) => {
      const addr = row.address >>> 0;
      const off = addr & (cfg.block_size_bytes - 1);
      const blk = addr >>> offBits;
      const idx = idxBits > 0 ? blk & (numSets - 1) : 0;
      const tag = blk >>> idxBits;
      return `<tr>
        <td>${row.index}</td>
        <td class="${row.op === "R" ? "tag-hit" : "tag-evict"}">${row.op}</td>
        <td>${row.address_hex}</td>
        <td>0x${tag.toString(16).toUpperCase()}</td>
        <td>${idx}</td>
        <td>${off}</td>
      </tr>`;
    }).join("")}</tbody>
  `;
}

/* ---------------- Navigation & Boot ---------------- */
function switchTab(tabId) {
  document.querySelectorAll(".nav-tab").forEach((b) => b.classList.toggle("active", b.dataset.tab === tabId));
  document.querySelectorAll(".tab-panel").forEach((p) => p.classList.toggle("active", p.id === `tab-${tabId}`));
  if (tabId === "experiments") {
    loadExperiments();
  } else if (tabId === "traces") {
    loadTraceList();
  } else if (tabId === "compare") {
    if (state.lastCompare) renderCompare(state.lastCompare);
    else runCompare();
  } else if (tabId === "simulator" && state.lastResult) {
    renderSimulationResult();
  }
}

function populateWorkloadSelectors() {
  const opts = state.catalog.map((w) => `<option value="${w.id}">[${w.category}] ${w.name}</option>`).join("");
  $("selWorkload").innerHTML = opts;
  $("cmpWorkload").innerHTML = opts;
  updateVariantAndSize();
  updateCompareSizes();
}

function updateVariantAndSize() {
  const spec = state.catalog.find((w) => w.id === $("selWorkload").value);
  if (!spec) return;
  $("selVariant").innerHTML = spec.variants.map((v) => `<option value="${v.id}">${v.name}</option>`).join("");
  $("selSize").innerHTML =
    spec.sizes.map((s) => `<option value="${s.id}">${s.label}</option>`).join("") +
    `<option value="custom">Custom Size…</option>`;
  toggleCustomSize();
}

function toggleCustomSize() {
  const spec = state.catalog.find((w) => w.id === $("selWorkload").value);
  const isCustom = $("selSize").value === "custom";
  $("customSizeWrap").classList.toggle("hidden", !isCustom);
  if (isCustom && spec?.custom_size) {
    const cm = spec.custom_size;
    $("customSizeLabel").textContent = cm.label;
    $("selCustomSize").min = cm.min;
    $("selCustomSize").max = cm.max;
    $("selCustomSize").step = cm.step || 1;
    $("selCustomSize").value = cm.default;
    $("customSizeHint").textContent = `Range: ${cm.min.toLocaleString()} – ${cm.max.toLocaleString()}`;
  }
}

async function init() {
  document.querySelectorAll(".nav-tab").forEach((btn) => btn.addEventListener("click", () => switchTab(btn.dataset.tab)));

  $("themeToggle").addEventListener("click", () => {
    const html = document.documentElement;
    const next = html.getAttribute("data-theme") === "dark" ? "light" : "dark";
    html.setAttribute("data-theme", next);
    $("themeIcon").textContent = next === "dark" ? "☀" : "☾";
    if (state.lastResult) renderSimulationResult();
    if (state.lastCompare) renderCompare(state.lastCompare);
    if (state.experiments) renderExperiments();
  });

  let configTimer;
  ["cfgCapacity", "cfgBlockSize", "cfgAssoc", "cfgPolicy"].forEach((id) => {
    $(id).addEventListener("change", () => {
      updateSidebarGeometry();
      if (state.activeTraceFile) selectTrace(state.activeTraceFile);

      clearTimeout(configTimer);
      configTimer = setTimeout(() => {
        const activeTab = document.querySelector(".nav-tab.active")?.dataset.tab;
        if (activeTab === "compare") {
          runCompare();
        } else if (activeTab === "simulator") {
          if (state.mode === "workload" || $("customTraceInput").value.trim().length > 0) {
            runSimulation();
          }
        }
      }, 100);
    });
  });

  // Also auto-run when user changes workload/variant/size in Simulator or Compare
  ["selWorkload", "selVariant", "selSize"].forEach((id) => {
    $(id).addEventListener("change", () => {
      if (id === "selWorkload") updateVariantAndSize();
      if (id === "selSize") toggleCustomSize();
      clearTimeout(configTimer);
      configTimer = setTimeout(() => {
        if (
          document.querySelector(".nav-tab.active")?.dataset.tab === "simulator" &&
          state.mode === "workload" &&
          $("selSize").value !== "custom"
        ) {
          runSimulation();
        }
      }, 100);
    });
  });

  $("selCustomSize").addEventListener("change", () => {
    if (document.querySelector(".nav-tab.active")?.dataset.tab === "simulator" && state.mode === "workload") {
      runSimulation();
    }
  });

  ["cmpWorkload", "cmpSize"].forEach((id) => {
    $(id).addEventListener("change", () => {
      if (id === "cmpWorkload") updateCompareSizes();
      if (id === "cmpSize") toggleCompareCustomSize();
      clearTimeout(configTimer);
      configTimer = setTimeout(() => {
        if (document.querySelector(".nav-tab.active")?.dataset.tab === "compare") {
          runCompare();
        }
      }, 100);
    });
  });

  $("cmpCustomSize").addEventListener("change", () => {
    if (document.querySelector(".nav-tab.active")?.dataset.tab === "compare") {
      runCompare();
    }
  });

  document.querySelectorAll(".seg-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".seg-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.mode = btn.dataset.mode;
      $("workloadSourceBox").classList.toggle("hidden", state.mode !== "workload");
      $("customSourceBox").classList.toggle("hidden", state.mode !== "custom");
    });
  });

  $("traceFileUpload").addEventListener("change", (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => {
      $("customTraceInput").value = String(reader.result || "");
      $("uploadFileName").textContent = `Loaded: ${file.name} (${file.size.toLocaleString()} B)`;
    };
    reader.readAsText(file);
  });

  $("runSimBtn").addEventListener("click", () => { switchTab("simulator"); runSimulation(); });
  $("runCompareBtn").addEventListener("click", runCompare);
  $("expSizeFilter").addEventListener("change", renderExperiments);
  $("expTableFilter").addEventListener("change", renderExpTable);

  $("stepResetBtn").addEventListener("click", () => { stopPlayback(); state.stepIndex = 0; renderStepState(); });
  $("stepPrevBtn").addEventListener("click", () => { stopPlayback(); state.stepIndex = Math.max(0, state.stepIndex - 1); renderStepState(); });
  $("stepNextBtn").addEventListener("click", () => {
    stopPlayback();
    const len = state.lastResult?.events?.length || 0;
    if (len) { state.stepIndex = Math.min(len - 1, state.stepIndex + 1); renderStepState(); }
  });
  $("stepPlayBtn").addEventListener("click", () => {
    const len = state.lastResult?.events?.length || 0;
    if (!len) return;
    if (state.playTimer) { stopPlayback(); return; }
    if (state.stepIndex >= len - 1) state.stepIndex = 0;
    $("stepPlayBtn").textContent = "⏸ Pause";
    state.playTimer = setInterval(() => {
      if (state.stepIndex < len - 1) {
        state.stepIndex++;
        renderStepState();
      } else stopPlayback();
    }, 350);
  });

  let resizeTimer;
  window.addEventListener("resize", () => {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(() => {
      if ($("tab-simulator").classList.contains("active") && state.lastResult) renderSimulationResult();
      if ($("tab-compare").classList.contains("active") && state.lastCompare) renderCompare(state.lastCompare);
      if ($("tab-experiments").classList.contains("active") && state.experiments) renderExperiments();
    }, 120);
  });

  const catRes = await fetch("/api/catalog");
  const catData = await catRes.json();
  // Keep only core Category A & B workloads in the UI
  state.catalog = (catData.workloads || []).filter((w) => w.category !== "Anomaly");
  populateWorkloadSelectors();
  updateSidebarGeometry();
  await runSimulation();
}

document.addEventListener("DOMContentLoaded", init);
