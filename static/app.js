/* Email Scraper — frontend logic */
(() => {
  "use strict";

  const $ = (sel) => document.querySelector(sel);
  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  // ---- elements -----------------------------------------------------
  const dropzone = $("#dropzone");
  const fileInput = $("#file-input");
  const fileChip = $("#file-chip");
  const fileName = $("#file-name");
  const fileSize = $("#file-size");
  const fileClear = $("#file-clear");
  const startBtn = $("#start-btn");
  const uploadForm = $("#upload-form");
  const uploadError = $("#upload-error");

  let selectedFile = null;
  let pollTimer = null;

  // ---- screen state machine ----------------------------------------
  function showScreen(id) {
    const next = document.getElementById(id);
    const current = document.querySelector(".screen.is-active");
    if (current === next) return;
    if (current && !reduceMotion) {
      current.classList.add("is-leaving");
      current.classList.remove("is-active");
      setTimeout(() => current.classList.remove("is-leaving"), 160);
    } else if (current) {
      current.classList.remove("is-active");
    }
    next.classList.add("is-active");
  }

  // ---- count-up animation ------------------------------------------
  function animateCount(el, to, duration = 600) {
    const from = parseInt(el.textContent, 10) || 0;
    if (reduceMotion || from === to) { el.textContent = to; return; }
    const start = performance.now();
    function tick(now) {
      const t = Math.min((now - start) / duration, 1);
      const eased = 1 - Math.pow(1 - t, 3); // ease-out cubic
      el.textContent = Math.round(from + (to - from) * eased);
      if (t < 1) requestAnimationFrame(tick);
    }
    requestAnimationFrame(tick);
  }

  // ---- file selection ----------------------------------------------
  const ACCEPTED = [".csv", ".xlsx", ".xls"];

  function humanSize(bytes) {
    if (bytes < 1024) return bytes + " B";
    if (bytes < 1048576) return (bytes / 1024).toFixed(1) + " KB";
    return (bytes / 1048576).toFixed(1) + " MB";
  }

  function setError(msg) {
    if (!msg) { uploadError.classList.add("hidden"); uploadError.textContent = ""; return; }
    uploadError.textContent = msg;
    uploadError.classList.remove("hidden");
  }

  function selectFile(file) {
    const ext = "." + (file.name.split(".").pop() || "").toLowerCase();
    if (!ACCEPTED.includes(ext)) {
      setError(`Unsupported file type "${ext}". Please use a CSV or Excel file.`);
      return;
    }
    setError(null);
    selectedFile = file;
    fileName.textContent = file.name;
    fileSize.textContent = humanSize(file.size);
    fileChip.classList.remove("hidden");
    fileChip.classList.add("show");
    startBtn.disabled = false;
  }

  function clearFile() {
    selectedFile = null;
    fileInput.value = "";
    fileChip.classList.add("hidden");
    fileChip.classList.remove("show");
    startBtn.disabled = true;
    setError(null);
  }

  fileInput.addEventListener("change", (e) => {
    if (e.target.files.length) selectFile(e.target.files[0]);
  });
  fileClear.addEventListener("click", clearFile);

  // drag & drop
  ["dragenter", "dragover"].forEach((evt) =>
    dropzone.addEventListener(evt, (e) => {
      e.preventDefault();
      dropzone.classList.add("is-dragover");
    })
  );
  ["dragleave", "drop"].forEach((evt) =>
    dropzone.addEventListener(evt, (e) => {
      e.preventDefault();
      if (evt === "dragleave" && dropzone.contains(e.relatedTarget)) return;
      dropzone.classList.remove("is-dragover");
    })
  );
  dropzone.addEventListener("drop", (e) => {
    if (e.dataTransfer.files.length) selectFile(e.dataTransfer.files[0]);
  });

  // ---- upload + processing -----------------------------------------
  uploadForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!selectedFile) return;

    const fd = new FormData();
    fd.append("file", selectedFile);
    startBtn.disabled = true;
    startBtn.textContent = "Uploading…";

    let data;
    try {
      const res = await fetch("/api/upload", { method: "POST", body: fd });
      data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Upload failed.");
    } catch (err) {
      setError(err.message || "Something went wrong uploading the file.");
      startBtn.disabled = false;
      startBtn.textContent = "Start scraping";
      return;
    }

    startBtn.textContent = "Start scraping";
    $("#p-total").textContent = data.total;
    $("#p-done").textContent = "0";
    $("#p-percent").textContent = "0%";
    $("#progress-bar").style.width = "0%";
    $("#p-found").textContent = "0";
    $("#p-failed").textContent = "0";
    showScreen("screen-processing");
    pollStatus(data.job_id);
  });

  function pollStatus(jobId) {
    clearInterval(pollTimer);
    pollTimer = setInterval(async () => {
      let s;
      try {
        s = await (await fetch(`/api/status/${jobId}`)).json();
      } catch { return; }

      $("#p-done").textContent = s.done;
      $("#p-percent").textContent = s.percent + "%";
      $("#progress-bar").style.width = s.percent + "%";
      animateCount($("#p-found"), s.found || 0, 400);
      animateCount($("#p-failed"), s.missing || 0, 400);

      if (s.status === "done") {
        clearInterval(pollTimer);
        loadResults(jobId);
      } else if (s.status === "error") {
        clearInterval(pollTimer);
        setError("Scraping failed: " + (s.error || "unknown error"));
        showScreen("screen-upload");
        startBtn.disabled = false;
      }
    }, 1000);
  }

  // ---- results ------------------------------------------------------
  async function loadResults(jobId) {
    const r = await (await fetch(`/api/results/${jobId}`)).json();

    showScreen("screen-results");
    animateCount($("#r-total"), r.total);
    animateCount($("#r-success"), r.success_count);
    animateCount($("#r-failed"), r.failed_count);

    renderTable($("#success-rows"), r.columns, r.success_preview);
    renderTable($("#failed-rows"), r.columns, r.failed_preview);

    // reveal cards + animated check + confetti
    const cards = document.querySelectorAll(".result-card");
    cards.forEach((c) => { c.classList.remove("reveal"); void c.offsetWidth; c.classList.add("reveal"); });
    const check = $(".check-path");
    check.classList.remove("draw"); void check.getBoundingClientRect(); check.classList.add("draw");
    if (r.success_count > 0) launchConfetti();

    // wire downloads
    $("#dl-success").onclick = () => downloadFile(jobId, "success", $("#dl-success"));
    $("#dl-failed").onclick = () => downloadFile(jobId, "failed", $("#dl-failed"));
  }

  function renderTable(tbody, columns, rows) {
    const table = tbody.closest("table");
    const thead = table.querySelector("thead");
    // show a compact set of columns: prefer name-ish, website, email, status
    const lower = columns.map((c) => c.toLowerCase());
    const pick = (...names) => {
      for (const n of names) { const i = lower.indexOf(n); if (i >= 0) return columns[i]; }
      return null;
    };
    const cols = [
      pick("name", "business_name", "company") || columns[0],
      pick("website"),
      pick("email"),
      pick("status"),
    ].filter(Boolean);

    thead.innerHTML = "<tr>" + cols.map((c) => `<th>${esc(c)}</th>`).join("") + "</tr>";
    tbody.innerHTML = "";
    if (!rows.length) {
      tbody.innerHTML = `<tr><td colspan="${cols.length}" class="text-center text-slate-400 py-6">No rows in this category 🎉</td></tr>`;
      return;
    }
    rows.forEach((row, i) => {
      const tr = document.createElement("tr");
      tr.innerHTML = cols.map((c) => `<td title="${esc(row[c])}">${esc(row[c])}</td>`).join("");
      tbody.appendChild(tr);
      if (reduceMotion) { tr.classList.add("row-in"); }
      else { tr.style.animationDelay = Math.min(i, 15) * 35 + "ms"; requestAnimationFrame(() => tr.classList.add("row-in")); }
    });
  }

  function esc(v) {
    if (v === null || v === undefined) return "";
    return String(v).replace(/[&<>"]/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[ch]));
  }

  async function downloadFile(jobId, kind, btn) {
    const label = btn.querySelector(".dl-label");
    const original = label.textContent;
    label.textContent = "Preparing…";
    btn.style.pointerEvents = "none";
    try {
      const res = await fetch(`/api/download/${jobId}/${kind}`);
      const blob = await res.blob();
      const dispo = res.headers.get("content-disposition") || "";
      const m = dispo.match(/filename="?([^"]+)"?/);
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = m ? m[1] : `${kind}.csv`;
      document.body.appendChild(a); a.click(); a.remove();
      URL.revokeObjectURL(a.href);
      label.textContent = "Downloaded ✓";
    } catch {
      label.textContent = "Failed — retry";
    }
    setTimeout(() => { label.textContent = original; btn.style.pointerEvents = ""; }, 1800);
  }

  // ---- restart ------------------------------------------------------
  $("#restart-btn").addEventListener("click", () => {
    clearFile();
    showScreen("screen-upload");
  });

  // ---- confetti (tiny, dependency-free) ----------------------------
  function launchConfetti() {
    if (reduceMotion) return;
    const canvas = $("#confetti");
    const ctx = canvas.getContext("2d");
    canvas.classList.remove("hidden");
    canvas.width = window.innerWidth;
    canvas.height = window.innerHeight;
    const colors = ["#4f46e5", "#10b981", "#f59e0b", "#6366f1", "#34d399"];
    const pieces = Array.from({ length: 120 }, () => ({
      x: Math.random() * canvas.width,
      y: -20 - Math.random() * canvas.height * 0.3,
      r: 4 + Math.random() * 5,
      c: colors[(Math.random() * colors.length) | 0],
      vx: -2 + Math.random() * 4,
      vy: 2 + Math.random() * 4,
      rot: Math.random() * Math.PI,
      vr: -0.2 + Math.random() * 0.4,
    }));
    const start = performance.now();
    function frame(now) {
      const elapsed = now - start;
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      pieces.forEach((p) => {
        p.x += p.vx; p.y += p.vy; p.vy += 0.05; p.rot += p.vr;
        ctx.save();
        ctx.translate(p.x, p.y); ctx.rotate(p.rot);
        ctx.fillStyle = p.c;
        ctx.fillRect(-p.r / 2, -p.r / 2, p.r, p.r * 0.6);
        ctx.restore();
      });
      if (elapsed < 2600) requestAnimationFrame(frame);
      else { ctx.clearRect(0, 0, canvas.width, canvas.height); canvas.classList.add("hidden"); }
    }
    requestAnimationFrame(frame);
  }
})();
