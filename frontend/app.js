/* NeetiLedger Frontend Application */

const PINNED_COOKIE_NAME = "neeti_pinned_states";
const BOOKMARKS_STORAGE_KEY = "neeti_saved_decisions";
const COOKIE_MAX_AGE_SEC = 60 * 60 * 24 * 365; // 1 year

function loadSavedDecisions() {
  try {
    const raw = localStorage.getItem(BOOKMARKS_STORAGE_KEY);
    if (!raw) return {};
    const parsed = JSON.parse(raw);
    return parsed && typeof parsed === "object" && !Array.isArray(parsed) ? parsed : {};
  } catch {
    return {};
  }
}

function persistSavedDecisions(map) {
  try {
    localStorage.setItem(BOOKMARKS_STORAGE_KEY, JSON.stringify(map));
  } catch {
    showBanner("Browser storage is full or unavailable. Could not save bookmark.", "warn");
  }
}

function updateSavedButtonLabel() {
  const btn = $("btnSavedOnly");
  if (!btn) return;
  const labelSpan = btn.querySelector("span");
  if (!labelSpan) return;
  const count = Object.keys(loadSavedDecisions()).length;
  labelSpan.textContent = count > 0 ? `Saved (${count})` : "Saved";
}

function filterAndSortLocalDecisions(items) {
  const j = state.jurisdiction;
  const q = state.search.trim().toLowerCase();
  const filtered = items.filter((d) => {
    if (j && j !== "ALL") {
      if (j === "STATES" && d.jurisdiction === "CENTER") return false;
      if (j !== "STATES" && d.jurisdiction !== j) return false;
    }
    if (state.category !== "ALL" && d.category !== state.category) return false;
    if (state.status !== "ALL" && d.status !== state.status) return false;
    if (state.minConfidence > 0 && (d.confidence_score ?? 0) < state.minConfidence) return false;
    if (q) {
      const hay = [
        d.headline,
        d.summary,
        d.ministry,
        d.beneficiaries,
        d.jurisdiction,
        ...(d.tags || []),
      ]
        .join(" ")
        .toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });

  const tsOf = (d) => d.first_reported_at || d.decision_date || "";
  filtered.sort((a, b) => {
    if (state.sort === "confidence_desc") {
      return (b.confidence_score - a.confidence_score) || tsOf(b).localeCompare(tsOf(a));
    }
    if (state.sort === "confidence_asc") {
      return (a.confidence_score - b.confidence_score) || tsOf(b).localeCompare(tsOf(a));
    }
    if (state.sort === "sources_desc") {
      return (b.source_count - a.source_count) || (b.confidence_score - a.confidence_score);
    }
    return tsOf(b).localeCompare(tsOf(a)) || (b.confidence_score - a.confidence_score);
  });

  const total = filtered.length;
  const avg_confidence = total
    ? Math.round(filtered.reduce((sum, x) => sum + (x.confidence_score ?? 0), 0) / total)
    : 0;
  const official_backed_pct = total
    ? Math.round((100 * filtered.filter((x) => x.official_backed).length) / total)
    : 0;
  const high_confidence_count = filtered.filter((x) => (x.confidence_score ?? 0) >= 80).length;
  const total_sources_checked = filtered.reduce((sum, x) => sum + (x.source_count ?? 0), 0);
  const live_count = filtered.filter((x) => x.origin === "live").length;

  return {
    items: filtered.map((d) => ({ ...d, is_bookmarked: true })),
    metrics: {
      total,
      avg_confidence,
      official_backed_pct,
      high_confidence_count,
      total_sources_checked,
      live_count,
    },
  };
}

// Approximate capital coordinates for client-side nearest-state sorting (no server call needed).
const STATE_COORDS = {
  "Andhra Pradesh": [16.51, 80.52],
  "Arunachal Pradesh": [27.08, 93.61],
  "Assam": [26.14, 91.74],
  "Bihar": [25.59, 85.14],
  "Chhattisgarh": [21.25, 81.63],
  "Delhi": [28.61, 77.21],
  "Goa": [15.50, 73.83],
  "Gujarat": [23.22, 72.64],
  "Haryana": [30.73, 76.78],
  "Himachal Pradesh": [31.10, 77.17],
  "Jammu and Kashmir": [34.08, 74.80],
  "Jharkhand": [23.34, 85.31],
  "Karnataka": [12.97, 77.59],
  "Kerala": [8.52, 76.94],
  "Ladakh": [34.15, 77.58],
  "Madhya Pradesh": [23.26, 77.41],
  "Maharashtra": [19.08, 72.88],
  "Manipur": [24.82, 93.94],
  "Meghalaya": [25.58, 91.89],
  "Mizoram": [23.73, 92.72],
  "Nagaland": [25.67, 94.11],
  "Odisha": [20.30, 85.82],
  "Puducherry": [11.94, 79.81],
  "Punjab": [30.73, 76.78],
  "Rajasthan": [26.91, 75.79],
  "Sikkim": [27.33, 88.61],
  "Tamil Nadu": [13.08, 80.27],
  "Telangana": [17.39, 78.49],
  "Tripura": [23.83, 91.29],
  "Uttar Pradesh": [26.85, 80.95],
  "Uttarakhand": [30.32, 78.03],
  "West Bengal": [22.57, 88.36],
};

function readCookie(name) {
  const prefix = `${name}=`;
  const parts = document.cookie.split(";");
  for (const part of parts) {
    const trimmed = part.trim();
    if (trimmed.startsWith(prefix)) {
      return decodeURIComponent(trimmed.slice(prefix.length));
    }
  }
  return null;
}

function writeCookie(name, value, maxAgeSec = COOKIE_MAX_AGE_SEC) {
  document.cookie = `${name}=${encodeURIComponent(value)}; path=/; max-age=${maxAgeSec}; SameSite=Lax`;
}

function clearCookie(name) {
  document.cookie = `${name}=; path=/; max-age=0; SameSite=Lax`;
}

function getPinnedStatesFromCookie() {
  const raw = readCookie(PINNED_COOKIE_NAME);
  if (raw === null) return null; // null means visitor has not customized yet -> use default
  try {
    const parsed = JSON.parse(raw);
    if (Array.isArray(parsed)) {
      return parsed.filter((s) => typeof s === "string" && s in STATE_COORDS);
    }
  } catch {
    return null;
  }
  return null;
}

function savePinnedStatesCookie(list) {
  const deduped = [...new Set(list)].filter((s) => s in STATE_COORDS);
  writeCookie(PINNED_COOKIE_NAME, JSON.stringify(deduped));
  state.pinnedStates = deduped;
}

function haversineKm(lat1, lon1, lat2, lon2) {
  const toRad = (deg) => (deg * Math.PI) / 180;
  const R = 6371;
  const dLat = toRad(lat2 - lat1);
  const dLon = toRad(lon2 - lon1);
  const a =
    Math.sin(dLat / 2) ** 2 +
    Math.cos(toRad(lat1)) * Math.cos(toRad(lat2)) * Math.sin(dLon / 2) ** 2;
  return R * 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
}

function sortStatesByDistance(lat, lon) {
  return Object.entries(STATE_COORDS)
    .map(([name, [slat, slon]]) => ({ name, km: Math.round(haversineKm(lat, lon, slat, slon)) }))
    .sort((a, b) => a.km - b.km);
}

const state = {
  jurisdiction: "ALL",
  category: "ALL",
  status: "ALL",
  minConfidence: 0,
  sort: "latest",
  search: "",
  bookmarkedOnly: false,
  expandedIds: new Set(),
  meta: null,
  decisions: [],
  lastAnalysis: null,
  allExpanded: false,
  pinnedStates: null, // null = use server default; array = user's cookie-saved list
  draftPinned: [],
  draftDistances: {},
  currentPage: 1,
};

const PAGE_SIZE = 50;

const $ = (id) => document.getElementById(id);

function escapeHtml(val) {
  return String(val ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function hasTimeComponent(dateStr) {
  return Boolean(dateStr && /T\d{2}:\d{2}/.test(String(dateStr)));
}

function formatDate(dateStr) {
  if (!dateStr) return "Undated";
  const raw = String(dateStr);
  const d = new Date(raw.length === 10 ? `${raw}T00:00:00` : raw);
  if (Number.isNaN(d.getTime())) return raw;
  return d.toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
}

function formatDateTime(dateStr) {
  if (!dateStr) return "Undated";
  const raw = String(dateStr);
  if (!hasTimeComponent(raw)) return formatDate(raw);
  const d = new Date(raw);
  if (Number.isNaN(d.getTime())) return raw;
  const datePart = d.toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
  const timePart = d.toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit", hour12: true });
  return `${datePart}, ${timePart}`;
}

function scoreBand(score) {
  if (score >= 80) return { cls: "high", label: "High", ring: "#10b981" };
  if (score >= 55) return { cls: "moderate", label: "Moderate", ring: "#f59e0b" };
  return { cls: "low", label: "Developing", ring: "#ef4444" };
}

function showBanner(msg, kind = "info", autoHideMs = 7000) {
  const el = $("statusBanner");
  el.className = `status-banner ${kind}`;
  el.innerHTML = `<span>${escapeHtml(msg)}</span><button type="button" class="btn btn-sm btn-ghost" id="dismissBanner">Dismiss</button>`;
  el.classList.remove("hidden");
  $("dismissBanner").onclick = () => el.classList.add("hidden");
  if (autoHideMs) {
    clearTimeout(showBanner._timer);
    showBanner._timer = setTimeout(() => el.classList.add("hidden"), autoHideMs);
  }
}

async function fetchJson(url, opts = {}) {
  const resp = await fetch(url, {
    headers: { "Content-Type": "application/json", ...(opts.headers || {}) },
    ...opts,
  });
  const data = await resp.json().catch(() => ({}));
  if (!resp.ok) {
    const err = new Error(data.error || `Request failed (${resp.status})`);
    err.payload = data;
    err.status = resp.status;
    throw err;
  }
  return data;
}

/* ── Load Metadata & Navigation Bar ── */
async function loadMeta() {
  state.meta = await fetchJson("/api/meta");
  if (state.pinnedStates === null) {
    state.pinnedStates = getPinnedStatesFromCookie();
  }
  renderTabs();
  renderAllStatesPopover();
  populateFilterOptions();
  renderMethodologyRegistry();
  updateProvenanceBadge();
}

function getDefaultPinnedStates() {
  if (!state.meta) return [];
  return state.meta.primary_tabs
    .filter((t) => t.id !== "ALL" && t.id !== "CENTER")
    .map((t) => t.id);
}

function getActivePinnedStates() {
  return state.pinnedStates !== null ? state.pinnedStates : getDefaultPinnedStates();
}

function renderTabs() {
  const container = $("primaryTabs");
  if (!state.meta) return;

  const countMap = new Map(state.meta.all_states.map((s) => [s.id, s.count]));
  const allTab = state.meta.primary_tabs.find((t) => t.id === "ALL");
  const centerTab = state.meta.primary_tabs.find((t) => t.id === "CENTER");
  const pinnedNames = getActivePinnedStates();

  const tabs = [
    allTab,
    centerTab,
    ...pinnedNames.map((name) => ({
      id: name,
      label: name,
      kind: name === "Delhi" ? "ut" : "state",
      count: countMap.get(name) ?? 0,
    })),
  ].filter(Boolean);

  // If user selected a state not currently pinned, show it temporarily at the end
  const isInPrimary = tabs.some((t) => t.id === state.jurisdiction);
  if (!isInPrimary && state.jurisdiction !== "ALL") {
    tabs.push({
      id: state.jurisdiction,
      label: state.jurisdiction,
      kind: "state",
      count: countMap.get(state.jurisdiction) ?? 0,
    });
  }

  container.innerHTML = tabs
    .map(
      (t) => `
      <button
        type="button"
        role="tab"
        aria-selected="${state.jurisdiction === t.id}"
        class="tab-btn ${state.jurisdiction === t.id ? "active" : ""}"
        data-jurisdiction="${escapeHtml(t.id)}"
        data-kind="${escapeHtml(t.kind || "state")}"
      >
        <span>${escapeHtml(t.label)}</span>
        <span class="tab-count">${t.count}</span>
      </button>
    `
    )
    .join("");

  container.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      setJurisdiction(btn.dataset.jurisdiction);
    });
  });
}

