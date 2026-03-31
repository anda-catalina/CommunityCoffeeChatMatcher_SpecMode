/**
 * Anda's Coffee Chat Matcher — Nav Bar Event Picker
 *
 * Wires up the Match and Results nav links as event-picker dropdowns.
 * When clicked, fetches GET /events and shows a dropdown to pick an
 * event, then navigates to the target page with ?event_id=X.
 */

/* global fetch */

(function initNavEventPickers() {
  var API_BASE_URL = window.COFFEE_CHAT_API_URL || "";

  /**
   * Format an ISO date string to a short locale date.
   * @param {string} isoStr - ISO 8601 date string.
   * @returns {string} Formatted date or "—".
   */
  function formatDate(isoStr) {
    if (!isoStr) return "—";
    try {
      return new Date(isoStr).toLocaleDateString(undefined, {
        year: "numeric",
        month: "short",
        day: "numeric",
      });
    } catch (e) {
      return "—";
    }
  }

  /**
   * Close any open nav dropdown.
   */
  function closeDropdown() {
    var existing = document.querySelector(".nav-event-dropdown");
    if (existing) existing.remove();
  }

  /**
   * Show an event picker dropdown below the clicked nav link.
   * @param {HTMLElement} anchor - The nav link element.
   * @param {string} targetPage - The page to navigate to (e.g. "match.html").
   */
  async function showEventPicker(anchor, targetPage) {
    closeDropdown();

    var dropdown = document.createElement("div");
    dropdown.className = "nav-event-dropdown";
    dropdown.innerHTML = '<div class="nav-event-dropdown-loading">Loading…</div>';

    // Position below the anchor
    var rect = anchor.getBoundingClientRect();
    dropdown.style.position = "fixed";
    dropdown.style.top = rect.bottom + 4 + "px";
    dropdown.style.left = Math.max(4, rect.left) + "px";
    dropdown.style.minWidth = "320px";
    document.body.appendChild(dropdown);

    try {
      var response = await fetch(API_BASE_URL + "/events");
      if (!response.ok) throw new Error("HTTP " + response.status);
      var data = await response.json();
      var events = data.events || [];

      dropdown.innerHTML = "";

      if (events.length === 0) {
        dropdown.innerHTML = '<div class="nav-event-dropdown-empty">No events yet</div>';
        return;
      }

      // Sort newest first
      events.sort(function(a, b) {
        return (b.created_at || "").localeCompare(a.created_at || "");
      });

      var title = document.createElement("div");
      title.className = "nav-event-dropdown-title";
      title.textContent = "Pick an event";
      dropdown.appendChild(title);

      events.forEach(function(evt) {
        var item = document.createElement("a");
        item.className = "nav-event-dropdown-item";
        item.href = targetPage + "?event_id=" + encodeURIComponent(evt.event_id);

        var statusIcon = "●";
        if (evt.status === "matched") statusIcon = "✓";
        else if (evt.status === "archived") statusIcon = "▪";

        item.innerHTML =
          '<span class="nav-event-dropdown-name">' + statusIcon + " " +
          escapeHtmlNav(evt.event_name || "Unnamed") + "</span>" +
          '<span class="nav-event-dropdown-date">' + formatDate(evt.created_at) + "</span>";

        item.addEventListener("click", function() { closeDropdown(); });
        dropdown.appendChild(item);
      });
    } catch (err) {
      dropdown.innerHTML = '<div class="nav-event-dropdown-empty">Unable to load events</div>';
    }
  }

  /**
   * Escape HTML for safe rendering.
   * @param {string} str - Raw string.
   * @returns {string} HTML-safe string.
   */
  function escapeHtmlNav(str) {
    var div = document.createElement("div");
    div.appendChild(document.createTextNode(str));
    return div.innerHTML;
  }

  // Wire up nav links
  var navLinks = document.querySelectorAll(".nav-bar .nav-link");
  navLinks.forEach(function(link) {
    var href = link.getAttribute("href") || "";
    if (href === "match.html" || href === "results.html") {
      link.addEventListener("click", function(e) {
        e.preventDefault();
        showEventPicker(link, href);
      });
    }
  });

  // Close dropdown on outside click
  document.addEventListener("click", function(e) {
    if (!e.target.closest(".nav-event-dropdown") && !e.target.closest(".nav-link")) {
      closeDropdown();
    }
  });
})();
