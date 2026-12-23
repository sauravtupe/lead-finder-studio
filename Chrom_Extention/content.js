// content.js
// Injected into *://www.google.com/maps/* — on a startScrape request it
// auto-scrolls the results feed, extracts deduplicated leads up to a target
// count, streams live batches to the popup, and reports completion.

(() => {
  "use strict";

  // --- Config ---------------------------------------------------------------
  const RENDER_WAIT_MS = 1400; // beat for Maps to render newly loaded cards
  const PATIENCE = 6; // consecutive no-progress steps before concluding the end
  const MAX_STEPS = 400; // absolute safety ceiling on scroll iterations

  // --- Run state ------------------------------------------------------------
  let scraping = false;
  let stopRequested = false;

  // UI words that can appear as standalone labels and must not be mistaken
  // for a business category.
  const UI_WORDS = new Set([
    "open",
    "closed",
    "directions",
    "website",
    "call",
    "share",
    "save",
    "open now",
    "closes soon",
    "opens soon",
    "open 24 hours",
    "temporarily closed",
    "permanently closed",
  ]);

  /**
   * Safely run an extractor, returning null if anything is missing/throws.
   * @param {Function} fn
   * @returns {string|null}
   */
  function safe(fn) {
    try {
      const value = fn();
      return value == null || value === "" ? null : value;
    } catch (_e) {
      return null;
    }
  }

  /**
   * Resolve after a random delay to mimic human browsing cadence.
   * @returns {Promise<void>}
   */
  function randomDelay(min = 800, max = 2000) {
    const ms = Math.floor(Math.random() * (max - min + 1)) + min;
    return new Promise((resolve) => setTimeout(resolve, ms));
  }

  // --- Field extractors -----------------------------------------------------

  function getName(card) {
    return safe(() => {
      const link = card.querySelector("a[aria-label]");
      if (link && link.getAttribute("aria-label")) {
        return link.getAttribute("aria-label").trim();
      }
      const h3 = card.querySelector("h3");
      if (h3 && h3.textContent) return h3.textContent.trim();
      const cardLabel = card.getAttribute("aria-label");
      return cardLabel ? cardLabel.trim() : null;
    });
  }

  function getRating(card) {
    return safe(() => {
      // The star widget's aria-label is like "4.5 stars".
      const starSpan = card.querySelector('span[aria-label*="star" i]');
      if (!starSpan) return null;
      const label = starSpan.getAttribute("aria-label") || "";
      const match = label.match(/[\d.]+/);
      return match ? match[0] : null;
    });
  }

  function getReviewCount(card) {
    return safe(() => {
      // Review count usually sits right after the rating, e.g. "(1,234)".
      const spans = Array.from(card.querySelectorAll("span"));
      for (const span of spans) {
        const text = (span.textContent || "").trim();
        if (/^\(?[\d,]+\)?$/.test(text) && /\d/.test(text) && !text.includes(".")) {
          return text.replace(/[(),]/g, "");
        }
      }
      return null;
    });
  }

  function getPhone(card) {
    return safe(() => {
      const phoneRe = /(\+?\d[\d\s().-]{7,}\d)/;
      const spans = Array.from(card.querySelectorAll("span"));
      for (const span of spans) {
        const text = (span.textContent || "").trim();
        const match = text.match(phoneRe);
        if (match) return match[0].trim();
      }
      return null;
    });
  }

  function getWebsite(card) {
    return safe(() => {
      const anchor =
        card.querySelector('a[data-value="Website"]') ||
        card.querySelector("a[data-value]") ||
        card.querySelector('a[href^="http"]:not([href*="google.com/maps"])');
      if (!anchor) return null;
      return anchor.getAttribute("href") || null;
    });
  }

  /**
   * Parse the "Category · Address" detail row that Maps renders under the name.
   * Returns { category, address } with either field null when unavailable.
   */
  function getCategoryAndAddress(card) {
    const out = { category: null, address: null };
    try {
      const nodes = Array.from(card.querySelectorAll("div, span"));
      for (const node of nodes) {
        const text = (node.textContent || "").trim();
        if (!text.includes("·")) continue;

        const parts = text
          .split("·")
          .map((s) => s.trim())
          .filter(Boolean);
        if (parts.length < 2) continue;

        const first = parts[0];
        const last = parts[parts.length - 1];

        // First segment should read like a category label, not a rating/UI word.
        const looksLikeCategory =
          /[A-Za-z]/.test(first) &&
          first.length <= 40 &&
          !/^\(?[\d.,]+\)?$/.test(first) &&
          !UI_WORDS.has(first.toLowerCase());

        if (looksLikeCategory) {
          out.category = first;
          // Address is typically the trailing segment with a number/street.
          out.address = /[A-Za-z0-9]/.test(last) ? last : null;
          return out;
        }
      }
    } catch (_e) {
      /* fall through to nulls */
    }
    return out;
  }

  // --- Card collection ------------------------------------------------------

  function getCards(feed) {
    let cards = Array.from(feed.querySelectorAll('div[role="article"]'));
    if (cards.length === 0) cards = Array.from(feed.children);
    return cards;
  }

  function wait(ms) {
    return new Promise((resolve) => setTimeout(resolve, ms));
  }

  // Drive the results feed to its bottom so Maps lazy-loads the next page.
  // Scrolling the last card into view is what actually fires Maps' loader.
  function scrollToBottom(feed) {
    const cards = getCards(feed);
    const last = cards[cards.length - 1];
    if (last && last.scrollIntoView) {
      last.scrollIntoView({ block: "end" });
    }
    feed.scrollTop = feed.scrollHeight;
  }

  // Bump the scroll position up a little so the next scroll-to-bottom counts
  // as real movement and re-fires Maps' lazy-load trigger (it ignores scrolls
  // that don't change position).
  function nudge(feed) {
    feed.scrollTop = Math.max(0, feed.scrollHeight - 800);
  }

  // True once Google reports there is nothing more to load. Covers the curly
  // and straight apostrophe variants of "You've reached the end of the list."
  function reachedEnd(feed) {
    const text = (feed.textContent || "").toLowerCase();
    return (
      text.includes("reached the end of the list") ||
      text.includes("no results found")
    );
  }

  function emitBatch(fresh, total) {
    chrome.runtime.sendMessage({ action: "countUpdate", leads: fresh, total });
  }

  /**
   * Extract not-yet-seen leads from the current DOM.
   * @returns {Array<object>} only the NEW leads found this pass
   */
  function extractNew(feed, results, seen) {
    const fresh = [];
    for (const card of getCards(feed)) {
      const name = getName(card);
      const rating = getRating(card);
      const phone = getPhone(card);

      // Skip structural/empty nodes that yielded nothing useful.
      if (!name && !rating && !phone) continue;

      // Deduplicate on name (only reliably unique field per card).
      if (name) {
        if (seen.has(name)) continue;
        seen.add(name);
      }

      const ca = getCategoryAndAddress(card);
      const lead = {
        name: name,
        phone: phone,
        category: ca.category,
        address: ca.address,
        rating: rating,
        reviewCount: getReviewCount(card),
        website: getWebsite(card),
        email: null, // not exposed on Maps cards — requires visiting the site
      };

      results.push(lead);
      fresh.push(lead);
    }
    return fresh;
  }

  function sendComplete(results) {
    chrome.storage.local.set({ leads: results });
    chrome.runtime.sendMessage({ action: "scrapeComplete", leads: results });
  }

  // --- Auto-scroll orchestration --------------------------------------------

  async function autoScrape(target) {
    const feed = document.querySelector('div[role="feed"]');
    if (!feed) {
      sendComplete([]);
      return;
    }

    const results = [];
    const seen = new Set();

    // Capture whatever is already rendered before the first scroll.
    let fresh = extractNew(feed, results, seen);
    emitBatch(fresh, results.length);

    let steps = 0;
    let noProgress = 0; // consecutive cycles with neither new leads nor growth
    let lastHeight = feed.scrollHeight;
    let lastCount = results.length;

    // Keep scrolling until we hit the target, Google says there's no more, or
    // we genuinely stall for several patient retries. The step cap is only a
    // safety ceiling — normal completion comes from target / end-of-list.
    while (!stopRequested && results.length < target && steps < MAX_STEPS) {
      steps++;

      // Push the feed to its bottom so Maps lazy-loads the next batch, then
      // give it a beat to render the newly fetched cards.
      scrollToBottom(feed);
      await wait(RENDER_WAIT_MS);
      if (stopRequested) break;

      // Collect any newly rendered cards and stream this batch live.
      fresh = extractNew(feed, results, seen);
      if (fresh.length) emitBatch(fresh, results.length);

      // Progress = more leads collected OR the feed grew taller (still loading).
      const grew = feed.scrollHeight > lastHeight;
      const gained = results.length > lastCount;
      if (grew || gained) {
        noProgress = 0;
        lastHeight = feed.scrollHeight;
        lastCount = results.length;
      } else {
        // No movement: nudge the scroll to re-fire Maps' loader and give a
        // slow network extra time before counting this as a real stall.
        noProgress++;
        nudge(feed);
        await wait(RENDER_WAIT_MS);
        fresh = extractNew(feed, results, seen);
        if (fresh.length) {
          emitBatch(fresh, results.length);
          noProgress = 0;
          lastCount = results.length;
        }
      }

      // Definitive end (Google's sentinel) wins immediately; otherwise stop
      // only after PATIENCE consecutive no-progress cycles.
      if (reachedEnd(feed)) break;
      if (noProgress >= PATIENCE) break;

      // Human-like jitter between scroll cycles.
      await randomDelay(800, 1800);
    }

    // Trim to the requested target and finish with everything collected.
    const final = results.slice(0, target);
    scraping = false;
    sendComplete(final);
  }

  // --- Messaging ------------------------------------------------------------

  chrome.runtime.onMessage.addListener((request, _sender, sendResponse) => {
    if (!request || !request.action) return;

    if (request.action === "ping") {
      // Readiness handshake for the popup.
      sendResponse({ ready: true });
      return; // synchronous response
    }

    if (request.action === "startScrape") {
      if (scraping) return; // ignore overlapping runs
      const target = Math.max(1, parseInt(request.target, 10) || 20);
      stopRequested = false;
      scraping = true;
      autoScrape(target);
      return; // results delivered via broadcast messages
    }

    if (request.action === "stopScrape") {
      // Halt the scroll loop on its next checkpoint.
      stopRequested = true;
      return;
    }
  });
})();