function renderAllStatesPopover(filterText = "") {
  const grid = $("allStatesGrid");
  if (!state.meta) return;
  const q = filterText.trim().toLowerCase();
  const list = state.meta.all_states.filter((s) => !q || s.label.toLowerCase().includes(q));
  grid.innerHTML = list
    .map(
      (s) => `
      <button
        type="button"
        class="state-option ${state.jurisdiction === s.id ? "selected" : ""}"
        data-state="${escapeHtml(s.id)}"
      >
        <span>${escapeHtml(s.label)}</span>
        <span class="tab-count">${s.count}</span>
      </button>
    `
    )
    .join("");

  grid.querySelectorAll(".state-option").forEach((btn) => {
    btn.addEventListener("click", () => {
      setJurisdiction(btn.dataset.state);
      toggleStatesPopover(false);
    });
  });
}

function populateFilterOptions() {
  const catSel = $("categoryFilter");
  const curCat = catSel.value || "ALL";
  catSel.innerHTML =
    `<option value="ALL">All Categories</option>` +
    state.meta.categories.map((c) => `<option value="${escapeHtml(c)}">${escapeHtml(c)}</option>`).join("");
  catSel.value = curCat;

  const stSel = $("statusFilter");
  const curSt = stSel.value || "ALL";
  stSel.innerHTML =
    `<option value="ALL">All Statuses</option>` +
    state.meta.statuses.map((s) => `<option value="${escapeHtml(s)}">${escapeHtml(s)}</option>`).join("");
  stSel.value = curSt;

  const inJur = $("inJurisdiction");
  inJur.innerHTML =
    `<option value="AUTO">Auto-detect</option><option value="CENTER">Center (Union Govt)</option>` +
    state.meta.all_state_names.map((s) => `<option value="${escapeHtml(s)}">${escapeHtml(s)}</option>`).join("");
}

