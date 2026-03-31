/**
 * Anda's Coffee Chat Matcher — Results Page Handler
 *
 * Fetches anonymized match results from GET /results and renders
 * avatar pictograms only (colored circles with initials + domain emojis).
 * No names or emails are displayed.
 *
 * Supports multi-tenancy via event_id URL parameter and archived
 * event viewing via event/ts URL parameters.
 */

/* global fetch */

// --- Configuration ---
var API_BASE_URL = window.COFFEE_CHAT_API_URL || "";

// --- Multi-tenancy: read event_id from URL ---

/**
 * Extract the event_id query parameter from the current URL.
 * @returns {string|null} The event_id value, or null if not present.
 */
function getEventIdFromUrl() {
  var params = new URLSearchParams(window.location.search);
  return params.get("event_id") || null;
}

/** @type {string|null} */
var eventId = getEventIdFromUrl();

// --- Domain emoji map ---
var DEFAULT_DOMAIN_EMOJI_MAP = {
  "Serverless": "⚡",
  "Conteneurs": "📦",
  "AI/ML": "🤖",
  "Sécurité": "🔒",
  "DevOps & CI/CD": "🔄",
  "Données & analytique": "📊",
  "Community Building": "🤝",
  "Développement de carrière": "🚀",
};
var DOMAIN_EMOJI_MAP = {};

/**
 * Fetch the event's domain config and build DOMAIN_EMOJI_MAP.
 * Falls back to DEFAULT_DOMAIN_EMOJI_MAP on failure.
 */
async function loadDomainEmojiMap() {
  if (!eventId) {
    DOMAIN_EMOJI_MAP = Object.assign({}, DEFAULT_DOMAIN_EMOJI_MAP);
    return;
  }
  try {
    var url = API_BASE_URL + "/event-config?event_id=" + encodeURIComponent(eventId);
    var resp = await fetch(url);
    if (!resp.ok) throw new Error("HTTP " + resp.status);
    var data = await resp.json();
    var domains = data.domains || [];
    if (domains.length === 0) {
      DOMAIN_EMOJI_MAP = Object.assign({}, DEFAULT_DOMAIN_EMOJI_MAP);
      return;
    }
    DOMAIN_EMOJI_MAP = {};
    domains.forEach(function(d) {
      if (d.emoji) {
        DOMAIN_EMOJI_MAP[d.name] = d.emoji;
      }
    });
  } catch (err) {
    DOMAIN_EMOJI_MAP = Object.assign({}, DEFAULT_DOMAIN_EMOJI_MAP);
  }
}

/**
 * Get domain emojis string for a list of domains.
 *
 * @param {string[]} domains - List of interest domain names.
 * @returns {string} Space-separated emoji string.
 */
function getDomainEmojis(domains) {
  return domains
    .map(function(d) { return DOMAIN_EMOJI_MAP[d] || ""; })
    .filter(Boolean)
    .join(" ");
}

// --- DOM references ---
var errorMessage = document.getElementById("errorMessage");
var loadingSpinner = document.getElementById("loadingSpinner");
var emptyState = document.getElementById("emptyState");
var matchList = document.getElementById("matchList");
var exportSection = document.getElementById("exportSection");
var exportCsvBtn = document.getElementById("exportCsvBtn");

// --- Message helpers ---
function showError(text) {
  errorMessage.textContent = text;
  errorMessage.classList.add("visible");
}

function hideError() {
  errorMessage.textContent = "";
  errorMessage.classList.remove("visible");
}

/**
 * Create an avatar pictogram element from pre-computed avatar data.
 * Uses initials and color directly from the API response.
 *
 * @param {object} avatarData - { attendee_id, initials, color, domains }.
 * @returns {HTMLElement} The avatar element.
 */
