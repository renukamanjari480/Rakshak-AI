// Tabs 8 to 13: Alert Centre, Online/Offline Mode, LoRa & Sensors, Analytics & Reports, Incident Replay, Settings

window.RakshakTabsSecondary = {
  renderAlerts(root, ctx) {
    const alerts = ctx.alerts || [];
    const ghats = (ctx.overview && ctx.overview.ghats) || [];
    const cams = ctx.cameras || [];
    const f = ctx.alertFilters || {};

    const filtered = alerts.filter(a => {
      if (f.ghat_id && a.ghat_id !== f.ghat_id) return false;
      if (f.camera_id && a.camera_id !== f.camera_id) return false;
      if (f.risk_level && a.risk_level !== f.risk_level) return false;
      if (f.detection_type && a.detection_type !== f.detection_type) return false;
      return true;
    });

    root.innerHTML = `
      <div class="page-header">
        <div>
          <h2 class="page-title">Alert Centre & Actionable Decision Support</h2>
          <p class="page-desc">Verified operational alerts with heatmap evidence, suggested responses, escalation tracking, and operator audit trail.</p>
        </div>
      </div>

      <div class="card mb-16">
        <div style="display:grid;grid-template-columns:repeat(auto-fit, minmax(170px, 1fr));gap:10px;">
          <div>
            <label class="field-label">Filter by Ghat</label>
            <select onchange="window.RakshakApp.setAlertFilter('ghat_id', this.value)">
              <option value="">All Ghats</option>
              ${ghats.map(g => `<option value="${g.ghat_id}" ${f.ghat_id === g.ghat_id ? 'selected' : ''}>${g.name}</option>`).join("")}
            </select>
          </div>
          <div>
            <label class="field-label">Filter by Camera</label>
            <select onchange="window.RakshakApp.setAlertFilter('camera_id', this.value)">
              <option value="">All Cameras</option>
              ${cams.map(c => `<option value="${c.camera_id}" ${f.camera_id === c.camera_id ? 'selected' : ''}>${c.camera_id}</option>`).join("")}
            </select>
          </div>
          <div>
            <label class="field-label">Filter by Risk Level</label>
            <select onchange="window.RakshakApp.setAlertFilter('risk_level', this.value)">
              <option value="">All Levels</option>
              <option value="CRITICAL" ${f.risk_level === 'CRITICAL' ? 'selected' : ''}>CRITICAL</option>
              <option value="WARNING" ${f.risk_level === 'WARNING' ? 'selected' : ''}>WARNING</option>
            </select>
          </div>
          <div>
            <label class="field-label">Filter by Alert Type</label>
            <select onchange="window.RakshakApp.setAlertFilter('detection_type', this.value)">
              <option value="">All Types</option>
              ${["COUNTER_FLOW","SUDDEN_SURGE","BOTTLENECK","CROWD_ACCUMULATION","BEHAVIOUR_INDICATOR","CAMERA_FAILURE","LOW_VISIBILITY","SENSOR_FAILURE","LORA_GATEWAY_FAILURE","NETWORK_FAILURE"].map(t => `<option value="${t}" ${f.detection_type === t ? 'selected' : ''}>${t}</option>`).join("")}
            </select>
          </div>
        </div>
      </div>

      ${filtered.length === 0 ? `<div class="card muted">No alerts match the current filters. Alerts are generated automatically from actual video processing, camera health checks, or sensor timeouts.</div>` : ""}

      ${filtered.map(a => `
        <div class="alert-item ${a.risk_level}">
          <div style="display:flex;justify-content:space-between;flex-wrap:wrap;gap:8px;margin-bottom:8px;">
            <div>
              <strong class="mono">${a.alert_id}</strong> &nbsp;
              <span class="badge badge-${a.risk_level}">${a.risk_level}</span>
              <span class="badge badge-INFO">${a.detection_type}</span>
              <span class="badge badge-${a.status}">${a.status}</span>
              <span class="badge badge-${a.connectivity_mode}">${a.connectivity_mode}</span>
              ${a.escalated ? `<span class="badge badge-CRITICAL">ESCALATED → ${a.escalated_to}</span>` : ''}
            </div>
            <div class="mono muted" style="font-size:12px;">${a.timestamp}</div>
          </div>

          <div style="display:grid;grid-template-columns:1.5fr 1fr auto;gap:14px;align-items:start;">
            <div>
              <div style="font-size:13px;margin-bottom:6px;">
                <strong>Ghat:</strong> ${a.ghat_name} &nbsp;|&nbsp;
                <strong>Source:</strong> ${a.camera_id || a.sensor_id || a.gateway_id || '-'} &nbsp;|&nbsp;
                <strong>Region:</strong> ${a.affected_region || '-'}
                ${a.crowd_count !== null && a.crowd_count !== undefined ? ` &nbsp;|&nbsp; <strong>Crowd Count:</strong> ${a.crowd_count}` : ''}
              </div>
              <div style="font-size:12px;color:var(--text-secondary);margin-bottom:6px;">
                <strong>Evidence:</strong> <code class="mono">${JSON.stringify(a.evidence)}</code>
              </div>
              <div style="font-size:12px;">
                <strong>Suggested Response (Human Verification Required):</strong>
                <ul style="margin:4px 0 0 18px;padding:0;color:#cbd5e1;">
                  ${(a.suggested_response || []).map(s => `<li>${s}</li>`).join("")}
                </ul>
              </div>
            </div>

            <div>
              <label class="field-label">Operator Notes</label>
              <textarea id="note-${a.alert_id}" rows="2" placeholder="Add verification or field coordination notes...">${a.operator_notes || ''}</textarea>
              <div class="btn-row mt-10">
                <button class="btn btn-sm btn-warn" onclick="window.RakshakApp.alertAction('${a.alert_id}', 'ACKNOWLEDGED')">Acknowledge</button>
                <button class="btn btn-sm btn-primary" onclick="window.RakshakApp.alertAction('${a.alert_id}', 'UNDER_REVIEW')">Under Review</button>
                <button class="btn btn-sm btn-success" onclick="window.RakshakApp.alertAction('${a.alert_id}', 'RESOLVED')">Resolve</button>
              </div>
            </div>

            <div style="display:flex;flex-direction:column;gap:6px;">
              ${a.heatmap_path ? `<img src="/${a.heatmap_path}" class="thumb-img" title="Heatmap Evidence" alt="Heatmap">` : ''}
              ${a.snapshot_path ? `<img src="/${a.snapshot_path}" class="thumb-img" title="Camera Frame Snapshot" alt="Snapshot">` : ''}
            </div>
          </div>
        </div>
      `).join("")}
    `;
  },

  renderOffline(root, ctx) {
    const m = ctx.modeInfo || {};
    const isOff = !!m.offline_mode;
    const logs = m.sync_history || [];

    root.innerHTML = `
      <div class="page-header">
        <div>
          <h2 class="page-title">Online / Offline Edge Operation & Synchronisation</h2>
          <p class="page-desc">Local AI inference, ByteTrack tracking, heatmaps, risk scoring, and SQLite alert storage continue uninterrupted without internet.</p>
        </div>
      </div>

      <div class="card mb-16" style="border-color:${isOff ? 'var(--warning)' : 'var(--normal)'};">
        <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:14px;">
          <div>
            <div class="kpi-label">Current Operating Mode</div>
            <div style="font-size:26px;font-weight:800;color:${isOff ? 'var(--warning)' : 'var(--normal)'};">
              ${isOff ? 'OFFLINE EDGE MODE ACTIVE' : 'ONLINE CONNECTED MODE'}
            </div>
            <div class="muted" style="font-size:12.5px;">
              Internet Reachable: <strong>${m.internet_reachable ? 'Yes' : 'No / Disabled'}</strong> &nbsp;|&nbsp;
              Last Successful Sync: <strong class="mono">${m.last_sync_time || 'Never'}</strong>
            </div>
          </div>
          <div class="btn-row">
            <button class="btn ${isOff ? 'btn-success' : 'btn-warn'}" onclick="window.RakshakApp.toggleOfflineMode(${!isOff})">
              ${isOff ? 'Reconnect & Switch to ONLINE Mode' : 'Simulate Network Loss (Switch to OFFLINE Mode)'}
            </button>
            <button class="btn btn-primary" onclick="window.RakshakApp.syncNow()" ${isOff ? 'disabled' : ''}>↻ Synchronise Pending Records</button>
          </div>
        </div>
      </div>

      <div class="grid-3 mb-16">
        <div class="kpi-card"><div class="kpi-label">Pending Alerts Queued Locally</div><div class="kpi-val">${m.pending_alerts ?? 0}</div><div class="kpi-sub">Deduplicated via unique dedup_key</div></div>
        <div class="kpi-card"><div class="kpi-label">Pending Sensor Readings Queued</div><div class="kpi-val">${m.pending_readings ?? 0}</div><div class="kpi-sub">Stored in local SQLite</div></div>
        <div class="kpi-card"><div class="kpi-label">Local AI Models Ready</div><div class="kpi-val" style="font-size:18px;color:var(--accent-teal)">CACHED IN models/</div><div class="kpi-sub">Runs without internet access</div></div>
      </div>

      <div class="card">
        <div class="card-title">Synchronisation History</div>
        <div class="table-wrap">
          <table class="data-table">
            <thead><tr><th>Timestamp</th><th>Mode</th><th>Alerts Synced</th><th>Readings Synced</th><th>Status</th><th>Message</th></tr></thead>
            <tbody>
              ${logs.length ? logs.map(l => `<tr><td class="mono">${l.ts}</td><td>${l.mode}</td><td class="mono">${l.alerts_synced}</td><td class="mono">${l.readings_synced}</td><td><span class="badge badge-ONLINE">${l.status}</span></td><td>${l.message}</td></tr>`).join("") : `<tr><td colspan="6" class="muted">No synchronisation events logged yet. Switch to Offline Mode, generate an alert, and reconnect to verify duplicate-free sync.</td></tr>`}
            </tbody>
          </table>
        </div>
      </div>
    `;
  },

  renderLora(root, ctx) {
    const d = ctx.lora || {};
    const gateways = d.gateways || [];
    const sensors = d.sensors || [];
    const packets = d.packets || [];
    const hw = d.hardware || {};

    root.innerHTML = `
      <div class="demo-banner">
        <span><strong>HARDWARE VS SIMULATION NOTICE:</strong> Gateways in <code>simulated</code> mode generate synthetic low-bandwidth telemetry for laptop demonstration. Switch a gateway to <code>serial_hardware</code> to read real USB/UART LoRa packets. Video is NEVER sent over LoRa.</span>
        <span class="badge badge-INFO">Serial Ports Detected: ${(hw.available_serial_ports || []).length}</span>
      </div>

      <div class="page-header">
        <div>
          <h2 class="page-title">LoRa Gateway & Environmental Sensor Monitoring</h2>
          <p class="page-desc">Low-bandwidth field telemetry, gateway status, timeout detection, and physical inspection alerts.</p>
        </div>
      </div>

      <div class="card mb-16">
        <div class="card-title">LoRa Gateways (${gateways.length})</div>
        <div class="table-wrap">
          <table class="data-table">
            <thead><tr><th>Gateway ID</th><th>Name & Ghat</th><th>Mode</th><th>Freq / Port</th><th>Packets</th><th>Status</th><th>Demo / Test Controls</th></tr></thead>
            <tbody>
              ${gateways.map(g => `
                <tr>
                  <td class="mono"><strong>${g.gateway_id}</strong></td>
                  <td>${g.name}<div class="muted" style="font-size:11px;">${g.ghat_id}</div></td>
                  <td><span class="badge badge-${g.mode === 'simulated' ? 'SIMULATED' : 'ONLINE'}">${g.mode}</span></td>
                  <td class="mono" style="font-size:11.5px;">${g.frequency_mhz} MHz • ${g.serial_port || '-'}</td>
                  <td class="mono">${g.packets_received}</td>
                  <td><span class="badge badge-${g.status === 'ONLINE' ? 'ONLINE' : 'CRITICAL'}">${g.status}</span></td>
                  <td>
                    <div class="btn-row">
                      <button class="btn btn-sm btn-warn" onclick="window.RakshakApp.loraSim('disconnect_gateway', '${g.gateway_id}')">Simulate Disconnect</button>
                      <button class="btn btn-sm btn-success" onclick="window.RakshakApp.loraSim('reconnect_gateway', '${g.gateway_id}')">Reconnect</button>
                    </div>
                  </td>
                </tr>
              `).join("")}
            </tbody>
          </table>
        </div>
      </div>

      <div class="card mb-16">
        <div class="card-title">Registered Environmental & Safety Sensors (${sensors.length})</div>
        <div class="table-wrap">
          <table class="data-table">
            <thead><tr><th>Sensor ID</th><th>Ghat / Zone</th><th>Source</th><th>Current Reading</th><th>Expected Range</th><th>Battery</th><th>Health</th><th>Test / Fault Simulation</th></tr></thead>
            <tbody>
              ${sensors.map(s => `
                <tr>
                  <td class="mono"><strong>${s.sensor_id}</strong><div class="muted" style="font-size:11px;">GW: ${s.gateway_id}</div></td>
                  <td>${s.ghat_id}<div class="muted" style="font-size:11px;">${s.zone_name}</div></td>
                  <td><span class="badge badge-${s.is_simulated ? 'SIMULATED' : 'ONLINE'}">${s.is_simulated ? 'SIMULATED' : 'HARDWARE'}</span></td>
                  <td class="mono"><strong>${s.last_reading ?? '-'} ${s.unit}</strong><div class="muted" style="font-size:11px;">${(s.last_update || '-').slice(11, 19)}</div></td>
                  <td class="mono">${s.expected_min} – ${s.expected_max} ${s.unit}</td>
                  <td class="mono">${s.battery_pct}%</td>
                  <td><span class="badge badge-${s.health}">${s.health}</span></td>
                  <td>
                    <div class="btn-row">
                      <button class="btn btn-sm btn-danger" onclick="window.RakshakApp.loraSim('pause_sensor', '${s.sensor_id}')">Simulate Timeout</button>
                      <button class="btn btn-sm btn-success" onclick="window.RakshakApp.loraSim('resume_sensor', '${s.sensor_id}')">Resume</button>
                      <button class="btn btn-sm btn-warn" onclick="window.RakshakApp.loraSim('inject_reading', '${s.sensor_id}', ${(s.expected_max || 100) + 25})">Spike</button>
                    </div>
                  </td>
                </tr>
              `).join("")}
            </tbody>
          </table>
        </div>
      </div>

      <div class="card">
        <div class="card-title">Recent LoRa Low-Bandwidth Packets (24-Byte Telemetry)</div>
        <div class="table-wrap" style="max-height:220px;overflow-y:auto;">
          <table class="data-table">
            <thead><tr><th>Timestamp</th><th>Gateway</th><th>Sensor</th><th>Ghat</th><th>Reading</th><th>Battery</th><th>Source</th></tr></thead>
            <tbody>
              ${packets.map(p => `<tr><td class="mono">${p.timestamp.slice(11, 19)}</td><td class="mono">${p.gateway_id}</td><td class="mono">${p.sensor_id}</td><td>${p.ghat_id}</td><td class="mono">${p.reading}</td><td class="mono">${p.battery_pct}%</td><td><span class="badge badge-${p.source === 'SIMULATED' ? 'SIMULATED' : 'ONLINE'}">${p.source}</span></td></tr>`).join("")}
            </tbody>
          </table>
        </div>
      </div>
    `;
  },

  renderAnalytics(root, ctx) {
    const an = ctx.analytics || {};
    const ghats = (ctx.overview && ctx.overview.ghats) || [];
    const cams = ctx.cameras || [];
    const af = ctx.analyticsFilters || {};

    root.innerHTML = `
      <div class="page-header">
        <div>
          <h2 class="page-title">Analytics & Operational Reports</h2>
          <p class="page-desc">Computed exclusively from actual processed video telemetry and recorded alerts in SQLite (no invented history).</p>
        </div>
        <div class="btn-row">
          <a class="btn btn-teal" href="/api/analytics/export/csv?camera_id=${af.camera_id || ''}&ghat_id=${af.ghat_id || ''}">Export CSV</a>
          <a class="btn btn-primary" href="/api/analytics/export/pdf?camera_id=${af.camera_id || ''}&ghat_id=${af.ghat_id || ''}">Generate PDF Report</a>
        </div>
      </div>

      <div class="card mb-16">
        <div style="display:grid;grid-template-columns:repeat(auto-fit, minmax(170px, 1fr));gap:10px;">
          <div>
            <label class="field-label">Ghat Filter</label>
            <select onchange="window.RakshakApp.setAnalyticsFilter('ghat_id', this.value)">
              <option value="">All Ghats</option>
              ${ghats.map(g => `<option value="${g.ghat_id}" ${af.ghat_id === g.ghat_id ? 'selected' : ''}>${g.name}</option>`).join("")}
            </select>
          </div>
          <div>
            <label class="field-label">Camera Filter</label>
            <select onchange="window.RakshakApp.setAnalyticsFilter('camera_id', this.value)">
              <option value="">All Cameras</option>
              ${cams.map(c => `<option value="${c.camera_id}" ${af.camera_id === c.camera_id ? 'selected' : ''}>${c.camera_id}</option>`).join("")}
            </select>
          </div>
          <div>
            <label class="field-label">Time Range</label>
            <select onchange="window.RakshakApp.setAnalyticsFilter('since_minutes', this.value)">
              <option value="" ${!af.since_minutes ? 'selected' : ''}>All Recorded Data</option>
              <option value="15" ${af.since_minutes === '15' ? 'selected' : ''}>Last 15 Minutes</option>
              <option value="60" ${af.since_minutes === '60' ? 'selected' : ''}>Last 1 Hour</option>
            </select>
          </div>
        </div>
      </div>

      <div class="kpi-grid">
        <div class="kpi-card"><div class="kpi-label">Total Recorded Alerts</div><div class="kpi-val">${an.total_alerts ?? 0}</div></div>
        <div class="kpi-card"><div class="kpi-label">Counter-Flow Events</div><div class="kpi-val">${an.counterflow_events ?? 0}</div></div>
        <div class="kpi-card"><div class="kpi-label">Surge Events</div><div class="kpi-val">${an.surge_events ?? 0}</div></div>
        <div class="kpi-card"><div class="kpi-label">Bottleneck Events</div><div class="kpi-val">${an.bottleneck_events ?? 0}</div></div>
        <div class="kpi-card"><div class="kpi-label">Camera Active Rate</div><div class="kpi-val">${an.camera_uptime_pct ?? 0}%</div></div>
        <div class="kpi-card"><div class="kpi-label">Sensor / Gateway Availability</div><div class="kpi-val">${an.sensor_availability_pct ?? 0}% / ${an.gateway_availability_pct ?? 0}%</div></div>
      </div>

      <div class="grid-2 mb-16">
        <div class="card">
          <div class="card-title">Crowd Count & Risk Score Trend</div>
          <canvas id="an-trend-chart"></canvas>
        </div>
        <div class="card">
          <div class="card-title">Peak Crowd Count per Camera</div>
          <canvas id="an-cam-chart"></canvas>
        </div>
      </div>

      <div class="grid-2">
        <div class="card">
          <div class="card-title">Movement Direction Distribution</div>
          <canvas id="an-dir-chart"></canvas>
        </div>
        <div class="card">
          <div class="card-title">Alert Frequency by Detection Type</div>
          <canvas id="an-alert-chart"></canvas>
        </div>
      </div>
    `;

    const pts = an.telemetry_points || [];
    window.RakshakCharts.drawLineChart(
      document.getElementById("an-trend-chart"),
      pts.map(p => (p.ts || "").slice(11, 19)),
      [
        { label: "People Count", color: "#22d3ee", data: pts.map(p => p.people_count) },
        { label: "Risk Score", color: "#f59e0b", data: pts.map(p => p.risk_score) }
      ]
    );
    window.RakshakCharts.drawBarChart(
      document.getElementById("an-cam-chart"),
      (an.camera_stats || []).map(c => ({ label: c.camera_id, value: c.peak_count, color: "#38bdf8" }))
    );
    const dirs = an.direction_distribution || {};
    window.RakshakCharts.drawBarChart(
      document.getElementById("an-dir-chart"),
      Object.keys(dirs).map(k => ({ label: k, value: dirs[k], color: "#22c55e" }))
    );
    const afreq = an.alert_frequency || {};
    window.RakshakCharts.drawBarChart(
      document.getElementById("an-alert-chart"),
      Object.keys(afreq).map(k => ({ label: k, value: afreq[k], color: "#ef4444" }))
    );
  },

  renderReplay(root, ctx) {
    const incidents = ctx.incidents || [];
    const selInc = incidents.find(i => i.incident_id === ctx.selectedIncidentId) || incidents[0];

    root.innerHTML = `
      <div class="page-header">
        <div>
          <h2 class="page-title">Incident Replay & Evidence Archive</h2>
          <p class="page-desc">Pre-alert and post-alert video segments, heatmap snapshots, and risk assessments captured automatically when alerts fire.</p>
        </div>
      </div>

      <div class="grid-asymmetric">
        <div class="card">
          <div class="card-title">Recorded Incidents (${incidents.length})</div>
          ${incidents.length === 0 ? `<div class="muted">No incidents recorded yet. Trigger an alert during Live Monitoring to automatically record pre/post incident video clips and heatmap evidence.</div>` : `
            <div class="table-wrap">
              <table class="data-table">
                <thead><tr><th>Incident ID</th><th>Alert</th><th>Camera / Ghat</th><th>Timestamp</th><th>Action</th></tr></thead>
                <tbody>
                  ${incidents.map(inc => `
                    <tr>
                      <td class="mono"><strong>${inc.incident_id}</strong></td>
                      <td class="mono">${inc.alert_id}</td>
                      <td>${inc.camera_id}<div class="muted" style="font-size:11px;">${inc.ghat_id}</div></td>
                      <td class="mono" style="font-size:11.5px;">${inc.timestamp}</td>
                      <td><button class="btn btn-sm btn-primary" onclick="window.RakshakApp.selectIncident('${inc.incident_id}')">Replay</button></td>
                    </tr>
                  `).join("")}
                </tbody>
              </table>
            </div>
          `}
        </div>

        <div class="card">
          <div class="card-title">Incident Evidence Player</div>
          ${selInc ? `
            <div class="mb-12"><strong>${selInc.incident_id}</strong> &nbsp;|&nbsp; Camera: ${selInc.camera_id} &nbsp;|&nbsp; ${selInc.timestamp}</div>
            ${selInc.full_clip_path ? `
              <div class="video-frame-box mb-12">
                <img src="/api/incidents/${selInc.incident_id}/stream" alt="Incident Replay Stream">
              </div>
              <div class="btn-row mb-12">
                <a class="btn btn-sm btn-primary" href="/${selInc.full_clip_path}" download>Download Full Clip (.mp4)</a>
                ${selInc.pre_clip_path ? `<a class="btn btn-sm" href="/${selInc.pre_clip_path}" download>Download Pre-Alert Clip</a>` : ''}
                ${selInc.post_clip_path ? `<a class="btn btn-sm" href="/${selInc.post_clip_path}" download>Download Post-Alert Clip</a>` : ''}
              </div>
            ` : `<div class="muted mb-12">Video clip still assembling or frame buffer empty; snapshot evidence below.</div>`}
            <div class="grid-2 mb-12">
              ${selInc.heatmap_path ? `<div><label class="field-label">Heatmap Snapshot</label><img src="/${selInc.heatmap_path}" style="width:100%;border-radius:6px;border:1px solid var(--border);"></div>` : ''}
              ${selInc.snapshot_path ? `<div><label class="field-label">Camera Snapshot</label><img src="/${selInc.snapshot_path}" style="width:100%;border-radius:6px;border:1px solid var(--border);"></div>` : ''}
            </div>
            <label class="field-label">Risk Assessment</label>
            <pre class="mono" style="font-size:11px;background:var(--bg-input);padding:8px;border-radius:6px;overflow:auto;max-height:130px;">${JSON.stringify(selInc.risk_assessment, null, 2)}</pre>
          ` : `<div class="muted">Select an incident to replay its saved video clip and evidence.</div>`}
        </div>
      </div>
    `;
  },

  renderSettings(root, ctx) {
    const s = ctx.settings || {};
    const sys = s.system || {};
    const th = s.thresholds || {};
    const ghats = s.ghats || [];
    const backups = s.backups || [];
    const audit = s.audit || [];
    const isAdmin = ctx.role === "Administrator";

    root.innerHTML = `
      <div class="page-header">
        <div>
          <h2 class="page-title">System Settings, Thresholds, Backup & Audit Trail</h2>
          <p class="page-desc">Active Role: <strong>${ctx.role}</strong> ${isAdmin ? '(Full edit access)' : '(Switch role to Administrator in top bar to modify thresholds & backups)'}</p>
        </div>
      </div>

      <div class="grid-2 mb-16">
        <div class="card">
          <div class="card-title">Detection & Early-Warning Thresholds</div>
          <div class="grid-2">
            <div><label class="field-label">YOLO Confidence</label><input type="number" step="0.05" id="set-conf" value="${th.detection_confidence ?? 0.35}"></div>
            <div><label class="field-label">Counter-Flow Warning (%)</label><input type="number" step="1" id="set-cf-warn" value="${th.counterflow_pct_warning ?? 22}"></div>
            <div><label class="field-label">Surge Speed Multiplier</label><input type="number" step="0.05" id="set-surge-mult" value="${th.surge_speed_multiplier_warning ?? 1.65}"></div>
            <div><label class="field-label">Bottleneck Min People</label><input type="number" step="1" id="set-bn-min" value="${th.bottleneck_min_people ?? 6}"></div>
            <div><label class="field-label">Sensor Timeout (sec)</label><input type="number" step="1" id="set-sen-to" value="${th.sensor_timeout_sec ?? 20}"></div>
            <div><label class="field-label">Alert Escalation Timeout (sec)</label><input type="number" step="5" id="set-esc-to" value="${sys.escalation_timeout_sec ?? 45}"></div>
            <div><label class="field-label">Incident Retention (Days)</label><input type="number" step="1" id="set-ret-days" value="${sys.retention_days ?? 14}"></div>
            <div><label class="field-label">Max Storage (MB)</label><input type="number" step="128" id="set-max-mb" value="${sys.max_storage_mb ?? 2048}"></div>
          </div>
          <div class="btn-row mt-10">
            <button class="btn btn-primary" onclick="window.RakshakApp.saveSettings()" ${!isAdmin ? 'disabled' : ''}>Save Thresholds & Retention</button>
          </div>
        </div>

        <div class="card">
          <div class="card-title">Ghat Operational Thresholds (Configurable Demo Zones)</div>
          <div class="table-wrap">
            <table class="data-table">
              <thead><tr><th>Ghat</th><th>Est. Capacity</th><th>Op Threshold</th><th>Save</th></tr></thead>
              <tbody>
                ${ghats.map(g => `
                  <tr>
                    <td>${g.name}</td>
                    <td><input type="number" id="gcap-${g.ghat_id}" value="${g.estimated_capacity}" style="width:78px;"></td>
                    <td><input type="number" id="gthr-${g.ghat_id}" value="${g.operational_threshold}" style="width:78px;"></td>
                    <td><button class="btn btn-sm btn-teal" onclick="window.RakshakApp.saveGhatThresh('${g.ghat_id}')" ${!isAdmin ? 'disabled' : ''}>Apply</button></td>
                  </tr>
                `).join("")}
              </tbody>
            </table>
          </div>
        </div>
      </div>

      <div class="grid-2">
        <div class="card">
          <div class="card-title"><span>Local Data Backup & Recovery</span><button class="btn btn-sm btn-teal" onclick="window.RakshakApp.createBackup()" ${!isAdmin ? 'disabled' : ''}>+ Create Backup</button></div>
          <div class="table-wrap" style="max-height:220px;overflow-y:auto;">
            <table class="data-table">
              <thead><tr><th>Backup File</th><th>Size</th><th>Created</th><th>Action</th></tr></thead>
              <tbody>
                ${backups.length ? backups.map(b => `<tr><td class="mono">${b.filename}</td><td class="mono">${b.size_kb} KB</td><td class="mono">${b.created}</td><td><button class="btn btn-sm btn-warn" onclick="window.RakshakApp.restoreBackup('${b.filename}')" ${!isAdmin ? 'disabled' : ''}>Restore</button></td></tr>`).join("") : `<tr><td colspan="4" class="muted">No backups created yet.</td></tr>`}
              </tbody>
            </table>
          </div>
        </div>

        <div class="card">
          <div class="card-title">Operator & System Audit Log</div>
          <div class="table-wrap" style="max-height:220px;overflow-y:auto;">
            <table class="data-table">
              <thead><tr><th>Time</th><th>Role</th><th>Action</th><th>Target</th><th>Details</th></tr></thead>
              <tbody>
                ${audit.map(a => `<tr><td class="mono" style="font-size:11px;">${a.ts.slice(11, 19)}</td><td>${a.user_role}</td><td class="mono" style="font-size:11px;">${a.action}</td><td class="mono">${a.target}</td><td style="font-size:11.5px;">${a.details}</td></tr>`).join("")}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    `;
  }
};
