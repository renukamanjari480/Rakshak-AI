// Tabs 1 to 7: Command Dashboard, AI Twin, Live Monitoring, Camera Management, Crowd Heatmaps, Early Detection, Risk Prediction

window.RakshakTabsPrimary = {
  renderDashboard(root, ctx) {
    const d = ctx.overview;
    if (!d) return;
    const k = d.kpis;
    const lang = ctx.lang;

    const ghatCards = d.ghats.map(g => {
      const gName = lang === "te" ? `${g.name_te} (${g.name})` : g.name;
      const latest = g.latest_alert
        ? `<span class="badge badge-${g.latest_alert.risk_level}">${g.latest_alert.detection_type}</span> <span class="muted mono">${g.latest_alert.timestamp.slice(11, 19)}</span>`
        : `<span class="muted">No active alerts</span>`;
      const adviceSteps = (g.what_to_do || []).map(step => `<li>${step}</li>`).join("");
      return `
        <div class="card">
          <div class="card-title">
            <span>${gName}</span>
            <span class="badge badge-${g.risk_level}">${g.risk_level} • ${g.risk_probability_pct ?? 0}% PROB</span>
          </div>
          <div style="display:grid;grid-template-columns:repeat(4,1fr);gap:8px;margin-bottom:10px;">
            <div><div class="kpi-label">People in Ghat</div><div class="mono" style="font-size:18px;font-weight:800;color:#0b3b6e">${g.crowd_count}</div><div class="kpi-sub">Cap: ${g.estimated_capacity} (Thr: ${g.operational_threshold})</div></div>
            <div><div class="kpi-label">Entering / Leaving</div><div class="mono" style="font-size:16px;font-weight:700"><span style="color:var(--normal)">+${g.inflow ?? 0}</span> / <span style="color:var(--accent-blue)">-${g.outflow ?? 0}</span></div><div class="kpi-sub">Net: ${(g.net_accumulation ?? 0) >= 0 ? '+' : ''}${g.net_accumulation ?? 0}</div></div>
            <div><div class="kpi-label">Occupancy %</div><div class="mono" style="font-size:18px;font-weight:700">${g.occupancy_pct}%</div><div class="kpi-sub">${g.camera_count} Cam (${g.connectivity_status})</div></div>
            <div><div class="kpi-label">Risk Probability</div><div class="mono" style="font-size:18px;font-weight:800;color:${g.risk_level === 'CRITICAL' ? 'var(--critical)' : (g.risk_level === 'WARNING' ? 'var(--warning)' : 'var(--normal)')}">${g.risk_probability_pct ?? 0}%</div><div class="kpi-sub mono">${(g.last_updated || '').slice(11, 19) || 'Live'}</div></div>
          </div>
          <div class="progress-bar mb-12"><div class="progress-fill" style="width:${Math.min(g.occupancy_pct, 100)}%;background:${g.risk_level === 'CRITICAL' ? 'var(--critical)' : (g.risk_level === 'WARNING' ? 'var(--warning)' : 'var(--normal)')}"></div></div>

          <div class="advice-box ${g.risk_level}">
            <div style="font-weight:700;margin-bottom:4px;">${g.stop_entry_recommended ? '🛑 ' : (g.prior_police_notice ? '⚠️ ' : '✅ ')}${g.advice_headline || 'NORMAL FLOW'}</div>
            <ul style="margin:0;padding-left:18px;">${adviceSteps}</ul>
          </div>

          <div style="display:flex;justify-content:space-between;align-items:center;font-size:12px;margin-bottom:10px;">
            <span><strong>Latest Alert:</strong> ${latest}</span>
            <span class="mono muted">Updated: ${(g.last_updated || '').slice(0, 19).replace('T', ' ')}</span>
          </div>
          <div class="btn-row">
            <button class="btn btn-primary btn-sm" onclick="window.RakshakApp.openGhatMonitoring('${g.ghat_id}')">Open Ghat Monitoring →</button>
            <button class="btn btn-sm" onclick="window.RakshakApp.openTwinForGhat('${g.ghat_id}')">Inspect in AI Twin</button>
            <button class="btn btn-sm ${g.stop_entry_recommended ? 'btn-danger' : 'btn-warn'}" onclick="window.RakshakApp.notifyPolice('${g.ghat_id}')">🚔 Notify & Transfer to Police Desk</button>
          </div>
        </div>
      `;
    }).join("");

    const extremeGhats = d.ghats.filter(g => g.siren_recommended);
    const priorGhats = d.ghats.filter(g => g.prior_police_notice && !g.siren_recommended);
    let sirenBannerHtml = "";
    if (k.siren_active || extremeGhats.length > 0) {
      const names = extremeGhats.map(g => `${g.name} (${g.occupancy_pct}% occ, ${g.risk_probability_pct}% risk)`).join(" • ") || "Critical Alert Active";
      sirenBannerHtml = `
        <div class="siren-banner extreme">
          <div>
            <div style="font-weight:800;font-size:14px;">🚨 EXTREME CONDITION SIREN — STOP INCOMING CROWD & TRANSFER TO POLICE CROWD MANAGEMENT</div>
            <div style="font-size:12.5px;opacity:0.95;">${names} &nbsp;|&nbsp; Timestamp: <span class="mono">${(k.server_timestamp || '').slice(0, 19).replace('T', ' ')}</span></div>
          </div>
          <div class="btn-row">
            <button class="btn btn-sm" onclick="window.RakshakApp.toggleSirenMute()">${ctx.sirenMuted ? 'Unmute Siren' : 'Silence Siren'}</button>
            ${extremeGhats[0] ? `<button class="btn btn-sm btn-warn" onclick="window.RakshakApp.notifyPolice('${extremeGhats[0].ghat_id}')">Confirm Police Dispatch Transfer</button>` : ''}
          </div>
        </div>
      `;
    } else if (priorGhats.length > 0) {
      const names = priorGhats.map(g => `${g.name} (${g.occupancy_pct}% occ, ${g.risk_probability_pct}% prob)`).join(" • ");
      sirenBannerHtml = `
        <div class="siren-banner prior">
          <div>
            <div style="font-weight:700;">⚠️ PRIOR NOTIFICATION — POLICE & CROWD MANAGEMENT STANDBY ADVISED</div>
            <div style="font-size:12.5px;">Rising crowd indicators at: ${names}. Notify Police Desk prior to extreme congestion.</div>
          </div>
          <div class="btn-row">
            <button class="btn btn-sm btn-warn" onclick="window.RakshakApp.notifyPolice('${priorGhats[0].ghat_id}')">Send Prior Notice to Police Desk</button>
          </div>
        </div>
      `;
    }

    const advisoriesHtml = (d.diversion_advisories || []).length
      ? d.diversion_advisories.map(adv => `
          <div class="alert-item ${adv.risk_level}">
            <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:4px;">
              <strong>${adv.pathway_name}</strong>
              <span class="badge badge-${adv.risk_level}">${adv.risk_level}</span>
            </div>
            <div style="font-size:12.5px;color:#cbd5e1;margin-bottom:6px;">${adv.advisory_text}</div>
            ${adv.recommended_alternatives.map(al => `<span class="pill normal" style="margin-right:6px;">Alt: ${al.name} (${al.estimated_occupancy_pct}%)</span>`).join("")}
          </div>
        `).join("")
      : `<div class="muted" style="font-size:13px;">All monitored pathways are flowing normally. No diversion advisories triggered.</div>`;

    root.innerHTML = `
      ${sirenBannerHtml}
      <div class="demo-banner">
        <span><strong>DEMONSTRATION PROFILE NOTICE:</strong> ${d.demo_disclaimer}</span>
        <span class="badge badge-INFO">CPU/GPU: ${k.detector_device}</span>
      </div>
      <div class="page-header">
        <div>
          <h2 class="page-title">${window.RAKSHAK_I18N[lang].nav.dashboard}</h2>
          <p class="page-desc">Real-time multi-ghat operational overview — Godavari Pushkaralu 2027 Control Room</p>
        </div>
        <div class="btn-row">
          <button class="btn btn-teal" onclick="window.RakshakApp.switchTab('live')">Go to Live Video Processing</button>
        </div>
      </div>

      <div class="kpi-grid">
        <div class="kpi-card"><div class="kpi-label">Registered Ghats</div><div class="kpi-val">${k.total_ghats}</div><div class="kpi-sub">Configurable Demo Profiles</div></div>
        <div class="kpi-card"><div class="kpi-label">Registered Cameras</div><div class="kpi-val">${k.total_cameras}</div><div class="kpi-sub">${k.active_cameras} Active • ${k.offline_cameras} Offline</div></div>
        <div class="kpi-card"><div class="kpi-label">People Detected (Total)</div><div class="kpi-val" style="color:var(--accent-teal)">${k.total_people_detected}</div><div class="kpi-sub">Per-camera sum (no double-count)</div></div>
        <div class="kpi-card"><div class="kpi-label">Zone Safety Status</div><div class="kpi-val"><span style="color:var(--normal)">${k.normal_zones}</span> / <span style="color:var(--warning)">${k.warning_zones}</span> / <span style="color:var(--critical)">${k.critical_zones}</span></div><div class="kpi-sub">Normal / Warning / Critical</div></div>
        <div class="kpi-card"><div class="kpi-label">Active Alerts</div><div class="kpi-val" style="color:${k.critical_alerts > 0 ? 'var(--critical)' : 'var(--text-primary)'}">${k.active_alerts}</div><div class="kpi-sub">${k.critical_alerts} Critical unacknowledged</div></div>
        <div class="kpi-card"><div class="kpi-label">LoRa Gateways & Sensors</div><div class="kpi-val">${k.connected_gateways}/${k.total_gateways} • ${k.connected_sensors}/${k.total_sensors}</div><div class="kpi-sub">Gateways • Sensors Online</div></div>
        <div class="kpi-card"><div class="kpi-label">Operating Mode</div><div class="kpi-val" style="font-size:18px;color:${k.operating_mode === 'ONLINE' ? 'var(--normal)' : 'var(--warning)'}">${k.operating_mode}</div><div class="kpi-sub">Sync: ${String(k.last_sync_time).slice(0, 19)}</div></div>
      </div>

      <h3 class="card-title" style="margin-top:6px;">Ghat-Wise Safety Overview (Configurable Demo Locations)</h3>
      <div class="grid-2 mb-16">${ghatCards}</div>

      ${this.renderCameraComparisonCard(d.camera_comparison, "dash-cam-comp-chart")}

      <div class="grid-asymmetric mb-16">
        <div class="card">
          <div class="card-title"><span>Monitored Corridor Schematic</span><button class="btn btn-sm" onclick="window.RakshakApp.switchTab('twin')">Open Full AI Twin →</button></div>
          <div id="dash-twin-mini"></div>
        </div>
        <div class="card">
          <div class="card-title"><span>Safe Route & Diversion Support</span><span class="badge badge-INFO">Human Approval Required</span></div>
          ${advisoriesHtml}
        </div>
      </div>

      ${this.renderDispatchedHeatmapsCard(d.dispatched_heatmaps)}
    `;

    if (ctx.twin) {
      window.RakshakTwin.renderSvg(document.getElementById("dash-twin-mini"), ctx.twin, ctx.selectedGhatId, (gid) => {
        window.RakshakApp.openTwinForGhat(gid);
      });
    }
    this.drawComparisonChart("dash-cam-comp-chart", d.camera_comparison);
  },

  renderDispatchedHeatmapsCard(dispatches) {
    const list = dispatches || [];
    return `
      <div class="card">
        <div class="card-title">
          <span>Control Center — Received Spatial Heatmap Maps (${list.length})</span>
          <span class="badge badge-INFO">Sent from Live Monitoring</span>
        </div>
        ${list.length === 0
          ? `<div class="muted" style="font-size:12.5px;">No spatial heatmap maps dispatched yet. Open <strong>Live Monitoring</strong> and click <strong>📡 Send Map to Control Center</strong> to transmit a standalone spatial crowd map here.</div>`
          : `<div class="grid-3">
              ${list.slice(0, 6).map(dp => `
                <div style="border:1px solid var(--border);border-radius:8px;padding:10px;background:var(--bg-card-alt);">
                  <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;">
                    <strong class="mono">${dp.camera_id} (${dp.heatmap_mode.toUpperCase()})</strong>
                    <span class="badge badge-${dp.risk_level}">${dp.risk_level} • ${dp.risk_probability_pct}%</span>
                  </div>
                  <img src="/${dp.heatmap_path}" alt="Spatial Heatmap Map" style="width:100%;height:150px;object-fit:cover;border-radius:6px;border:1px solid var(--border-dark);background:#060e1c;">
                  <div style="font-size:11.5px;margin-top:6px;">
                    <strong>${dp.ghat_name}</strong> • People: <strong class="mono">${dp.people_count}</strong> (+${dp.inflow}/-${dp.outflow})
                    <div class="muted mono">${(dp.timestamp || '').slice(0, 19).replace('T', ' ')}</div>
                    <div style="margin-top:4px;">${dp.interpretation || ''}</div>
                  </div>
                </div>
              `).join("")}
            </div>`
        }
      </div>
    `;
  },

  renderCameraComparisonCard(comp, chartId) {
    if (!comp) return "";
    const rows = comp.cameras || [];
    const dangerCams = comp.cameras_in_danger || [];
    const bannerClass = dangerCams.length > 0 ? "advice-box CRITICAL" : "advice-box NORMAL";
    return `
      <div class="card mb-16">
        <div class="card-title">
          <span>Cross-Camera Danger Detection, Data Interpretation & Risk Probability Comparison</span>
          <button class="btn btn-sm btn-teal" onclick="window.RakshakApp.openMulti4Live()">Open 4-Camera Live Wall →</button>
        </div>
        <div class="${bannerClass}" id="${chartId}-summary">
          <strong>${dangerCams.length > 0 ? '🚨 CAMERA FOOTAGE IN DANGER:' : '✅ CROSS-CAMERA STATUS:'}</strong> ${comp.comparison_summary || ''}
        </div>
        <div class="grid-asymmetric">
          <div class="table-wrap">
            <table class="data-table">
              <thead><tr><th>Camera</th><th>Ghat / Zone</th><th>Status</th><th>People (In/Out)</th><th>Risk Prob.</th><th>Danger / Hazard</th><th>Data Interpretation</th></tr></thead>
              <tbody id="${chartId}-tbody">
                ${rows.map(r => `
                  <tr style="${r.in_danger ? 'background:#fef2f2;' : ''}">
                    <td class="mono"><strong>${r.camera_id}</strong></td>
                    <td>${r.ghat_name}<div class="muted" style="font-size:11px;">${r.zone_name}</div></td>
                    <td><span class="badge badge-${r.processing_status}">${r.processing_status}</span></td>
                    <td class="mono">${r.people_count} <span class="muted">(+${r.inflow}/-${r.outflow})</span></td>
                    <td class="mono"><strong>${r.risk_probability_pct}%</strong> <span class="badge badge-${r.risk_level}">${r.risk_level}</span></td>
                    <td>${r.in_danger ? `<span class="badge badge-CRITICAL">IN DANGER</span> <span style="font-size:11.5px;">${r.danger_reason}</span>` : `<span class="muted">${r.danger_reason}</span>`}</td>
                    <td style="font-size:12px;">${r.interpretation}</td>
                  </tr>
                `).join("")}
              </tbody>
            </table>
          </div>
          <div>
            <label class="field-label">Risk Probability % Across Cameras</label>
            <canvas id="${chartId}"></canvas>
          </div>
        </div>
      </div>
    `;
  },

  drawComparisonChart(chartId, comp) {
    if (!comp || !window.RakshakCharts) return;
    const canvas = document.getElementById(chartId);
    if (!canvas) return;
    const rows = comp.cameras || [];
    window.RakshakCharts.drawBarChart(
      canvas,
      rows.map(r => ({
        label: r.camera_id,
        value: r.risk_probability_pct,
        color: r.risk_level === "CRITICAL" ? "#dc2626" : (r.risk_level === "WARNING" ? "#d97706" : "#0284c7"),
      })),
      "No camera data yet"
    );
  },

  renderTwin(root, ctx) {
    const twin = ctx.twin;
    if (!twin) return;
    const selGhat = (twin.ghats || []).find(g => g.ghat_id === ctx.selectedGhatId) || twin.ghats[0];
    const gCams = (twin.cameras || []).filter(c => c.ghat_id === selGhat.ghat_id);
    const gSensors = (twin.sensors || []).filter(s => s.ghat_id === selGhat.ghat_id);
    const gAlerts = (twin.recent_alerts || []).filter(a => a.ghat_id === selGhat.ghat_id && a.status !== "RESOLVED");

    root.innerHTML = `
      <div class="page-header">
        <div>
          <h2 class="page-title">Interactive AI Twin — Godavari Pushkaralu 2027</h2>
          <p class="page-desc">Live spatial representation driven by YOLO+ByteTrack detections, pathway congestion, and LoRa sensor telemetry.</p>
        </div>
        <div class="btn-row">
          ${twin.ghats.map(g => `<button class="btn btn-sm ${g.ghat_id === selGhat.ghat_id ? 'btn-primary' : ''}" onclick="window.RakshakApp.selectTwinGhat('${g.ghat_id}')">${g.name}</button>`).join("")}
        </div>
      </div>

      <div class="grid-asymmetric">
        <div class="card">
          <div class="card-title"><span>Godavari Riverfront Spatial Twin</span><span class="muted" style="font-size:11px;">Click any ghat or camera node</span></div>
          <div id="twin-main-canvas"></div>
          <div style="display:flex;gap:14px;flex-wrap:wrap;margin-top:10px;font-size:11.5px;color:var(--text-secondary);">
            <span>● Circle: Zone Density</span>
            <span>● Blue Dot + Arrow: Camera & Dominant Crowd Direction</span>
            <span>◆ Diamond: LoRa Gateway</span>
            <span>■ Square: Sensor Node</span>
          </div>
        </div>

        <div class="card">
          <div class="card-title"><span>Selected Ghat Inspector</span><span class="badge badge-${selGhat.risk_level}">${selGhat.risk_level}</span></div>
          <h3 style="margin:0 0 8px;">${selGhat.name}</h3>
          <div class="grid-2 mb-12">
            <div><div class="kpi-label">Crowd Count</div><div class="mono" style="font-size:20px;font-weight:700">${selGhat.crowd_count}</div></div>
            <div><div class="kpi-label">Density / Occupancy</div><div class="mono" style="font-size:20px;font-weight:700">${selGhat.occupancy_pct}%</div></div>
          </div>

          <div class="card-title" style="margin-top:10px;">Camera Feeds in Ghat (${gCams.length})</div>
          ${gCams.map(c => `
            <div style="padding:8px;background:var(--bg-card-alt);border-radius:7px;margin-bottom:8px;border:1px solid var(--border);">
              <div style="display:flex;justify-content:space-between;align-items:center;">
                <strong>${c.camera_id} — ${c.zone_name}</strong>
                <span class="badge badge-${c.processing_status}">${c.processing_status}</span>
              </div>
              <div class="muted" style="font-size:12px;margin:4px 0;">Count: ${c.people_count} • Speed: ${c.avg_speed_px_sec} px/s • Dir: ${c.dominant_angle_deg}°</div>
              ${c.processing_status === 'PROCESSING' ? `<img src="/api/cameras/${c.camera_id}/frame/annotated?t=${Date.now()}" class="thumb-img" style="width:100%;height:110px;">` : ''}
              <div class="btn-row mt-10"><button class="btn btn-sm btn-primary" onclick="window.RakshakApp.openLiveCamera('${c.camera_id}')">Open in Live Monitoring</button></div>
            </div>
          `).join("")}

          <div class="card-title" style="margin-top:12px;">Sensors (${gSensors.length})</div>
          ${gSensors.map(s => `
            <div style="display:flex;justify-content:space-between;font-size:12px;padding:4px 0;border-bottom:1px solid rgba(30,55,96,0.4);">
              <span>${s.sensor_id} ${s.is_simulated ? '<span class="muted">(SIM)</span>' : ''}</span>
              <span class="mono">${s.last_reading ?? '-'} ${s.unit} <span class="badge badge-${s.health}">${s.health}</span></span>
            </div>
          `).join("")}

          <div class="card-title" style="margin-top:12px;">Active Alerts (${gAlerts.length})</div>
          ${gAlerts.length ? gAlerts.slice(0, 4).map(a => `<div style="font-size:12px;margin-bottom:4px;"><span class="badge badge-${a.risk_level}">${a.detection_type}</span> ${a.affected_region}</div>`).join("") : `<div class="muted" style="font-size:12px;">None</div>`}
        </div>
      </div>
    `;

    window.RakshakTwin.renderSvg(document.getElementById("twin-main-canvas"), twin, selGhat.ghat_id, (gid) => {
      window.RakshakApp.selectTwinGhat(gid);
    });
  },

  renderLive(root, ctx) {
    if (ctx.liveLayout === "multi4") {
      this.renderLiveMulti4(root, ctx);
      return;
    }
    const cams = ctx.cameras || [];
    const videos = ctx.videos || [];
    const selId = ctx.selectedCameraId || (cams[0] && cams[0].camera_id);
    const cam = cams.find(c => c.camera_id === selId) || cams[0];
    if (!cam) return;
    const rt = cam.runtime || {};
    const people = rt.people || {};
    const mov = rt.movement || {};
    const risk = rt.risk || {};
    const quality = rt.quality || {};
    const tracks = rt.tracks || [];
    const status = rt.processing_status || cam.status || "IDLE";
    const isActive = status === "PROCESSING" || status === "PAUSED";
    const viewMode = ctx.liveViewMode || "annotated";

    root.innerHTML = `
      <div class="page-header">
        <div>
          <h2 class="page-title">Live Monitoring & Real-Time AI Video Processing</h2>
          <p class="page-desc">YOLO person detection + ByteTrack tracking + Movement vectors + Risk assessment</p>
        </div>
        <div class="btn-row">
          <button class="btn btn-sm btn-primary" onclick="window.RakshakApp.setLiveLayout('single')">Single Camera</button>
          <button class="btn btn-sm btn-teal" onclick="window.RakshakApp.setLiveLayout('multi4')">⊞ 4 Simultaneous Cameras & Comparison</button>
          <span class="badge badge-${status}" id="live-status-badge">${status}</span>
          <span class="pill" id="live-fps-pill">FPS: ${rt.fps ?? 0}</span>
          <span class="pill">Engine: ${rt.detector_device || 'CPU'}</span>
        </div>
      </div>

      <div class="card mb-16">
        <div style="display:grid;grid-template-columns:repeat(auto-fit, minmax(185px, 1fr));gap:12px;align-items:end;">
          <div>
            <label class="field-label">Select Camera</label>
            <select id="live-cam-select" onchange="window.RakshakApp.selectCamera(this.value)">
              ${cams.map(c => `<option value="${c.camera_id}" ${c.camera_id === cam.camera_id ? 'selected' : ''}>${c.camera_id} — ${c.name}</option>`).join("")}
            </select>
          </div>
          <div>
            <label class="field-label">Assigned Ghat & Region</label>
            <input type="text" value="${cam.ghat_id} / ${cam.zone_name}" readonly>
          </div>
          <div>
            <label class="field-label">Video Source Type</label>
            <select id="live-src-type">
              <option value="video_file" ${cam.source_type === 'video_file' ? 'selected' : ''}>Sample / Uploaded Video</option>
              <option value="webcam" ${cam.source_type === 'webcam' ? 'selected' : ''}>Laptop Webcam (Index 0)</option>
              <option value="rtsp" ${cam.source_type === 'rtsp' ? 'selected' : ''}>RTSP Live Stream</option>
            </select>
          </div>
          <div>
            <label class="field-label">Select Video / Stream URI</label>
            <select id="live-video-pick" onchange="document.getElementById('live-src-uri').value=this.value">
              <option value="">-- Choose video in videos/ --</option>
              ${videos.map(v => `<option value="${v.uri}" ${cam.source_uri === v.uri ? 'selected' : ''}>${v.filename} (${v.size_mb} MB)</option>`).join("")}
            </select>
            <input type="text" id="live-src-uri" value="${cam.source_uri || ''}" placeholder="videos/demo.mp4 or 0 or rtsp://..." style="margin-top:4px;">
          </div>
          <div>
            <label class="field-label">Upload MP4 / AVI Video</label>
            <div style="display:flex;gap:6px;">
              <input type="file" id="live-upload-input" accept=".mp4,.avi,.mov,.mkv,.webm" style="font-size:11.5px;">
              <button class="btn btn-teal btn-sm" onclick="window.RakshakApp.uploadAndStart('${cam.camera_id}')">Upload</button>
            </div>
          </div>
          <div>
            <label class="field-label">Detection Confidence (${cam.conf_threshold})</label>
            <input type="range" min="0.15" max="0.80" step="0.05" value="${cam.conf_threshold}" onchange="window.RakshakApp.updateCamThreshold('${cam.camera_id}', this.value)">
          </div>
        </div>

        <div class="btn-row mt-10" style="justify-content:space-between;">
          <div class="btn-row">
            <button class="btn btn-primary" onclick="window.RakshakApp.controlCamera('${cam.camera_id}', 'start')">▶ Start Processing</button>
            <button class="btn btn-warn" onclick="window.RakshakApp.controlCamera('${cam.camera_id}', 'pause')" ${status !== 'PROCESSING' ? 'disabled' : ''}>⏸ Pause</button>
            <button class="btn btn-success" onclick="window.RakshakApp.controlCamera('${cam.camera_id}', 'resume')" ${status !== 'PAUSED' ? 'disabled' : ''}>⏯ Resume</button>
            <button class="btn btn-danger" onclick="window.RakshakApp.controlCamera('${cam.camera_id}', 'stop')" ${!isActive ? 'disabled' : ''}>⏹ Stop</button>
            <button class="btn" onclick="window.RakshakApp.toggleRoiEditor()">✎ Edit ROI & Counting Line</button>
          </div>
          <div class="btn-row">
            <button class="btn btn-sm ${viewMode === 'annotated' ? 'btn-primary' : ''}" onclick="window.RakshakApp.setLiveView('annotated')">AI Processed</button>
            <button class="btn btn-sm ${viewMode === 'raw' ? 'btn-primary' : ''}" onclick="window.RakshakApp.setLiveView('raw')">Original</button>
            <button class="btn btn-sm ${viewMode === 'both' ? 'btn-primary' : ''}" onclick="window.RakshakApp.setLiveView('both')">Side-by-Side</button>
          </div>
        </div>
      </div>

      ${ctx.showRoiEditor ? `
        <div class="card mb-16">
          <div class="card-title"><span>ROI Polygon & Counting Line Configuration (Normalized 0..1)</span><button class="btn btn-sm" onclick="window.RakshakApp.toggleRoiEditor()">Close</button></div>
          <div class="grid-3">
            <div><label class="field-label">ROI Polygon JSON</label><input type="text" id="roi-json-input" value='${JSON.stringify(cam.roi_polygon)}'></div>
            <div><label class="field-label">Counting Line JSON</label><input type="text" id="cline-json-input" value='${JSON.stringify(cam.counting_line)}'></div>
            <div style="display:flex;align-items:end;"><button class="btn btn-teal" onclick="window.RakshakApp.saveCameraGeometry('${cam.camera_id}')">Save Geometry</button></div>
          </div>
        </div>
      ` : ''}

      <div class="grid-asymmetric">
        <div class="card">
          <div class="card-title">
            <span>${cam.camera_id} — ${viewMode === 'both' ? 'Original vs AI Processed Feed' : (viewMode === 'raw' ? 'Original Video Feed' : 'AI Processed Feed (YOLO + ByteTrack)')}</span>
            <span class="badge badge-${risk.risk_level || 'NORMAL'}" id="live-risk-badge">${risk.risk_level || 'NORMAL'} (${risk.risk_score ?? 0})</span>
          </div>
          ${isActive ? (
            viewMode === "both" ? `
              <div class="grid-2">
                <div class="video-frame-box"><img id="live-img-raw" src="/api/cameras/${cam.camera_id}/stream/raw" alt="Original feed"></div>
                <div class="video-frame-box"><img id="live-img-ann" src="/api/cameras/${cam.camera_id}/stream/annotated" alt="AI processed feed"></div>
              </div>
            ` : `
              <div class="video-frame-box">
                <img id="live-img-main" src="/api/cameras/${cam.camera_id}/stream/${viewMode === 'raw' ? 'raw' : 'annotated'}" alt="Live video feed">
              </div>
            `
          ) : `
            <div class="video-frame-box">
              <div class="video-placeholder">
                <p style="font-size:15px;color:var(--text-primary);margin-bottom:6px;">Camera is currently IDLE (No static fake feed shown)</p>
                <p>Select a sample video from <code>videos/</code>, upload an MP4/AVI file, or choose Webcam / RTSP above and click <strong>Start Processing</strong>.</p>
                ${rt.error ? `<p style="color:var(--critical);margin-top:8px;">Error: ${rt.error}</p>` : ''}
              </div>
            </div>
          `}
        </div>

        <div class="card">
          <div class="card-title"><span>Real-Time Camera Telemetry</span><span class="badge badge-${quality.quality_label || 'GOOD'}" id="live-quality-badge">${quality.quality_label || 'GOOD'}</span></div>
          <div style="display:grid;grid-template-columns:repeat(2,1fr);gap:10px;margin-bottom:12px;" id="live-metrics-grid">
            <div><div class="kpi-label">People Detected</div><div class="mono" style="font-size:22px;font-weight:700;color:var(--accent-teal)">${people.current_count ?? 0}</div><div class="kpi-sub">Inside ROI: ${people.roi_count ?? 0}</div></div>
            <div><div class="kpi-label">Occupancy & Risk Prob.</div><div class="mono" style="font-size:20px;font-weight:700">${people.occupancy_threshold_pct ?? 0}% • ${risk.risk_probability_pct ?? 0}%</div><div class="kpi-sub">Occupancy • Risk Probability</div></div>
            <div><div class="kpi-label">Entering / Leaving</div><div class="mono" style="font-size:17px;font-weight:700">+${people.inflow ?? 0} / -${people.outflow ?? 0}</div><div class="kpi-sub">Net Accum: ${people.net_accumulation ?? 0}</div></div>
            <div><div class="kpi-label">Avg Speed & Dir</div><div class="mono" style="font-size:17px;font-weight:700">${mov.avg_speed_px_sec ?? 0} px/s</div><div class="kpi-sub">Angle: ${mov.dominant_angle_deg ?? 0}° • Dwell: ${mov.avg_dwell_sec ?? 0}s</div></div>
          </div>

          <div class="card-title">Abnormal Indicators & Risk</div>
          <div id="live-abnormals" style="font-size:12.5px;margin-bottom:12px;">
            <div>Counter-Flow: <span class="badge badge-${(rt.counterflow||{}).status || 'NORMAL'}">${(rt.counterflow||{}).opposing_pct ?? 0}% (${(rt.counterflow||{}).status || 'NORMAL'})</span></div>
            <div class="mt-10">Sudden Surge: <span class="badge badge-${(rt.surge||{}).status || 'NORMAL'}">${(rt.surge||{}).pct_change ?? 0}% vs base (${(rt.surge||{}).status || 'NORMAL'})</span></div>
            <div class="mt-10">Bottleneck: <span class="badge badge-${(rt.bottleneck||{}).status || 'NORMAL'}">Score ${(rt.bottleneck||{}).bottleneck_score ?? 0} (${(rt.bottleneck||{}).status || 'NORMAL'})</span></div>
            <div class="muted mt-10">${risk.explanation || ''}</div>
          </div>

          <div class="card-title">Active ByteTrack IDs (${tracks.length})</div>
          <div class="table-wrap" style="max-height:190px;overflow-y:auto;">
            <table class="data-table">
              <thead><tr><th>ID</th><th>Speed</th><th>Dir</th><th>Dwell</th><th>Conf</th></tr></thead>
              <tbody id="live-tracks-body">
                ${tracks.length ? tracks.slice(0, 15).map(t => `<tr><td class="mono">#${t.track_id}</td><td class="mono">${t.speed_px_sec}</td><td class="mono">${t.angle_deg ?? '-'}°</td><td class="mono">${t.dwell_sec}s</td><td class="mono">${t.confidence}</td></tr>`).join("") : `<tr><td colspan="5" class="muted">No active tracks</td></tr>`}
              </tbody>
            </table>
          </div>
        </div>
      </div>

      <div class="card mt-10">
        <div class="card-title">
          <span>Live Spatial Crowd Heatmap Map — ${cam.camera_id} (Standalone Map, No Video Overlay)</span>
          <div class="btn-row">
            <select style="width:auto;" onchange="window.RakshakApp.setLiveMapMode(this.value)">
              <option value="density" ${(ctx.liveMapMode || 'density') === 'density' ? 'selected' : ''}>Density Spatial Map</option>
              <option value="flow" ${ctx.liveMapMode === 'flow' ? 'selected' : ''}>Movement Flow Map</option>
              <option value="risk" ${ctx.liveMapMode === 'risk' ? 'selected' : ''}>Risk Zone Map</option>
            </select>
            <button class="btn btn-sm btn-teal" onclick="window.RakshakApp.sendHeatmapToControlCenter('${cam.camera_id}', '${ctx.liveMapMode || 'density'}')">📡 Send Map to Control Center</button>
          </div>
        </div>
        <div class="grid-asymmetric">
          <div class="video-frame-box" style="min-height:240px;">
            <img id="live-spatial-map-img" src="/api/cameras/${cam.camera_id}/heatmap?mode=${ctx.liveMapMode || 'density'}&window_sec=60&view_mode=spatial_map&t=${Date.now()}" alt="Live Spatial Crowd Heatmap Map" style="max-height:360px;">
          </div>
          <div>
            <div class="advice-box ${risk.risk_level || 'NORMAL'}">
              <strong>Live Map Summary (${cam.zone_name}):</strong><br>
              People on Map: <strong class="mono">${people.current_count ?? 0}</strong> • Entering/Leaving: <strong class="mono">+${people.inflow ?? 0}/-${people.outflow ?? 0}</strong><br>
              Risk Probability: <strong class="mono">${risk.risk_probability_pct ?? 0}%</strong> (${risk.risk_level || 'NORMAL'})
            </div>
            <p class="muted" style="font-size:12.5px;">This is an actual top-down spatial heatmap grid showing the monitored ROI boundary, counting line, crowd concentration hotspots, and directional movement vectors without CCTV video underneath. Click <strong>Send Map to Control Center</strong> to dispatch this map snapshot and interpretation directly to the Command Dashboard & Alert Centre.</p>
          </div>
        </div>
      </div>
    `;
  },

  renderLiveMulti4(root, ctx) {
    const cams = ctx.cameras || [];
    const videos = ctx.videos || [];
    const comp = ctx.cameraComparison || (ctx.overview && ctx.overview.camera_comparison) || { cameras: [], cameras_in_danger: [] };
    const compMap = {};
    (comp.cameras || []).forEach(r => { compMap[r.camera_id] = r; });

    const slots = (ctx.multiSlots || []).slice(0, 4);
    while (slots.length < 4 && cams[slots.length]) slots.push(cams[slots.length].camera_id);

    const dangerCams = comp.cameras_in_danger || [];
    const dangerBanner = dangerCams.length > 0
      ? `<div class="siren-banner extreme" id="multi4-danger-banner">
           <div>
             <div style="font-weight:800;font-size:14px;">🚨 CAMERA FOOTAGE IN DANGER: ${dangerCams.map(d => `${d.camera_id} (${d.risk_probability_pct}% Risk Prob.)`).join(" | ")}</div>
             <div style="font-size:12.5px;">${comp.comparison_summary}</div>
           </div>
           <div class="btn-row">
             <button class="btn btn-sm" onclick="window.RakshakApp.switchTab('alerts')">Open Alert Centre</button>
             <button class="btn btn-sm btn-warn" onclick="window.RakshakApp.notifyPolice('${dangerCams[0].ghat_id}')">Transfer to Police Desk</button>
           </div>
         </div>`
      : `<div class="advice-box NORMAL mb-12" id="multi4-danger-banner">
           <strong>✅ SIMULTANEOUS 4-CAMERA MONITORING READY:</strong> ${comp.comparison_summary || 'Start all 4 cameras or individual feeds below to run simultaneous AI analysis and cross-camera danger comparison.'}
         </div>`;

    const slotCards = slots.map((cid, idx) => {
      const cam = cams.find(c => c.camera_id === cid) || cams[0];
      if (!cam) return "";
      const rt = cam.runtime || {};
      const st = rt.processing_status || cam.status || "IDLE";
      const isAct = st === "PROCESSING" || st === "PAUSED";
      const cmp = compMap[cam.camera_id] || {};
      const rLvl = cmp.risk_level || "NORMAL";
      const rProb = cmp.risk_probability_pct ?? 0;
      const borderCol = cmp.in_danger ? (rLvl === "CRITICAL" ? "var(--critical)" : "var(--warning)") : "var(--border)";

      return `
        <div class="card" style="border:2px solid ${borderCol};">
          <div class="card-title">
            <span>Feed #${idx + 1}: ${cam.camera_id} (${cam.zone_name})</span>
            <span id="m4-badge-${idx}" class="badge badge-${cmp.in_danger ? rLvl : st}">${cmp.in_danger ? `DANGER • ${rLvl} (${rProb}%)` : `${st} • ${rProb}%`}</span>
          </div>

          <div style="display:grid;grid-template-columns:1fr 1.2fr auto;gap:6px;margin-bottom:8px;align-items:center;">
            <select onchange="window.RakshakApp.setMultiSlotCamera(${idx}, this.value)">
              ${cams.map(c => `<option value="${c.camera_id}" ${c.camera_id === cam.camera_id ? 'selected' : ''}>${c.camera_id} (${c.ghat_id})</option>`).join("")}
            </select>
            <select id="m4-vid-${idx}">
              <option value="">-- Select video in videos/ --</option>
              ${videos.map(v => `<option value="${v.uri}" ${cam.source_uri === v.uri ? 'selected' : ''}>${v.filename}</option>`).join("")}
            </select>
            <div class="btn-row">
              <button class="btn btn-sm btn-primary" onclick="window.RakshakApp.startSlotCamera(${idx}, '${cam.camera_id}')">▶ Start</button>
              <button class="btn btn-sm btn-danger" onclick="window.RakshakApp.controlCamera('${cam.camera_id}', 'stop')">⏹</button>
            </div>
          </div>

          <div style="display:flex;gap:6px;margin-bottom:8px;align-items:center;">
            <input type="file" id="m4-file-${idx}" accept=".mp4,.avi,.mov,.mkv,.webm" style="font-size:11px;">
            <button class="btn btn-sm btn-teal" onclick="window.RakshakApp.uploadSlotVideo(${idx}, '${cam.camera_id}')">Upload & Run</button>
            <button class="btn btn-sm ${(ctx.m4SlotMapMode && ctx.m4SlotMapMode[idx]) ? 'btn-primary' : ''}" onclick="window.RakshakApp.toggleSlotMapMode(${idx})">${(ctx.m4SlotMapMode && ctx.m4SlotMapMode[idx]) ? '📹 Show Video' : '🗺️ Spatial Map'}</button>
            <button class="btn btn-sm btn-warn" onclick="window.RakshakApp.sendHeatmapToControlCenter('${cam.camera_id}', 'risk')" title="Send Spatial Map to Control Center">📡 Send Map</button>
          </div>

          <div class="video-frame-box" style="min-height:220px;" id="m4-box-${idx}">
            ${(ctx.m4SlotMapMode && ctx.m4SlotMapMode[idx])
              ? `<img id="m4-img-${idx}" src="/api/cameras/${cam.camera_id}/heatmap?mode=${ctx.liveMapMode || 'density'}&window_sec=60&view_mode=spatial_map&t=${Date.now()}" alt="${cam.camera_id} spatial map" style="max-height:250px;">`
              : (isAct
                ? `<img id="m4-img-${idx}" src="/api/cameras/${cam.camera_id}/frame/annotated?t=${Date.now()}" alt="${cam.camera_id} live feed" style="max-height:250px;">`
                : `<div class="video-placeholder" style="padding:20px;">Camera ${cam.camera_id} is IDLE.<br>Click <strong>▶ Start</strong> or <strong>Start All 4 Cameras</strong> (or toggle <strong>🗺️ Spatial Map</strong>).</div>`)
            }
          </div>

          <div id="m4-meta-${idx}" style="margin-top:8px;font-size:12px;">
            <div style="display:grid;grid-template-columns:repeat(4,1fr);gap:6px;margin-bottom:6px;">
              <div><span class="muted">People:</span> <strong class="mono">${cmp.people_count ?? 0}</strong></div>
              <div><span class="muted">In/Out:</span> <strong class="mono">+${cmp.inflow ?? 0}/-${cmp.outflow ?? 0}</strong></div>
              <div><span class="muted">Speed:</span> <strong class="mono">${cmp.avg_speed_px_sec ?? 0}</strong></div>
              <div><span class="muted">Risk Prob:</span> <strong class="mono">${rProb}%</strong></div>
            </div>
            <div class="advice-box ${rLvl}" style="margin-bottom:0;padding:7px 9px;">
              <strong>Interpretation:</strong> ${cmp.interpretation || ''}
            </div>
          </div>
        </div>
      `;
    }).join("");

    root.innerHTML = `
      <div class="page-header">
        <div>
          <h2 class="page-title">Simultaneous 4-Camera AI Monitoring & Cross-Camera Comparison</h2>
          <p class="page-desc">All 4 camera feeds run parallel YOLO + ByteTrack + abnormal detection + alerts + risk probability comparison.</p>
        </div>
        <div class="btn-row">
          <button class="btn btn-sm" onclick="window.RakshakApp.setLiveLayout('single')">Single Camera Focus</button>
          <button class="btn btn-sm btn-primary" onclick="window.RakshakApp.setLiveLayout('multi4')">⊞ 4 Simultaneous Cameras</button>
          <button class="btn btn-teal" onclick="window.RakshakApp.startAll4Cameras()">▶ Start All 4 Cameras Simultaneously</button>
          <button class="btn btn-warn" onclick="window.RakshakApp.sendAll4HeatmapsToControlCenter()">📡 Send All 4 Maps to Control Center</button>
          <button class="btn btn-danger" onclick="window.RakshakApp.stopAllCameras()">⏹ Stop All</button>
        </div>
      </div>

      ${dangerBanner}

      <div class="grid-2 mb-16">${slotCards}</div>

      <div class="card mb-16">
        <div class="card-title">
          <span>Live 4-Camera Spatial Heatmap Map Wall (Actual Spatial Maps — No Video Overlay)</span>
          <select style="width:auto;" onchange="window.RakshakApp.setLiveMapMode(this.value)">
            <option value="density" ${(ctx.liveMapMode || 'density') === 'density' ? 'selected' : ''}>Density Spatial Maps</option>
            <option value="flow" ${ctx.liveMapMode === 'flow' ? 'selected' : ''}>Movement Flow Maps</option>
            <option value="risk" ${ctx.liveMapMode === 'risk' ? 'selected' : ''}>Risk Zone Maps</option>
          </select>
        </div>
        <div class="grid-4" style="display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:12px;">
          ${slots.map((cid, idx) => `
            <div style="border:1px solid var(--border);border-radius:8px;padding:8px;background:var(--bg-card-alt);">
              <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;font-size:12px;">
                <strong class="mono">${cid}</strong>
                <button class="btn btn-sm btn-teal" onclick="window.RakshakApp.sendHeatmapToControlCenter('${cid}', '${ctx.liveMapMode || 'density'}')">📡 Send Map</button>
              </div>
              <img id="m4-map-${idx}" src="/api/cameras/${cid}/heatmap?mode=${ctx.liveMapMode || 'density'}&window_sec=60&view_mode=spatial_map&t=${Date.now()}" style="width:100%;height:150px;object-fit:contain;border-radius:6px;background:#060e1c;border:1px solid var(--border-dark);" alt="${cid} spatial map">
            </div>
          `).join("")}
        </div>
      </div>

      ${this.renderCameraComparisonCard(comp, "multi4-comp-chart")}
    `;

    this.drawComparisonChart("multi4-comp-chart", comp);
  },

  renderCameras(root, ctx) {
    const cams = ctx.cameras || [];
    const ghats = (ctx.overview && ctx.overview.ghats) || [];

    root.innerHTML = `
      <div class="page-header">
        <div>
          <h2 class="page-title">Camera Management & Health Diagnostics</h2>
          <p class="page-desc">Configure cameras, ghat/zone assignments, ROI, and monitor feed reliability (frozen, blocked, blurred, low-light).</p>
        </div>
      </div>

      <div class="card mb-16">
        <div class="card-title">Add or Update Camera</div>
        <div style="display:grid;grid-template-columns:repeat(auto-fit, minmax(170px, 1fr));gap:10px;align-items:end;">
          <div><label class="field-label">Camera ID</label><input type="text" id="cm-id" placeholder="CAM-RMV-03"></div>
          <div><label class="field-label">Camera Name</label><input type="text" id="cm-name" placeholder="South Entry Mast"></div>
          <div><label class="field-label">Ghat</label>
            <select id="cm-ghat">${ghats.map(g => `<option value="${g.ghat_id}">${g.name}</option>`).join("")}</select>
          </div>
          <div><label class="field-label">Zone Name</label><input type="text" id="cm-zone" placeholder="South Exit Corridor"></div>
          <div><label class="field-label">Location Desc</label><input type="text" id="cm-loc" placeholder="Pole #5"></div>
          <div><label class="field-label">Source Type</label>
            <select id="cm-stype"><option value="video_file">video_file</option><option value="webcam">webcam</option><option value="rtsp">rtsp</option><option value="unassigned">unassigned</option></select>
          </div>
          <div><label class="field-label">Source URI</label><input type="text" id="cm-suri" placeholder="videos/normal.mp4"></div>
          <div><button class="btn btn-primary" onclick="window.RakshakApp.saveNewCamera()">Save Camera</button></div>
        </div>
      </div>

      <div class="card">
        <div class="card-title">Registered Cameras (${cams.length})</div>
        <div class="table-wrap">
          <table class="data-table">
            <thead><tr><th>Camera ID</th><th>Name & Location</th><th>Ghat / Zone</th><th>Source</th><th>Status</th><th>Feed Quality</th><th>Last Frame</th><th>Actions</th></tr></thead>
            <tbody>
              ${cams.map(c => {
                const rt = c.runtime || {};
                const q = rt.quality || c.quality || {};
                const st = rt.processing_status || c.status || "IDLE";
                return `
                  <tr>
                    <td class="mono"><strong>${c.camera_id}</strong></td>
                    <td>${c.name}<div class="muted" style="font-size:11px;">${c.location_desc || ''}</div></td>
                    <td>${c.ghat_id}<div class="muted" style="font-size:11px;">${c.zone_name || ''}</div></td>
                    <td class="mono" style="font-size:11.5px;">${c.source_type}: ${c.source_uri || '-'}</td>
                    <td><span class="badge badge-${st}">${st}</span></td>
                    <td>
                      <span class="badge badge-${q.quality_label || 'GOOD'}">${q.quality_label || 'GOOD'}</span>
                      <div class="muted" style="font-size:11px;">${(q.issues || []).join(", ") || `Lum:${q.brightness ?? '-'} Sharp:${q.sharpness ?? '-'}`}</div>
                    </td>
                    <td class="mono" style="font-size:11px;">${(c.last_frame_ts || '-').slice(0, 19)}</td>
                    <td>
                      <div class="btn-row">
                        <button class="btn btn-sm btn-primary" onclick="window.RakshakApp.openLiveCamera('${c.camera_id}')">Monitor</button>
                        <button class="btn btn-sm" onclick="window.RakshakApp.toggleCameraEnabled('${c.camera_id}', ${!c.enabled})">${c.enabled ? 'Disable' : 'Enable'}</button>
                        <button class="btn btn-sm btn-danger" onclick="window.RakshakApp.deleteCamera('${c.camera_id}')">Delete</button>
                      </div>
                    </td>
                  </tr>
                `;
              }).join("")}
            </tbody>
          </table>
        </div>
      </div>
    `;
  },

  renderHeatmaps(root, ctx) {
    const cams = ctx.cameras || [];
    const selId = ctx.selectedCameraId || (cams[0] && cams[0].camera_id);
    const hmMode = ctx.hmMode || "density";
    const hmWin = ctx.hmWin || 60;
    const hmView = ctx.hmView || "overlay";

    root.innerHTML = `
      <div class="page-header">
        <div>
          <h2 class="page-title">Crowd Heatmaps (OpenCV Real-Time Generation)</h2>
          <p class="page-desc">Crowd Density, Movement Flow (Optical Flow + Vectors), and Risk Zone Heatmaps across sliding time windows.</p>
        </div>
      </div>

      <div class="card mb-16">
        <div style="display:grid;grid-template-columns:repeat(auto-fit, minmax(170px, 1fr));gap:12px;align-items:end;">
          <div>
            <label class="field-label">Camera</label>
            <select onchange="window.RakshakApp.selectCamera(this.value)">
              ${cams.map(c => `<option value="${c.camera_id}" ${c.camera_id === selId ? 'selected' : ''}>${c.camera_id} — ${c.zone_name}</option>`).join("")}
            </select>
          </div>
          <div>
            <label class="field-label">Heatmap Type</label>
            <select onchange="window.RakshakApp.setHmOpt('hmMode', this.value)">
              <option value="density" ${hmMode === 'density' ? 'selected' : ''}>A. Crowd Density Heatmap</option>
              <option value="flow" ${hmMode === 'flow' ? 'selected' : ''}>B. Movement Flow Heatmap</option>
              <option value="risk" ${hmMode === 'risk' ? 'selected' : ''}>C. Risk Zone Heatmap</option>
            </select>
          </div>
          <div>
            <label class="field-label">Time Window</label>
            <select onchange="window.RakshakApp.setHmOpt('hmWin', Number(this.value))">
              <option value="30" ${hmWin === 30 ? 'selected' : ''}>30 seconds</option>
              <option value="60" ${hmWin === 60 ? 'selected' : ''}>1 minute</option>
              <option value="300" ${hmWin === 300 ? 'selected' : ''}>5 minutes</option>
              <option value="900" ${hmWin === 900 ? 'selected' : ''}>15 minutes</option>
            </select>
          </div>
          <div>
            <label class="field-label">Custom Window (sec)</label>
            <input type="number" min="5" max="900" value="${hmWin}" onchange="window.RakshakApp.setHmOpt('hmWin', Number(this.value))">
          </div>
          <div>
            <label class="field-label">Display View</label>
            <select onchange="window.RakshakApp.setHmOpt('hmView', this.value)">
              <option value="spatial_map" ${hmView === 'spatial_map' ? 'selected' : ''}>Actual Spatial Map (No Video)</option>
              <option value="overlay" ${hmView === 'overlay' ? 'selected' : ''}>Overlay on Video</option>
              <option value="pure" ${hmView === 'pure' ? 'selected' : ''}>Pure Colormap</option>
              <option value="side_by_side" ${hmView === 'side_by_side' ? 'selected' : ''}>Side-by-Side Comparison</option>
            </select>
          </div>
          <div>
            <a class="btn btn-teal" href="/api/cameras/${selId}/heatmap?mode=${hmMode}&window_sec=${hmWin}&view_mode=${hmView}" download="heatmap_${selId}_${hmMode}.jpg">Download Snapshot</a>
          </div>
        </div>
      </div>

      <div class="card">
        <div class="card-title"><span>Live Rendered Heatmap — ${selId} (${hmMode.toUpperCase()} / ${hmWin}s)</span><span class="muted">Auto-updates from processed frames</span></div>
        <div class="video-frame-box">
          <img id="hm-live-img" src="/api/cameras/${selId}/heatmap?mode=${hmMode}&window_sec=${hmWin}&view_mode=${hmView}&t=${Date.now()}"
               onerror="this.style.display='none';document.getElementById('hm-empty').style.display='block';"
               onload="this.style.display='block';document.getElementById('hm-empty').style.display='none';" alt="Heatmap">
          <div id="hm-empty" class="video-placeholder" style="display:none;">
            No processed frames available yet for <strong>${selId}</strong>. Start video processing in Live Monitoring first.
          </div>
        </div>
      </div>
    `;
  },

  renderEarlyDetection(root, ctx) {
    const cams = ctx.cameras || [];
    const selId = ctx.selectedCameraId || (cams[0] && cams[0].camera_id);
    const cam = cams.find(c => c.camera_id === selId) || cams[0] || {};
    const rt = cam.runtime || {};
    const cf = rt.counterflow || {};
    const sg = rt.surge || {};
    const bn = rt.bottleneck || {};
    const bh = rt.behaviour || {};

    root.innerHTML = `
      <div class="page-header">
        <div>
          <h2 class="page-title">Abnormal Movement & Crowd Behaviour Early Detection</h2>
          <p class="page-desc">Three independent kinematic detectors + optional crowd-level behaviour indicators (no facial recognition).</p>
        </div>
        <div>
          <select onchange="window.RakshakApp.selectCamera(this.value)">
            ${cams.map(c => `<option value="${c.camera_id}" ${c.camera_id === selId ? 'selected' : ''}>${c.camera_id} — ${c.zone_name}</option>`).join("")}
          </select>
        </div>
      </div>

      <div class="grid-3 mb-16">
        <div class="card">
          <div class="card-title"><span>A. Counter-Flow Detection</span><span class="badge badge-${cf.status || 'NORMAL'}">${cf.status || 'NORMAL'}</span></div>
          <div class="kpi-val mono">${cf.opposing_pct ?? 0}%</div>
          <div class="kpi-label">Opposing Pedestrian Flow</div>
          <div style="margin-top:10px;font-size:12.5px;">
            <div>Moving Tracked People: <strong class="mono">${cf.tracked_moving ?? 0}</strong></div>
            <div>Opposing Individuals: <strong class="mono">${cf.opposing_count ?? 0}</strong></div>
            <div>Dominant Angle: <strong class="mono">${cf.dominant_angle_deg ?? 0}°</strong></div>
            <div>Affected Region: <strong>${cf.affected_region || cam.zone_name || '-'}</strong></div>
            <div>Persistence Duration: <strong class="mono">${cf.duration_sec ?? 0}s</strong></div>
          </div>
        </div>

        <div class="card">
          <div class="card-title"><span>B. Sudden Crowd Surge</span><span class="badge badge-${sg.status || 'NORMAL'}">${sg.status || 'NORMAL'}</span></div>
          <div class="kpi-val mono">${sg.pct_change ?? 0}%</div>
          <div class="kpi-label">Speed Change vs Rolling Baseline</div>
          <div style="margin-top:10px;font-size:12.5px;">
            <div>Current Speed: <strong class="mono">${sg.current_speed_px_sec ?? 0} px/s</strong></div>
            <div>Rolling Baseline: <strong class="mono">${sg.baseline_speed_px_sec ?? 0} px/s</strong></div>
            <div>People Involved: <strong class="mono">${sg.people_involved ?? 0}</strong></div>
            <div>Affected Region: <strong>${sg.affected_region || cam.zone_name || '-'}</strong></div>
            <div>Duration: <strong class="mono">${sg.duration_sec ?? 0}s</strong></div>
          </div>
        </div>

        <div class="card">
          <div class="card-title"><span>C. Bottleneck Congestion</span><span class="badge badge-${bn.status || 'NORMAL'}">${bn.status || 'NORMAL'}</span></div>
          <div class="kpi-val mono">${bn.bottleneck_score ?? 0}<span style="font-size:13px;color:var(--text-secondary)">/100</span></div>
          <div class="kpi-label">Bottleneck Severity Score</div>
          <div style="margin-top:10px;font-size:12.5px;">
            <div>Inside ROI: <strong class="mono">${bn.roi_count ?? 0}</strong> (In: ${bn.inflow ?? 0} / Out: ${bn.outflow ?? 0})</div>
            <div>Net Accumulation: <strong class="mono">${bn.accumulation ?? 0}</strong></div>
            <div>Avg ROI Speed: <strong class="mono">${bn.avg_roi_speed_px_sec ?? 0} px/s</strong></div>
            <div>Congestion Duration: <strong class="mono">${bn.congestion_duration_sec ?? 0}s</strong></div>
          </div>
        </div>
      </div>

      <div class="card">
        <div class="card-title">
          <span>D. Crowd-Level Behaviour Indicators (Optional)</span>
          <span class="badge badge-${(bh.indicators||[]).length ? 'WARNING' : 'NORMAL'}">${(bh.indicators||[]).length ? 'VERIFY FOOTAGE' : 'NORMAL'}</span>
        </div>
        <p class="muted" style="font-size:12px;margin-top:0;">${bh.privacy_note || 'Crowd-level kinematics only; no facial recognition or personal identity tracking.'}</p>
        <div class="grid-2">
          <div>
            <div>Sudden Running Count: <strong class="mono">${bh.running_count ?? 0}</strong></div>
            <div>Rapid Directional Changes: <strong class="mono">${bh.rapid_turn_count ?? 0}</strong></div>
            <div>Possible Person-on-Ground Posture: <strong class="mono">${bh.fall_candidate_count ?? 0}</strong></div>
            <div>Sudden Radial Dispersal: <strong>${bh.dispersal_detected ? 'DETECTED' : 'No'}</strong></div>
          </div>
          <div>
            ${(bh.indicators || []).length
              ? bh.indicators.map(ind => `<div class="alert-item WARNING"><strong>${ind.type}</strong> (Conf: ${ind.confidence})<br><span class="muted">${ind.detail}</span><br><em>Operator visual verification required.</em></div>`).join("")
              : `<div class="muted">No abnormal crowd-level behaviour indicators currently flagged on ${cam.camera_id}.</div>`}
          </div>
        </div>
      </div>
    `;
  },

  renderRisk(root, ctx) {
    const cams = ctx.cameras || [];
    const selId = ctx.selectedCameraId || (cams[0] && cams[0].camera_id);
    const cam = cams.find(c => c.camera_id === selId) || cams[0] || {};
    const rt = cam.runtime || {};
    const risk = rt.risk || {};
    const contribs = risk.contributing_indicators || [];

    root.innerHTML = `
      <div class="page-header">
        <div>
          <h2 class="page-title">Advanced Risk Prediction & Explainable Scoring</h2>
          <p class="page-desc">Multi-indicator rolling-window assessment. Transparent rule-based advisory (never claims guaranteed stampede prediction).</p>
        </div>
        <div class="btn-row">
          <select onchange="window.RakshakApp.selectCamera(this.value)">
            ${cams.map(c => `<option value="${c.camera_id}" ${c.camera_id === selId ? 'selected' : ''}>${c.camera_id} — ${c.zone_name}</option>`).join("")}
          </select>
          <select onchange="window.RakshakApp.setRiskWindow('${selId}', Number(this.value))">
            <option value="30" ${risk.window_sec === 30 ? 'selected' : ''}>Window: 30s</option>
            <option value="60" ${(!risk.window_sec || risk.window_sec === 60) ? 'selected' : ''}>Window: 1m</option>
            <option value="300" ${risk.window_sec === 300 ? 'selected' : ''}>Window: 5m</option>
            <option value="900" ${risk.window_sec === 900 ? 'selected' : ''}>Window: 15m</option>
          </select>
        </div>
      </div>

      <div class="grid-asymmetric">
        <div class="card">
          <div class="card-title"><span>Risk Assessment — ${cam.camera_id}</span><span class="badge badge-${risk.risk_level || 'NORMAL'}">${risk.risk_level || 'NORMAL'}</span></div>
          <div style="display:flex;align-items:center;gap:24px;margin-bottom:16px;">
            <div style="min-width:135px;text-align:center;padding:16px;border-radius:10px;background:var(--bg-card-alt);border:2px solid ${risk.risk_level === 'CRITICAL' ? 'var(--critical)' : (risk.risk_level === 'WARNING' ? 'var(--warning)' : 'var(--normal)')};">
              <div class="mono" style="font-size:32px;font-weight:800;">${risk.risk_probability_pct ?? 0}%</div>
              <div class="kpi-label">Risk Probability</div>
              <div class="mono muted" style="font-size:12px;">Score: ${risk.risk_score ?? 0}/100</div>
            </div>
            <div>
              <div><strong>Trend:</strong> <span class="badge badge-INFO">${risk.trend || 'STABLE'}</span> &nbsp; ${risk.prior_notification ? '<span class="badge badge-WARNING">PRIOR NOTICE ACTIVE</span>' : ''} ${risk.siren_recommended ? '<span class="badge badge-CRITICAL">SIREN ADVISED</span>' : ''}</div>
              <div class="mt-10"><strong>Data Quality:</strong> <span class="badge badge-${risk.data_quality || 'GOOD'}">${risk.data_quality || 'GOOD'}</span> &nbsp; <strong>Confidence:</strong> <span class="mono">${Math.round((risk.confidence || 0) * 100)}%</span></div>
              <div class="mt-10"><strong>Why this level:</strong> ${risk.explanation || 'Awaiting processed video frames.'}</div>
              <div class="mt-10" style="color:#0e7490;"><strong>Suggested Action:</strong> ${risk.suggested_action || '-'}</div>
            </div>
          </div>

          <div class="card-title">Contributing Indicators Breakdown</div>
          ${contribs.length ? contribs.map(c => `
            <div style="margin-bottom:9px;">
              <div style="display:flex;justify-content:space-between;font-size:12.5px;">
                <span><strong>${c.indicator}</strong> — <span class="muted">${c.detail}</span></span>
                <span class="mono">+${c.points} pts</span>
              </div>
              <div class="progress-bar"><div class="progress-fill" style="width:${Math.min(c.points * 3.5, 100)}%"></div></div>
            </div>
          `).join("") : `<div class="muted">No elevated risk indicators currently active.</div>`}
        </div>

        <div class="card">
          <div class="card-title">Methodology & Safety Boundaries</div>
          <p style="font-size:12.5px;color:#cbd5e1;"><strong>Engine Type:</strong> ${risk.model_type || 'Explainable Rule-Based Multi-Indicator Engine'}</p>
          <ul style="padding-left:18px;font-size:12.5px;color:var(--text-secondary);">
            <li>Combines occupancy density, net accumulation rate, counter-flow percentage, sudden surge ratio, bottleneck duration, behaviour indicators, and environmental sensor checks.</li>
            <li>Poor camera visibility (blur, darkness, obstruction) lowers the <em>Confidence</em> and <em>Data Quality</em> indicators rather than falsely escalating into a crowd emergency.</li>
            <li>Missing LoRa sensor packets trigger maintenance warnings rather than crowd emergencies.</li>
            <li>All high-risk alerts require human operator verification before field action.</li>
          </ul>
        </div>
      </div>
    `;
  }
};
