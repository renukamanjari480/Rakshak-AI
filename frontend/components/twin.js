// Interactive SVG AI Twin renderer for Godavari Pushkaralu 2027

window.RakshakTwin = {
  riskColor(lvl) {
    if (lvl === "CRITICAL") return "#ef4444";
    if (lvl === "WARNING") return "#f59e0b";
    return "#22c55e";
  },

  renderSvg(container, twinData, selectedGhatId, onSelectGhat) {
    if (!container || !twinData) return;
    const ghats = twinData.ghats || [];
    const pathways = twinData.pathways || [];
    const cameras = twinData.cameras || [];
    const gateways = twinData.gateways || [];
    const sensors = twinData.sensors || [];
    const zoneMetrics = twinData.zone_metrics || {};

    // Build zone coordinate lookup
    const zonePos = {};
    ghats.forEach(g => {
      (g.raw_zones || []).forEach(z => {
        zonePos[z.zone_id] = z.pos;
      });
    });

    const ns = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(ns, "svg");
    svg.setAttribute("viewBox", "0 0 960 480");
    svg.style.width = "100%";
    svg.style.height = "auto";
    svg.style.background = "#040b16";
    svg.style.borderRadius = "8px";
    svg.style.border = "1px solid #1e3760";

    const defs = document.createElementNS(ns, "defs");
    defs.innerHTML = `
      <linearGradient id="riverGrad" x1="0" y1="0" x2="1" y2="0">
        <stop offset="0%" stop-color="#072540"/>
        <stop offset="50%" stop-color="#0a365c"/>
        <stop offset="100%" stop-color="#072540"/>
      </linearGradient>
      <marker id="arrowCyan" markerWidth="8" markerHeight="8" refX="6" refY="3" orient="auto">
        <path d="M0,0 L0,6 L7,3 z" fill="#22d3ee"/>
      </marker>
    `;
    svg.appendChild(defs);

    // Godavari River Band
    const river = document.createElementNS(ns, "path");
    river.setAttribute("d", "M0,275 Q240,255 480,278 T960,270 L960,322 Q720,335 480,315 T0,325 Z");
    river.setAttribute("fill", "url(#riverGrad)");
    river.setAttribute("stroke", "#1e5685");
    river.setAttribute("stroke-width", "1.5");
    svg.appendChild(river);

    const rText = document.createElementNS(ns, "text");
    rText.setAttribute("x", "480");
    rText.setAttribute("y", "303");
    rText.setAttribute("text-anchor", "middle");
    rText.setAttribute("fill", "#67e8f9");
    rText.setAttribute("font-size", "12");
    rText.setAttribute("letter-spacing", "5");
    rText.setAttribute("opacity", "0.75");
    rText.textContent = "RIVER GODAVARI — MONITORED CORRIDOR";
    svg.appendChild(rText);

    // Pathways
    pathways.forEach(p => {
      const a = zonePos[p.from_zone];
      const b = zonePos[p.to_zone];
      if (!a || !b) return;
      const zmA = zoneMetrics[p.from_zone] || {};
      const zmB = zoneMetrics[p.to_zone] || {};
      const rLvl = (zmA.risk_level === "CRITICAL" || zmB.risk_level === "CRITICAL")
        ? "CRITICAL"
        : ((zmA.risk_level === "WARNING" || zmB.risk_level === "WARNING") ? "WARNING" : "NORMAL");
      const line = document.createElementNS(ns, "line");
      line.setAttribute("x1", a[0]); line.setAttribute("y1", a[1]);
      line.setAttribute("x2", b[0]); line.setAttribute("y2", b[1]);
      line.setAttribute("stroke", rLvl === "NORMAL" ? "#2563eb" : this.riskColor(rLvl));
      line.setAttribute("stroke-width", p.is_narrow ? "2.5" : "3.5");
      if (p.is_narrow) line.setAttribute("stroke-dasharray", "5,4");
      line.setAttribute("opacity", "0.75");
      svg.appendChild(line);
    });

    // Ghat Containers & Zones
    ghats.forEach(g => {
      const b = g.twin_bounds || { x: 80, y: 90, w: 220, h: 160 };
      const isSel = g.ghat_id === selectedGhatId;
      const rCol = this.riskColor(g.risk_level);

      const grp = document.createElementNS(ns, "g");
      grp.style.cursor = "pointer";
      grp.addEventListener("click", () => onSelectGhat && onSelectGhat(g.ghat_id));

      const rect = document.createElementNS(ns, "rect");
      rect.setAttribute("x", b.x); rect.setAttribute("y", b.y);
      rect.setAttribute("width", b.w); rect.setAttribute("height", b.h);
      rect.setAttribute("rx", "10");
      rect.setAttribute("fill", isSel ? "rgba(34, 211, 238, 0.12)" : "rgba(15, 31, 58, 0.88)");
      rect.setAttribute("stroke", isSel ? "#22d3ee" : rCol);
      rect.setAttribute("stroke-width", isSel ? "2.5" : "1.6");
      grp.appendChild(rect);

      const title = document.createElementNS(ns, "text");
      title.setAttribute("x", b.x + 10); title.setAttribute("y", b.y + 20);
      title.setAttribute("fill", "#f8fafc");
      title.setAttribute("font-size", "12.5");
      title.setAttribute("font-weight", "700");
      title.textContent = `${g.name}`;
      grp.appendChild(title);

      const sub = document.createElementNS(ns, "text");
      sub.setAttribute("x", b.x + 10); sub.setAttribute("y", b.y + 36);
      sub.setAttribute("fill", rCol);
      sub.setAttribute("font-size", "11");
      sub.setAttribute("font-weight", "600");
      sub.textContent = `Crowd: ${g.crowd_count} (${g.occupancy_pct}%) • ${g.risk_level}`;
      grp.appendChild(sub);

      // Zones inside ghat
      (g.raw_zones || []).forEach(z => {
        const zm = zoneMetrics[z.zone_id] || { people_count: 0, risk_level: "NORMAL" };
        const zCol = this.riskColor(zm.risk_level);
        const zc = document.createElementNS(ns, "circle");
        zc.setAttribute("cx", z.pos[0]); zc.setAttribute("cy", z.pos[1]);
        zc.setAttribute("r", z.type === "narrow_passage" ? "11" : "14");
        zc.setAttribute("fill", zCol);
        zc.setAttribute("fill-opacity", "0.22");
        zc.setAttribute("stroke", zCol);
        zc.setAttribute("stroke-width", "1.5");
        grp.appendChild(zc);

        const zl = document.createElementNS(ns, "text");
        zl.setAttribute("x", z.pos[0]); zl.setAttribute("y", z.pos[1] + 24);
        zl.setAttribute("text-anchor", "middle");
        zl.setAttribute("fill", "#cbd5e1");
        zl.setAttribute("font-size", "9.5");
        zl.textContent = `${z.name} (${zm.people_count})`;
        grp.appendChild(zl);
      });

      svg.appendChild(grp);
    });

    // Cameras + Movement Flow Arrows
    cameras.forEach(c => {
      const [cx, cy] = c.twin_pos || [150, 150];
      const active = c.processing_status === "PROCESSING";
      const rCol = active ? this.riskColor(c.risk_level) : "#64748b";

      const cg = document.createElementNS(ns, "g");
      cg.style.cursor = "pointer";
      cg.addEventListener("click", () => onSelectGhat && onSelectGhat(c.ghat_id));

      const dot = document.createElementNS(ns, "circle");
      dot.setAttribute("cx", cx); dot.setAttribute("cy", cy);
      dot.setAttribute("r", "7");
      dot.setAttribute("fill", active ? "#0ea5e9" : "#334155");
      dot.setAttribute("stroke", rCol);
      dot.setAttribute("stroke-width", "2");
      cg.appendChild(dot);

      const lbl = document.createElementNS(ns, "text");
      lbl.setAttribute("x", cx + 10); lbl.setAttribute("y", cy + 4);
      lbl.setAttribute("fill", "#38bdf8");
      lbl.setAttribute("font-size", "10");
      lbl.setAttribute("font-weight", "700");
      lbl.textContent = `${c.camera_id} [${c.people_count}]`;
      cg.appendChild(lbl);

      // Movement direction arrow if camera is moving crowd
      if (active && c.avg_speed_px_sec > 5) {
        const rad = ((c.dominant_angle_deg || 0) * Math.PI) / 180;
        const ax = cx + Math.cos(rad) * 26;
        const ay = cy + Math.sin(rad) * 26;
        const arr = document.createElementNS(ns, "line");
        arr.setAttribute("x1", cx); arr.setAttribute("y1", cy);
        arr.setAttribute("x2", ax); arr.setAttribute("y2", ay);
        arr.setAttribute("stroke", "#22d3ee");
        arr.setAttribute("stroke-width", "2");
        arr.setAttribute("marker-end", "url(#arrowCyan)");
        cg.appendChild(arr);
      }

      svg.appendChild(cg);
    });

    // LoRa Gateways (Diamonds)
    gateways.forEach(gw => {
      const [gx, gy] = gw.twin_pos || [100, 100];
      const col = gw.status === "ONLINE" ? "#22d3ee" : "#ef4444";
      const poly = document.createElementNS(ns, "polygon");
      poly.setAttribute("points", `${gx},${gy - 7} ${gx + 7},${gy} ${gx},${gy + 7} ${gx - 7},${gy}`);
      poly.setAttribute("fill", "#082f49");
      poly.setAttribute("stroke", col);
      poly.setAttribute("stroke-width", "1.8");
      svg.appendChild(poly);

      const t = document.createElementNS(ns, "text");
      t.setAttribute("x", gx + 9); t.setAttribute("y", gy + 3);
      t.setAttribute("fill", col);
      t.setAttribute("font-size", "9.5");
      t.textContent = gw.gateway_id;
      svg.appendChild(t);
    });

    // Sensors (Small squares)
    sensors.forEach(s => {
      const [sx, sy] = s.twin_pos || [100, 200];
      const col = s.health === "NOT_RESPONDING" ? "#ef4444" : (s.health === "WARNING" ? "#f59e0b" : "#4ade80");
      const sq = document.createElementNS(ns, "rect");
      sq.setAttribute("x", sx - 4); sq.setAttribute("y", sy - 4);
      sq.setAttribute("width", "8"); sq.setAttribute("height", "8");
      sq.setAttribute("fill", col);
      svg.appendChild(sq);
    });

    container.innerHTML = "";
    container.appendChild(svg);
  }
};
