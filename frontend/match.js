/**
 * Anda's Coffee Chat Matcher — Match Page Handler
 *
 * Fetches signups, renders avatar pictograms, triggers matching,
 * plays the staggered match-reveal animation, and displays results
 * in a responsive grid layout.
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
 * Extract up to 2 uppercase initials from a name.
 * @param {string} name - Attendee display name.
 * @returns {string} 1-2 uppercase characters.
 */
function getInitials(name) {
  var trimmed = name.trim();
  if (!trimmed) return "?";
  var parts = trimmed.split(/\s+/);
  if (parts.length === 1) return parts[0][0].toUpperCase();
  return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase();
}

/**
 * Derive a deterministic hex color from a name.
 * @param {string} name - Attendee display name.
 * @returns {string} 7-char hex color string.
 */
function nameToColor(name) {
  var trimmed = name.trim();
  if (!trimmed) return "#888888";
  var hash = 0;
  for (var i = 0; i < trimmed.length; i++) {
    hash = ((hash << 5) - hash + trimmed.charCodeAt(i)) | 0;
  }
  var hex = (Math.abs(hash) % 0xFFFFFF).toString(16).toUpperCase();
  while (hex.length < 6) hex = "0" + hex;
  return "#" + hex;
}

/**
 * Get domain emojis string for a list of domains.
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
var avatarGrid = document.getElementById("avatarGrid");
var matchBtn = document.getElementById("matchBtn");
var signupSection = document.getElementById("signupSection");
var animationSection = document.getElementById("animationSection");
var animationPool = document.getElementById("animationPool");
var matchRevealList = document.getElementById("matchRevealList");
var postMatchActions = document.getElementById("postMatchActions");
var exportCsvBtn = document.getElementById("exportCsvBtn");
var signupHeading = document.getElementById("signupHeading");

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
 * Create an avatar pictogram DOM element.
 * @param {object} attendee - { attendee_id, name, domains }.
 * @returns {HTMLElement} The avatar element.
 */
function createAvatarElement(attendee) {
  var el = document.createElement("div");
  el.className = "avatar";
  el.setAttribute("role", "listitem");
  el.setAttribute("aria-label", getInitials(attendee.name) + " avatar");

  var circle = document.createElement("div");
  circle.className = "avatar-circle";
  circle.style.backgroundColor = nameToColor(attendee.name);
  circle.textContent = getInitials(attendee.name);

  var emojis = document.createElement("div");
  emojis.className = "avatar-emojis";
  emojis.textContent = getDomainEmojis(attendee.domains);

  el.appendChild(circle);
  el.appendChild(emojis);
  return el;
}

// --- Fetch and render signups ---
async function loadSignups() {
  hideError();
  loadingSpinner.classList.remove("hidden");
  emptyState.classList.add("hidden");
  avatarGrid.innerHTML = "";

  try {
    var url = API_BASE_URL + "/signups?event_id=" + encodeURIComponent(eventId);
    var response = await fetch(url);
    if (!response.ok) throw new Error("HTTP " + response.status);
    var data = await response.json();
    var attendees = data.attendees || [];

    loadingSpinner.classList.add("hidden");

    if (attendees.length === 0) {
      emptyState.classList.remove("hidden");
      matchBtn.disabled = true;
      return;
    }

    signupHeading.textContent = "Registered Attendees (" + attendees.length + ")";
    attendees.forEach(function(attendee) {
      avatarGrid.appendChild(createAvatarElement(attendee));
    });
    matchBtn.disabled = false;
  } catch (err) {
    loadingSpinner.classList.add("hidden");
    showError("Unable to load signups. Please check your connection and try again.");
  }
}

/**
 * Create a match pair card with coffee icon between two avatars.
 * @param {object} match - Match object from API.
 * @returns {HTMLElement} The match-pair element.
 */
function createMatchPairElement(match) {
  var card = document.createElement("div");
  card.className = "match-card reveal";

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
  return card;
}