function renderMethodologyRegistry() {
  const tbody = $("registryTableBody");
  const list = state.meta.source_registry || [];
  $("registryCount").textContent = String(list.length);
  tbody.innerHTML = list
    .map(
      (r) => `
      <tr>
        <td><strong>${escapeHtml(r.name)}</strong></td>
        <td><code>${escapeHtml(r.domain)}</code></td>
        <td><span class="tier-badge tier-${r.tier}">Tier ${r.tier} &bull; ${escapeHtml(r.tier_label)}</span></td>
        <td>${Math.round(r.weight * 100)}%</td>
      </tr>
    `
    )
    .join("");
}

function updateProvenanceBadge() {
  const pill = $("provenancePill");
  const text = $("provenanceText");
  if (!state.meta) return;
  const sched = state.meta.auto_sync;
  if (state.meta.live_total > 0) {
    pill.classList.add("live");
    const autoNote =
      sched && sched.enabled ? ` • Auto-sync ${sched.interval_minutes}m` : "";
    text.textContent = `${state.meta.live_total} Live RSS + Baseline Archive${autoNote}`;
  } else {
    pill.classList.remove("live");
    text.textContent = "Curated Baseline Archive (Offline-ready)";
  }
  if (sched) {
    const retNote =
      sched.retention_days > 0
        ? `Retention: prunes unbookmarked live records older than ${sched.retention_days} days.`
        : "Retention pruning disabled.";
    const nextNote = sched.next_sync_at
      ? ` Next auto-sync: ${new Date(sched.next_sync_at).toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit" })}.`
      : "";
    pill.title = `${retNote}${nextNote}`;
  }
}

/* ── Load & Render Decisions ── */
function updateScopeHeading() {
  const j = state.jurisdiction;
  if (j === "ALL") {
    $("scopeKicker").textContent = "Federal & State Policy Monitor";
    $("scopeTitle").textContent = "All Government Decisions";
    $("scopeSubtitle").textContent =
      "Central government and state/UT policy reforms, bills, cabinet approvals, and citizen schemes in one verified feed.";
  } else if (j === "CENTER") {
    $("scopeKicker").textContent = "Union Government of India";
    $("scopeTitle").textContent = "Central Government Decisions";
    $("scopeSubtitle").textContent =
      "Union Cabinet approvals, Parliamentary enactments, Gazette notifications, RBI directives, and national welfare schemes.";
  } else {
    $("scopeKicker").textContent = "State / UT Government";
    $("scopeTitle").textContent = `${j} Government Decisions`;
    $("scopeSubtitle").textContent =
      `Verified policy decisions, cabinet orders, budgets, and citizen-facing reforms issued by ${j}.`;
  }
}

async function loadDecisions(resetPagination = true) {
  if (resetPagination) state.currentPage = 1;
  updateSavedButtonLabel();
  const savedMap = loadSavedDecisions();

  if (state.bookmarkedOnly) {
    const localRes = filterAndSortLocalDecisions(Object.values(savedMap));
    state.decisions = localRes.items;
    updateMetrics(localRes.metrics);
    renderDecisions();
    return;
  }

  const params = new URLSearchParams({
    jurisdiction: state.jurisdiction,
    category: state.category,
    status: state.status,
    min_confidence: String(state.minConfidence),
    sort: state.sort,
    q: state.search,
    bookmarked: "0",
  });

  const data = await fetchJson(`/api/decisions?${params.toString()}`);
  let changed = false;
  state.decisions = (data.items || []).map((item) => {
    const key = item.slug || String(item.id);
    const isSaved = Object.prototype.hasOwnProperty.call(savedMap, key);
    if (isSaved) {
      // Refresh cached snapshot so saved items stay up to date when corroborated by new sources
      savedMap[key] = { ...item, is_bookmarked: true };
      changed = true;
    }
    return { ...item, is_bookmarked: isSaved };
  });
  if (changed) persistSavedDecisions(savedMap);
  updateMetrics(data.metrics || {});
  renderDecisions();
}

function updateMetrics(m) {
  $("metricTotal").textContent = String(m.total ?? 0);
  $("metricTotalSub").textContent =
    state.jurisdiction === "ALL"
      ? `${state.meta?.active_jurisdictions || 0} active jurisdictions`
      : state.jurisdiction === "CENTER"
      ? "Union Ministries & Regulators"
      : `${state.jurisdiction} ledger`;
  $("metricAvgConf").textContent = `${m.avg_confidence ?? 0}%`;
  const band = scoreBand(m.avg_confidence ?? 0);
  $("metricAvgConfSub").textContent = m.total ? `${band.label} average reliability` : "No records in view";
  $("metricOfficialPct").textContent = `${m.official_backed_pct ?? 0}%`;
  $("metricSources").textContent = String(m.total_sources_checked ?? 0);
  $("metricHighConfSub").textContent = `${m.high_confidence_count ?? 0} high-confidence (80%+)`;
}

function gaugeSvg(score, ringColor) {
  const r = 16;
  const c = 2 * Math.PI * r;
  const offset = c * (1 - Math.max(0, Math.min(100, score)) / 100);
  return `
    <div class="gauge-ring">
      <svg width="40" height="40" viewBox="0 0 40 40" aria-hidden="true">
        <circle cx="20" cy="20" r="${r}" fill="none" stroke="var(--ring-track)" stroke-width="3.6" />
        <circle cx="20" cy="20" r="${r}" fill="none" stroke="${ringColor}" stroke-width="3.6"
          stroke-linecap="round" stroke-dasharray="${c.toFixed(1)}" stroke-dashoffset="${offset.toFixed(1)}" />
      </svg>
      <span class="gauge-num">${score}%</span>
    </div>
  `;
}

function renderBreakdown(bd) {
  const items = [
    { label: "Official Record Verification", data: bd.official_verification },
    { label: "Independent Corroboration", data: bd.corroboration },
    { label: "Cross-Source Consistency", data: bd.consistency },
    { label: "Metadata Completeness", data: bd.completeness },
  ];
  return items
    .map(({ label, data }) => {
      const s = data?.score ?? 0;
      const mx = data?.max ?? 10;
      const pct = Math.max(0, Math.min(100, Math.round((s / mx) * 100)));
      const cls = pct >= 75 ? "high" : pct >= 45 ? "moderate" : "low";
      return `
        <div class="bd-row">
          <div class="bd-top">
            <span>${escapeHtml(label)}</span>
            <span>${s} / ${mx}</span>
          </div>
          <div class="bd-bar"><div class="bd-fill ${cls}" style="width:${pct}%"></div></div>
          <span class="bd-detail">${escapeHtml(data?.detail || "")}</span>
        </div>
      `;
    })
    .join("");
}

