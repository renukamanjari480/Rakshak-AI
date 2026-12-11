// Zero-dependency Canvas/SVG chart renderers for offline-safe RAKSHAK AI visualization

window.RakshakCharts = {
  drawLineChart(canvas, labels, seriesList, emptyText = "No processed telemetry recorded yet") {
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    const w = canvas.width = canvas.clientWidth || 560;
    const h = canvas.height = 220;
    ctx.clearRect(0, 0, w, h);

    ctx.fillStyle = "#f8fafc";
    ctx.fillRect(0, 0, w, h);

    if (!labels || labels.length === 0) {
      ctx.fillStyle = "#64748b";
      ctx.font = "13px Segoe UI";
      ctx.textAlign = "center";
      ctx.fillText(emptyText, w / 2, h / 2);
      return;
    }

    const padL = 42, padR = 16, padT = 24, padB = 28;
    const plotW = w - padL - padR;
    const plotH = h - padT - padB;

    let maxV = 10;
    seriesList.forEach(s => s.data.forEach(v => { if (v > maxV) maxV = v; }));
    maxV = Math.ceil(maxV * 1.15);

    ctx.strokeStyle = "#cbd5e1";
    ctx.lineWidth = 1;
    ctx.fillStyle = "#475569";
    ctx.font = "10.5px Segoe UI";
    ctx.textAlign = "right";
    for (let i = 0; i <= 4; i++) {
      const y = padT + (plotH * i) / 4;
      const val = Math.round(maxV * (1 - i / 4));
      ctx.beginPath(); ctx.moveTo(padL, y); ctx.lineTo(w - padR, y); ctx.stroke();
      ctx.fillText(String(val), padL - 6, y + 3);
    }

    let lx = padL;
    ctx.textAlign = "left";
    seriesList.forEach(s => {
      ctx.fillStyle = s.color;
      ctx.fillRect(lx, 7, 10, 8);
      ctx.fillStyle = "#0f172a";
      ctx.fillText(s.label, lx + 14, 15);
      lx += ctx.measureText(s.label).width + 32;
    });

    const n = labels.length;
    seriesList.forEach(s => {
      ctx.strokeStyle = s.color;
      ctx.lineWidth = 2.2;
      ctx.beginPath();
      s.data.forEach((v, idx) => {
        const x = padL + (n === 1 ? plotW / 2 : (idx / (n - 1)) * plotW);
        const y = padT + plotH - (v / maxV) * plotH;
        if (idx === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
      });
      ctx.stroke();
    });

    ctx.fillStyle = "#475569";
    ctx.textAlign = "center";
    const step = Math.max(1, Math.floor(n / 5));
    for (let i = 0; i < n; i += step) {
      const x = padL + (n === 1 ? plotW / 2 : (i / (n - 1)) * plotW);
      ctx.fillText(labels[i], x, h - 8);
    }
  },

  drawBarChart(canvas, items, emptyText = "No data recorded yet") {
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    const w = canvas.width = canvas.clientWidth || 460;
    const h = canvas.height = 220;
    ctx.clearRect(0, 0, w, h);
    ctx.fillStyle = "#f8fafc";
    ctx.fillRect(0, 0, w, h);

    if (!items || items.length === 0) {
      ctx.fillStyle = "#64748b";
      ctx.font = "13px Segoe UI";
      ctx.textAlign = "center";
      ctx.fillText(emptyText, w / 2, h / 2);
      return;
    }

    const padL = 40, padR = 14, padT = 18, padB = 40;
    const plotW = w - padL - padR;
    const plotH = h - padT - padB;
    const maxV = Math.max(5, ...items.map(i => i.value)) * 1.15;
    const barW = Math.min(48, (plotW / items.length) * 0.6);
    const gap = plotW / items.length;

    ctx.strokeStyle = "#cbd5e1";
    ctx.beginPath(); ctx.moveTo(padL, padT + plotH); ctx.lineTo(w - padR, padT + plotH); ctx.stroke();

    items.forEach((it, idx) => {
      const x = padL + idx * gap + (gap - barW) / 2;
      const bh = (it.value / maxV) * plotH;
      const y = padT + plotH - bh;
      ctx.fillStyle = it.color || "#0284c7";
      ctx.fillRect(x, y, barW, bh);

      ctx.fillStyle = "#0f172a";
      ctx.font = "11px Segoe UI";
      ctx.textAlign = "center";
      ctx.fillText(String(it.value), x + barW / 2, y - 4);

      ctx.fillStyle = "#475569";
      ctx.font = "10px Segoe UI";
      const lbl = it.label.length > 13 ? it.label.slice(0, 12) + "…" : it.label;
      ctx.fillText(lbl, x + barW / 2, h - 14);
    });
  }
};