/**
 * Place all avatars in the animation pool with floating effect.
 * @param {object[]} matches - Array of match objects from API.
 */
function populateAnimationPool(matches) {
  animationPool.innerHTML = "";
  var allAttendees = [];
  matches.forEach(function(m) {
    allAttendees.push(m.attendee_1);
    allAttendees.push(m.attendee_2);
  });
  var seen = {};
  var unique = [];
  allAttendees.forEach(function(a) {
    if (!seen[a.attendee_id]) {
      seen[a.attendee_id] = true;
      unique.push(a);
    }
  });
  unique.forEach(function(attendee, i) {
    var avatar = createAvatarElement(attendee);
    avatar.classList.add("floating");
    avatar.style.left = (10 + Math.random() * 70) + "%";
    avatar.style.top = (10 + Math.random() * 60) + "%";
    avatar.style.animationDelay = (i * 0.2) + "s";
    animationPool.appendChild(avatar);
  });
}

/**
 * Animate match pairs: fade pool avatars, then reveal all at once in grid.
 * @param {object[]} matches - Array of match objects from API.
 * @returns {Promise} Resolves when animation completes.
 */
function animateMatches(matches) {
  return new Promise(function(resolve) {
    populateAnimationPool(matches);
    var poolDuration = 2000;

    setTimeout(function() {
      var poolAvatars = animationPool.querySelectorAll(".avatar");
      poolAvatars.forEach(function(a) {
        a.style.opacity = "0";
        a.style.transition = "opacity 0.5s ease";
      });

      setTimeout(function() {
        animationPool.classList.add("hidden");
        // Render all pairs at once into the grid
        matchRevealList.innerHTML = "";
        matches.forEach(function(match) {
          var pairEl = createMatchPairElement(match);
          matchRevealList.appendChild(pairEl);
        });
        postMatchActions.classList.remove("hidden");
        resolve();
      }, 600);
    }, poolDuration);
  });
}

/**
 * Poll GET /results for matches after a 502/504 gateway error.
 * Retries up to maxRetries times with a delay between each attempt.
 * @param {string} eventIdParam - The event_id to poll results for.
 * @param {number} maxRetries - Maximum number of polling attempts.
 * @param {number} delayMs - Milliseconds to wait between retries.
 * @returns {Promise<object[]>} Resolved match array, or empty if none found.
 */
async function pollForResults(eventIdParam, maxRetries, delayMs) {
  for (var attempt = 0; attempt < maxRetries; attempt++) {
    await new Promise(function(resolve) {
      setTimeout(resolve, delayMs);
    });
    try {
      var url = API_BASE_URL + "/results?event_id=" + encodeURIComponent(eventIdParam);
      var resp = await fetch(url);
      if (resp.ok) {
        var data = await resp.json();
        var matches = data.matches || [];
        if (matches.length > 0) {
          return matches;
        }
      }
    } catch (e) {
      // Polling attempt failed, continue to next retry
    }
  }
  return [];
}

/**
 * Handle Match button click: call POST /match, run animation.
 * Falls back to polling GET /results on 502/504 gateway errors.
 */
async function triggerMatch() {
  hideError();
  matchBtn.disabled = true;
  matchBtn.textContent = "Matching…";

  try {
    var response = await fetch(API_BASE_URL + "/match", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ event_id: eventId }),
    });

    if (!response.ok) {
      if (response.status === 502 || response.status === 504) {
        var polledMatches = await pollForResults(eventId, 3, 2000);
        if (polledMatches.length > 0) {
          signupSection.classList.add("hidden");
          animationSection.classList.remove("hidden");
          await animateMatches(polledMatches);
          matchBtn.textContent = "Matched ✓";
          return;
        }
        throw new Error("Matching timed out and no results were found. Please try again.");
      }
      var errData = await response.json().catch(function() { return {}; });
      throw new Error(errData.error || "Matching failed (HTTP " + response.status + ")");
    }

    var data = await response.json();
    var matches = data.matches || [];

    if (matches.length === 0) {
      showError("No matches were generated.");
      matchBtn.textContent = "Match Attendees";
      return;
    }

    signupSection.classList.add("hidden");
    animationSection.classList.remove("hidden");
    await animateMatches(matches);
    matchBtn.textContent = "Matched ✓";
  } catch (err) {
    showError(err.message || "Something went wrong during matching.");
    matchBtn.textContent = "Match Attendees";
  }
}