function createAvatarElement(avatarData) {
  var el = document.createElement("div");
  el.className = "avatar";
  el.setAttribute("aria-label", avatarData.initials + " avatar");

  var circle = document.createElement("div");
  circle.className = "avatar-circle";
  circle.style.backgroundColor = avatarData.color;
  circle.textContent = avatarData.initials;

  var emojis = document.createElement("div");
  emojis.className = "avatar-emojis";
  emojis.textContent = getDomainEmojis(avatarData.domains);

  el.appendChild(circle);
  el.appendChild(emojis);
  return el;
}

/**
 * Create shared domain tags element.
 *
 * @param {string[]} sharedDomains - List of shared domain names.
 * @returns {HTMLElement} Container with domain tag badges.
 */
function createSharedDomainTags(sharedDomains) {
  var container = document.createElement("div");
  container.className = "shared-domains";

  sharedDomains.forEach(function(domain) {
    var tag = document.createElement("span");
    tag.className = "shared-domain-tag";
    var emoji = DOMAIN_EMOJI_MAP[domain] || "";
    tag.textContent = emoji ? emoji + " " + domain : domain;
    container.appendChild(tag);
  });

  return container;
}

/**
 * Create a match pair card with coffee icon between two avatars
 * and shared domain tags below.
 *
 * @param {object} match - Match object from GET /results API.
 * @returns {HTMLElement} The match-pair element.
 */
function createMatchPairElement(match) {
  var card = document.createElement("div");
  card.className = "match-card";
  card.setAttribute("role", "listitem");

  var pair = document.createElement("div");
  pair.className = "match-pair-row";

  var avatar1 = createAvatarElement(match.attendee_1);
  var coffeeIcon = document.createElement("span");
  coffeeIcon.className = "coffee-icon";
  coffeeIcon.textContent = "☕";
  coffeeIcon.setAttribute("aria-hidden", "true");
  var avatar2 = createAvatarElement(match.attendee_2);

  pair.appendChild(avatar1);
  pair.appendChild(coffeeIcon);
  pair.appendChild(avatar2);
  card.appendChild(pair);

  if (match.shared_domains && match.shared_domains.length > 0) {
    card.appendChild(createSharedDomainTags(match.shared_domains));
  }

  return card;
}

/**
 * Escape a value for CSV output. Wraps in quotes if it contains
 * commas, quotes, or newlines, and doubles internal quotes.
 *
 * @param {string} val - The value to escape.
 * @returns {string} CSV-safe string.
 */