function renderSources(sources) {
  const dated = sources.filter((s) => hasTimeComponent(s.published_at));
  const earliestTs = dated.length >= 2
    ? dated.reduce((min, s) => (s.published_at < min ? s.published_at : min), dated[0].published_at)
    : null;

  return sources
    .map((s) => {
      const agCls =
        s.agreement === "Agrees" || s.agreement === "Corroborates"
          ? "agrees"
          : s.agreement === "Details differ" || s.agreement === "Conflicting"
          ? "differs"
          : "";
      const isEarliest = earliestTs && s.published_at === earliestTs;
      const titleHtml = s.url
        ? `<a class="source-name" href="${escapeHtml(s.url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(s.name)} ↗</a>`
        : `<span class="source-name">${escapeHtml(s.name)}</span>`;
      const tsHtml = s.published_at
        ? `<span class="source-time" title="Published timestamp">${escapeHtml(formatDateTime(s.published_at))}</span>`
        : "";
      return `
        <div class="source-item">
          <div class="source-top">
            ${titleHtml}
          </div>
          <div class="source-badges">
            <span class="tier-badge tier-${s.tier}">Tier ${s.tier} &bull; ${escapeHtml(s.tier_label)}</span>
            <span class="agree-badge ${agCls}">${escapeHtml(s.agreement)}</span>
            ${isEarliest ? `<span class="agree-badge first-report">First reported</span>` : ""}
          </div>
          ${tsHtml}
          ${s.excerpt ? `<p class="source-excerpt">${escapeHtml(s.excerpt)}</p>` : ""}
        </div>
      `;
    })
    .join("");
}

