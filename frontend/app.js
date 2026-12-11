// Main state manager, API client, Web Audio emergency siren, smart live polling, and 13-tab router

window.RakshakSiren = {
  ctx: null,
  timer: null,
  active: false,

  unlock() {
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtx) return null;
    if (!this.ctx) this.ctx = new AudioCtx();
    if (this.ctx.state === "suspended") this.ctx.resume().catch(() => {});
    return this.ctx;
  },

  playPulse(cycles = 1) {
    const ctx = this.unlock();
    if (!ctx) return;
    const now = ctx.currentTime;
    for (let i = 0; i < cycles; i++) {
      const start = now + i * 0.7;
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = "sawtooth";
      osc.frequency.setValueAtTime(680, start);
      osc.frequency.linearRampToValueAtTime(960, start + 0.32);
      osc.frequency.linearRampToValueAtTime(680, start + 0.62);
      gain.gain.setValueAtTime(0.001, start);
      gain.gain.exponentialRampToValueAtTime(0.12, start + 0.05);
      gain.gain.exponentialRampToValueAtTime(0.001, start + 0.62);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(start);
      osc.stop(start + 0.65);
    }
  },

  setExtreme(shouldSound, muted) {
    if (!shouldSound || muted) {
      if (this.timer) { clearInterval(this.timer); this.timer = null; }
      this.active = false;
      return;
    }
    if (!this.active) {
      this.active = true;
      this.playPulse(2);
      this.timer = setInterval(() => this.playPulse(1), 2200);
    }
  }
};