function csvEscape(val) {
  var str = String(val || "");
  if (str.indexOf(",") !== -1 || str.indexOf('"') !== -1 || str.indexOf("\n") !== -1) {
    return '"' + str.replace(/"/g, '""') + '"';
  }
  return str;
}

/**
 * Handle Export CSV button click on the results page.
 * Fetches full match data from GET /export-matches?event_id=X
 * and triggers a browser CSV download.
 */
async function handleExportCsv() {
  hideError();
  try {
    var url = API_BASE_URL + "/export-matches?event_id=" + encodeURIComponent(eventId);
    var response = await fetch(url);
    if (!response.ok) {
      throw new Error("HTTP " + response.status);
    }
    var data = await response.json();
    var matches = data.matches || [];

    if (matches.length === 0) {
      showError("No matches to export.");
      return;
    }

    var header = "match_id,attendee_1_name,attendee_1_email,attendee_2_name,attendee_2_email,shared_domains";
    var rows = matches.map(function(m) {
      return [
        csvEscape(m.match_id),
        csvEscape(m.attendee_1_name),
        csvEscape(m.attendee_1_email),
        csvEscape(m.attendee_2_name),
        csvEscape(m.attendee_2_email),
        csvEscape((m.shared_domains || []).join("; ")),
      ].join(",");
    });
    var csv = header + "\n" + rows.join("\n");

    var eventName = (data.event_name || "Coffee_Chat_Matcher").replace(/\s+/g, "_");
    var dateStr = new Date().toISOString().slice(0, 10);
    var filename = "matches_" + eventName + "_" + dateStr + ".csv";

    var blob = new Blob(["\ufeff" + csv], { type: "text/csv;charset=utf-8;" });
    var link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
  } catch (err) {
    showError("Unable to export matches. Please try again.");
  }
}

/**
 * Create an avatar from a name string (for archived match data).
 *
 * @param {string} name - Attendee name.
 * @param {string[]} domains - Interest domains (may be empty for archived).
 * @returns {HTMLElement} The avatar element.
 */
function createNameAvatar(name, domains) {
  var trimmed = (name || "").trim();
  var initials = "?";
  if (trimmed) {
    var parts = trimmed.split(/\s+/);
    initials = parts.length === 1
      ? parts[0][0].toUpperCase()
      : (parts[0][0] + parts[parts.length - 1][0]).toUpperCase();
  }

  // Simple hash for color
  var hash = 0;
  for (var i = 0; i < trimmed.length; i++) {
    hash = ((hash << 5) - hash + trimmed.charCodeAt(i)) | 0;
  }
  var hex = (Math.abs(hash) % 0xFFFFFF).toString(16).toUpperCase();
  while (hex.length < 6) hex = "0" + hex;
  var color = trimmed ? "#" + hex : "#888888";

  var el = document.createElement("div");
  el.className = "avatar";
  el.setAttribute("aria-label", initials + " avatar");

  var circle = document.createElement("div");
  circle.className = "avatar-circle";
  circle.style.backgroundColor = color;
  circle.textContent = initials;

  var emojis = document.createElement("div");
  emojis.className = "avatar-emojis";
  emojis.textContent = getDomainEmojis(domains || []);

  el.appendChild(circle);
  el.appendChild(emojis);
  return el;
}

/**
 * Create a match card for archived match data (has names instead of avatar data).
 *
 * @param {object} match - Archived match with attendee names/emails/shared_domains.
 * @returns {HTMLElement} The match card element.
 */
function createArchivedMatchCard(match) {
  var card = document.createElement("div");
  card.className = "match-card";
  card.setAttribute("role", "listitem");

  var pair = document.createElement("div");
  pair.className = "match-pair-row";

  var avatar1 = createNameAvatar(match.attendee_1_name, []);
  var coffeeIcon = document.createElement("span");
  coffeeIcon.className = "coffee-icon";
  coffeeIcon.textContent = "☕";
  coffeeIcon.setAttribute("aria-hidden", "true");
  var avatar2 = createNameAvatar(match.attendee_2_name, []);

  pair.appendChild(avatar1);
  pair.appendChild(coffeeIcon);
  pair.appendChild(avatar2);
  card.appendChild(pair);

  if (match.shared_domains && match.shared_domains.length > 0) {
    card.appendChild(createSharedDomainTags(match.shared_domains));
  }

  return card;
}

/**
 * Fetch match results from the API and render them.
 * Supports two modes:
 * - Current event: GET /results?event_id=X (requires event_id)
 * - Archived event: GET /history?event_name=X&timestamp=Y (via URL params)
 */
async function loadResults() {
  hideError();
  loadingSpinner.classList.remove("hidden");
  emptyState.classList.add("hidden");
  matchList.innerHTML = "";

  // Check for archived event query params
  var urlParams = new URLSearchParams(window.location.search);
  var archivedEvent = urlParams.get("event");
  var archivedTs = urlParams.get("ts");
  var isArchived = archivedEvent && archivedTs;

  // Validate: need either event_id or archived event params
  if (!isArchived && !eventId) {
    loadingSpinner.classList.add("hidden");
    showError("No event specified. Please use a valid event link (e.g. results.html?event_id=abc123).");
    return;
  }

  try {
    var response;
    var data;

    if (isArchived) {
      // Load archived event matches
      var url = API_BASE_URL + "/history?event_name=" + encodeURIComponent(archivedEvent) +
        "&timestamp=" + encodeURIComponent(archivedTs);
      response = await fetch(url);
      if (!response.ok) throw new Error("HTTP " + response.status);
      data = await response.json();
    } else {
      // Load current event matches scoped by event_id
      var resultsUrl = API_BASE_URL + "/results?event_id=" + encodeURIComponent(eventId);
      response = await fetch(resultsUrl);
      if (!response.ok) throw new Error("HTTP " + response.status);
      data = await response.json();
    }

    var matches = data.matches || [];
    loadingSpinner.classList.add("hidden");

    if (matches.length === 0) {
      emptyState.classList.remove("hidden");
      return;
    }

    matches.forEach(function(match) {
      if (isArchived) {
        matchList.appendChild(createArchivedMatchCard(match));
      } else {
        matchList.appendChild(createMatchPairElement(match));
      }
    });

    // Show export button
    exportSection.classList.remove("hidden");
    if (isArchived) {
      exportCsvBtn.addEventListener("click", function() {
        handleExportArchivedCsv(archivedEvent, archivedTs);
      });
    } else {
      exportCsvBtn.addEventListener("click", handleExportCsv);
    }
  } catch (err) {
    loadingSpinner.classList.add("hidden");
    showError("Unable to load results. Please check your connection and try again.");
  }
}

/**
 * Handle Export CSV for an archived event on the results page.
 *
 * @param {string} eventName - The archived event name.
 * @param {string} timestamp - The archive timestamp.
 */
async function handleExportArchivedCsv(eventName, timestamp) {
  hideError();
  try {
    var url = API_BASE_URL + "/history?event_name=" + encodeURIComponent(eventName) +
      "&timestamp=" + encodeURIComponent(timestamp);
    var response = await fetch(url);
    if (!response.ok) throw new Error("HTTP " + response.status);
    var data = await response.json();
    var matches = data.matches || [];
    if (matches.length === 0) { showError("No matches found."); return; }

    var header = "match_id,attendee_1_name,attendee_1_email,attendee_2_name,attendee_2_email,shared_domains";
    var rows = matches.map(function(m) {
      return [
        csvEscape(m.match_id), csvEscape(m.attendee_1_name), csvEscape(m.attendee_1_email),
        csvEscape(m.attendee_2_name), csvEscape(m.attendee_2_email),
        csvEscape((m.shared_domains || []).join("; ")),
      ].join(",");
    });
    var csv = header + "\n" + rows.join("\n");
    var safeName = (eventName || "event").replace(/\s+/g, "_");
    var dateStr = timestamp ? timestamp.slice(0, 10) : new Date().toISOString().slice(0, 10);
    var filename = "matches_" + safeName + "_" + dateStr + ".csv";

    var blob = new Blob(["\ufeff" + csv], { type: "text/csv;charset=utf-8;" });
    var link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
  } catch (err) {
    showError("Unable to export matches. Please try again.");
  }
}

// --- Init ---
loadDomainEmojiMap().then(function() {
  loadResults();
}).catch(function() {
  loadResults();
});

/**
 * Fetch the configured event name from GET /event-config?event_id=X
 * and update the event banner text. Falls back to
 * "Anda's Coffee Chat Matcher" if the endpoint is unavailable or no event_id.
 */
(async function loadEventBanner() {
  var bannerText = document.getElementById("eventBannerText");
  if (!bannerText) return;

  // If viewing archived event, show that event name
  var urlParams = new URLSearchParams(window.location.search);
  var archivedEvent = urlParams.get("event");
  if (archivedEvent) {
    bannerText.textContent = archivedEvent + " (Archived)";
    return;
  }

  if (!eventId) {
    bannerText.textContent = "Coffee Chat Matcher";
    return;
  }

  try {
    var url = API_BASE_URL + "/event-config?event_id=" + encodeURIComponent(eventId);
    var resp = await fetch(url);
    if (!resp.ok) throw new Error();
    var data = await resp.json();
    bannerText.textContent = (data.event_name && data.event_name !== "Anda's Coffee Chat Matcher" ? data.event_name : "Coffee Chat Matcher");
  } catch (err) {
    bannerText.textContent = "Coffee Chat Matcher";
  }
})();