// --- CSV export ---

/**
 * Escape a value for CSV output.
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
 * Handle Export CSV button click.
 */
async function handleExportCsv() {
  hideError();
  try {
    var url = API_BASE_URL + "/export-matches?event_id=" + encodeURIComponent(eventId);
    var response = await fetch(url);
    if (!response.ok) throw new Error("HTTP " + response.status);
    var data = await response.json();
    var matches = data.matches || [];
    if (matches.length === 0) { showError("No matches to export."); return; }

    var header = "match_id,attendee_1_name,attendee_1_email,attendee_2_name,attendee_2_email,shared_domains";
    var rows = matches.map(function(m) {
      return [
        csvEscape(m.match_id), csvEscape(m.attendee_1_name), csvEscape(m.attendee_1_email),
        csvEscape(m.attendee_2_name), csvEscape(m.attendee_2_email),
        csvEscape((m.shared_domains || []).join("; ")),
      ].join(",");
    });
    var csv = header + "\n" + rows.join("\n");
    var eventName = (data.event_name || "Coffee_Chat_Matcher").replace(/\s+/g, "_");
    var filename = "matches_" + eventName + "_" + new Date().toISOString().slice(0, 10) + ".csv";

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

// --- Event listeners ---
matchBtn.addEventListener("click", triggerMatch);
exportCsvBtn.addEventListener("click", handleExportCsv);

// --- Init ---

/**
 * If no event_id is present in the URL, show an error and disable
 * match functionality. Otherwise load signups for the event.
 */
if (!eventId) {
  loadingSpinner.classList.add("hidden");
  matchBtn.disabled = true;
  showError("No event specified. Please use a valid event link (e.g. match.html?event_id=abc123).");
} else {
  loadDomainEmojiMap().then(function() {
    checkExistingMatches();
  }).catch(function() {
    checkExistingMatches();
  });
}

/**
 * Check if matches already exist for this event. If so, show them
 * directly instead of the signup grid + match button.
 */
async function checkExistingMatches() {
  try {
    var url = API_BASE_URL + "/results?event_id=" + encodeURIComponent(eventId);
    var response = await fetch(url);
    if (response.ok) {
      var data = await response.json();
      var matches = data.matches || [];
      if (matches.length > 0) {
        loadingSpinner.classList.add("hidden");
        signupSection.classList.add("hidden");
        animationSection.classList.remove("hidden");
        matchRevealList.innerHTML = "";
        matches.forEach(function(match) {
          matchRevealList.appendChild(createMatchPairElement(match));
        });
        postMatchActions.classList.remove("hidden");
        matchBtn.textContent = "Matched ✓";
        matchBtn.disabled = true;
        return;
      }
    }
  } catch (err) {
    // Fall through to normal signup loading
  }
  await loadSignups();
}

/**
 * Update the "View Results" link to include event_id as a query parameter.
 */
(function updateResultsLink() {
  if (!eventId) return;
  var resultsLink = document.querySelector('#postMatchActions a[href*="results.html"]');
  if (resultsLink) {
    resultsLink.href = "results.html?event_id=" + encodeURIComponent(eventId);
  }
})();

/**
 * Fetch the configured event name from GET /event-config?event_id=X
 * and update the event banner text. Falls back to
 * "Anda's Coffee Chat Matcher" if the endpoint is unavailable or no event_id.
 */
(async function loadEventBanner() {
  var bannerText = document.getElementById("eventBannerText");
  if (!bannerText) return;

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
