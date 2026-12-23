// popup.js
// Input-driven orchestration: reads category/city/count, navigates the active
// tab to a Maps search, kicks off scraping in content.js, reflects live
// progress, and exports collected leads as a styled .xlsx workbook.

(() => {
  "use strict";

  // --- Element refs ---------------------------------------------------------
  const categoryEl = document.getElementById("category");
  const cityEl = document.getElementById("city");
  const countEl = document.getElementById("count");

  const scrapeBtn = document.getElementById("scrapeBtn");
  const stopBtn = document.getElementById("stopBtn");
  const csvBtn = document.getElementById("csvBtn");

  const statusBadge = document.getElementById("statusBadge");
  const leadCount = document.getElementById("leadCount");
  const leadTarget = document.getElementById("leadTarget");
  const resultsBody = document.getElementById("resultsBody");

  // --- State ----------------------------------------------------------------
  let leads = []; // all collected leads this run
  let target = 20; // requested count
  let meta = { city: "", category: "" };

  // --- UI helpers -----------------------------------------------------------

  function setStatus(text, cls) {
    statusBadge.textContent = text;
    statusBadge.className = "badge " + cls;
  }

  function setCounter() {
    leadCount.textContent = String(leads.length);
    leadTarget.textContent = String(target);
    csvBtn.disabled = leads.length === 0;
  }

  function validateInputs() {
    const ok =
      categoryEl.value.trim() !== "" &&
      cityEl.value.trim() !== "" &&
      countEl.value.trim() !== "";
    scrapeBtn.disabled = !ok;
  }

  function escapeHtml(value) {
    return String(value == null ? "" : value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function clearTable() {
    resultsBody.innerHTML =
      '<tr><td class="empty" colspan="6">No leads yet — fill the fields and hit Scrape</td></tr>';
  }

  function rowHtml(l) {
    const name = escapeHtml(l.name || "—");
    const phone = escapeHtml(l.phone || "—");
    const category = escapeHtml(l.category || "—");
    const address = escapeHtml(l.address || "—");
    const rating = escapeHtml(l.rating || "—");
    const website = l.website
      ? `<a href="${escapeHtml(l.website)}" target="_blank" title="${escapeHtml(l.website)}">link</a>`
      : "—";
    return (
      `<tr><td title="${name}">${name}</td>` +
      `<td title="${phone}">${phone}</td>` +
      `<td title="${category}">${category}</td>` +
      `<td title="${address}">${address}</td>` +
      `<td>${rating}</td>` +
      `<td>${website}</td></tr>`
    );
  }

  // Append a batch of new leads to the live table.
  function appendRows(newLeads) {
    if (!newLeads || !newLeads.length) return;
    // Drop the placeholder row on first real data.
    const placeholder = resultsBody.querySelector("td.empty");
    if (placeholder) resultsBody.innerHTML = "";
    resultsBody.insertAdjacentHTML("beforeend", newLeads.map(rowHtml).join(""));
  }

  // Re-render the whole table from `leads` (used on restore / completion).
  function renderAll() {
    if (!leads.length) {
      clearTable();
      return;
    }
    resultsBody.innerHTML = leads.map(rowHtml).join("");
  }

  function persist() {
    chrome.storage.local.set({ leads, target, meta });
  }

  // --- Scrape flow ----------------------------------------------------------

  scrapeBtn.addEventListener("click", () => {
    const category = categoryEl.value.trim();
    const city = cityEl.value.trim();
    target = Math.max(1, Math.min(200, parseInt(countEl.value, 10) || 20));

    meta = { city, category };
    leads = [];
    setCounter();
    clearTable();

    // Build the Maps search URL (encode the full "<category> in <city>" query).
    const query = encodeURIComponent(`${category} in ${city}`);
    const url = `https://www.google.com/maps/search/${query}`;

    scrapeBtn.disabled = true;
    stopBtn.disabled = false;
    csvBtn.disabled = true;
    setStatus("Searching...", "searching");

    chrome.tabs.query({ active: true, currentWindow: true }, (tabs) => {
      const tab = tabs && tabs[0];
      if (!tab) {
        // No active tab to drive - open a fresh one instead.
        chrome.tabs.create({ url }, (created) => waitThenScrape(created.id));
        return;
      }
      chrome.tabs.update(tab.id, { url }, () => waitThenScrape(tab.id));
    });
  });

  // Wait for the Maps tab to finish loading, then hand off to content.js.
  function waitThenScrape(tabId) {
    const onUpdated = (id, info) => {
      if (id === tabId && info.status === "complete") {
        chrome.tabs.onUpdated.removeListener(onUpdated);
        // Maps renders the feed a beat after 'complete' - give it a moment,
        // then ping the content script until it answers before scraping.
        setTimeout(() => pingThenStart(tabId, 15), 1200);
      }
    };
    chrome.tabs.onUpdated.addListener(onUpdated);
  }

  // Ensure the content script is alive (ping/ack) before sending startScrape.
  function pingThenStart(tabId, attemptsLeft) {
    chrome.tabs.sendMessage(tabId, { action: "ping" }, (resp) => {
      if (chrome.runtime.lastError || !resp) {
        if (attemptsLeft > 0) {
          setTimeout(() => pingThenStart(tabId, attemptsLeft - 1), 700);
        } else {
          setStatus("Tab not ready", "ready");
          scrapeBtn.disabled = false;
          stopBtn.disabled = true;
        }
        return;
      }
      chrome.tabs.sendMessage(tabId, { action: "startScrape", target });
      setStatus("Scraping...", "scraping");
    });
  }

  stopBtn.addEventListener("click", () => {
    chrome.tabs.query({ active: true, currentWindow: true }, (tabs) => {
      if (tabs && tabs[0] && tabs[0].id != null) {
        chrome.tabs.sendMessage(tabs[0].id, { action: "stopScrape" });
      }
    });
    scrapeBtn.disabled = false;
    stopBtn.disabled = true;
    setStatus("Ready", "ready");
  });

  // --- Export helpers -------------------------------------------------------

  // Normalize a value for output: drop non-breaking spaces / control chars and
  // collapse whitespace so cells are clean (this removes the stray non-breaking
  // space artifacts that came from Google Maps' markup).
  function clean(value) {
    if (value == null) return "";
    return String(value)
      .replace(/\u00a0/g, " ") // non-breaking space -> normal space
      .replace(/[\u0000-\u001f\u007f]+/g, " ") // strip control characters
      .replace(/\s+/g, " ") // collapse whitespace runs
      .trim();
  }

  function xmlEscape(s) {
    return s
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&apos;");
  }

  function safeFilePart(s) {
    return (
      String(s || "data")
        .trim()
        .toLowerCase()
        .replace(/[^a-z0-9]+/g, "_")
        .replace(/^_+|_+$/g, "") || "data"
    );
  }

  function triggerDownload(blob, filename) {
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  // --- Minimal ZIP writer (stored / no compression) -------------------------
  // XLSX is a ZIP of XML parts. Stored entries keep this dependency-free while
  // remaining fully valid for Excel and Google Sheets.

  const CRC_TABLE = (() => {
    const table = new Uint32Array(256);
    for (let n = 0; n < 256; n++) {
      let c = n;
      for (let k = 0; k < 8; k++) {
        c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
      }
      table[n] = c >>> 0;
    }
    return table;
  })();

  function crc32(bytes) {
    let c = 0xffffffff;
    for (let i = 0; i < bytes.length; i++) {
      c = CRC_TABLE[(c ^ bytes[i]) & 0xff] ^ (c >>> 8);
    }
    return (c ^ 0xffffffff) >>> 0;
  }

  function zipStore(files) {
    const enc = new TextEncoder();
    const u16 = (n) => [n & 0xff, (n >>> 8) & 0xff];
    const u32 = (n) => [
      n & 0xff,
      (n >>> 8) & 0xff,
      (n >>> 16) & 0xff,
      (n >>> 24) & 0xff,
    ];

    const chunks = [];
    const central = [];
    let offset = 0;
    const DOS_DATE = 0x21; // 1980-01-01, a valid placeholder date

    for (const file of files) {
      const name = enc.encode(file.name);
      const data = file.data;
      const crc = crc32(data);

      // Local file header + name + data.
      const local = [].concat(
        u32(0x04034b50), u16(20), u16(0), u16(0), u16(0), u16(DOS_DATE),
        u32(crc), u32(data.length), u32(data.length),
        u16(name.length), u16(0)
      );
      chunks.push(new Uint8Array(local), name, data);

      // Central directory record (collected, written after all entries).
      const cd = [].concat(
        u32(0x02014b50), u16(20), u16(20), u16(0), u16(0), u16(0), u16(DOS_DATE),
        u32(crc), u32(data.length), u32(data.length),
        u16(name.length), u16(0), u16(0), u16(0), u16(0),
        u32(0), u32(offset)
      );
      central.push(new Uint8Array(cd), name);

      offset += local.length + name.length + data.length;
    }

    const cdStart = offset;
    let cdSize = 0;
    for (const part of central) cdSize += part.length;
    for (const part of central) chunks.push(part);

    const end = [].concat(
      u32(0x06054b50), u16(0), u16(0),
      u16(files.length), u16(files.length),
      u32(cdSize), u32(cdStart), u16(0)
    );
    chunks.push(new Uint8Array(end));

    let total = 0;
    for (const ch of chunks) total += ch.length;
    const out = new Uint8Array(total);
    let p = 0;
    for (const ch of chunks) {
      out.set(ch, p);
      p += ch.length;
    }
    return out;
  }

  // --- XLSX builder ---------------------------------------------------------

  // Column order, header label, width (Excel units), source key, and type.
  const XLSX_COLUMNS = [
    { header: "Name", width: 34, key: "name" },
    { header: "Phone", width: 20, key: "phone" },
    { header: "Category", width: 24, key: "category" },
    { header: "Address", width: 44, key: "address" },
    { header: "Rating", width: 9, key: "rating", numeric: true },
    { header: "Website", width: 52, key: "website" },
    { header: "Email", width: 26, key: "email" },
  ];

  function colLetter(index) {
    let n = index + 1;
    let s = "";
    while (n > 0) {
      const m = (n - 1) % 26;
      s = String.fromCharCode(65 + m) + s;
      n = Math.floor((n - 1) / 26);
    }
    return s;
  }

  const XLSX_CONTENT_TYPES =
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>' +
    '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">' +
    '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>' +
    '<Default Extension="xml" ContentType="application/xml"/>' +
    '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>' +
    '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>' +
    '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>' +
    "</Types>";

  const XLSX_ROOT_RELS =
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>' +
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">' +
    '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>' +
    "</Relationships>";

  const XLSX_WORKBOOK =
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>' +
    '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">' +
    '<sheets><sheet name="Leads" sheetId="1" r:id="rId1"/></sheets>' +
    "</workbook>";

  const XLSX_WORKBOOK_RELS =
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>' +
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">' +
    '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>' +
    '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>' +
    "</Relationships>";

  // Default style (0) + bold white header on a dark-blue fill (1).
  const XLSX_STYLES =
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>' +
    '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">' +
    '<fonts count="2">' +
    '<font><sz val="11"/><name val="Calibri"/></font>' +
    '<font><b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="Calibri"/></font>' +
    "</fonts>" +
    '<fills count="3">' +
    '<fill><patternFill patternType="none"/></fill>' +
    '<fill><patternFill patternType="gray125"/></fill>' +
    '<fill><patternFill patternType="solid"><fgColor rgb="FF1F4E78"/><bgColor indexed="64"/></patternFill></fill>' +
    "</fills>" +
    '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>' +
    '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>' +
    '<cellXfs count="2">' +
    '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>' +
    '<xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1" applyAlignment="1"><alignment vertical="center"/></xf>' +
    "</cellXfs>" +
    "</styleSheet>";

  function buildSheetXml(rows) {
    let cols = "<cols>";
    XLSX_COLUMNS.forEach((c, i) => {
      cols += `<col min="${i + 1}" max="${i + 1}" width="${c.width}" customWidth="1"/>`;
    });
    cols += "</cols>";

    // Styled header row.
    let body = '<row r="1">';
    XLSX_COLUMNS.forEach((c, i) => {
      body += `<c r="${colLetter(i)}1" s="1" t="inlineStr"><is><t>${xmlEscape(c.header)}</t></is></c>`;
    });
    body += "</row>";

    // Data rows.
    let rowNum = 1;
    for (const lead of rows) {
      rowNum++;
      body += `<row r="${rowNum}">`;
      XLSX_COLUMNS.forEach((c, i) => {
        const ref = `${colLetter(i)}${rowNum}`;
        const val = clean(lead[c.key]);
        if (c.numeric) {
          const num = parseFloat(val);
          body += isNaN(num) ? `<c r="${ref}"/>` : `<c r="${ref}"><v>${num}</v></c>`;
        } else if (val === "") {
          body += `<c r="${ref}"/>`;
        } else {
          body += `<c r="${ref}" t="inlineStr"><is><t xml:space="preserve">${xmlEscape(val)}</t></is></c>`;
        }
      });
      body += "</row>";
    }

    const lastCol = colLetter(XLSX_COLUMNS.length - 1);
    return (
      '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>' +
      '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">' +
      '<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>' +
      '<sheetFormatPr defaultRowHeight="15"/>' +
      cols +
      "<sheetData>" + body + "</sheetData>" +
      `<autoFilter ref="A1:${lastCol}${rowNum}"/>` +
      "</worksheet>"
    );
  }

  function buildXlsx(rows) {
    const enc = new TextEncoder();
    const files = [
      { name: "[Content_Types].xml", data: enc.encode(XLSX_CONTENT_TYPES) },
      { name: "_rels/.rels", data: enc.encode(XLSX_ROOT_RELS) },
      { name: "xl/workbook.xml", data: enc.encode(XLSX_WORKBOOK) },
      { name: "xl/_rels/workbook.xml.rels", data: enc.encode(XLSX_WORKBOOK_RELS) },
      { name: "xl/styles.xml", data: enc.encode(XLSX_STYLES) },
      { name: "xl/worksheets/sheet1.xml", data: enc.encode(buildSheetXml(rows)) },
    ];
    return zipStore(files);
  }

  csvBtn.addEventListener("click", () => {
    if (!leads.length) return;
    const bytes = buildXlsx(leads);
    const blob = new Blob([bytes], {
      type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    });
    const fname = `maps_leads_${safeFilePart(meta.city)}_${safeFilePart(meta.category)}.xlsx`;
    triggerDownload(blob, fname);
  });

  // --- Messages from content.js --------------------------------------------

  chrome.runtime.onMessage.addListener((message) => {
    if (!message || !message.action) return;

    if (message.action === "countUpdate") {
      // Append only this batch's new leads to keep the table in sync.
      if (Array.isArray(message.leads) && message.leads.length) {
        leads = leads.concat(message.leads);
        appendRows(message.leads);
      }
      if (typeof message.total === "number") {
        leadCount.textContent = String(message.total);
      } else {
        leadCount.textContent = String(leads.length);
      }
      csvBtn.disabled = leads.length === 0;
      persist();
    } else if (message.action === "scrapeComplete") {
      // Authoritative full set - replace and re-render.
      if (Array.isArray(message.leads)) leads = message.leads;
      setCounter();
      renderAll();
      csvBtn.disabled = leads.length === 0;
      scrapeBtn.disabled = false;
      stopBtn.disabled = true;
      setStatus("Done ✅", "done");
      persist();
    }
  });

  // --- Init -----------------------------------------------------------------

  ["input", "change"].forEach((evt) => {
    categoryEl.addEventListener(evt, validateInputs);
    cityEl.addEventListener(evt, validateInputs);
    countEl.addEventListener(evt, validateInputs);
  });

  // Restore the last run so reopening the popup keeps results/count.
  chrome.storage.local.get(["leads", "target", "meta"], (data) => {
    if (data) {
      if (typeof data.target === "number") target = data.target;
      if (data.meta) {
        meta = data.meta;
        if (meta.category) categoryEl.value = meta.category;
        if (meta.city) cityEl.value = meta.city;
      }
      if (Array.isArray(data.leads)) leads = data.leads;
    }
    countEl.value = String(target);
    setCounter();
    renderAll();
    validateInputs();
  });
})();