window.RakshakApp = {
  state: {
    tab: "dashboard",
    lang: "en",
    role: "Supervisor",
    selectedGhatId: "ghat-rmv",
    selectedCameraId: "CAM-RMV-01",
    multiSlots: ["CAM-RMV-01", "CAM-RMV-02", "CAM-PSK-01", "CAM-SAR-01"],
    liveLayout: "single",
    liveMapMode: "density",
    m4SlotMapMode: [false, false, false, false],
    selectedIncidentId: null,
    liveViewMode: "annotated",
    showRoiEditor: false,
    hmMode: "density",
    hmWin: 60,
    hmView: "overlay",
    sirenMuted: false,
    alertFilters: {},
    analyticsFilters: {},
    overview: null,
    cameraComparison: null,
    twin: null,
    cameras: [],
    videos: [],
    alerts: [],
    modeInfo: null,
    lora: null,
    analytics: null,
    incidents: [],
    settings: null,
    _lastLiveRenderKey: "",
  },

  async api(path, opts = {}) {
    const res = await fetch(path, opts);
    if (!res.ok) {
      let msg = `HTTP ${res.status}`;
      try { const j = await res.json(); msg = j.detail || msg; } catch (_) {}
      throw new Error(msg);
    }
    return res.json();
  },

  init() {
    this.renderNav();
    this.updateBrandText();
    this.refreshAll(true);
    setInterval(() => this.pollTick(), 2000);
    setInterval(() => this.multi4FrameTick(), 450);
    setInterval(() => {
      const c = document.getElementById("hdr-clock-pill");
      if (c) c.textContent = new Date().toLocaleTimeString();
    }, 1000);
    if (document.addEventListener) {
      document.addEventListener("pointerdown", () => window.RakshakSiren.unlock(), { once: true });
    }
  },

  updateBrandText() {
    const t = window.RAKSHAK_I18N[this.state.lang];
    document.getElementById("hdr-event").textContent = t.event_name;
    document.getElementById("hdr-title").textContent = t.app_name;
    document.getElementById("hdr-sub").textContent = t.subtitle;
  },

  renderNav() {
    const t = window.RAKSHAK_I18N[this.state.lang].nav;
    const items = [
      { id: "dashboard", label: t.dashboard, sec: "OPERATIONS" },
      { id: "twin", label: t.twin },
      { id: "live", label: t.live },
      { id: "cameras", label: t.cameras },
      { id: "heatmaps", label: t.heatmaps, sec: "AI INTELLIGENCE" },
      { id: "detection", label: t.detection },
      { id: "risk", label: t.risk },
      { id: "alerts", label: t.alerts, badge: true, sec: "RESPONSE & EDGE" },
      { id: "offline", label: t.offline },
      { id: "lora", label: t.lora },
      { id: "analytics", label: t.analytics, sec: "ARCHIVE & ADMIN" },
      { id: "replay", label: t.replay },
      { id: "settings", label: t.settings },
    ];
    const activeAlerts = (this.state.overview && this.state.overview.kpis && this.state.overview.kpis.active_alerts) || 0;
    const nav = document.getElementById("sidebar-nav");
    let html = "";
    items.forEach(it => {
      if (it.sec) html += `<div class="nav-section-label">${it.sec}</div>`;
      html += `
        <button class="nav-btn ${this.state.tab === it.id ? 'active' : ''}" onclick="window.RakshakApp.switchTab('${it.id}')">
          <span>${it.label}</span>
          ${it.badge && activeAlerts > 0 ? `<span class="nav-badge">${activeAlerts}</span>` : ""}
        </button>
      `;
    });
    nav.innerHTML = html;
  },

  switchTab(tabId) {
    this.state.tab = tabId;
    this.state._lastLiveRenderKey = "";
    this.renderNav();
    this.refreshAll(true);
  },

  setLanguage(lang) {
    this.state.lang = lang;
    this.updateBrandText();
    this.renderNav();
    this.renderCurrentTab(true);
  },

  setRole(role) {
    this.state.role = role;
    this.renderCurrentTab(true);
  },

  async refreshAll(forceRender = false) {
    try {
      const [overview, cams, videos, modeInfo] = await Promise.all([
        this.api("/api/system/overview"),
        this.api("/api/cameras"),
        this.api("/api/videos"),
        this.api("/api/mode"),
      ]);
      this.state.overview = overview;
      this.state.cameraComparison = overview.camera_comparison || null;
      this.state.cameras = cams.cameras || [];
      this.state.videos = videos.videos || [];
      this.state.modeInfo = modeInfo;

      const tab = this.state.tab;
      if (tab === "dashboard" || tab === "twin") {
        this.state.twin = await this.api("/api/twin");
      }
      if (tab === "alerts") {
        const res = await this.api("/api/alerts");
        this.state.alerts = res.alerts || [];
      }
      if (tab === "lora") {
        this.state.lora = await this.api("/api/lora/status");
      }
      if (tab === "analytics") {
        const af = this.state.analyticsFilters || {};
        const qs = new URLSearchParams();
        if (af.camera_id) qs.set("camera_id", af.camera_id);
        if (af.ghat_id) qs.set("ghat_id", af.ghat_id);
        if (af.since_minutes) qs.set("since_minutes", af.since_minutes);
        this.state.analytics = await this.api(`/api/analytics?${qs.toString()}`);
      }
      if (tab === "replay") {
        const res = await this.api("/api/incidents");
        this.state.incidents = res.incidents || [];
      }
      if (tab === "settings") {
        this.state.settings = await this.api("/api/settings");
      }

      this.updateHeaderPills();
      this.renderNav();
      this.renderCurrentTab(forceRender);
    } catch (err) {
      console.error("Refresh error:", err);
      const root = document.getElementById("tab-root");
      if (root && !this.state.overview) {
        const isFile = window.location.protocol === "file:";
        root.innerHTML = `
          <div class="card" style="border-color:var(--warning);max-width:740px;">
            <div class="card-title"><span>Backend Connection Required</span><span class="badge badge-WARNING">DISCONNECTED</span></div>
            <p style="margin-top:0;">${isFile
              ? "You opened <code>frontend/index.html</code> directly as a local file. RAKSHAK AI requires its Python AI backend server to run YOLO detection, ByteTrack, heatmaps, and live camera streams."
              : "Unable to reach the RAKSHAK AI backend API."}</p>
            <p><strong>Run this command in the project folder:</strong></p>
            <pre class="mono" style="background:var(--bg-input);padding:10px;border-radius:7px;border:1px solid var(--border);">python app.py</pre>
            <p class="muted">Then open <a href="http://127.0.0.1:8000" style="color:var(--accent-teal);font-weight:700;">http://127.0.0.1:8000</a> in your browser.</p>
          </div>
        `;
      }
    }
  },

  async pollTick() {
    await this.refreshAll(false);
  },

  updateHeaderPills() {
    const k = this.state.overview && this.state.overview.kpis;
    if (!k) return;
    const modeEl = document.getElementById("hdr-mode-pill");
    const isOff = k.operating_mode === "OFFLINE";
    modeEl.className = `pill ${isOff ? 'offline' : 'online'}`;
    modeEl.innerHTML = `<span class="dot"></span> ${k.operating_mode}`;

    const alEl = document.getElementById("hdr-alert-pill");
    alEl.className = `pill ${k.critical_alerts > 0 ? 'critical' : (k.active_alerts > 0 ? 'warning' : 'normal')}`;
    alEl.innerHTML = `<span class="dot"></span> Alerts: ${k.active_alerts} (${k.critical_alerts} Crit)`;

    const sirenBtn = document.getElementById("hdr-siren-btn");
    if (sirenBtn) {
      if (this.state.sirenMuted) {
        sirenBtn.className = "btn btn-sm";
        sirenBtn.textContent = "🔕 Siren: MUTED";
      } else if (k.siren_active) {
        sirenBtn.className = "btn btn-sm btn-danger";
        sirenBtn.textContent = "🚨 SIREN: ACTIVE";
      } else {
        sirenBtn.className = "btn btn-sm";
        sirenBtn.textContent = "🔔 Siren: ARMED";
      }
    }
    window.RakshakSiren.setExtreme(!!k.siren_active, this.state.sirenMuted);

    const clk = document.getElementById("hdr-clock-pill");
    if (clk && k.server_timestamp) clk.textContent = String(k.server_timestamp).slice(11, 19) + " UTC";

    document.getElementById("hdr-sync-pill").textContent = `Sync: ${String(k.last_sync_time).slice(0, 19)}`;
  },

  renderCurrentTab(forceRender = false) {
    const root = document.getElementById("tab-root");
    const tab = this.state.tab;

    if (tab === "live") {
      if (this.state.liveLayout === "multi4") {
        const slots = (this.state.multiSlots || []).slice(0, 4);
        const stateKey = "multi4:" + slots.map(cid => {
          const c = (this.state.cameras || []).find(x => x.camera_id === cid);
          const st = c ? ((c.runtime && c.runtime.processing_status) || c.status || "IDLE") : "IDLE";
          return `${cid}:${st === "PROCESSING" || st === "PAUSED"}`;
        }).join("|");
        if (!forceRender && this.state._lastLiveRenderKey === stateKey && document.getElementById("multi4-danger-banner")) {
          this.patchMulti4Wall();
          return;
        }
        this.state._lastLiveRenderKey = stateKey;
        window.RakshakTabsPrimary.renderLive(root, this.state);
        return;
      }

      const cam = (this.state.cameras || []).find(c => c.camera_id === this.state.selectedCameraId) || this.state.cameras[0];
      const st = cam ? ((cam.runtime && cam.runtime.processing_status) || cam.status || "IDLE") : "IDLE";
      const isAct = st === "PROCESSING" || st === "PAUSED";
      const renderKey = `single:${cam && cam.camera_id}:${isAct}:${this.state.liveViewMode}:${this.state.showRoiEditor}`;
      if (!forceRender && this.state._lastLiveRenderKey === renderKey && document.getElementById("live-metrics-grid")) {
        this.patchLiveMetrics(cam);
        return;
      }
      this.state._lastLiveRenderKey = renderKey;
      window.RakshakTabsPrimary.renderLive(root, this.state);
      return;
    }

    if (tab === "heatmaps" && !forceRender && document.getElementById("hm-live-img")) {
      const img = document.getElementById("hm-live-img");
      img.src = `/api/cameras/${this.state.selectedCameraId}/heatmap?mode=${this.state.hmMode}&window_sec=${this.state.hmWin}&view_mode=${this.state.hmView}&t=${Date.now()}`;
      return;
    }

    if ((tab === "replay" || tab === "settings") && !forceRender && root.children.length > 0) {
      return; // Avoid interrupting video playback or form edits during background polling
    }

    if (tab === "dashboard") window.RakshakTabsPrimary.renderDashboard(root, this.state);
    else if (tab === "twin") window.RakshakTabsPrimary.renderTwin(root, this.state);
    else if (tab === "cameras") window.RakshakTabsPrimary.renderCameras(root, this.state);
    else if (tab === "heatmaps") window.RakshakTabsPrimary.renderHeatmaps(root, this.state);
    else if (tab === "detection") window.RakshakTabsPrimary.renderEarlyDetection(root, this.state);
    else if (tab === "risk") window.RakshakTabsPrimary.renderRisk(root, this.state);
    else if (tab === "alerts") window.RakshakTabsSecondary.renderAlerts(root, this.state);
    else if (tab === "offline") window.RakshakTabsSecondary.renderOffline(root, this.state);
    else if (tab === "lora") window.RakshakTabsSecondary.renderLora(root, this.state);
    else if (tab === "analytics") window.RakshakTabsSecondary.renderAnalytics(root, this.state);
    else if (tab === "replay") window.RakshakTabsSecondary.renderReplay(root, this.state);
    else if (tab === "settings") window.RakshakTabsSecondary.renderSettings(root, this.state);
  },

  patchLiveMetrics(cam) {
    if (!cam) return;
    const rt = cam.runtime || {};
    const p = rt.people || {};
    const m = rt.movement || {};
    const r = rt.risk || {};
    const q = rt.quality || {};
    const st = rt.processing_status || cam.status || "IDLE";

    const sb = document.getElementById("live-status-badge");
    if (sb) { sb.className = `badge badge-${st}`; sb.textContent = st; }
    const fpsEl = document.getElementById("live-fps-pill");
    if (fpsEl) fpsEl.textContent = `FPS: ${rt.fps ?? 0}`;
    const rb = document.getElementById("live-risk-badge");
    if (rb) { rb.className = `badge badge-${r.risk_level || 'NORMAL'}`; rb.textContent = `${r.risk_level || 'NORMAL'} (${r.risk_score ?? 0})`; }
    const qb = document.getElementById("live-quality-badge");
    if (qb) { qb.className = `badge badge-${q.quality_label || 'GOOD'}`; qb.textContent = q.quality_label || 'GOOD'; }

    const mg = document.getElementById("live-metrics-grid");
    if (mg) {
      mg.innerHTML = `
        <div><div class="kpi-label">People Detected</div><div class="mono" style="font-size:22px;font-weight:700;color:var(--accent-teal)">${p.current_count ?? 0}</div><div class="kpi-sub">Inside ROI: ${p.roi_count ?? 0}</div></div>
        <div><div class="kpi-label">Occupancy & Risk Prob.</div><div class="mono" style="font-size:20px;font-weight:700">${p.occupancy_threshold_pct ?? 0}% • ${r.risk_probability_pct ?? 0}%</div><div class="kpi-sub">Occupancy • Risk Probability</div></div>
        <div><div class="kpi-label">Entering / Leaving</div><div class="mono" style="font-size:17px;font-weight:700">+${p.inflow ?? 0} / -${p.outflow ?? 0}</div><div class="kpi-sub">Net Accum: ${p.net_accumulation ?? 0}</div></div>
        <div><div class="kpi-label">Avg Speed & Dir</div><div class="mono" style="font-size:17px;font-weight:700">${m.avg_speed_px_sec ?? 0} px/s</div><div class="kpi-sub">Angle: ${m.dominant_angle_deg ?? 0}° • Dwell: ${m.avg_dwell_sec ?? 0}s</div></div>
      `;
    }
    const ab = document.getElementById("live-abnormals");
    if (ab) {
      ab.innerHTML = `
        <div>Counter-Flow: <span class="badge badge-${(rt.counterflow||{}).status || 'NORMAL'}">${(rt.counterflow||{}).opposing_pct ?? 0}% (${(rt.counterflow||{}).status || 'NORMAL'})</span></div>
        <div class="mt-10">Sudden Surge: <span class="badge badge-${(rt.surge||{}).status || 'NORMAL'}">${(rt.surge||{}).pct_change ?? 0}% vs base (${(rt.surge||{}).status || 'NORMAL'})</span></div>
        <div class="mt-10">Bottleneck: <span class="badge badge-${(rt.bottleneck||{}).status || 'NORMAL'}">Score ${(rt.bottleneck||{}).bottleneck_score ?? 0} (${(rt.bottleneck||{}).status || 'NORMAL'})</span></div>
        <div class="muted mt-10">${r.explanation || ''}</div>
      `;
    }
    const tb = document.getElementById("live-tracks-body");
    if (tb) {
      const tracks = rt.tracks || [];
      tb.innerHTML = tracks.length
        ? tracks.slice(0, 15).map(t => `<tr><td class="mono">#${t.track_id}</td><td class="mono">${t.speed_px_sec}</td><td class="mono">${t.angle_deg ?? '-'}°</td><td class="mono">${t.dwell_sec}s</td><td class="mono">${t.confidence}</td></tr>`).join("")
        : `<tr><td colspan="5" class="muted">No active tracks</td></tr>`;
    }
    const smap = document.getElementById("live-spatial-map-img");
    if (smap) {
      smap.src = `/api/cameras/${cam.camera_id}/heatmap?mode=${this.state.liveMapMode || 'density'}&window_sec=60&view_mode=spatial_map&t=${Date.now()}`;
    }
  },

  patchMulti4Wall() {
    const comp = this.state.cameraComparison || (this.state.overview && this.state.overview.camera_comparison);
    if (!comp) return;
    const compMap = {};
    (comp.cameras || []).forEach(r => { compMap[r.camera_id] = r; });

    const slots = (this.state.multiSlots || []).slice(0, 4);
    slots.forEach((cid, idx) => {
      const cmp = compMap[cid] || {};
      const rLvl = cmp.risk_level || "NORMAL";
      const rProb = cmp.risk_probability_pct ?? 0;
      const st = cmp.processing_status || "IDLE";
      const badge = document.getElementById(`m4-badge-${idx}`);
      if (badge) {
        badge.className = `badge badge-${cmp.in_danger ? rLvl : st}`;
        badge.textContent = cmp.in_danger ? `DANGER • ${rLvl} (${rProb}%)` : `${st} • ${rProb}%`;
      }
      const meta = document.getElementById(`m4-meta-${idx}`);
      if (meta) {
        meta.innerHTML = `
          <div style="display:grid;grid-template-columns:repeat(4,1fr);gap:6px;margin-bottom:6px;">
            <div><span class="muted">People:</span> <strong class="mono">${cmp.people_count ?? 0}</strong></div>
            <div><span class="muted">In/Out:</span> <strong class="mono">+${cmp.inflow ?? 0}/-${cmp.outflow ?? 0}</strong></div>
            <div><span class="muted">Speed:</span> <strong class="mono">${cmp.avg_speed_px_sec ?? 0}</strong></div>
            <div><span class="muted">Risk Prob:</span> <strong class="mono">${rProb}%</strong></div>
          </div>
          <div class="advice-box ${rLvl}" style="margin-bottom:0;padding:7px 9px;">
            <strong>Interpretation:</strong> ${cmp.interpretation || ''}
          </div>
        `;
      }
    });

    const banner = document.getElementById("multi4-danger-banner");
    const dangerCams = comp.cameras_in_danger || [];
    if (banner) {
      if (dangerCams.length > 0) {
        banner.className = "siren-banner extreme";
        banner.innerHTML = `
          <div>
            <div style="font-weight:800;font-size:14px;">🚨 CAMERA FOOTAGE IN DANGER: ${dangerCams.map(d => `${d.camera_id} (${d.risk_probability_pct}% Risk Prob.)`).join(" | ")}</div>
            <div style="font-size:12.5px;">${comp.comparison_summary}</div>
          </div>
          <div class="btn-row">
            <button class="btn btn-sm" onclick="window.RakshakApp.switchTab('alerts')">Open Alert Centre</button>
            <button class="btn btn-sm btn-warn" onclick="window.RakshakApp.notifyPolice('${dangerCams[0].ghat_id}')">Transfer to Police Desk</button>
          </div>
        `;
      } else {
        banner.className = "advice-box NORMAL mb-12";
        banner.innerHTML = `<strong>✅ SIMULTANEOUS 4-CAMERA MONITORING ACTIVE:</strong> ${comp.comparison_summary || ''}`;
      }
    }

    const sumEl = document.getElementById("multi4-comp-chart-summary");
    if (sumEl) {
      sumEl.className = dangerCams.length > 0 ? "advice-box CRITICAL" : "advice-box NORMAL";
      sumEl.innerHTML = `<strong>${dangerCams.length > 0 ? '🚨 CAMERA FOOTAGE IN DANGER:' : '✅ CROSS-CAMERA STATUS:'}</strong> ${comp.comparison_summary || ''}`;
    }
    const tb = document.getElementById("multi4-comp-chart-tbody");
    if (tb) {
      tb.innerHTML = (comp.cameras || []).map(r => `
        <tr style="${r.in_danger ? 'background:#fef2f2;' : ''}">
          <td class="mono"><strong>${r.camera_id}</strong></td>
          <td>${r.ghat_name}<div class="muted" style="font-size:11px;">${r.zone_name}</div></td>
          <td><span class="badge badge-${r.processing_status}">${r.processing_status}</span></td>
          <td class="mono">${r.people_count} <span class="muted">(+${r.inflow}/-${r.outflow})</span></td>
          <td class="mono"><strong>${r.risk_probability_pct}%</strong> <span class="badge badge-${r.risk_level}">${r.risk_level}</span></td>
          <td>${r.in_danger ? `<span class="badge badge-CRITICAL">IN DANGER</span> <span style="font-size:11.5px;">${r.danger_reason}</span>` : `<span class="muted">${r.danger_reason}</span>`}</td>
          <td style="font-size:12px;">${r.interpretation}</td>
        </tr>
      `).join("");
    }
    window.RakshakTabsPrimary.drawComparisonChart("multi4-comp-chart", comp);
  },

  multi4FrameTick() {
    if (this.state.tab !== "live" || this.state.liveLayout !== "multi4") return;
    const slots = (this.state.multiSlots || []).slice(0, 4);
    const ts = Date.now();
    const mapMode = this.state.liveMapMode || "density";
    slots.forEach((cid, idx) => {
      const cam = (this.state.cameras || []).find(c => c.camera_id === cid);
      const st = cam ? ((cam.runtime && cam.runtime.processing_status) || cam.status || "IDLE") : "IDLE";
      const slotIsMap = this.state.m4SlotMapMode && this.state.m4SlotMapMode[idx];
      if (st === "PROCESSING") {
        const img = document.getElementById(`m4-img-${idx}`);
        if (img) {
          img.src = slotIsMap
            ? `/api/cameras/${cid}/heatmap?mode=${mapMode}&window_sec=60&view_mode=spatial_map&t=${ts}`
            : `/api/cameras/${cid}/frame/annotated?t=${ts}`;
        }
        const mapImg = document.getElementById(`m4-map-${idx}`);
        if (mapImg) mapImg.src = `/api/cameras/${cid}/heatmap?mode=${mapMode}&window_sec=60&view_mode=spatial_map&t=${ts}`;
      }
    });
  },

  // ---- Interactive Actions ----
  setLiveMapMode(mode) {
    this.state.liveMapMode = mode;
    this.state._lastLiveRenderKey = "";
    this.renderCurrentTab(true);
  },

  toggleSlotMapMode(idx) {
    if (!this.state.m4SlotMapMode) this.state.m4SlotMapMode = [false, false, false, false];
    this.state.m4SlotMapMode[idx] = !this.state.m4SlotMapMode[idx];
    this.state._lastLiveRenderKey = "";
    this.renderCurrentTab(true);
  },

  async sendHeatmapToControlCenter(cameraId, mode = "density") {
    try {
      const res = await this.api(`/api/cameras/${cameraId}/send-heatmap`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ mode: mode || this.state.liveMapMode || "density", window_sec: 60.0, role: this.state.role, actor: "control-room" }),
      });
      alert(`Spatial Heatmap Map sent to Control Center (${res.dispatch.dispatch_id} — ${res.dispatch.ghat_name}, Risk Prob: ${res.dispatch.risk_probability_pct}%).`);
      await this.refreshAll(true);
    } catch (e) {
      alert("Send heatmap error: " + e.message);
    }
  },

  async sendAll4HeatmapsToControlCenter() {
    const slots = (this.state.multiSlots || []).slice(0, 4);
    const mode = this.state.liveMapMode || "density";
    const sent = [];
    for (const cid of slots) {
      try {
        const res = await this.api(`/api/cameras/${cid}/send-heatmap`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ mode, window_sec: 60.0, role: this.state.role, actor: "control-room" }),
        });
        sent.push(res.dispatch.camera_id);
      } catch (_) {}
    }
    alert(`Dispatched ${sent.length} Spatial Heatmap Maps to Control Center: ${sent.join(", ")}.`);
    await this.refreshAll(true);
  },

  openMulti4Live() {
    this.state.liveLayout = "multi4";
    this.switchTab("live");
  },

  setLiveLayout(layout) {
    this.state.liveLayout = layout;
    this.state._lastLiveRenderKey = "";
    this.renderCurrentTab(true);
  },

  setMultiSlotCamera(slotIdx, cameraId) {
    this.state.multiSlots[slotIdx] = cameraId;
    this.state._lastLiveRenderKey = "";
    this.renderCurrentTab(true);
  },

  async startSlotCamera(slotIdx, cameraId) {
    const sel = document.getElementById(`m4-vid-${slotIdx}`);
    const uri = sel ? sel.value : "";
    const payload = uri ? { action: "start", source_type: "video_file", source_uri: uri, loop_video: true } : { action: "start", loop_video: true };
    try {
      await this.api(`/api/cameras/${cameraId}/control`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      this.state._lastLiveRenderKey = "";
      await this.refreshAll(true);
    } catch (e) {
      alert(e.message);
    }
  },

  async uploadSlotVideo(slotIdx, cameraId) {
    const inp = document.getElementById(`m4-file-${slotIdx}`);
    if (!inp || !inp.files || !inp.files[0]) { alert("Select an MP4/AVI video file first."); return; }
    const fd = new FormData();
    fd.append("file", inp.files[0]);
    fd.append("auto_start", "true");
    await fetch(`/api/cameras/${cameraId}/upload`, { method: "POST", body: fd });
    this.state._lastLiveRenderKey = "";
    await this.refreshAll(true);
  },

  async startAll4Cameras() {
    const slots = (this.state.multiSlots || []).slice(0, 4);
    const defaults = [
      "videos/sample_normal_crowd.avi",
      "videos/test_counterflow.mp4",
      "videos/test_sudden_surge.mp4",
      "videos/test_bottleneck.mp4",
    ];
    const cameras = slots.map((cid, idx) => {
      const sel = document.getElementById(`m4-vid-${idx}`);
      const chosen = sel && sel.value ? sel.value : defaults[idx % defaults.length];
      return { camera_id: cid, source_type: "video_file", source_uri: chosen, loop_video: true };
    });
    await this.api("/api/cameras/batch-control", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action: "start_all", cameras }),
    });
    this.state._lastLiveRenderKey = "";
    await this.refreshAll(true);
  },

  async stopAllCameras() {
    await this.api("/api/cameras/batch-control", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action: "stop_all" }),
    });
    this.state._lastLiveRenderKey = "";
    await this.refreshAll(true);
  },
  openGhatMonitoring(ghatId) {
    this.state.selectedGhatId = ghatId;
    const cam = (this.state.cameras || []).find(c => c.ghat_id === ghatId);
    if (cam) this.state.selectedCameraId = cam.camera_id;
    this.switchTab("live");
  },

  openTwinForGhat(ghatId) {
    this.state.selectedGhatId = ghatId;
    this.switchTab("twin");
  },

  selectTwinGhat(ghatId) {
    this.state.selectedGhatId = ghatId;
    this.renderCurrentTab(true);
  },

  openLiveCamera(cameraId) {
    this.state.selectedCameraId = cameraId;
    this.switchTab("live");
  },

  selectCamera(cameraId) {
    this.state.selectedCameraId = cameraId;
    this.state._lastLiveRenderKey = "";
    this.renderCurrentTab(true);
  },

  setLiveView(mode) {
    this.state.liveViewMode = mode;
    this.state._lastLiveRenderKey = "";
    this.renderCurrentTab(true);
  },

  toggleRoiEditor() {
    this.state.showRoiEditor = !this.state.showRoiEditor;
    this.state._lastLiveRenderKey = "";
    this.renderCurrentTab(true);
  },

  async saveCameraGeometry(cameraId) {
    const cam = this.state.cameras.find(c => c.camera_id === cameraId);
    if (!cam) return;
    try {
      const roi = JSON.parse(document.getElementById("roi-json-input").value);
      const cline = JSON.parse(document.getElementById("cline-json-input").value);
      await this.api("/api/cameras", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ...cam, roi_polygon: roi, counting_line: cline }),
      });
      this.state.showRoiEditor = false;
      await this.refreshAll(true);
    } catch (e) {
      alert("Invalid geometry JSON: " + e.message);
    }
  },

  async updateCamThreshold(cameraId, val) {
    const cam = this.state.cameras.find(c => c.camera_id === cameraId);
    if (!cam) return;
    await this.api("/api/cameras", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ...cam, conf_threshold: Number(val) }),
    });
    await this.refreshAll(true);
  },

  async controlCamera(cameraId, action) {
    try {
      const payload = { action };
      if (action === "start") {
        payload.source_type = document.getElementById("live-src-type").value;
        payload.source_uri = document.getElementById("live-src-uri").value.trim() || (payload.source_type === "webcam" ? "0" : "");
        payload.loop_video = true;
      }
      await this.api(`/api/cameras/${cameraId}/control`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      this.state._lastLiveRenderKey = "";
      await this.refreshAll(true);
    } catch (e) {
      alert(e.message);
    }
  },

  async uploadAndStart(cameraId) {
    const inp = document.getElementById("live-upload-input");
    if (!inp || !inp.files || !inp.files[0]) {
      alert("Choose an MP4 or AVI file first.");
      return;
    }
    const fd = new FormData();
    fd.append("file", inp.files[0]);
    fd.append("auto_start", "true");
    try {
      await fetch(`/api/cameras/${cameraId}/upload`, { method: "POST", body: fd });
      this.state._lastLiveRenderKey = "";
      await this.refreshAll(true);
    } catch (e) {
      alert("Upload failed: " + e.message);
    }
  },

  async saveNewCamera() {
    const cid = document.getElementById("cm-id").value.trim();
    const name = document.getElementById("cm-name").value.trim();
    if (!cid || !name) { alert("Camera ID and Name are required."); return; }
    await this.api("/api/cameras", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        camera_id: cid,
        name,
        ghat_id: document.getElementById("cm-ghat").value,
        zone_name: document.getElementById("cm-zone").value.trim() || "Monitored Zone",
        location_desc: document.getElementById("cm-loc").value.trim(),
        source_type: document.getElementById("cm-stype").value,
        source_uri: document.getElementById("cm-suri").value.trim(),
        enabled: true,
      }),
    });
    await this.refreshAll(true);
  },

  async toggleCameraEnabled(cameraId, enabled) {
    const cam = this.state.cameras.find(c => c.camera_id === cameraId);
    if (!cam) return;
    await this.api("/api/cameras", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ...cam, enabled }),
    });
    await this.refreshAll(true);
  },

  async deleteCamera(cameraId) {
    if (!confirm(`Delete camera ${cameraId}?`)) return;
    await this.api(`/api/cameras/${cameraId}`, { method: "DELETE" });
    await this.refreshAll(true);
  },

  setHmOpt(key, val) {
    this.state[key] = val;
    this.renderCurrentTab(true);
  },

  async setRiskWindow(cameraId, sec) {
    await this.api(`/api/cameras/${cameraId}/control`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action: "resume", risk_window_sec: sec }),
    }).catch(() => {});
    await this.refreshAll(true);
  },

  setAlertFilter(key, val) {
    this.state.alertFilters[key] = val;
    this.renderCurrentTab(true);
  },

  async alertAction(alertId, status) {
    const notesEl = document.getElementById(`note-${alertId}`);
    const operator_notes = notesEl ? notesEl.value : "";
    await this.api(`/api/alerts/${alertId}/action`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ status, operator_notes, role: this.state.role, actor: "control-room" }),
    });
    await this.refreshAll(true);
  },

  async toggleOfflineMode(offline) {
    await this.api("/api/mode", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ offline, role: this.state.role, actor: "control-room" }),
    });
    await this.refreshAll(true);
  },

  async syncNow() {
    await this.api("/api/sync", { method: "POST" });
    await this.refreshAll(true);
  },

  async loraSim(action, targetId, value = null) {
    await this.api("/api/lora/simulate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action, target_id: targetId, value }),
    });
    await this.refreshAll(true);
  },

  setAnalyticsFilter(key, val) {
    this.state.analyticsFilters[key] = val;
    this.refreshAll(true);
  },

  selectIncident(incId) {
    this.state.selectedIncidentId = incId;
    this.renderCurrentTab(true);
  },

  async saveSettings() {
    await this.api("/api/settings", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        role: this.state.role,
        thresholds: {
          detection_confidence: Number(document.getElementById("set-conf").value),
          counterflow_pct_warning: Number(document.getElementById("set-cf-warn").value),
          surge_speed_multiplier_warning: Number(document.getElementById("set-surge-mult").value),
          bottleneck_min_people: Number(document.getElementById("set-bn-min").value),
          sensor_timeout_sec: Number(document.getElementById("set-sen-to").value),
        },
        system: {
          escalation_timeout_sec: Number(document.getElementById("set-esc-to").value),
          retention_days: Number(document.getElementById("set-ret-days").value),
          max_storage_mb: Number(document.getElementById("set-max-mb").value),
        },
      }),
    });
    alert("Settings saved.");
    await this.refreshAll(true);
  },

  async saveGhatThresh(ghatId) {
    await this.api("/api/settings", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        role: this.state.role,
        ghat_threshold: {
          ghat_id: ghatId,
          estimated_capacity: Number(document.getElementById(`gcap-${ghatId}`).value),
          operational_threshold: Number(document.getElementById(`gthr-${ghatId}`).value),
        },
      }),
    });
    await this.refreshAll(true);
  },

  async createBackup() {
    await this.api("/api/backup", { method: "POST" });
    await this.refreshAll(true);
  },

  async restoreBackup(filename) {
    if (!confirm(`Restore database from ${filename}?`)) return;
    await this.api(`/api/restore?filename=${encodeURIComponent(filename)}`, { method: "POST" });
    await this.refreshAll(true);
  },

  toggleSirenMute() {
    window.RakshakSiren.unlock();
    this.state.sirenMuted = !this.state.sirenMuted;
    this.updateHeaderPills();
    this.renderCurrentTab(true);
  },

  testSiren() {
    window.RakshakSiren.playPulse(2);
  },

  async notifyPolice(ghatId) {
    try {
      const res = await this.api(`/api/ghats/${encodeURIComponent(ghatId)}/notify-police`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ role: this.state.role, actor: "control-room" }),
      });
      alert(`Police Crowd Management Desk notified for ${res.ghat.name} (${res.ghat.crowd_count} people, ${res.ghat.occupancy_pct}% occupancy, ${res.ghat.risk_probability_pct}% risk probability) at ${res.timestamp}.`);
      await this.refreshAll(true);
    } catch (e) {
      alert("Police transfer error: " + e.message);
    }
  }
};

window.addEventListener("DOMContentLoaded", () => window.RakshakApp.init());
