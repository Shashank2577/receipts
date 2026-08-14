/* =========================================================================
   receipts dashboard

   One rule drives the whole interface: a number is never a bare fact. Every
   metric renders as a button, and pressing it opens the evidence drawer with
   the plain-English meaning, the arithmetic with real numbers, what was
   sampled and excluded, the assumptions, the caveats, the ranked exemplars,
   and links to the underlying commits, pull requests and files.

   No dependencies. Charts are hand-drawn SVG so the page renders identically
   offline, in an email attachment, and behind a strict content policy.

   REPORT is injected by receipts/export/bundle.py.
   ========================================================================= */

(function () {
  "use strict";

  const R = window.REPORT;
  const GLOSSARY = new Map(R.glossary.definitions.map((d) => [d.id, d]));
  const FAMILIES = R.glossary.families;

  const state = {
    scope: R.root_scope,
    tab: "overview",
    navQuery: "",
    glossQuery: "",
  };

  /* Rehydrate metrics from the glossary.

     The bundler strips the prose that is identical in every scope — it would
     otherwise be repeated across 54 metrics x every scope and dominate the file
     size — so each metric is filled back in from its definition here. Caveats
     and assumptions concatenate: the definition's own, then any added for this
     particular scope during computation. */
  const SHARED_FIELDS = ["plain_english", "why_it_matters", "how_to_read", "family",
    "direction", "unit", "tier", "label"];

  Object.values(R.scopes).forEach((scope) => {
    scope.metrics.forEach((metric) => {
      const d = GLOSSARY.get(metric.id);
      if (!d) return;
      SHARED_FIELDS.forEach((f) => {
        if (metric[f] === undefined) metric[f] = d[f];
      });
      metric.assumptions = (d.assumptions || []).concat(metric.assumptions || []);
      metric.caveats = (d.caveats || []).concat(metric.caveats || []);
    });
  });

  /* ------------------------------------------------------------ presentation */

  /* Which metrics lead each family, and which are supporting detail. The first
     version showed all of them as identical cards, so a reader had to know the
     domain to find the important number. */
  const FAMILY_PRIMARY = {
    delivery: ["delivery.lead_time_p50", "delivery.time_to_first_review_p50",
               "delivery.deploy_frequency_per_week"],
    velocity: ["velocity.commits_total", "velocity.lines_added", "velocity.commit_size_p50"],
    quality: ["quality.rework_rate", "quality.test_line_ratio", "quality.duplication_rate"],
    ai: ["ai.detected_commit_share", "ai.detected_line_share", "ai.adopter_share"],
    people: ["people.active_contributors", "people.bus_factor", "people.knowledge_silo_share"],
    process: ["process.review_coverage", "process.self_merge_share", "process.direct_push_share"],
    temporal: ["temporal.after_hours_share", "temporal.weekend_share"],
    ci: ["ci.failure_rate", "ci.duration_p50_minutes"],
  };

  /* Metrics that describe a repository, not a person. Shown on an individual's
     page they are pure noise and actively misleading: of course one person wrote
     100% of their own commits and is their own bus factor. The count of what was
     withheld is stated on the page rather than hidden. */
  const NOT_MEANINGFUL_FOR_A_PERSON = new Set([
    "people.active_contributors", "people.bus_factor", "people.top_contributor_share",
    "people.knowledge_silo_share", "people.contributor_retention",
    "process.reviewer_load_top_share", "process.branch_count", "process.stale_branch_share",
    "ai.tool_concentration", "ai.config_artifact_count",
    "quality.hotspot_concentration", "quality.long_function_share",
    "quality.max_nesting_p90", "quality.duplication_rate", "quality.comment_density",
    "ci.failure_rate", "ci.duration_p50_minutes", "ci.runs_per_week",
  ]);

  function isRelevant(metricId) {
    if (currentScope().scope.level === "person" && NOT_MEANINGFUL_FOR_A_PERSON.has(metricId)) {
      return false;
    }
    return true;
  }

  function withheldCount() {
    if (currentScope().scope.level !== "person") return 0;
    return currentScope().metrics.filter((m) => NOT_MEANINGFUL_FOR_A_PERSON.has(m.id)).length;
  }

  /* A number can be arithmetically correct and still mislead on its own. A
     six-minute median merge time reads as elite delivery until you notice review
     coverage is zero — the speed is absence of review, not efficiency. These
     rules surface that contradiction on the tile itself. */
  function flagFor(metric, map) {
    const other = (id) => {
      const m = map.get(id);
      return m && typeof m.value === "number" ? m.value : null;
    };
    if (metric.id === "delivery.lead_time_p50" && metric.value != null && metric.value < 1) {
      const coverage = other("process.review_coverage");
      if (coverage != null && coverage < 50) {
        return "Fast because changes are not being reviewed, not because delivery is efficient. " +
          "Read this next to review coverage.";
      }
    }
    if (metric.id === "delivery.deploy_frequency_per_week" && metric.value != null) {
      const direct = other("process.direct_push_share");
      if (direct != null && direct > 25) {
        return `${direct.toFixed(0)}% of these landings bypassed a pull request, so this cadence ` +
          "is partly unreviewed pushes.";
      }
    }
    if (metric.id === "velocity.lines_added" && metric.value != null && metric.value > 200000) {
      return "Large enough to be an initial code import rather than a period of work. " +
        "Check the biggest contributing commit in the evidence.";
    }
    if (metric.id === "quality.test_line_ratio" && metric.value != null && metric.value < 10) {
      return "Almost no automated tests are arriving with new code.";
    }
    return null;
  }

  /* ---------------------------------------------------------------- helpers */

  const $ = (sel, root) => (root || document).querySelector(sel);
  const el = (tag, cls, text) => {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  };
  const esc = (s) =>
    String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({
      "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
    }[c]));

  const scopeOf = (key) => R.scopes[key];
  const currentScope = () => scopeOf(state.scope);
  const metricsOf = (key) => {
    const s = scopeOf(key);
    const map = new Map();
    if (s) s.metrics.forEach((m) => map.set(m.id, m));
    return map;
  };
  const num = (n) => (n == null ? "—" : Number(n).toLocaleString());
  const shortDate = (iso) => (iso ? String(iso).slice(0, 10) : "—");

  /** Is a change in this metric an improvement? Needed so a falling rework
   *  rate reads as green while a falling test ratio reads as red. */
  function verdict(direction, changePct) {
    if (changePct == null || Math.abs(changePct) < 2) return "flat";
    if (direction === "neutral") return "flat";
    const rising = changePct > 0;
    const goodWhenRising = direction === "higher_is_better";
    return rising === goodWhenRising ? "better" : "worse";
  }

  /* ------------------------------------------------------------- metric card */

  function metricCard(metric, opts) {
    const options = opts || {};
    const card = el("button", "metric");
    card.setAttribute("aria-label", `${metric.label}: ${metric.display}. Show evidence.`);
    card.appendChild(el("span", "metric-label", metric.label));

    const value = el("span", metric.value == null ? "metric-value na" : "metric-value",
      metric.display);
    value.style.display = "block";
    card.appendChild(value);

    const foot = el("span", "metric-foot");
    foot.appendChild(el("span", `chip ${metric.confidence}`, metric.confidence));
    if (metric.tier !== "measured") {
      foot.appendChild(el("span", "chip neutral", metric.tier));
    }
    if (options.delta && options.delta.changePct != null) {
      const v = verdict(metric.direction, options.delta.changePct);
      const sign = options.delta.changePct > 0 ? "+" : "";
      foot.appendChild(
        el("span", `delta ${v}`, `${sign}${options.delta.changePct}%`)
      );
    }
    foot.appendChild(el("span", "metric-cue", "why? →"));
    card.appendChild(foot);

    const series = (currentScope().series || []).find((s) => s.metric_id === metric.id);
    if (series && options.spark !== false) {
      const spark = sparkline(series);
      if (spark) {
        const holder = el("span", "metric-spark");
        holder.appendChild(spark);
        card.appendChild(holder);
      }
    }

    card.addEventListener("click", () => openDrawer(metric));
    return card;
  }

  function heroTile(metric, map) {
    const tile = el("button", "hero");
    const flag = flagFor(metric, map);
    if (flag) tile.classList.add("flagged");
    tile.setAttribute("aria-label", `${metric.label}: ${metric.display}. Show evidence.`);

    tile.appendChild(el("span", "open-cue", "→"));
    tile.appendChild(el("span", "hero-label", metric.label));
    const value = el("span", metric.value == null ? "hero-value na" : "hero-value", metric.display);
    value.style.display = "block";
    tile.appendChild(value);
    tile.appendChild(el("span", "hero-sub", howToReadShort(metric)));

    const series = seriesFor(metric.id);
    if (series) {
      const spark = sparkline(series, 44);
      if (spark) {
        const holder = el("span", "hero-spark");
        holder.appendChild(spark);
        tile.appendChild(holder);
      }
    }

    const foot = el("span", "hero-foot");
    foot.appendChild(el("span", `chip ${metric.confidence}`, metric.confidence));
    if (metric.tier !== "measured") foot.appendChild(el("span", "chip neutral", metric.tier));
    tile.appendChild(foot);

    if (flag) {
      const note = el("span", "flag-note");
      note.appendChild(el("span", null, "\u26A0"));
      note.appendChild(el("span", null, flag));
      tile.appendChild(note);
    }

    tile.addEventListener("click", () => openDrawer(metric));
    return tile;
  }

  /* The first sentence of "how to read it", so a leader gets the interpretation
     without opening the drawer. */
  function howToReadShort(metric) {
    const text = metric.how_to_read || "";
    let first = (text.split(/(?<=\.)\s/)[0] || "").trim();
    // Prefer a complete clause over a truncated sentence: many of these open with
    // the benchmark ("Under 15% is normal and healthy; ...") which is the useful half.
    const clause = first.split(/;\s/)[0];
    if (clause.length >= 28 && clause.length < first.length) first = clause + ".";
    if (first.length <= 84) return first;
    // Cut at a word boundary; slicing mid-word ("probabl…") reads as a defect.
    const cut = first.slice(0, 84);
    const space = cut.lastIndexOf(" ");
    return (space > 36 ? cut.slice(0, space) : cut).replace(/[,;:.]$/, "") + "\u2026";
  }

  function heroGrid(metrics, map) {
    const grid = el("div", "hero-grid");
    grid.style.setProperty("--hero-cols", String(Math.min(4, Math.max(1, metrics.length))));
    metrics.forEach((m) => grid.appendChild(heroTile(m, map)));
    return grid;
  }

  function seriesFor(metricId) {
    return (currentScope().series || []).find((s) => s.metric_id === metricId);
  }

  function metricRow(metric) {
    const row = el("button", "mrow");
    row.setAttribute("aria-label", `${metric.label}: ${metric.display}. Show evidence.`);

    const label = el("span", "mrow-label");
    label.appendChild(document.createTextNode(metric.label));
    const aka = (GLOSSARY.get(metric.id) || {}).also_known_as || [];
    if (aka.length) label.appendChild(el("small", null, `also called ${aka.slice(0, 2).join(", ")}`));
    row.appendChild(label);

    row.appendChild(el("span", metric.value == null ? "mrow-value na" : "mrow-value", metric.display));

    const sparkCell = el("span", "mrow-spark");
    const series = seriesFor(metric.id);
    if (series) {
      const spark = sparkline(series, 22);
      if (spark) sparkCell.appendChild(spark);
    }
    row.appendChild(sparkCell);

    const meta = el("span", "mrow-meta");
    meta.appendChild(el("span", `chip ${metric.confidence}`, metric.confidence));
    if (metric.tier !== "measured") meta.appendChild(el("span", "chip neutral", metric.tier));
    row.appendChild(meta);
    row.appendChild(el("span", "open-cue", "\u203A"));

    row.addEventListener("click", () => openDrawer(metric));
    return row;
  }

  function metricList(metrics) {
    const wrap = el("div", "mlist");
    const head = el("div", "mlist-head");
    ["Metric", "Value", "Trend", "Confidence", ""].forEach((h, i) => {
      const cell = el("span", null, h);
      if (i === 1) cell.style.textAlign = "right";
      if (i === 3) cell.style.textAlign = "right";
      head.appendChild(cell);
    });
    wrap.appendChild(head);
    metrics.forEach((m) => wrap.appendChild(metricRow(m)));
    return wrap;
  }

  /* A family rendered with a reading order: primary numbers large, the rest as a
     scannable list underneath. */
  function familyBlock(family) {
    const meta = FAMILIES[family];
    const map = metricsOf(state.scope);
    const ids = (meta.metric_ids || []).filter(isRelevant);
    const primaryIds = (FAMILY_PRIMARY[family] || []).filter((id) => ids.includes(id));
    const restIds = ids.filter((id) => !primaryIds.includes(id));

    const frag = document.createDocumentFragment();
    if (primaryIds.length) {
      frag.appendChild(
        heroGrid(primaryIds.map((id) => map.get(id)).filter(Boolean), map)
      );
    }
    if (restIds.length) {
      const list = el("div");
      list.style.marginTop = primaryIds.length ? "14px" : "0";
      list.appendChild(metricList(restIds.map((id) => map.get(id)).filter(Boolean)));
      frag.appendChild(list);
    }
    const withheld = currentScope().metrics.filter(
      (m) => m.family === family && !isRelevant(m.id)
    ).length;
    if (withheld) {
      frag.appendChild(
        el("p", "tier-note",
          `${withheld} metric${withheld === 1 ? "" : "s"} in this family describe a repository ` +
          "rather than a person, so they are not shown on an individual's page. They are on the " +
          "repository's own page and in the full export.")
      );
    }
    return frag;
  }

  function metricGrid(ids, opts) {
    const map = metricsOf(state.scope);
    const grid = el("div", "grid grid-metrics");
    ids.forEach((id) => {
      const metric = map.get(id);
      if (metric) grid.appendChild(metricCard(metric, opts));
    });
    return grid;
  }

  /* ------------------------------------------------------------------ charts */

  const SVG_NS = "http://www.w3.org/2000/svg";
  const svgEl = (tag, attrs) => {
    const node = document.createElementNS(SVG_NS, tag);
    for (const k in attrs) node.setAttribute(k, attrs[k]);
    return node;
  };

  function sparkline(series, height) {
    const points = series.points.filter((p) => p.value != null);
    // A sparkline needs variation to mean anything. Three identical points draw a
    // flat line that reads as "measured and stable" when it often means "one
    // month of data" — so decline to draw it.
    if (points.length < 3) return null;
    const values = points.map((p) => p.value);
    const lo = Math.min(...values), hi = Math.max(...values);
    if (hi === lo) return null;
    const w = 200, h = height || 30;
    const span = hi - lo || 1;
    const step = w / Math.max(1, points.length - 1);
    const path = points
      .map((p, i) => `${i ? "L" : "M"}${(i * step).toFixed(1)},${(h - 2 - ((p.value - lo) / span) * (h - 6)).toFixed(1)}`)
      .join(" ");
    const svg = svgEl("svg", { viewBox: `0 0 ${w} ${h}`, preserveAspectRatio: "none",
      role: "presentation" });
    svg.appendChild(svgEl("path", { d: path, class: "series-line", stroke: "var(--accent)",
      "stroke-width": "1.6", opacity: "0.85" }));
    const last = points[points.length - 1];
    svg.appendChild(svgEl("circle", {
      cx: w, cy: (h - 2 - ((last.value - lo) / span) * (h - 6)).toFixed(1), r: "2.2",
      fill: "var(--accent)", class: "series-dot",
    }));
    return svg;
  }

  /** Line/area chart with a hover tooltip that shows each point's own
   *  numerator and denominator, so a reader can see whether a percentage
   *  rests on three records or three thousand. */
  function lineChart(series, opts) {
    const options = opts || {};
    const card = el("div", "chart-card");
    const head = el("div", "chart-head");
    head.appendChild(el("h4", "chart-title", series.label));
    if (series.note) head.appendChild(el("span", "chart-note", series.note));
    card.appendChild(head);

    const body = el("div", "chart-body");
    const points = series.points;
    const withValues = points.filter((p) => p.value != null);
    if (withValues.length === 0) {
      body.appendChild(el("div", "empty", "No data for this period."));
      card.appendChild(body);
      return card;
    }
    // A constant series drawn as a line chart is worse than no chart: it produces
    // a flat trace against an axis whose five ticks all render the same label
    // (the "0h 0h 0h 0h 0h" this used to show). State the value instead.
    const distinct = new Set(withValues.map((p) => p.value));
    if (distinct.size === 1) {
      const flat = el("div", "chart-flat");
      flat.appendChild(el("span", null, "No variation across the period — flat at"));
      flat.appendChild(el("b", null, formatUnit(withValues[0].value, series.unit)));
      flat.appendChild(
        el("span", null,
          `over ${withValues.length} month${withValues.length === 1 ? "" : "s"} with data.`)
      );
      body.appendChild(flat);
      card.appendChild(body);
      return card;
    }

    const W = 760, H = options.height || 190;
    const M = { top: 12, right: 14, bottom: 26, left: 46 };
    const iw = W - M.left - M.right, ih = H - M.top - M.bottom;
    const values = withValues.map((p) => p.value);
    let hi = Math.max(...values), lo = Math.min(0, Math.min(...values));
    if (series.unit === "percent") hi = Math.max(hi, 10);
    hi = hi * 1.08 || 1;
    const x = (i) => M.left + (points.length === 1 ? iw / 2 : (i / (points.length - 1)) * iw);
    const y = (v) => M.top + ih - ((v - lo) / (hi - lo || 1)) * ih;

    const svg = svgEl("svg", { viewBox: `0 0 ${W} ${H}`, role: "img",
      "aria-label": series.label });

    // Gridlines with de-duplicated labels. Five evenly spaced ticks over a small
    // range can round to the same string; drawing them all makes the axis look
    // broken. Only label a tick when its text differs from the one below it.
    let lastLabel = null;
    for (let t = 0; t <= 4; t++) {
      const v = lo + ((hi - lo) * t) / 4;
      svg.appendChild(svgEl("line", { x1: M.left, x2: W - M.right, y1: y(v), y2: y(v),
        class: t === 0 ? "axis-line" : "grid-line" }));
      const text = formatAxis(v, series.unit, hi - lo);
      if (text === lastLabel) continue;
      lastLabel = text;
      const label = svgEl("text", { x: M.left - 7, y: y(v) + 3, class: "axis-text",
        "text-anchor": "end" });
      label.textContent = text;
      svg.appendChild(label);
    }

    // x labels: first, middle, last, kept sparse so they never collide
    [0, Math.floor((points.length - 1) / 2), points.length - 1]
      .filter((i, k, arr) => arr.indexOf(i) === k && points[i])
      .forEach((i) => {
        const label = svgEl("text", { x: x(i), y: H - 8, class: "axis-text",
          "text-anchor": i === 0 ? "start" : i === points.length - 1 ? "end" : "middle" });
        label.textContent = points[i].month;
        svg.appendChild(label);
      });

    // area + line, drawn per contiguous run so gaps stay visible as gaps
    const runs = [];
    let run = [];
    points.forEach((p, i) => {
      if (p.value == null) { if (run.length) runs.push(run); run = []; }
      else run.push({ i, p });
    });
    if (run.length) runs.push(run);

    const color = options.color || "var(--accent)";
    runs.forEach((seg) => {
      if (seg.length === 1) {
        svg.appendChild(svgEl("circle", { cx: x(seg[0].i), cy: y(seg[0].p.value), r: "2.6",
          fill: color }));
        return;
      }
      const d = seg.map((s, k) => `${k ? "L" : "M"}${x(s.i).toFixed(1)},${y(s.p.value).toFixed(1)}`)
        .join(" ");
      const area = `${d} L${x(seg[seg.length - 1].i).toFixed(1)},${y(lo)} L${x(seg[0].i).toFixed(1)},${y(lo)} Z`;
      svg.appendChild(svgEl("path", { d: area, fill: color, opacity: "0.09" }));
      svg.appendChild(svgEl("path", { d, class: "series-line", stroke: color }));
    });

    // hover targets
    const tooltip = el("div", "tooltip");
    points.forEach((p, i) => {
      const halfStep = points.length > 1 ? iw / (points.length - 1) / 2 : iw / 2;
      const hit = svgEl("rect", {
        x: Math.max(M.left, x(i) - halfStep), y: M.top,
        width: Math.max(6, halfStep * 2), height: ih, fill: "transparent",
      });
      hit.style.cursor = "crosshair";
      hit.addEventListener("mouseenter", () => {
        tooltip.innerHTML = tooltipHTML(series, p);
        tooltip.classList.add("on");
        const left = (x(i) / W) * 100;
        tooltip.style.left = `min(max(0px, ${left}% - 80px), calc(100% - 180px))`;
        tooltip.style.top = "4px";
        if (p.value != null) {
          marker.setAttribute("cx", x(i));
          marker.setAttribute("cy", y(p.value));
          marker.setAttribute("opacity", "1");
        }
      });
      hit.addEventListener("mouseleave", () => {
        tooltip.classList.remove("on");
        marker.setAttribute("opacity", "0");
      });
      svg.appendChild(hit);
    });
    const marker = svgEl("circle", { r: "3.6", fill: color, class: "series-dot", opacity: "0" });
    svg.appendChild(marker);

    body.appendChild(svg);
    body.appendChild(tooltip);
    card.appendChild(body);

    if (series.metric_id) {
      const link = el("button", "btn", "See how this is calculated");
      link.style.marginTop = "8px";
      link.addEventListener("click", () => {
        const metric = metricsOf(state.scope).get(series.metric_id);
        if (metric) openDrawer(metric);
      });
      card.appendChild(link);
    }
    return card;
  }

  /* Axis label precision scales with the range being shown, so a series spanning
     0–0.4 hours reads "12 min" rather than five ticks all saying "0h". */
  function formatAxis(v, unit, range) {
    const span = range == null ? Infinity : range;
    if (unit === "percent") return span < 4 ? `${v.toFixed(1)}%` : `${Math.round(v)}%`;
    if (unit === "hours") {
      if (span < 2) return `${Math.round(v * 60)}m`;
      if (v >= 48) return `${Math.round(v / 24)}d`;
      return span < 10 ? `${v.toFixed(1)}h` : `${Math.round(v)}h`;
    }
    if (unit === "minutes") return span < 5 ? `${v.toFixed(1)}m` : `${Math.round(v)}m`;
    if (Math.abs(v) >= 1000000) return `${(v / 1000000).toFixed(1)}M`;
    if (Math.abs(v) >= 1000) return `${Math.round(v / 1000)}k`;
    if (span < 4) return v.toFixed(1);
    return String(Math.round(v));
  }

  function formatUnit(v, unit) {
    if (v == null) return "not available";
    if (unit === "percent") return `${v}%`;
    if (unit === "hours") return v < 1 ? `${Math.round(v * 60)} min` : `${v} h`;
    if (unit === "minutes") return `${v} min`;
    return num(v);
  }

  function tooltipHTML(series, point) {
    const rows = Object.entries(point.detail || {})
      .filter(([, v]) => v != null && !(Array.isArray(v) && v.length === 0))
      .slice(0, 5)
      .map(([k, v]) => {
        const val = Array.isArray(v) ? v.slice(0, 3).join(", ") : num(v);
        return `<div class="tooltip-row"><span>${esc(k.replace(/_/g, " "))}</span><b>${esc(val)}</b></div>`;
      })
      .join("");
    const value = point.value == null ? "no data" :
      series.unit === "percent" ? `${point.value}%` :
      series.unit === "hours" ? `${point.value} h` : num(point.value);
    return `<div class="tooltip-title">${esc(point.month)} · ${esc(value)}</div>${rows}`;
  }

  function barChart(rows, opts) {
    const options = opts || {};
    const card = el("div", "chart-card");
    const head = el("div", "chart-head");
    head.appendChild(el("h4", "chart-title", options.title || ""));
    if (options.note) head.appendChild(el("span", "chart-note", options.note));
    card.appendChild(head);

    const body = el("div", "chart-body");
    if (!rows.length) {
      body.appendChild(el("div", "empty", "Nothing to show."));
      card.appendChild(body);
      return card;
    }
    const W = 760, rowH = 24, M = { top: 6, right: 60, bottom: 6, left: options.labelWidth || 200 };
    const H = M.top + rows.length * rowH + M.bottom;
    const iw = W - M.left - M.right;
    const hi = Math.max(...rows.map((r) => r.value)) || 1;
    const svg = svgEl("svg", { viewBox: `0 0 ${W} ${H}`, role: "img",
      "aria-label": options.title || "bar chart" });

    rows.forEach((row, i) => {
      const y = M.top + i * rowH;
      const label = svgEl("text", { x: M.left - 8, y: y + rowH / 2 + 3.5, class: "axis-text",
        "text-anchor": "end" });
      label.textContent = row.label.length > 34 ? `…${row.label.slice(-33)}` : row.label;
      svg.appendChild(label);
      svg.appendChild(svgEl("rect", {
        x: M.left, y: y + 4, width: Math.max(1.5, (row.value / hi) * iw), height: rowH - 10,
        fill: row.color || "var(--accent)", opacity: row.opacity || "0.82", class: "bar",
      }));
      const value = svgEl("text", { x: M.left + Math.max(1.5, (row.value / hi) * iw) + 7,
        y: y + rowH / 2 + 3.5, class: "axis-text" });
      value.textContent = row.display || num(row.value);
      svg.appendChild(value);
      if (row.title) {
        const t = svgEl("title");
        t.textContent = row.title;
        svg.appendChild(t);
      }
    });
    body.appendChild(svg);
    card.appendChild(body);
    return card;
  }

  function heatmap(data) {
    const card = el("div", "chart-card");
    const head = el("div", "chart-head");
    head.appendChild(el("h4", "chart-title", "When work is saved"));
    head.appendChild(el("span", "chart-note", `${num(data.total)} commits, author local time`));
    card.appendChild(head);

    const body = el("div", "chart-body");
    const cell = 26, labelW = 34, topH = 16;
    const W = labelW + 24 * cell, H = topH + 7 * cell + 6;
    const hi = Math.max(1, ...data.grid.flat());
    const svg = svgEl("svg", { viewBox: `0 0 ${W} ${H}`, role: "img",
      "aria-label": "commit activity by weekday and hour" });

    for (let h = 0; h < 24; h += 3) {
      const t = svgEl("text", { x: labelW + h * cell + cell / 2, y: 11, class: "axis-text",
        "text-anchor": "middle" });
      t.textContent = String(h).padStart(2, "0");
      svg.appendChild(t);
    }
    data.grid.forEach((row, d) => {
      const t = svgEl("text", { x: labelW - 7, y: topH + d * cell + cell / 2 + 3.5,
        class: "axis-text", "text-anchor": "end" });
      t.textContent = data.weekdays[d];
      svg.appendChild(t);
      row.forEach((count, h) => {
        const intensity = count === 0 ? 0 : 0.12 + 0.88 * Math.sqrt(count / hi);
        const rect = svgEl("rect", {
          x: labelW + h * cell + 1.5, y: topH + d * cell + 1.5,
          width: cell - 3, height: cell - 3, class: "heat-cell",
          fill: count === 0 ? "var(--surface-3)" : "var(--accent)",
          "fill-opacity": count === 0 ? 1 : intensity.toFixed(3),
        });
        const title = svgEl("title");
        title.textContent = `${data.weekdays[d]} ${String(h).padStart(2, "0")}:00 — ${count} commits`;
        rect.appendChild(title);
        svg.appendChild(rect);
      });
    });
    body.appendChild(svg);
    card.appendChild(body);
    card.appendChild(el("div", "chart-note", data.note));
    return card;
  }

  /* ------------------------------------------------------------------ drawer */

  function openDrawer(metric) {
    const drawer = $("#drawer");
    const scrim = $("#scrim");
    $("#drawer-body").innerHTML = "";
    $("#drawer-body").appendChild(drawerContent(metric));

    $("#drawer-eyebrow").textContent =
      `${FAMILIES[metric.family].label} · ${metric.scope.label}`;
    $("#drawer-title").textContent = metric.label;
    $("#drawer-value").textContent = metric.display;
    const chips = $("#drawer-chips");
    chips.innerHTML = "";
    chips.appendChild(el("span", `chip ${metric.confidence}`, `${metric.confidence} confidence`));
    chips.appendChild(el("span", "chip neutral", tierLabel(metric.tier)));
    chips.appendChild(el("span", "chip accent", metric.id));

    drawer.classList.add("on");
    scrim.classList.add("on");
    drawer.setAttribute("aria-hidden", "false");
    $("#drawer-body").scrollTop = 0;
    $(".drawer-close").focus();
  }

  function closeDrawer() {
    $("#drawer").classList.remove("on");
    $("#scrim").classList.remove("on");
    $("#drawer").setAttribute("aria-hidden", "true");
  }

  function tierLabel(tier) {
    return {
      measured: "measured directly",
      proxy: "proxy for the real thing",
      inferred: "inferred from optional signals",
    }[tier] || tier;
  }

  function block(label, node) {
    const wrap = el("div", "ev-block");
    wrap.appendChild(el("div", "ev-label", label));
    wrap.appendChild(node);
    return wrap;
  }

  function drawerContent(metric) {
    const frag = document.createDocumentFragment();
    const definition = GLOSSARY.get(metric.id);

    frag.appendChild(block("What this number means", el("p", "ev-text", metric.plain_english)));
    frag.appendChild(block("Why it matters", el("p", "ev-text muted", metric.why_it_matters)));
    frag.appendChild(block("How to read it", el("p", "ev-text muted", metric.how_to_read)));

    if (definition && definition.also_known_as.length) {
      frag.appendChild(block("Also called",
        el("p", "ev-text muted", definition.also_known_as.join(", "))));
    }

    // ------------------------------------------------------------- arithmetic
    const calc = document.createDocumentFragment();
    calc.appendChild(el("div", "formula", metric.formula));
    const inputs = el("dl", "kv");
    inputs.style.marginTop = "10px";
    Object.entries(metric.inputs).forEach(([k, v]) => {
      inputs.appendChild(el("dt", null, k));
      inputs.appendChild(el("dd", null, typeof v === "number" ? num(v) : String(v)));
    });
    calc.appendChild(inputs);
    frag.appendChild(block("The arithmetic, with the real numbers", calc));

    // ----------------------------------------------------------------- sample
    const sample = metric.sample;
    const sampleWrap = document.createDocumentFragment();
    sampleWrap.appendChild(
      el("p", "ev-text",
        `${num(sample.n)} of ${num(sample.population)} ${sample.unit} — ${sample.coverage_pct}% coverage.`)
    );
    const excluded = Object.entries(sample.excluded || {});
    if (excluded.length) {
      const list = el("ul", "bullets");
      excluded.forEach(([reason, count]) => {
        list.appendChild(el("li", null, count ? `${reason} — ${num(count)}` : reason));
      });
      sampleWrap.appendChild(el("div", "ev-label", "Excluded"));
      sampleWrap.appendChild(list);
    }
    frag.appendChild(block("What was counted", sampleWrap));

    // ------------------------------------------------------------- exemplars
    if (metric.exemplars.length) {
      const holder = document.createDocumentFragment();
      holder.appendChild(
        el("p", "ev-text muted",
          "The specific records this number rests on, heaviest first. Each one is checkable.")
      );
      metric.exemplars.forEach((ex) => holder.appendChild(exemplarCard(ex)));
      frag.appendChild(block("Strongest evidence", holder));
    }

    // ---------------------------------------------------- assumptions/caveats
    if (metric.assumptions.length) {
      const list = el("ul", "bullets");
      metric.assumptions.forEach((a) => list.appendChild(el("li", null, a)));
      frag.appendChild(block("Assumptions built into this number", list));
    }
    if (metric.caveats.length) {
      const holder = document.createDocumentFragment();
      metric.caveats.forEach((c) => {
        const callout = el("div", metric.tier === "inferred" ? "callout" : "callout neutral", c);
        callout.style.marginBottom = "8px";
        holder.appendChild(callout);
      });
      frag.appendChild(block("What this number cannot tell you", holder));
    }

    // ---------------------------------------------------------------- records
    if (metric.sources.length) {
      const holder = el("div");
      metric.sources.forEach((s) => holder.appendChild(recordRow(s)));
      frag.appendChild(block(`Underlying records (${metric.sources.length})`, holder));
    } else if (metric.no_sources_reason) {
      frag.appendChild(block("Underlying records",
        el("div", "callout neutral", metric.no_sources_reason)));
    }

    // ----------------------------------------------------------------- export
    const actions = el("div");
    actions.style.display = "flex";
    actions.style.gap = "8px";
    actions.style.flexWrap = "wrap";
    const copy = el("button", "btn", "Copy this metric as JSON");
    copy.addEventListener("click", () => {
      const text = JSON.stringify(metric, null, 2);
      if (navigator.clipboard) {
        navigator.clipboard.writeText(text).then(
          () => { copy.textContent = "Copied"; setTimeout(() => (copy.textContent = "Copy this metric as JSON"), 1600); },
          () => { copy.textContent = "Copy failed"; }
        );
      }
    });
    actions.appendChild(copy);
    const cli = el("div", "formula",
      `receipts verify --report report.json \\\n  --metric ${metric.id} --scope ${metric.scope.key}`);
    const exportWrap = document.createDocumentFragment();
    exportWrap.appendChild(actions);
    exportWrap.appendChild(
      el("p", "ev-text muted",
        "Re-derive this number outside the dashboard, or hand it to a reviewer:")
    );
    exportWrap.appendChild(cli);
    frag.appendChild(block("Take this away", exportWrap));

    return frag;
  }

  function exemplarCard(ex) {
    const card = el("div", "exemplar");
    card.appendChild(el("div", "exemplar-rank", `EVIDENCE ${ex.rank}`));
    card.appendChild(el("div", "exemplar-headline", ex.headline));
    card.appendChild(el("div", "exemplar-why", ex.why_this_proves_it));

    const foot = el("div", "exemplar-foot");
    const s = ex.source;
    if (s.url) {
      const link = el("a", null, `${s.repo ? s.repo + " " : ""}${s.ref} ↗`);
      link.href = s.url;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      foot.appendChild(link);
    } else {
      foot.appendChild(el("span", "record-ref", s.ref));
    }
    if (ex.weight != null) {
      let text = `${num(ex.weight)} ${ex.weight_unit}`;
      if (ex.share_of_total_pct != null) text += ` · ${ex.share_of_total_pct}% of the total`;
      foot.appendChild(el("span", "exemplar-weight", text));
    }
    card.appendChild(foot);

    const values = Object.entries(s.values || {})
      .filter(([, v]) => v != null && v !== "" && !(Array.isArray(v) && !v.length));
    if (values.length) {
      card.appendChild(
        el("div", "record-values",
          values.map(([k, v]) => `${k}=${Array.isArray(v) ? v.join("/") : v}`).join("  "))
      );
    }
    return card;
  }

  function recordRow(s) {
    const row = el("div", "record");
    if (s.url) {
      const link = el("a", "record-ref", s.ref);
      link.href = s.url;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      row.appendChild(link);
    } else {
      row.appendChild(el("span", "record-ref", s.ref));
    }
    const detail = el("div", "record-detail");
    detail.appendChild(el("div", null, `${s.repo ? s.repo + " — " : ""}${s.detail}`));
    const values = Object.entries(s.values || {})
      .filter(([, v]) => v != null && v !== "" && !(Array.isArray(v) && !v.length))
      .slice(0, 6);
    if (values.length) {
      detail.appendChild(
        el("div", "record-values",
          values.map(([k, v]) => `${k}=${Array.isArray(v) ? v.join("/") : v}`).join("  "))
      );
    }
    row.appendChild(detail);
    return row;
  }

  /* -------------------------------------------------------------------- tabs */

  const TABS = [
    { id: "overview", label: "Overview" },
    { id: "delivery", label: "Delivery flow" },
    { id: "ai", label: "AI adoption" },
    { id: "quality", label: "Code health" },
    { id: "people", label: "People" },
    { id: "process", label: "Review & process" },
    { id: "temporal", label: "Working patterns" },
    { id: "compare", label: "Before / after" },
    { id: "evidence", label: "Evidence & limits" },
    { id: "glossary", label: "Glossary" },
  ];

  function familyIds(family) {
    return (FAMILIES[family] && FAMILIES[family].metric_ids) || [];
  }

  function section(title, blurb, node) {
    const wrap = el("section", "section");
    const head = el("div", "section-head");
    head.appendChild(el("h3", "section-title", title));
    if (blurb) head.appendChild(el("p", "section-blurb", blurb));
    wrap.appendChild(head);
    if (node) wrap.appendChild(node);
    return wrap;
  }

  function seriesById(id) {
    return (currentScope().series || []).find((s) => s.id === id);
  }

  function chartsRow(ids) {
    const grid = el("div", "grid grid-2");
    ids.forEach((id, i) => {
      const series = seriesById(id);
      if (series) grid.appendChild(lineChart(series, { color: `var(--c${(i % 6) + 1})` }));
    });
    return grid;
  }

  /* ------------------------------------------------------------ tab: overview */

  /* Four numbers that together describe the state of play: how fast work ships,
     how much of it carries an AI trace, whether it stays shipped, and whether
     anyone looked at it. Chosen so that no one of them can be quoted alone
     without the others contradicting a rosy reading. */
  const OVERVIEW_HEROES = [
    "delivery.lead_time_p50",
    "ai.detected_commit_share",
    "quality.rework_rate",
    "process.review_coverage",
  ];

  const OVERVIEW_SUPPORTING = [
    "delivery.deploy_frequency_per_week",
    "quality.test_line_ratio",
    "people.active_contributors",
    "people.bus_factor",
    "velocity.commits_total",
    "velocity.lines_added",
    "process.self_merge_share",
    "temporal.after_hours_share",
  ];

  function renderOverview() {
    const frag = document.createDocumentFragment();
    const scope = currentScope();
    const facts = scope.facts;
    const map = metricsOf(state.scope);

    // ------------------------------------------------------------ verdict strip
    const heroes = heroGrid(
      OVERVIEW_HEROES.filter(isRelevant).map((id) => map.get(id)).filter(Boolean),
      map
    );
    frag.appendChild(
      section(
        "Where this stands",
        "Four numbers that constrain each other: speed means little without review, and volume " +
        "means little without rework. Open any of them for the arithmetic and the records behind it.",
        heroes
      )
    );

    // ---------------------------------------------------------------- findings
    const relevant = R.headlines.filter((h) => isRelevantHeadline(h, scope));
    const list = el("div", "grid");
    if (relevant.length === 0) {
      const ok = el("div", "card");
      ok.appendChild(el("h4", null, "No rule-based findings triggered for this scope"));
      ok.appendChild(
        el("p", "section-blurb",
          "The thresholds that raise a finding are listed on the Evidence & limits tab. " +
          "Nothing triggering is a genuine result, not an absence of analysis.")
      );
      list.appendChild(ok);
    }
    relevant.forEach((h) => list.appendChild(headlineCard(h)));
    frag.appendChild(
      section(
        relevant.length ? `What needs attention (${relevant.length})` : "What needs attention",
        "Selected by fixed rules, not judgement, so the same data always produces the same " +
        "findings. Each links to the metric and the specific records behind it.",
        list
      )
    );

    // ------------------------------------------------------- supporting numbers
    const supporting = OVERVIEW_SUPPORTING.filter(isRelevant)
      .map((id) => map.get(id))
      .filter(Boolean);
    if (supporting.length) {
      frag.appendChild(
        section("The rest of the picture",
          "Context for the four above. Every row opens its own evidence.",
          metricList(supporting))
      );
    }

    // ------------------------------------------------------------------ trends
    frag.appendChild(section("How this changed over time", null,
      chartsRow(["commits", "ai_share", "rework", "test_ratio"])));

    // ------------------------------------------------------------ contributors
    if ((facts.top_contributors || []).length > 1 && scope.scope.level !== "person") {
      frag.appendChild(
        section(
          "Contribution spread",
          "Volume, not value. A hard-won small fix and a large amount of boilerplate look the " +
          "same here, so read this as concentration risk rather than a ranking.",
          barChart(
            facts.top_contributors.slice(0, 12).map((c, i) => ({
              label: c.name,
              value: c.lines,
              display: `${num(c.lines)} lines \u00b7 ${num(c.commits)} commits`,
              color: `var(--c${(i % 6) + 1})`,
              title: `${c.name}: ${num(c.lines)} lines changed across ${num(c.commits)} commits`,
            })),
            { title: "Lines changed by contributor", labelWidth: 170 }
          )
        )
      );
    }

    // ------------------------------------------------------------------- facts
    const factsCard = el("div", "table-wrap");
    const table = el("table");
    const tbody = el("tbody");
    const rows = [
      ["Period observed", `${shortDate(scope.scope.since)} \u2192 ${shortDate(scope.scope.until)} (${facts.span_weeks} weeks)`],
      ["Commits counted", `${num(facts.commits)} (${num(facts.merge_commits)} merge commits excluded)`],
      ["Lines counted", `${num(facts.lines_added)} added, ${num(facts.lines_removed)} removed`],
      ["Pull requests", `${num(facts.pull_requests)} seen \u00b7 ${num(facts.merged_pull_requests)} merged \u00b7 ${num(facts.open_pull_requests)} open \u00b7 ${num(facts.reviews)} reviews recorded`],
    ];
    if (scope.scope.level === "person") {
      rows.splice(1, 0, ["Repositories worked in", (facts.repos || []).join(", ") || "\u2014"]);
      rows.push(["Git addresses merged into this person", (facts.emails || []).join(", ") || "\u2014"]);
    } else {
      rows.splice(1, 0, ["Repositories", (scope.scope.repos || []).join(", ") || "\u2014"]);
      rows.push(["Contributors", `${num(facts.contributors)} (automated accounts excluded)`]);
      rows.push(["Pipeline runs", num(facts.workflow_runs)]);
    }
    rows.forEach(([k, v]) => {
      const tr = el("tr");
      tr.appendChild(el("td", null, k));
      tr.appendChild(el("td", null, v));
      tbody.appendChild(tr);
    });
    table.appendChild(tbody);
    factsCard.appendChild(table);
    frag.appendChild(section("What was examined", null, factsCard));

    return frag;
  }

  function isRelevantHeadline(h, scope) {
    if (h.scope_key === scope.scope.key) return true;
    if (scope.scope.level === "org") return true;
    if (scope.scope.level === "project") return (scope.children || []).includes(h.scope_key);
    return false;
  }

  function headlineCard(h) {
    const card = el("button", `headline ${h.severity}`);
    card.appendChild(el("div", "headline-bar"));
    const body = el("div", "headline-body");
    const top = el("div", "headline-top");
    top.appendChild(
      el("span", `chip ${h.severity === "critical" ? "low" : h.severity === "warning" ? "medium" : ""}`,
        { critical: "Act now", warning: "Investigate", info: "Awareness" }[h.severity] || h.severity)
    );
    top.appendChild(el("span", "headline-title", h.title));
    const where = R.scopes[h.scope_key];
    if (where) top.appendChild(el("span", "chip neutral", where.scope.label));
    body.appendChild(top);
    body.appendChild(el("div", "headline-detail", h.detail));
    const action = el("div", "headline-action");
    action.appendChild(el("strong", null, "What to do: "));
    action.appendChild(document.createTextNode(h.action));
    body.appendChild(action);
    card.appendChild(body);
    card.addEventListener("click", () => {
      const metric = metricsOf(h.scope_key).get(h.metric_id);
      if (metric) openDrawer(metric);
    });
    return card;
  }

  /* --------------------------------------------------------- tab: per family */

  function renderFamily(family, extras) {
    const frag = document.createDocumentFragment();
    const meta = FAMILIES[family];
    frag.appendChild(section(meta.label, meta.blurb, familyBlock(family)));
    if (extras) extras(frag);
    return frag;
  }

  function renderDelivery() {
    return renderFamily("delivery", (frag) => {
      frag.appendChild(section("Trends", null, chartsRow(["lead_time", "review_coverage"])));
    });
  }

  function renderAi() {
    const frag = document.createDocumentFragment();
    frag.appendChild(
      section(
        "Read this first",
        null,
        (() => {
          const callout = el("div", "callout");
          callout.textContent =
            "Every figure in this section is a floor, not a measurement. Git records who " +
            "committed a change, not who or what wrote each line, so these numbers count only " +
            "work where a tool chose to leave a trace — and every one of those traces can be " +
            "switched off in a single setting. The true figure is higher by an unknown margin. " +
            "Quote these as “at least”, never as “AI wrote X% of our code”.";
          return callout;
        })()
      )
    );
    frag.appendChild(section(FAMILIES.ai.label, FAMILIES.ai.blurb, familyBlock("ai")));
    frag.appendChild(section("Adoption over time", null, chartsRow(["ai_share"])));

    // per-repo AI comparison, only meaningful above repo level
    const scope = currentScope();
    if (scope.scope.level !== "repo") {
      const rows = (scope.scope.repos || [])
        .map((name) => {
          const m = metricsOf(`repo:${name}`).get("ai.detected_commit_share");
          const facts = (R.scopes[`repo:${name}`] || {}).facts || {};
          return m && m.value != null
            ? {
                label: name.split("/").pop(),
                value: m.value,
                display: `${m.display} of ${num(facts.commits)} commits`,
                title: `${name}: ${m.display} — ${m.formula}`,
              }
            : null;
        })
        .filter(Boolean)
        .sort((a, b) => b.value - a.value);
      if (rows.length > 1) {
        frag.appendChild(
          section(
            "Where the traces are",
            "Differences between repositories often reflect which tool a team chose and whether " +
            "they left its default settings alone, rather than how much AI assistance they use.",
            barChart(rows, { title: "Commits with an AI trace, by repository", labelWidth: 200 })
          )
        );
      }
    }
    return frag;
  }

  function renderQuality() {
    return renderFamily("quality", (frag) => {
      frag.appendChild(section("Trends", null, chartsRow(["rework", "test_ratio"])));
      frag.appendChild(
        section(FAMILIES.velocity.label, FAMILIES.velocity.blurb, familyBlock("velocity"))
      );
      frag.appendChild(section("Output over time", null, chartsRow(["commits", "lines"])));
    });
  }

  function renderPeople() {
    const frag = document.createDocumentFragment();
    frag.appendChild(
      section(
        "Before you share this section",
        null,
        (() => {
          const c = el("div", "callout");
          c.textContent = R.data_quality.governance_note;
          return c;
        })()
      )
    );
    frag.appendChild(section(FAMILIES.people.label, FAMILIES.people.blurb,
      familyBlock("people")));
    if (currentScope().scope.level !== "person") {
      frag.appendChild(section("Contributors over time", null, chartsRow(["contributors"])));
    }

    const contributors = currentScope().facts.top_contributors || [];
    if (contributors.length) {
      const wrap = el("div", "table-wrap");
      const table = el("table");
      const thead = el("thead");
      const hr = el("tr");
      ["Contributor", "Commits", "Lines changed", "Share of lines"].forEach((h, i) => {
        hr.appendChild(el("th", i ? "num" : null, h));
      });
      thead.appendChild(hr);
      table.appendChild(thead);
      const total = contributors.reduce((sum, c) => sum + c.lines, 0) || 1;
      const tbody = el("tbody");
      contributors.forEach((c) => {
        const tr = el("tr");
        const nameCell = el("td");
        const link = el("button", "row-link", c.name);
        link.addEventListener("click", () => selectScope(`person:${c.key}`));
        nameCell.appendChild(link);
        tr.appendChild(nameCell);
        tr.appendChild(el("td", "num", num(c.commits)));
        tr.appendChild(el("td", "num", num(c.lines)));
        tr.appendChild(el("td", "num", `${((c.lines / total) * 100).toFixed(1)}%`));
        tbody.appendChild(tr);
      });
      table.appendChild(tbody);
      wrap.appendChild(table);
      frag.appendChild(section("Everyone who contributed",
        "Select a name to see that person's own scope, with the same metrics and the same evidence.",
        wrap));
    }
    return frag;
  }

  function renderProcess() {
    return renderFamily("process", (frag) => {
      frag.appendChild(section("Review coverage over time", null, chartsRow(["review_coverage"])));
      if (currentScope().scope.level !== "person") {
        frag.appendChild(section(FAMILIES.ci.label, FAMILIES.ci.blurb, familyBlock("ci")));
      }
    });
  }

  function renderTemporal() {
    const frag = document.createDocumentFragment();
    frag.appendChild(section(FAMILIES.temporal.label, FAMILIES.temporal.blurb,
      familyBlock("temporal")));
    const heat = currentScope().heatmap;
    if (heat && heat.grid) frag.appendChild(section("Activity by day and hour", null, heatmap(heat)));
    frag.appendChild(section("Out-of-hours work over time", null, chartsRow(["after_hours"])));
    return frag;
  }

  /* ---------------------------------------------------------- tab: before/after */

  function renderCompare() {
    const frag = document.createDocumentFragment();
    const comparison = currentScope().comparison;
    if (!comparison) {
      const card = el("div", "card");
      card.appendChild(el("h4", null, "Not enough history in this scope to compare two periods"));
      card.appendChild(
        el("p", "section-blurb",
          "A comparison needs at least ten commits either side of the split point. Reporting a " +
          "comparison on less than that would produce a large percentage change from noise.")
      );
      frag.appendChild(section("Before / after", null, card));
      return frag;
    }

    const intro = el("div", "callout neutral");
    intro.textContent = `${comparison.split_reason} ${comparison.caveat}`;
    frag.appendChild(
      section(
        "Comparing two periods",
        `${comparison.before_label}: ${num(comparison.before_commits)} commits. ` +
        `${comparison.after_label}: ${num(comparison.after_commits)} commits.`,
        intro
      )
    );

    const wrap = el("div", "table-wrap");
    const table = el("table");
    const thead = el("thead");
    const hr = el("tr");
    ["Metric", comparison.before_label, comparison.after_label, "Change", ""].forEach((h, i) => {
      hr.appendChild(el("th", i > 0 && i < 4 ? "num" : null, h));
    });
    thead.appendChild(hr);
    table.appendChild(thead);
    const tbody = el("tbody");
    comparison.rows.forEach((row) => {
      const tr = el("tr");
      tr.appendChild(el("td", null, row.label));
      tr.appendChild(el("td", "num", row.before_display));
      tr.appendChild(el("td", "num", row.after_display));
      // Percentage metrics move in percentage points; everything else in relative
      // percent. Mixing the two is how "0.2% to 27.6%" becomes "+13,700%".
      const usePoints = row.change_points != null;
      const magnitude = usePoints ? row.change_points : row.change_pct;
      const v = verdict(row.direction, magnitude);
      const change = el("td", "num");
      const label =
        magnitude == null
          ? "—"
          : `${magnitude > 0 ? "+" : ""}${magnitude}${usePoints ? " pts" : "%"}`;
      const span = el("span", `delta ${v}`, label);
      if (magnitude != null) {
        span.title = usePoints
          ? `${row.before_display} → ${row.after_display} (${magnitude > 0 ? "+" : ""}${magnitude} percentage points)`
          : `${row.before_display} → ${row.after_display}`;
      }
      change.appendChild(span);
      tr.appendChild(change);
      const evidence = el("td");
      const btn = el("button", "btn", "evidence");
      btn.addEventListener("click", () => {
        const metric = metricsOf(state.scope).get(row.metric_id);
        if (metric) openDrawer(metric);
      });
      evidence.appendChild(btn);
      tr.appendChild(evidence);
      tbody.appendChild(tr);
    });
    table.appendChild(tbody);
    wrap.appendChild(table);
    frag.appendChild(
      section(
        "What moved",
        "Green means the change is in the direction you want for that metric; red means against. " +
        "Changes under 2% are shown as flat because they are within noise.",
        wrap
      )
    );
    return frag;
  }

  /* ---------------------------------------------------- tab: evidence & limits */

  function renderEvidence() {
    const frag = document.createDocumentFragment();
    const dq = R.data_quality;

    const legend = el("div", "card");
    legend.appendChild(el("h4", null, "What the confidence labels mean"));
    const dl = el("dl", "kv");
    dl.style.marginTop = "8px";
    Object.entries(dq.confidence_legend).forEach(([k, v]) => {
      dl.appendChild(el("dt", null, k));
      dl.appendChild(el("dd", null, v));
    });
    legend.appendChild(dl);
    const dl2 = el("dl", "kv");
    dl2.style.marginTop = "12px";
    Object.entries(dq.tier_legend).forEach(([k, v]) => {
      dl2.appendChild(el("dt", null, k));
      dl2.appendChild(el("dd", null, v));
    });
    legend.appendChild(el("h4", null, "And the evidence tiers"));
    legend.appendChild(dl2);
    frag.appendChild(section("How to read confidence", null, legend));

    const limits = el("div", "grid");
    dq.structural_limits.forEach((limit) => {
      const card = el("div", "card");
      card.appendChild(el("h4", null, limit.title));
      card.appendChild(el("p", "section-blurb", limit.detail));
      limits.appendChild(card);
    });
    frag.appendChild(
      section("What this data fundamentally cannot show",
        "These are limits of git and of the tooling landscape, not gaps in this collection.",
        limits)
    );

    // coverage
    const cov = dq.coverage;
    const covWrap = el("div", "table-wrap");
    const covTable = el("table");
    const covBody = el("tbody");
    const covRows = [
      ["Repositories collected", num(cov.repos_collected)],
      ["Repositories that failed", num(cov.repos_failed)],
      ["Lines excluded as generated, vendored or binary", num(cov.total_lines_excluded_as_generated)],
      ["Pull request history truncated in", (cov.pull_requests_truncated_in || []).join(", ") || "none"],
      ["Structure scan did not run in", (cov.structure_scan_missing_in || []).join(", ") || "none"],
      ["No pipeline data in", (cov.no_ci_data_in || []).join(", ") || "none"],
      ["No review records at all in", (cov.no_review_records_in || []).join(", ") || "none"],
    ];
    covRows.forEach(([k, v]) => {
      const tr = el("tr");
      tr.appendChild(el("td", null, k));
      tr.appendChild(el("td", null, v));
      covBody.appendChild(tr);
    });
    covTable.appendChild(covBody);
    covWrap.appendChild(covTable);
    frag.appendChild(section("Coverage of this run", null, covWrap));

    // exclusions
    const ex = R.exclusions;
    if (Object.keys(ex.lines_by_reason || {}).length) {
      const wrap = el("div", "table-wrap");
      const table = el("table");
      const thead = el("thead");
      const hr = el("tr");
      ["Reason a file was excluded", "File changes", "Lines"].forEach((h, i) =>
        hr.appendChild(el("th", i ? "num" : null, h)));
      thead.appendChild(hr);
      table.appendChild(thead);
      const tbody = el("tbody");
      Object.entries(ex.lines_by_reason)
        .sort((a, b) => b[1] - a[1])
        .forEach(([reason, lines]) => {
          const tr = el("tr");
          tr.appendChild(el("td", null, reason));
          tr.appendChild(el("td", "num", num((ex.by_reason || {})[reason])));
          tr.appendChild(el("td", "num", num(lines)));
          tbody.appendChild(tr);
        });
      table.appendChild(tbody);
      wrap.appendChild(table);
      frag.appendChild(
        section(
          "Why the line counts are smaller than a raw git log",
          `${num(ex.total_lines_excluded)} lines were left out of every line total in this report. ` +
          "Machine-generated and third-party files would otherwise dominate every chart.",
          wrap
        )
      );

      if ((ex.top_paths || []).length) {
        frag.appendChild(
          section("The biggest excluded files", null,
            barChart(
              ex.top_paths.slice(0, 10).map((p) => ({
                label: p.path.split("/").pop(),
                value: p.lines,
                display: `${num(p.lines)} lines`,
                color: "var(--c3)",
                title: `${p.path} — ${num(p.lines)} lines excluded`,
              })),
              { title: "Lines excluded per file", labelWidth: 220 }
            ))
        );
      }
    }

    // thresholds
    const th = el("div", "table-wrap");
    const thTable = el("table");
    const thHead = el("thead");
    const thHr = el("tr");
    ["Setting", "Value"].forEach((h, i) => thHr.appendChild(el("th", i ? "num" : null, h)));
    thHead.appendChild(thHr);
    thTable.appendChild(thHead);
    const thBody = el("tbody");
    Object.entries(R.thresholds).sort().forEach(([k, v]) => {
      const tr = el("tr");
      tr.appendChild(el("td", "mono", k));
      tr.appendChild(el("td", "num", num(v)));
      thBody.appendChild(tr);
    });
    thTable.appendChild(thBody);
    th.appendChild(thTable);
    frag.appendChild(
      section("Thresholds used in this run",
        "Every judgement call in the report, in one place, so you can disagree with a number by " +
        "disagreeing with the setting behind it.",
        th)
    );

    // collection provenance
    const c = R.collection;
    const prov = el("div", "card");
    const provList = el("ul", "bullets");
    [
      `Started ${String(c.started_at).slice(0, 19)} UTC and took ${c.duration_seconds} seconds.`,
      `${num(c.repos_collected)} repositories collected, ${num(c.repos_failed)} failed.`,
      `${num(c.graphql_calls)} GraphQL calls and ${num(c.rest_calls)} REST calls to GitHub.`,
      `${num(c.llm_calls)} language-model calls, costing $${Number(c.llm_cost_usd).toFixed(2)}. ` +
        "Every metric in this report comes from git and the GitHub API, not from a model.",
      `Identity resolution merged ${num((c.identity_resolution || {}).identities_merged)} sets of ` +
        `addresses into single people and excluded ` +
        `${num((c.identity_resolution || {}).bots_excluded)} automated accounts.`,
      "Repositories were read through bare mirror clones. Nothing was written to any source repository.",
    ].forEach((line) => provList.appendChild(el("li", null, line)));
    prov.appendChild(provList);
    if ((c.warnings || []).length) {
      prov.appendChild(el("div", "ev-label", "Warnings during collection"));
      const wl = el("ul", "bullets");
      c.warnings.forEach((w) => wl.appendChild(el("li", null, w)));
      prov.appendChild(wl);
    }
    frag.appendChild(section("How this was collected", null, prov));

    // per-repo collection detail
    if ((c.repos || []).length) {
      const wrap = el("div", "table-wrap");
      const table = el("table");
      const thead = el("thead");
      const hr = el("tr");
      ["Repository", "Status", "Seconds", "Commits", "Pull requests", "Notes"].forEach((h, i) =>
        hr.appendChild(el("th", i > 1 && i < 5 ? "num" : null, h)));
      thead.appendChild(hr);
      table.appendChild(thead);
      const tbody = el("tbody");
      c.repos.forEach((r) => {
        const tr = el("tr");
        tr.appendChild(el("td", null, r.repo));
        const status = el("td");
        status.appendChild(el("span", `chip ${r.ok ? "high" : "low"}`, r.ok ? "collected" : "failed"));
        tr.appendChild(status);
        tr.appendChild(el("td", "num", num(r.seconds)));
        tr.appendChild(el("td", "num", num(r.commits)));
        tr.appendChild(el("td", "num", num(r.pull_requests)));
        tr.appendChild(el("td", null, (r.notes || []).join(" · ") || r.error || "—"));
        tbody.appendChild(tr);
      });
      table.appendChild(tbody);
      wrap.appendChild(table);
      frag.appendChild(section("Per-repository collection record", null, wrap));
    }

    // Be explicit that the on-screen record lists are capped. A reader must never
    // assume the twelve commits shown are all the commits behind a number.
    if (R.dashboard_pruning) {
      const p = R.dashboard_pruning;
      const card = el("div", "callout neutral");
      card.textContent =
        `${p.note} This page is showing at most ${p.source_cap} records per metric ` +
        `(${p.person_source_cap} on an individual's page); ` +
        `${num(p.sources)} further records and ${num(p.exemplars)} further examples exist in ` +
        "the full export.";
      frag.appendChild(section("What this page is not showing you", null, card));
    }

    frag.appendChild(
      section("Before circulating this report", null,
        (() => { const c2 = el("div", "callout"); c2.textContent = dq.governance_note; return c2; })())
    );
    return frag;
  }

  /* ------------------------------------------------------------ tab: glossary */

  function renderGlossary() {
    const frag = document.createDocumentFragment();
    const search = el("div", "nav-search");
    search.style.margin = "0 0 16px";
    search.style.maxWidth = "420px";
    const input = el("input");
    input.type = "search";
    input.placeholder = "Search metrics, e.g. churn, DORA, bus factor…";
    input.value = state.glossQuery;
    input.addEventListener("input", () => {
      state.glossQuery = input.value.toLowerCase();
      renderGlossaryList(listHolder);
    });
    search.appendChild(input);
    frag.appendChild(
      section(
        "Every metric, in plain English",
        "Written for a mixed audience. If a term on any screen is unclear, it is defined here, " +
        "along with what it cannot tell you.",
        search
      )
    );
    const listHolder = el("div");
    renderGlossaryList(listHolder);
    frag.appendChild(listHolder);
    return frag;
  }

  function renderGlossaryList(holder) {
    holder.innerHTML = "";
    const q = state.glossQuery;
    Object.entries(FAMILIES).forEach(([key, meta]) => {
      const matches = R.glossary.definitions.filter((d) => {
        if (d.family !== key) return false;
        if (!q) return true;
        return (
          d.label.toLowerCase().includes(q) ||
          d.id.toLowerCase().includes(q) ||
          d.plain_english.toLowerCase().includes(q) ||
          d.also_known_as.join(" ").toLowerCase().includes(q)
        );
      });
      if (!matches.length) return;
      const card = el("div", "card");
      card.appendChild(el("h4", "section-title", meta.label));
      card.appendChild(el("p", "section-blurb", meta.blurb));
      matches.forEach((d) => card.appendChild(glossaryItem(d)));
      const wrap = el("section", "section");
      wrap.appendChild(card);
      holder.appendChild(wrap);
    });
    if (!holder.children.length) {
      holder.appendChild(el("div", "empty", "No metric matches that search."));
    }
  }

  function glossaryItem(d) {
    const item = el("div", "gloss-item");
    const head = el("div", "gloss-head");
    head.appendChild(el("span", "gloss-name", d.label));
    head.appendChild(el("span", "chip neutral", d.tier));
    head.appendChild(el("span", `chip ${d.confidence}`, d.confidence));
    if (d.also_known_as.length) {
      head.appendChild(el("span", "gloss-aka", `also called ${d.also_known_as.join(", ")}`));
    }
    item.appendChild(head);
    item.appendChild(el("p", "ev-text", d.plain_english));

    const grid = el("div", "gloss-grid");
    const fields = [
      ["Why it matters", d.why_it_matters],
      ["How to read it", d.how_to_read],
    ];
    if (d.assumptions.length) fields.push(["Assumptions", d.assumptions.join(" ")]);
    if (d.caveats.length) fields.push(["What it cannot tell you", d.caveats.join(" ")]);
    fields.forEach(([label, text]) => {
      const col = el("div");
      col.appendChild(el("div", "gloss-field-label", label));
      col.appendChild(el("div", "gloss-field-text", text));
      grid.appendChild(col);
    });
    item.appendChild(grid);
    item.appendChild(el("div", "formula", d.formula));
    return item;
  }

  /* ------------------------------------------------------------------ chrome */

  const RENDERERS = {
    overview: renderOverview,
    delivery: renderDelivery,
    ai: renderAi,
    quality: renderQuality,
    people: renderPeople,
    process: renderProcess,
    temporal: renderTemporal,
    compare: renderCompare,
    evidence: renderEvidence,
    glossary: renderGlossary,
  };

  function renderSidebar() {
    const nav = $("#nav");
    nav.innerHTML = "";
    const q = state.navQuery;

    const rootGroup = el("div", "nav-group");
    rootGroup.appendChild(el("div", "nav-group-title", "All repositories"));
    rootGroup.appendChild(navItem(R.root_scope, R.scopes[R.root_scope].scope.label, false));
    nav.appendChild(rootGroup);

    const projects = R.navigation.projects.filter((p) => {
      if (!q) return true;
      return (
        p.label.toLowerCase().includes(q) ||
        p.repos.some((r) => r.label.toLowerCase().includes(q))
      );
    });
    if (projects.length) {
      const group = el("div", "nav-group");
      group.appendChild(el("div", "nav-group-title", `Projects (${R.navigation.projects.length})`));
      projects.forEach((p) => {
        group.appendChild(navItem(p.key, p.label, false));
        p.repos
          .filter((r) => !q || r.label.toLowerCase().includes(q) || p.label.toLowerCase().includes(q))
          .forEach((r) => group.appendChild(navItem(r.key, r.label.split("/").pop(), true)));
      });
      nav.appendChild(group);
    }

    const people = R.navigation.people
      .filter((p) => !q || p.label.toLowerCase().includes(q))
      .sort((a, b) => b.commits - a.commits);
    if (people.length) {
      const group = el("div", "nav-group");
      group.appendChild(el("div", "nav-group-title", `People (${R.navigation.people.length})`));
      people.forEach((p) => group.appendChild(navItem(p.key, p.label, true, p.commits)));
      nav.appendChild(group);
    }
  }

  function navItem(key, label, indent, count) {
    const item = el("button", `nav-item${indent ? " indent" : ""}`);
    item.appendChild(el("span", null, label));
    if (count != null) item.appendChild(el("span", "nav-count", num(count)));
    item.setAttribute("aria-current", state.scope === key ? "true" : "false");
    item.addEventListener("click", () => selectScope(key));
    return item;
  }

  function renderTabs() {
    const holder = $("#tabs");
    holder.innerHTML = "";
    TABS.forEach((tab) => {
      const btn = el("button", "tab", tab.label);
      btn.setAttribute("role", "tab");
      btn.setAttribute("aria-selected", state.tab === tab.id ? "true" : "false");
      btn.addEventListener("click", () => {
        state.tab = tab.id;
        renderTabs();
        renderContent();
        window.scrollTo({ top: 0, behavior: "smooth" });
      });
      holder.appendChild(btn);
    });
  }

  function renderHeader() {
    const scope = currentScope();
    $("#scope-title").textContent = scope.scope.label;
    const facts = scope.facts;
    const plural = (n, one, many) => `${num(n)} ${n === 1 ? one : many || one + "s"}`;
    const bits = [
      scope.scope.level,
      `${shortDate(scope.scope.since)} → ${shortDate(scope.scope.until)}`,
      plural(facts.commits, "commit"),
    ];
    // A person scope always has exactly one contributor, so saying so is noise.
    // Show which repositories they worked in instead — that is the useful fact.
    if (scope.scope.level === "person") {
      bits.push(plural((facts.repos || []).length, "repository", "repositories"));
    } else {
      bits.push(plural(facts.contributors, "contributor"));
      if (scope.scope.level !== "repo" && (scope.scope.repos || []).length) {
        bits.splice(1, 0, plural(scope.scope.repos.length, "repository", "repositories"));
      }
    }
    $("#scope-meta").textContent = bits.join(" · ");
  }

  function renderContent() {
    const holder = $("#content");
    holder.innerHTML = "";
    const scope = currentScope();
    if (!scope) {
      holder.appendChild(el("div", "empty", "That scope is not in this report."));
      return;
    }
    if (scope.facts.commits === 0 && state.tab !== "evidence" && state.tab !== "glossary") {
      const card = el("div", "card");
      card.appendChild(el("h4", null, "No commits were collected in this scope"));
      card.appendChild(
        el("p", "section-blurb",
          "Every metric here would be 'not available' rather than zero. See the Evidence & " +
          "limits tab for what the collection could and could not read.")
      );
      holder.appendChild(card);
      return;
    }
    holder.appendChild((RENDERERS[state.tab] || renderOverview)());
  }

  function selectScope(key) {
    if (!R.scopes[key]) return;
    state.scope = key;
    closeDrawer();
    renderSidebar();
    renderHeader();
    renderContent();
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  /* -------------------------------------------------------------------- init */

  function init() {
    $("#report-generated").textContent = `Data as of ${String(R.generated_at).slice(0, 10)}`;
    renderSidebar();
    renderTabs();
    renderHeader();
    renderContent();

    $("#nav-search").addEventListener("input", (e) => {
      state.navQuery = e.target.value.toLowerCase();
      renderSidebar();
    });

    $("#scrim").addEventListener("click", closeDrawer);
    $(".drawer-close").addEventListener("click", closeDrawer);
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") closeDrawer();
    });

    const themeBtn = $("#theme-toggle");
    const stored = (() => { try { return localStorage.getItem("receipts-theme"); } catch (_) { return null; } })();
    if (stored) document.documentElement.setAttribute("data-theme", stored);
    themeBtn.addEventListener("click", () => {
      const isDark =
        document.documentElement.getAttribute("data-theme") === "dark" ||
        (!document.documentElement.getAttribute("data-theme") &&
          window.matchMedia("(prefers-color-scheme: dark)").matches);
      const next = isDark ? "light" : "dark";
      document.documentElement.setAttribute("data-theme", next);
      try { localStorage.setItem("receipts-theme", next); } catch (_) {}
    });

    $("#print").addEventListener("click", () => window.print());
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