function renderDecisions() {
  const listEl = $("decisionsList");
  const emptyEl = $("emptyState");
  const pagBar = $("paginationBar");

  if (!state.decisions.length) {
    listEl.innerHTML = "";
    if (pagBar) pagBar.classList.add("hidden");
    const fetchBtn = $("btnFetchStateLive");
    if (fetchBtn) {
      const isState = state.jurisdiction !== "ALL" && state.jurisdiction !== "CENTER";
      fetchBtn.style.display = isState ? "inline-flex" : "none";
      fetchBtn.textContent = isState ? `Fetch Latest ${state.jurisdiction} Decisions` : "Fetch Live Updates";
    }
    emptyEl.classList.remove("hidden");
    return;
  }
  emptyEl.classList.add("hidden");

  const totalItems = state.decisions.length;
  const totalPages = Math.max(1, Math.ceil(totalItems / PAGE_SIZE));
  if (state.currentPage > totalPages) state.currentPage = totalPages;
  if (state.currentPage < 1) state.currentPage = 1;

  const startIdx = (state.currentPage - 1) * PAGE_SIZE;
  const visibleItems = state.decisions.slice(startIdx, startIdx + PAGE_SIZE);
  const endIdx = startIdx + visibleItems.length;

  renderPagination(pagBar, startIdx + 1, endIdx, totalItems, totalPages);

  listEl.innerHTML = visibleItems
    .map((d) => {
      const band = scoreBand(d.confidence_score);
      const isOpen = state.expandedIds.has(d.id);
      const jurClass = d.jurisdiction === "CENTER" ? "pill-center" : "pill-state";
      const jurLabel = d.jurisdiction === "CENTER" ? "Center" : d.jurisdiction;
      const originPill =
        d.origin === "live"
          ? `<span class="pill pill-live">Live RSS</span>`
          : d.origin === "submitted"
          ? `<span class="pill pill-submitted">Verified Submission</span>`
          : "";

      return `
        <article class="decision-card ${isOpen ? "expanded" : ""}" data-id="${d.id}">
          <button type="button" class="card-header" aria-expanded="${isOpen}" data-toggle="${d.id}">
            <div>
              <div class="card-meta-row">
                <span class="pill ${jurClass}">${escapeHtml(jurLabel)}</span>
                <span class="pill pill-category">${escapeHtml(d.category)}</span>
                <span class="pill pill-status">${escapeHtml(d.status)}</span>
                ${originPill}
                <span class="meta-date" title="${hasTimeComponent(d.first_reported_at) ? `First reported at ${escapeHtml(formatDateTime(d.first_reported_at))} (local time)` : "Decision date"}">${escapeHtml(formatDateTime(d.first_reported_at || d.decision_date))}</span>
              </div>
              <h2 class="card-headline">${escapeHtml(d.headline)}</h2>
              <div class="card-subhint">
                <span>${escapeHtml(d.ministry)}</span>
                <span>&bull;</span>
                <span>${d.source_count} source${d.source_count === 1 ? "" : "s"} checked</span>
                ${
                  d.official_backed
                    ? `<span>&bull;</span>&nbsp;<span class="official-tag">&#10003; Official Record Backed</span>`
                    : ""
                }
                ${d.is_bookmarked ? `<span>&bull;</span><span>&#9733; Saved</span>` : ""}
              </div>
            </div>

            <div class="card-score-cluster">
              <div class="gauge-box ${band.cls}" title="Confidence score calculated from ${d.source_count} source(s)">
                ${gaugeSvg(d.confidence_score, band.ring)}
                <div class="gauge-text">
                  <span class="gauge-label">${band.label}</span>
                  <span class="gauge-sub">Confidence</span>
                </div>
              </div>
              <span class="chevron" aria-hidden="true">
                <svg viewBox="0 0 20 20" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2">
                  <path d="m5 7.5 5 5 5-5" stroke-linecap="round" stroke-linejoin="round" />
                </svg>
              </span>
            </div>
          </button>

          <div class="card-drawer">
            <div class="card-drawer-inner">
              <div class="drawer-content">
                <div class="drawer-grid">
                  <div class="panel">
                    <h3 class="panel-title">Plain-Language Summary</h3>
                    <p class="summary-text">${escapeHtml(d.summary)}</p>
                    ${
                      d.key_points?.length
                        ? `<h4 class="panel-title" style="margin-top:14px">What Changes for You</h4>
                           <ul class="takeaways-list">
                             ${d.key_points.map((pt) => `<li>${escapeHtml(pt)}</li>`).join("")}
                           </ul>`
                        : ""
                    }
                    <div class="facts-grid">
                      <div class="fact-cell">
                        <span class="fact-label">Decision Type</span>
                        <span class="fact-val">${escapeHtml(d.decision_type)}</span>
                      </div>
                      <div class="fact-cell">
                        <span class="fact-label">Effective Date</span>
                        <span class="fact-val">${escapeHtml(d.effective_date)}</span>
                      </div>
                      <div class="fact-cell">
                        <span class="fact-label">Outlay / Scope</span>
                        <span class="fact-val">${escapeHtml(d.outlay)}</span>
                      </div>
                      <div class="fact-cell">
                        <span class="fact-label">Who Is Affected</span>
                        <span class="fact-val">${escapeHtml(d.beneficiaries)}</span>
                      </div>
                    </div>
                  </div>

                  <div class="panel">
                    <h3 class="panel-title">Confidence Score Breakdown (${d.confidence_score}/100)</h3>
                    <div class="breakdown-list">
                      ${renderBreakdown(d.confidence_breakdown || {})}
                    </div>
                  </div>
                </div>

                <div>
                  <h3 class="panel-title">Verified Sources (${d.sources.length})</h3>
                  <div class="sources-grid">${renderSources(d.sources)}</div>
                </div>

                <div class="drawer-actions">
                  <div class="tags-row">
                    ${(d.tags || []).map((t) => `<span class="tag-chip">#${escapeHtml(t)}</span>`).join("")}
                  </div>
                  <div class="action-group">
                    <button type="button" class="btn btn-ghost btn-sm" data-copy="${d.id}">Copy Brief</button>
                    <button type="button" class="btn btn-secondary btn-sm" data-bookmark="${escapeHtml(d.slug || String(d.id))}">
                      ${d.is_bookmarked ? "&#9733; Saved" : "&#9734; Save"}
                    </button>
                    ${
                      d.origin === "submitted"
                        ? `<button type="button" class="btn btn-danger-ghost btn-sm" data-delete="${d.id}">Delete</button>`
                        : ""
                    }
                  </div>
                </div>
              </div>
            </div>
          </div>
        </article>
      `;
    })
    .join("");

  // Bind expand/collapse
  listEl.querySelectorAll("[data-toggle]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const id = Number(btn.dataset.toggle);
      if (state.expandedIds.has(id)) {
        state.expandedIds.delete(id);
      } else {
        state.expandedIds.add(id);
      }
      const card = btn.closest(".decision-card");
      const open = state.expandedIds.has(id);
      card.classList.toggle("expanded", open);
      btn.setAttribute("aria-expanded", String(open));
      syncExpandAllLabel();
    });
  });

  // Bind copy summary
  listEl.querySelectorAll("[data-copy]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const d = state.decisions.find((x) => x.id === Number(btn.dataset.copy));
      if (!d) return;
      const text = `${d.headline} [${d.jurisdiction} | Confidence: ${d.confidence_score}%]\n\n${d.summary}\n\nSources: ${d.sources.map((s) => s.name).join(", ")}`;
      try {
        await navigator.clipboard.writeText(text);
        const old = btn.textContent;
        btn.textContent = "Copied!";
        setTimeout(() => (btn.textContent = old), 1600);
      } catch {
        showBanner("Clipboard blocked by browser permissions.", "warn");
      }
    });
  });

  // Bind bookmark (persisted per user in browser localStorage, keyed by slug)
  listEl.querySelectorAll("[data-bookmark]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const slug = btn.dataset.bookmark;
      const savedMap = loadSavedDecisions();
      const item = state.decisions.find((x) => (x.slug || String(x.id)) === slug);
      if (Object.prototype.hasOwnProperty.call(savedMap, slug)) {
        delete savedMap[slug];
        if (item) item.is_bookmarked = false;
        if (state.bookmarkedOnly) {
          state.decisions = state.decisions.filter((x) => (x.slug || String(x.id)) !== slug);
        }
      } else if (item) {
        savedMap[slug] = { ...item, is_bookmarked: true, saved_at: new Date().toISOString() };
        item.is_bookmarked = true;
      }
      persistSavedDecisions(savedMap);
      updateSavedButtonLabel();
      if (state.bookmarkedOnly) {
        const localRes = filterAndSortLocalDecisions(Object.values(savedMap));
        state.decisions = localRes.items;
        updateMetrics(localRes.metrics);
      }
      renderDecisions();
    });
  });

  // Bind delete (submitted items)
  listEl.querySelectorAll("[data-delete]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const id = Number(btn.dataset.delete);
      try {
        await fetchJson(`/api/decisions/${id}`, { method: "DELETE" });
        state.expandedIds.delete(id);
        showBanner("Submitted decision removed from ledger.", "info");
        await Promise.all([loadMeta(), loadDecisions()]);
      } catch (err) {
        showBanner(err.message, "error");
      }
    });
  });

  syncExpandAllLabel();
}

function getVisibleSlice() {
  const startIdx = (state.currentPage - 1) * PAGE_SIZE;
  return state.decisions.slice(startIdx, startIdx + PAGE_SIZE);
}

function renderPagination(pagBar, fromNum, toNum, totalItems, totalPages) {
  if (!pagBar) return;
  if (totalPages <= 1) {
    pagBar.classList.add("hidden");
    return;
  }
  pagBar.classList.remove("hidden");
  $("paginationInfo").textContent =
    `Showing ${fromNum.toLocaleString("en-IN")}–${toNum.toLocaleString("en-IN")} of ${totalItems.toLocaleString("en-IN")} decisions (Page ${state.currentPage} of ${totalPages})`;

  const cur = state.currentPage;
  const pages = [];
  const addPage = (p) => {
    if (p >= 1 && p <= totalPages && !pages.includes(p)) pages.push(p);
  };
  addPage(1);
  for (let p = cur - 1; p <= cur + 1; p++) addPage(p);
  addPage(totalPages);
  pages.sort((a, b) => a - b);

  const controls = [];
  controls.push(
    `<button type="button" class="page-btn" data-page="${cur - 1}" ${cur === 1 ? "disabled" : ""} aria-label="Previous page">&lsaquo; Prev</button>`
  );
  let prev = 0;
  for (const p of pages) {
    if (prev && p - prev > 1) {
      controls.push(`<span class="page-ellipsis" aria-hidden="true">&hellip;</span>`);
    }
    controls.push(
      `<button type="button" class="page-btn ${p === cur ? "active" : ""}" data-page="${p}" ${p === cur ? 'aria-current="page"' : ""}>${p}</button>`
    );
    prev = p;
  }
  controls.push(
    `<button type="button" class="page-btn" data-page="${cur + 1}" ${cur === totalPages ? "disabled" : ""} aria-label="Next page">Next &rsaquo;</button>`
  );

  const controlsEl = $("paginationControls");
  controlsEl.innerHTML = controls.join("");
  controlsEl.querySelectorAll("[data-page]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = Number(btn.dataset.page);
      if (target < 1 || target > totalPages || target === state.currentPage) return;
      state.currentPage = target;
      renderDecisions();
      const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      const listTop = $("decisionsList");
      if (listTop) {
        const y = Math.max(0, listTop.getBoundingClientRect().top + window.scrollY - 120);
        window.scrollTo({ top: y, behavior: reduced ? "auto" : "smooth" });
      }
    });
  });
}

function syncExpandAllLabel() {
  const visible = getVisibleSlice();
  const allOpen = visible.length > 0 && visible.every((d) => state.expandedIds.has(d.id));
  state.allExpanded = allOpen;
  $("toggleAllLabel").textContent = allOpen ? "Collapse All" : "Expand All";
}

function updateSyncButtonLabel() {
  const btn = $("btnSync");
  if (!btn) return;
  const labelSpan = btn.querySelector("span");
  if (!labelSpan) return;
  if (state.jurisdiction === "ALL") {
    labelSpan.textContent = "Sync Live Feeds";
    btn.title = "Sync live RSS feeds across Center and all 32 states and UTs";
  } else if (state.jurisdiction === "CENTER") {
    labelSpan.textContent = "Sync Center";
    btn.title = "Sync live RSS feeds for Central Government decisions only";
  } else {
    labelSpan.textContent = `Sync ${state.jurisdiction}`;
    btn.title = `Sync live RSS feed for ${state.jurisdiction} decisions only`;
  }
}

function setJurisdiction(jur) {
  state.jurisdiction = jur;
  updateScopeHeading();
  updateSyncButtonLabel();
  renderTabs();
  renderAllStatesPopover($("stateSearchInput").value || "");
  loadDecisions();
}

function toggleStatesPopover(force) {
  const pop = $("statesPopover");
  const btn = $("btnMoreStates");
  const open = typeof force === "boolean" ? force : pop.classList.contains("hidden");
  pop.classList.toggle("hidden", !open);
  btn.setAttribute("aria-expanded", String(open));
  if (open) {
    $("stateSearchInput").focus();
  }
}

/* ── Live Sync ── */
async function triggerSync(targetJurisdiction = null) {
  const btn = $("btnSync");
  const icon = btn.querySelector(".sync-icon");
  btn.disabled = true;
  icon.classList.add("spin");
  const effectiveJur =
    targetJurisdiction && targetJurisdiction !== "ALL" ? targetJurisdiction : null;
  const url = effectiveJur
    ? `/api/sync?jurisdiction=${encodeURIComponent(effectiveJur)}`
    : "/api/sync";
  try {
    const res = await fetchJson(url, { method: "POST" });
    const kind = res.status === "ok" ? "ok" : res.status === "busy" ? "info" : "warn";
    showBanner(res.message, kind, 9000);
    await Promise.all([loadMeta(), loadDecisions()]);
  } catch (err) {
    showBanner(`Sync failed: ${err.message}`, "error");
  } finally {
    btn.disabled = false;
    icon.classList.remove("spin");
  }
}

/* ── Analyzer Modal Logic ── */
function addSourceRow(prefill = {}) {
  const container = $("sourceRows");
  const row = document.createElement("div");
  row.className = "source-input-row";
  row.innerHTML = `
    <div class="source-input-top">
      <label class="field">
        <span>Source URL or Domain</span>
        <input type="text" class="src-url" placeholder="e.g., pib.gov.in or thehindu.com" value="${escapeHtml(prefill.url || prefill.domain || "")}" />
      </label>
      <label class="field">
        <span>Source Tier (optional)</span>
        <select class="src-tier">
          <option value="">Auto from domain</option>
          <option value="1">Tier 1: Official Record</option>
          <option value="2">Tier 2: National Press / Wire</option>
          <option value="3">Tier 3: Regional / Broadcast</option>
          <option value="4">Tier 4: Independent / Other</option>
        </select>
      </label>
      <button type="button" class="btn btn-ghost btn-sm src-remove" title="Remove source">&times;</button>
    </div>
    <label class="field">
      <span>Report Text / Key Paragraph</span>
      <textarea class="src-excerpt" placeholder="Paste the article paragraph or official press release text here...">${escapeHtml(prefill.excerpt || "")}</textarea>
    </label>
  `;
  if (prefill.tier) {
    row.querySelector(".src-tier").value = String(prefill.tier);
  }
  row.querySelector(".src-remove").onclick = () => {
    if (container.children.length > 1) row.remove();
  };
  container.appendChild(row);
}

function collectAnalyzerPayload() {
  const sources = Array.from($("sourceRows").querySelectorAll(".source-input-row"))
    .map((row) => ({
      url: row.querySelector(".src-url").value.trim(),
      tier: row.querySelector(".src-tier").value || undefined,
      excerpt: row.querySelector(".src-excerpt").value.trim(),
    }))
    .filter((s) => s.url || s.excerpt);

  return {
    headline: $("inHeadline").value.trim(),
    jurisdiction: $("inJurisdiction").value,
    effective_date: $("inEffectiveDate").value.trim(),
    ministry: $("inMinistry").value.trim(),
    decision_date: $("inDecisionDate").value || new Date().toISOString().slice(0, 10),
    sources,
  };
}

function renderAnalysisPreview(res) {
  const box = $("analysisPreview");
  const check = res.decision_check;
  const p = res.preview;
  const band = scoreBand(p.confidence_score);

  if (!check.is_decision) {
    const flags = (check.noise_flags || []).map((f) => `<span class="tag-chip">${escapeHtml(f)}</span>`).join(" ");
    box.innerHTML = `
      <div class="verdict-banner reject" style="margin-bottom:10px">
        &#9888; Filtered Out (Non-Decision Rhetoric) &mdash; ${escapeHtml(check.reason)} (Relevance score: ${Math.round(check.decision_score * 100)}%)
      </div>
      <div class="panel">
        <div class="card-meta-row">
          <span class="pill pill-status" style="background:#fef2f2;color:#b91c1c;border-color:#fecaca">Rejected &bull; Not a Policy Decision</span>
        </div>
        <p class="summary-text" style="font-size:0.88rem;color:var(--ink-secondary)">
          NeetiLedger excludes election speeches, partisan jibes, opinion polls, and unacted promises so citizens only see concrete government decisions, bills, orders, budgets, and schemes.
        </p>
        ${flags ? `<div class="tags-row" style="margin-top:10px"><span class="fact-label" style="align-self:center;margin-right:4px">Flagged phrases:</span>${flags}</div>` : ""}
      </div>
    `;
    box.classList.remove("hidden");
    $("btnSaveAnalyzed").disabled = true;
    return;
  }

  box.innerHTML = `
    <div class="verdict-banner pass">
      &#10003; Verified Government Decision &mdash; ${escapeHtml(check.reason)} (Relevance score: ${Math.round(check.decision_score * 100)}%)
    </div>
    <div class="drawer-grid">
      <div class="panel">
        <div class="card-meta-row">
          <span class="pill ${p.jurisdiction === "CENTER" ? "pill-center" : "pill-state"}">${escapeHtml(p.jurisdiction)}</span>
          <span class="pill pill-category">${escapeHtml(p.category)}</span>
          <span class="pill pill-status">${escapeHtml(p.status)}</span>
        </div>
        <h3 style="margin:4px 0 8px;font-family:var(--font-serif)">${escapeHtml(p.headline)}</h3>
        <p class="summary-text">${escapeHtml(p.summary)}</p>
        <ul class="takeaways-list">${(p.key_points || []).map((k) => `<li>${escapeHtml(k)}</li>`).join("")}</ul>
      </div>
      <div class="panel">
        <div style="display:flex;align-items:center;justify-content:space-between;margin-bottom:10px">
          <span class="panel-title" style="margin:0">Calculated Confidence</span>
          <strong style="font-size:1.2rem;color:${band.ring}">${p.confidence_score}% (${band.label})</strong>
        </div>
        <div class="breakdown-list">${renderBreakdown(p.confidence_breakdown)}</div>
      </div>
    </div>
  `;
  box.classList.remove("hidden");
  $("btnSaveAnalyzed").disabled = !check.is_decision;
}

function openPinsModal() {
  if (!state.meta) return;
  toggleStatesPopover(false);
  state.draftPinned = [...getActivePinnedStates()];
  state.draftDistances = {};
  $("pinsStatusText").textContent =
    state.pinnedStates !== null ? "Using your saved cookie" : "Using default order";
  $("pinSearchInput").value = "";

  const refSel = $("pinNearestSelect");
  refSel.innerHTML =
    `<option value="">Choose state...</option>` +
    state.meta.all_state_names
      .map((s) => `<option value="${escapeHtml(s)}">${escapeHtml(s)}</option>`)
      .join("");

  renderPinsEditor();
  openModal("pinsModal");
}

function renderPinsEditor() {
  const pinnedList = $("pinnedList");
  const toggleGrid = $("pinToggleGrid");
  const q = ($("pinSearchInput").value || "").trim().toLowerCase();
  const countMap = new Map((state.meta?.all_states || []).map((s) => [s.id, s.count]));

  $("pinnedCountLabel").textContent = String(state.draftPinned.length);

  if (!state.draftPinned.length) {
    pinnedList.innerHTML = `<div class="pinned-empty">No states pinned yet. Select states below or click <strong>Sort by Nearest</strong>.</div>`;
  } else {
    pinnedList.innerHTML = state.draftPinned
      .map((name, idx) => {
        const km = state.draftDistances[name];
        const distHtml =
          typeof km === "number" ? `<span class="pinned-dist">~${km.toLocaleString("en-IN")} km</span>` : "";
        return `
          <div class="pinned-row">
            <div class="pinned-row-left">
              <span class="pinned-rank">${idx + 1}.</span>
              <span>${escapeHtml(name)}</span>
              <span class="tab-count">${countMap.get(name) ?? 0}</span>
              ${distHtml}
            </div>
            <div class="pinned-row-actions">
              <button type="button" class="icon-btn" data-move-up="${idx}" ${idx === 0 ? "disabled" : ""} title="Move left / up">&uarr;</button>
              <button type="button" class="icon-btn" data-move-down="${idx}" ${idx === state.draftPinned.length - 1 ? "disabled" : ""} title="Move right / down">&darr;</button>
              <button type="button" class="icon-btn remove" data-unpin="${escapeHtml(name)}" title="Unpin">&times;</button>
            </div>
          </div>
        `;
      })
      .join("");

    pinnedList.querySelectorAll("[data-move-up]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const i = Number(btn.dataset.moveUp);
        if (i > 0) {
          [state.draftPinned[i - 1], state.draftPinned[i]] = [state.draftPinned[i], state.draftPinned[i - 1]];
          renderPinsEditor();
        }
      });
    });
    pinnedList.querySelectorAll("[data-move-down]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const i = Number(btn.dataset.moveDown);
        if (i < state.draftPinned.length - 1) {
          [state.draftPinned[i + 1], state.draftPinned[i]] = [state.draftPinned[i], state.draftPinned[i + 1]];
          renderPinsEditor();
        }
      });
    });
    pinnedList.querySelectorAll("[data-unpin]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const target = btn.dataset.unpin;
        state.draftPinned = state.draftPinned.filter((s) => s !== target);
        renderPinsEditor();
      });
    });
  }

  const allList = (state.meta?.all_states || []).filter(
    (s) => !q || s.label.toLowerCase().includes(q)
  );
  const pinnedSet = new Set(state.draftPinned);
  toggleGrid.innerHTML = allList
    .map((s) => {
      const isPinned = pinnedSet.has(s.id);
      return `
        <button type="button" class="pin-toggle-btn ${isPinned ? "pinned" : ""}" data-toggle-pin="${escapeHtml(s.id)}">
          <span>${isPinned ? "&#10003; " : "+ "}${escapeHtml(s.label)}</span>
          <span class="tab-count">${s.count}</span>
        </button>
      `;
    })
    .join("");

  toggleGrid.querySelectorAll("[data-toggle-pin]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const name = btn.dataset.togglePin;
      if (state.draftPinned.includes(name)) {
        state.draftPinned = state.draftPinned.filter((s) => s !== name);
      } else {
        state.draftPinned.push(name);
      }
      renderPinsEditor();
    });
  });
}

function applyNearestOrder(lat, lon, label) {
  const sorted = sortStatesByDistance(lat, lon);
  state.draftPinned = sorted.slice(0, 10).map((x) => x.name);
  state.draftDistances = Object.fromEntries(sorted.map((x) => [x.name, x.km]));
  $("pinsStatusText").textContent = `Sorted nearest 10 to ${label}`;
  renderPinsEditor();
}

function openModal(id) {
  $(id).classList.remove("hidden");
}

function closeModal(id) {
  $(id).classList.add("hidden");
}

function resetAnalyzerForm() {
  $("analyzerForm").reset();
  $("inDecisionDate").value = new Date().toISOString().slice(0, 10);
  $("sourceRows").innerHTML = "";
  addSourceRow({ url: "pib.gov.in" });
  addSourceRow({ url: "thehindu.com" });
  $("analysisPreview").classList.add("hidden");
  $("btnSaveAnalyzed").disabled = true;
  state.lastAnalysis = null;
}

/* ── Event Wiring ── */
function bindEvents() {
  const THEME_COOKIE_NAME = "neeti_theme";
  const systemDarkMq = window.matchMedia ? window.matchMedia("(prefers-color-scheme: dark)") : null;
  const resolveEffectiveTheme = (pref) => {
    if (pref === "system") return systemDarkMq && systemDarkMq.matches ? "dark" : "light";
    return pref === "dark" ? "dark" : "light";
  };
  const applyThemePref = (pref) => {
    const valid = pref === "dark" || pref === "light" || pref === "system" ? pref : "system";
    document.documentElement.setAttribute("data-theme-pref", valid);
    document.documentElement.setAttribute("data-theme", resolveEffectiveTheme(valid));
    const sel = $("themeSelect");
    if (sel) sel.value = valid;
  };
  const savedThemePref = document.documentElement.getAttribute("data-theme-pref") || readCookie(THEME_COOKIE_NAME) || "system";
  applyThemePref(savedThemePref);
  $("themeSelect").addEventListener("change", (e) => {
    const pref = e.target.value;
    writeCookie(THEME_COOKIE_NAME, pref);
    applyThemePref(pref);
  });
  if (systemDarkMq && systemDarkMq.addEventListener) {
    systemDarkMq.addEventListener("change", () => {
      if ((document.documentElement.getAttribute("data-theme-pref") || "system") === "system") {
        applyThemePref("system");
      }
    });
  }

  $("brandHome").addEventListener("click", () => setJurisdiction("ALL"));
  $("btnSync").addEventListener("click", () => triggerSync(state.jurisdiction));
  $("btnFetchStateLive").addEventListener("click", () => triggerSync(state.jurisdiction));
  $("btnMethodology").addEventListener("click", () => openModal("methodologyModal"));
  $("btnOpenAnalyzer").addEventListener("click", () => {
    resetAnalyzerForm();
    openModal("analyzerModal");
  });

  const scrollTopBtn = $("btnScrollTop");
  if (scrollTopBtn) {
    const updateScrollBtn = () => {
      scrollTopBtn.classList.toggle("visible", window.scrollY > 320);
    };
    window.addEventListener("scroll", updateScrollBtn, { passive: true });
    scrollTopBtn.addEventListener("click", () => {
      const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      window.scrollTo({ top: 0, behavior: reduced ? "auto" : "smooth" });
    });
    updateScrollBtn();
  }

  document.querySelectorAll("[data-close]").forEach((btn) => {
    btn.addEventListener("click", () => closeModal(btn.dataset.close));
  });

  document.querySelectorAll(".modal-backdrop").forEach((bd) => {
    bd.addEventListener("click", (e) => {
      if (e.target === bd) closeModal(bd.id);
    });
  });

  $("btnMoreStates").addEventListener("click", (e) => {
    e.stopPropagation();
    toggleStatesPopover();
  });

  $("btnEditPins").addEventListener("click", openPinsModal);
  $("btnPopoverEditPins").addEventListener("click", openPinsModal);

  $("pinSearchInput").addEventListener("input", renderPinsEditor);

  $("btnPinNearestGps").addEventListener("click", () => {
    if (!navigator.geolocation) {
      $("pinsStatusText").textContent = "Geolocation unavailable — pick a state instead.";
      return;
    }
    $("pinsStatusText").textContent = "Detecting location…";
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        applyNearestOrder(pos.coords.latitude, pos.coords.longitude, "your location");
      },
      () => {
        $("pinsStatusText").textContent = "Location declined — choose a state dropdown.";
      },
      { enableHighAccuracy: false, timeout: 7000 }
    );
  });

  $("pinNearestSelect").addEventListener("change", (e) => {
    const refState = e.target.value;
    if (!refState || !STATE_COORDS[refState]) return;
    const [lat, lon] = STATE_COORDS[refState];
    applyNearestOrder(lat, lon, refState);
  });

  $("btnResetPins").addEventListener("click", () => {
    clearCookie(PINNED_COOKIE_NAME);
    state.pinnedStates = null;
    state.draftPinned = [...getDefaultPinnedStates()];
    state.draftDistances = {};
    $("pinNearestSelect").value = "";
    $("pinsStatusText").textContent = "Reset to default order";
    renderTabs();
    renderPinsEditor();
  });

  $("btnSavePins").addEventListener("click", () => {
    savePinnedStatesCookie(state.draftPinned);
    closeModal("pinsModal");
    renderTabs();
    showBanner(`Saved ${state.pinnedStates.length} pinned state(s) to your browser cookie.`, "ok");
  });

  $("stateSearchInput").addEventListener("input", (e) => {
    renderAllStatesPopover(e.target.value);
  });

  document.addEventListener("click", (e) => {
    if (!e.target.closest(".more-states-wrap")) {
      toggleStatesPopover(false);
    }
  });

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      toggleStatesPopover(false);
      ["pinsModal", "methodologyModal", "analyzerModal"].forEach((id) => {
        const el = $(id);
        if (el && !el.classList.contains("hidden")) closeModal(id);
      });
    }
  });

  // Search debounce
  let searchTimer;
  $("searchInput").addEventListener("input", (e) => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => {
      state.search = e.target.value;
      loadDecisions();
    }, 220);
  });

  $("categoryFilter").addEventListener("change", (e) => {
    state.category = e.target.value;
    loadDecisions();
  });

  $("statusFilter").addEventListener("change", (e) => {
    state.status = e.target.value;
    loadDecisions();
  });

  $("confidenceFilter").addEventListener("change", (e) => {
    state.minConfidence = Number(e.target.value);
    loadDecisions();
  });

  $("sortSelect").addEventListener("change", (e) => {
    state.sort = e.target.value;
    loadDecisions();
  });

  $("btnSavedOnly").addEventListener("click", () => {
    state.bookmarkedOnly = !state.bookmarkedOnly;
    $("btnSavedOnly").classList.toggle("active", state.bookmarkedOnly);
    $("btnSavedOnly").setAttribute("aria-pressed", String(state.bookmarkedOnly));
    loadDecisions();
  });

  $("btnToggleAll").addEventListener("click", () => {
    const visible = getVisibleSlice();
    if (state.allExpanded) {
      visible.forEach((d) => state.expandedIds.delete(d.id));
    } else {
      visible.forEach((d) => state.expandedIds.add(d.id));
    }
    renderDecisions();
  });

  $("btnResetFilters").addEventListener("click", () => {
    state.jurisdiction = "ALL";
    state.category = "ALL";
    state.status = "ALL";
    state.minConfidence = 0;
    state.search = "";
    state.bookmarkedOnly = false;
    state.sort = "latest";
    $("searchInput").value = "";
    $("categoryFilter").value = "ALL";
    $("statusFilter").value = "ALL";
    $("confidenceFilter").value = "0";
    $("sortSelect").value = "latest";
    $("btnSavedOnly").classList.remove("active");
    updateScopeHeading();
    renderTabs();
    loadDecisions();
  });

  // Analyzer controls
  $("btnAddSourceRow").addEventListener("click", () => addSourceRow());

  $("btnLoadSampleDemo").addEventListener("click", () => {
    $("inHeadline").value = "Karnataka Cabinet Approves ₹1,200 Crore Rural Drinking Water Pipeline Project";
    $("inJurisdiction").value = "Karnataka";
    $("inEffectiveDate").value = "June 2026";
    $("inMinistry").value = "Rural Development & Panchayat Raj Dept, Karnataka";
    $("sourceRows").innerHTML = "";
    addSourceRow({
      url: "https://www.karnataka.gov.in/",
      excerpt:
        "The Karnataka Cabinet has approved a ₹1,200 crore rural drinking water pipeline project covering 1,400 villages across four drought-prone districts. Work begins in June 2026 to deliver piped tap connections to 3.5 lakh rural households.",
    });
    addSourceRow({
      url: "https://www.thehindu.com/",
      excerpt:
        "Karnataka clears ₹1,200 crore water supply scheme targeting 1,400 drought-hit villages and 3.5 lakh households from June 2026.",
    });
    addSourceRow({
      url: "https://www.deccanherald.com/",
      excerpt:
        "State cabinet gives nod to ₹1,200 crore rural pipeline project providing clean drinking water for 3.5 lakh families across 1,400 villages.",
    });
  });

  $("btnLoadNoiseDemo").addEventListener("click", () => {
    $("inHeadline").value = "Opposition leader slams ruling party at massive election rally, vows big promises";
    $("inJurisdiction").value = "AUTO";
    $("inEffectiveDate").value = "";
    $("inMinistry").value = "";
    $("sourceRows").innerHTML = "";
    addSourceRow({
      url: "https://www.ndtv.com/",
      excerpt:
        "At a packed public meeting, leaders engaged in a fierce war of words and traded jibes ahead of opinion polls, promising new schemes if voted to power.",
    });
  });

  $("analyzerForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const payload = collectAnalyzerPayload();
    if (!payload.headline || !payload.sources.length) {
      showBanner("Please enter a headline and at least one source report.", "warn");
      return;
    }
    try {
      const res = await fetchJson("/api/analyze", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      state.lastAnalysis = payload;
      renderAnalysisPreview(res);
    } catch (err) {
      showBanner(err.message, "error");
    }
  });

  $("btnSaveAnalyzed").addEventListener("click", async () => {
    if (!state.lastAnalysis) return;
    try {
      const saved = await fetchJson("/api/decisions", {
        method: "POST",
        body: JSON.stringify(state.lastAnalysis),
      });
      closeModal("analyzerModal");
      showBanner(`Saved "${saved.saved.headline}" (${saved.saved.confidence_score}% confidence).`, "ok");
      state.expandedIds.add(saved.saved.id);
      await Promise.all([loadMeta(), loadDecisions()]);
    } catch (err) {
      showBanner(err.message, "error");
    }
  });
}

/* ── Boot ── */
async function init() {
  bindEvents();
  updateSyncButtonLabel();
  try {
    await loadMeta();
    await loadDecisions();
  } catch (err) {
    $("decisionsList").innerHTML = `<div class="empty-state"><h3>Failed to load platform data</h3><p>${escapeHtml(err.message)}</p></div>`;
  }
}

init();
