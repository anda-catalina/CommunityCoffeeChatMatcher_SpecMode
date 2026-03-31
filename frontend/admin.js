/**
 * Anda's Coffee Chat Matcher — Admin Dashboard
 *
 * Multi-tenancy admin page: lists all events, creates new events,
 * and scopes import/export/reset/match operations to a selected event_id.
 */

/* global fetch */

var API_BASE_URL = window.COFFEE_CHAT_API_URL || "";

/** @type {string|null} Currently selected event ID */
var selectedEventId = null;

/** Default interest domains used when no custom domains are configured. */
var DEFAULT_DOMAINS = [
  { name: "Serverless", emoji: "⚡" },
  { name: "Conteneurs", emoji: "📦" },
  { name: "AI/ML", emoji: "🤖" },
  { name: "Sécurité", emoji: "🔒" },
  { name: "DevOps & CI/CD", emoji: "🔄" },
  { name: "Données & analytique", emoji: "📊" },
  { name: "Community Building", emoji: "🤝" },
  { name: "Développement de carrière", emoji: "🚀" },
];

/** @type {Array<{name: string, emoji: string}>} Current domain editor rows */
var editorDomains = [];

/** Default email template (duplicated from backend DEFAULT_EMAIL_TEMPLATE). */
var DEFAULT_EMAIL_TEMPLATE = {
  subject: "Anda's Coffee Chat Matcher @{event_name} — Votre coffee chat",
  body:
    "Bonjour {recipient_name},\n\n" +
    "Suite à votre inscription au Anda's Coffee Chat Matcher @{event_name}, " +
    "vous avez été mis(e) en relation pour un coffee chat !\n\n" +
    "Votre partenaire :\n" +
    "Nom : {partner_name}\n" +
    "Email : {partner_email}\n" +
    "Domaines en commun : {shared_domains}\n\n" +
    "N'hésitez pas à prendre contact et profitez de votre coffee chat ! ☕\n",
};

/** Sample data used for the live template preview. */
var SAMPLE_PREVIEW_DATA = {
  recipient_name: "Alice Dupont",
  partner_name: "Bob Martin",
  partner_email: "bob@example.com",
  shared_domains: "Serverless, AI/ML",
  event_name: "AWS Summit Paris 2025",
};

// --- DOM references ---
var errorMessage = document.getElementById("errorMessage");
var newEventNameInput = document.getElementById("newEventNameInput");
var createEventBtn = document.getElementById("createEventBtn");
var createEventError = document.getElementById("createEventError");
var eventsLoading = document.getElementById("eventsLoading");
var eventsEmpty = document.getElementById("eventsEmpty");
var eventsList = document.getElementById("eventsList");
var eventDetailSection = document.getElementById("eventDetailSection");
var eventDetailTitle = document.getElementById("eventDetailTitle");
var eventDetailStatus = document.getElementById("eventDetailStatus");
var eventDetailActions = document.getElementById("eventDetailActions");
var importFileInput = document.getElementById("importFileInput");
var importProgress = document.getElementById("importProgress");
var importProgressText = document.getElementById("importProgressText");
var importResult = document.getElementById("importResult");
var historyEmpty = document.getElementById("historyEmpty");
var historyList = document.getElementById("historyList");

// --- Message helpers ---

/**
 * Show a global error message.
 * @param {string} text - Error text to display.
 */
function showError(text) {
  errorMessage.textContent = text;
  errorMessage.classList.add("visible");
}

/**
 * Hide the global error message.
 */
function hideError() {
  errorMessage.textContent = "";
  errorMessage.classList.remove("visible");
}

// --- Events list ---

/**
 * Fetch all events from GET /events and render the event list.
 * Each event card shows event_name, status, created_at, and action links.
 */
async function loadEvents() {
  eventsLoading.classList.remove("hidden");
  eventsEmpty.classList.add("hidden");
  eventsList.classList.add("hidden");

  try {
    var response = await fetch(API_BASE_URL + "/events");
    if (!response.ok) throw new Error("HTTP " + response.status);
    var data = await response.json();
    var events = data.events || [];

    eventsLoading.classList.add("hidden");

    if (events.length === 0) {
      eventsEmpty.classList.remove("hidden");
      return;
    }

    eventsList.innerHTML = "";
    eventsList.classList.remove("hidden");

    // Sort by created_at descending (newest first)
    events.sort(function(a, b) {
      return (b.created_at || "").localeCompare(a.created_at || "");
    });

    events.forEach(function(evt) {
      var card = document.createElement("div");
      card.className = "history-card";

      var statusLabel = "● Active";
      var statusClass = "event-status-badge-running";
      if (evt.status === "matched") {
        statusLabel = "✓ Matched";
        statusClass = "event-status-badge-done";
      } else if (evt.status === "archived") {
        statusLabel = "Archived";
        statusClass = "event-status-badge-archived";
      }

      var dateStr = evt.created_at ? new Date(evt.created_at).toLocaleString() : "—";

      card.innerHTML =
        '<div class="history-card-info">' +
        '<span class="history-card-name">' +
        escapeHtml(evt.event_name || "Unnamed Event") +
        ' <span class="' + statusClass + '">' + statusLabel + '</span>' +
        '</span>' +
        '<span class="history-card-meta">Created: ' + dateStr + '</span>' +
        '</div>';

      // Action buttons
      var actionsDiv = document.createElement("div");
      actionsDiv.style.cssText = "display: flex; gap: 6px; align-items: center;";

      var manageBtn = document.createElement("button");
      manageBtn.className = "btn btn-primary";
      manageBtn.style.cssText = "padding: 4px 12px; font-size: 0.8rem;";
      manageBtn.textContent = "Manage";
      manageBtn.addEventListener("click", (function(evtData) {
        return function() { selectEvent(evtData); };
      })(evt));
      actionsDiv.appendChild(manageBtn);

      var matchLink = document.createElement("a");
      matchLink.href = "match.html?event_id=" + encodeURIComponent(evt.event_id);
      matchLink.className = "btn btn-primary";
      matchLink.style.cssText = "padding: 4px 12px; font-size: 0.8rem;";
      matchLink.textContent = "Match";
      actionsDiv.appendChild(matchLink);

      var resultsLink = document.createElement("a");
      resultsLink.href = "results.html?event_id=" + encodeURIComponent(evt.event_id);
      resultsLink.className = "btn btn-primary";
      resultsLink.style.cssText = "padding: 4px 12px; font-size: 0.8rem;";
      resultsLink.textContent = "Results";
      actionsDiv.appendChild(resultsLink);

      card.appendChild(actionsDiv);
      eventsList.appendChild(card);
    });
  } catch (err) {
    eventsLoading.classList.add("hidden");
    eventsEmpty.classList.remove("hidden");
    eventsEmpty.querySelector("p").textContent = "Unable to load events.";
  }
}

// --- Create event ---

/**
 * Handle "Create Event" button click.
 * Validates the event name, calls POST /events, and refreshes the list.
 */
async function handleCreateEvent() {
  var name = newEventNameInput.value.trim();
  createEventError.textContent = "";

  if (!name) {
    createEventError.textContent = "Event name must not be empty.";
    return;
  }
  if (name.length > 200) {
    createEventError.textContent = "Event name must be at most 200 characters.";
    return;
  }

  hideError();
  createEventBtn.disabled = true;
  createEventBtn.textContent = "Creating…";

  try {
    var response = await fetch(API_BASE_URL + "/events", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ event_name: name }),
    });

    if (!response.ok) {
      var errData = await response.json().catch(function() { return {}; });
      throw new Error(errData.error || "Failed to create event (HTTP " + response.status + ")");
    }

    newEventNameInput.value = "";
    await loadEvents();
  } catch (err) {
    createEventError.textContent = err.message || "Failed to create event.";
  } finally {
    createEventBtn.disabled = false;
    createEventBtn.textContent = "+ Create Event";
  }
}

// --- Select event (manage) ---

/**
 * Select an event for management. Shows the detail section with
 * status, action buttons, and import functionality scoped to this event.
 * @param {object} evt - Event object with event_id, event_name, status.
 */
/**
 * Enable inline editing of the event name in the detail section.
 * Replaces the title with an input field; saves on Enter or blur.
 * @param {object} evt - The event object with event_id and event_name.
 */
function handleRenameEvent(evt) {
  var currentName = evt.event_name || "Unnamed Event";
  var input = document.createElement("input");
  input.type = "text";
  input.className = "form-input";
  input.value = currentName;
  input.maxLength = 200;
  input.style.fontSize = "1.25rem";
  input.style.textAlign = "center";
  input.style.maxWidth = "400px";
  input.style.margin = "0 auto";
  input.style.display = "block";

  eventDetailTitle.textContent = "";
  eventDetailTitle.appendChild(input);
  input.focus();
  input.select();

  var saved = false;

  /**
   * Save the new event name via PUT /event-config.
   */
  async function save() {
    if (saved) return;
    saved = true;

    var newName = input.value.trim();
    if (!newName || newName === currentName) {
      renderEventTitle(evt);
      return;
    }

    try {
      var res = await fetch(API_BASE_URL + "/event-config", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          event_id: evt.event_id,
          event_name: newName,
        }),
      });
      if (res.ok) {
        evt.event_name = newName;
        renderEventTitle(evt);
        loadEvents();
      } else {
        showError("Failed to rename event.");
        renderEventTitle(evt);
      }
    } catch (err) {
      showError("Failed to rename event.");
      renderEventTitle(evt);
    }
  }

  input.addEventListener("keydown", function(e) {
    if (e.key === "Enter") { e.preventDefault(); save(); }
    if (e.key === "Escape") { saved = true; renderEventTitle(evt); }
  });
  input.addEventListener("blur", save);
}

/**
 * Render the event title with an edit (pencil) button.
 * @param {object} evt - The event object with event_id and event_name.
 */
function renderEventTitle(evt) {
  eventDetailTitle.textContent = "";
  var nameSpan = document.createElement("span");
  nameSpan.textContent = escapeHtml(evt.event_name || "Unnamed Event");
  eventDetailTitle.appendChild(nameSpan);

  var editBtn = document.createElement("button");
  editBtn.className = "btn-icon";
  editBtn.title = "Rename event";
  editBtn.setAttribute("aria-label", "Rename event");
  editBtn.textContent = " ✏️";
  editBtn.style.background = "none";
  editBtn.style.border = "none";
  editBtn.style.cursor = "pointer";
  editBtn.style.fontSize = "0.9em";
  editBtn.addEventListener("click", function() { handleRenameEvent(evt); });
  eventDetailTitle.appendChild(editBtn);
}

async function selectEvent(evt) {
  selectedEventId = evt.event_id;
  hideError();
  importResult.classList.add("hidden");
  importProgress.classList.add("hidden");

  eventDetailSection.classList.remove("hidden");
  renderEventTitle(evt);

  // Fetch signups and results for this event
  try {
    var results = await Promise.all([
      fetch(API_BASE_URL + "/signups?event_id=" + encodeURIComponent(evt.event_id))
        .then(function(r) { return r.ok ? r.json() : { attendees: [] }; }),
      fetch(API_BASE_URL + "/results?event_id=" + encodeURIComponent(evt.event_id))
        .then(function(r) { return r.ok ? r.json() : { matches: [] }; }),
    ]);

    var signupCount = (results[0].attendees || []).length;
    var matchCount = (results[1].matches || []).length;
    var hasMatches = matchCount > 0;

    // Status display
    eventDetailStatus.innerHTML = "";
    var statusDiv = document.createElement("div");
    statusDiv.className = "text-center";

    if (hasMatches) {
      statusDiv.innerHTML =
        '<div class="event-status event-status-done">' +
        '<span class="event-status-badge">✓ Matched</span>' +
        '<p>' + signupCount + ' attendees · ' + matchCount + ' pairs</p>' +
        '</div>';
    } else if (signupCount > 0) {
      statusDiv.innerHTML =
        '<div class="event-status event-status-running">' +
        '<span class="event-status-badge">● Signups Open</span>' +
        '<p>' + signupCount + ' attendees registered</p>' +
        '</div>';
    } else {
      statusDiv.innerHTML =
        '<div class="event-status event-status-new">' +
        '<span class="event-status-badge">○ No Signups</span>' +
        '<p>Waiting for attendees to register</p>' +
        '</div>';
    }
    eventDetailStatus.appendChild(statusDiv);

    // Action buttons
    eventDetailActions.innerHTML = "";

    var signupLink = document.createElement("a");
    signupLink.href = "signup.html?event_id=" + encodeURIComponent(evt.event_id);
    signupLink.className = "btn btn-primary";
    signupLink.textContent = "Signup Page →";
    eventDetailActions.appendChild(signupLink);

    if (hasMatches) {
      var viewBtn = document.createElement("a");
      viewBtn.href = "results.html?event_id=" + encodeURIComponent(evt.event_id);
      viewBtn.className = "btn btn-primary";
      viewBtn.textContent = "View Results →";
      eventDetailActions.appendChild(viewBtn);

      var exportBtn = document.createElement("button");
      exportBtn.className = "btn btn-primary";
      exportBtn.textContent = "Export CSV";
      exportBtn.addEventListener("click", handleExportCsv);
      eventDetailActions.appendChild(exportBtn);
    }

    if (signupCount > 0 && !hasMatches) {
      var matchLink = document.createElement("a");
      matchLink.href = "match.html?event_id=" + encodeURIComponent(evt.event_id);
      matchLink.className = "btn btn-accent";
      matchLink.textContent = "Go to Match Page →";
      eventDetailActions.appendChild(matchLink);
    }

    if (signupCount > 0 || hasMatches) {
      var archiveBtn = document.createElement("button");
      archiveBtn.className = "btn btn-primary";
      archiveBtn.textContent = "Archive";
      archiveBtn.addEventListener("click", function() { handleArchiveEvent(evt); });
      eventDetailActions.appendChild(archiveBtn);

      var resetBtn = document.createElement("button");
      resetBtn.className = "btn btn-accent";
      resetBtn.textContent = "Reset";
      resetBtn.addEventListener("click", function() { handleReset(); });
      eventDetailActions.appendChild(resetBtn);
    }

    var deleteBtn = document.createElement("button");
    deleteBtn.className = "btn btn-accent";
    deleteBtn.style.cssText = "background: var(--color-error); font-size: 0.85rem;";
    deleteBtn.textContent = "Delete Event";
    deleteBtn.addEventListener("click", function() { handleDeleteEvent(evt); });
    eventDetailActions.appendChild(deleteBtn);

    // Load Domain Editor
    await loadDomainEditor(evt.event_id);

    // Load Template Editor
    await loadTemplateEditor(evt.event_id);

    // Scroll to detail section
    eventDetailSection.scrollIntoView({ behavior: "smooth", block: "start" });
  } catch (err) {
    eventDetailStatus.innerHTML =
      '<p class="text-center" style="color: var(--color-text-muted);">Unable to load event details.</p>';
  }
}

// --- HTML escaping ---

/**
 * Escape HTML special characters to prevent XSS.
 * @param {string} str - Raw string to escape.
 * @returns {string} HTML-safe string.
 */
function escapeHtml(str) {
  var div = document.createElement("div");
  div.appendChild(document.createTextNode(str));
  return div.innerHTML;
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
 * Handle Export CSV button click for the currently selected event.
 * Fetches GET /export-matches?event_id=X and triggers a browser download.
 */
async function handleExportCsv() {
  if (!selectedEventId) { showError("No event selected."); return; }
  hideError();
  try {
    var response = await fetch(
      API_BASE_URL + "/export-matches?event_id=" + encodeURIComponent(selectedEventId)
    );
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

/**
 * Handle Export CSV for an archived event.
 * Fetches match data from GET /history?event_name=X&timestamp=Y.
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
    if (matches.length === 0) { showError("No matches found for this event."); return; }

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
    showError("Unable to export archived matches. Please try again.");
  }
}

// --- Bulk import ---

/**
 * Import attendees from a JSON file with batched concurrency.
 * Each POST /signup call includes the selected event_id.
 * @param {object[]} attendees - Array of attendee objects.
 */
async function importAttendees(attendees) {
  if (!selectedEventId) { showError("No event selected."); return; }

  var completed = 0;
  var failures = [];
  var batchSize = 10;

  importProgress.classList.remove("hidden");
  importResult.classList.add("hidden");
  importProgressText.textContent = "0/" + attendees.length + " imported";

  for (var i = 0; i < attendees.length; i += batchSize) {
    var batch = attendees.slice(i, i + batchSize);
    var results = await Promise.allSettled(
      batch.map(function(a) {
        var payload = Object.assign({}, a, { event_id: selectedEventId });
        return fetch(API_BASE_URL + "/signup", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        }).then(function(resp) {
          if (!resp.ok) {
            return resp.json().catch(function() { return {}; }).then(function(body) {
              throw new Error(body.error || "HTTP " + resp.status);
            });
          }
          return resp;
        });
      })
    );

    results.forEach(function(result, idx) {
      completed++;
      if (result.status === "rejected") {
        failures.push({
          attendee: batch[idx],
          reason: result.reason ? result.reason.message : "Unknown error",
        });
      }
    });
    importProgressText.textContent = completed + "/" + attendees.length + " imported";
  }

  importProgress.classList.add("hidden");
  importResult.classList.remove("hidden");

  if (failures.length === 0) {
    importResult.className = "mt-md message message-success visible";
    importResult.textContent = "All " + attendees.length + " attendees imported successfully.";
  } else {
    importResult.className = "mt-md message message-error visible";
    importResult.textContent = failures.length + " of " + attendees.length + " failed: " +
      failures.map(function(f) { return (f.attendee.email || "unknown") + " (" + f.reason + ")"; }).join(", ");
  }

  // Refresh event detail to show updated signup count
  await loadEvents();
}

/**
 * Handle file selection for JSON import.
 */
function handleImportFile() {
  var file = importFileInput.files[0];
  if (!file) return;
  var reader = new FileReader();
  reader.onload = function(e) {
    try {
      var data = JSON.parse(e.target.result);
      if (!Array.isArray(data) || data.length === 0) throw new Error("not an array");
      importAttendees(data);
    } catch (err) {
      importResult.classList.remove("hidden");
      importResult.className = "mt-md message message-error visible";
      importResult.textContent = "Invalid file format. Please select a valid JSON file.";
    }
    importFileInput.value = "";
  };
  reader.onerror = function() {
    importResult.classList.remove("hidden");
    importResult.className = "mt-md message message-error visible";
    importResult.textContent = "Unable to read file. Please try again.";
    importFileInput.value = "";
  };
  reader.readAsText(file);
}

// --- Reset flow ---

/**
 * Show a custom confirmation modal and return the user's choice.
 * @param {string} title - Modal title.
 * @param {string} message - Modal body text.
 * @param {Array<{label: string, value: string, className: string}>} buttons - Button options.
 * @returns {Promise<string|null>} The chosen button value, or null if dismissed.
 */
function showConfirmModal(title, message, buttons) {
  return new Promise(function(resolve) {
    var backdrop = document.createElement("div");
    backdrop.className = "modal-backdrop";

    var modal = document.createElement("div");
    modal.className = "modal-dialog";
    modal.setAttribute("role", "dialog");
    modal.setAttribute("aria-label", title);

    var heading = document.createElement("h3");
    heading.textContent = title;
    heading.style.margin = "0 0 8px 0";

    var msg = document.createElement("p");
    msg.textContent = message;
    msg.style.margin = "0 0 16px 0";

    var btnRow = document.createElement("div");
    btnRow.style.cssText = "display: flex; gap: 8px; justify-content: flex-end; flex-wrap: wrap;";

    function cleanup(value) {
      document.body.removeChild(backdrop);
      resolve(value);
    }

    buttons.forEach(function(b) {
      var btn = document.createElement("button");
      btn.className = b.className || "btn btn-primary";
      btn.textContent = b.label;
      btn.addEventListener("click", function() { cleanup(b.value); });
      btnRow.appendChild(btn);
    });

    backdrop.addEventListener("click", function(e) {
      if (e.target === backdrop) cleanup(null);
    });

    modal.appendChild(heading);
    modal.appendChild(msg);
    modal.appendChild(btnRow);
    backdrop.appendChild(modal);
    document.body.appendChild(backdrop);

    var firstBtn = btnRow.querySelector("button");
    if (firstBtn) firstBtn.focus();
  });
}

/**
 * Handle Archive button click. Archives the event data (signups + matches)
 * then deletes the event from the active events list.
 * @param {object} evt - The event object with event_id and event_name.
 */
async function handleArchiveEvent(evt) {
  var choice = await showConfirmModal(
    "Archive Event",
    "Event \"" + escapeHtml(evt.event_name || "") + "\" will be archived and removed from the active events list.",
    [
      { label: "Archive", value: "confirm", className: "btn btn-primary" },
      { label: "Cancel", value: "cancel", className: "btn btn-primary" },
    ]
  );

  if (choice !== "confirm") return;

  hideError();
  try {
    // Step 1: Archive via reset with archive=true
    var resetResp = await fetch(API_BASE_URL + "/reset", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ event_id: evt.event_id, archive: true }),
    });

    if (!resetResp.ok) {
      var errData = await resetResp.json().catch(function() { return {}; });
      throw new Error(errData.error || "Archive failed (HTTP " + resetResp.status + ")");
    }

    // Step 2: Delete the event from active list
    var deleteResp = await fetch(
      API_BASE_URL + "/events?event_id=" + encodeURIComponent(evt.event_id),
      { method: "DELETE" }
    );

    if (!deleteResp.ok) {
      var delErr = await deleteResp.json().catch(function() { return {}; });
      throw new Error(delErr.error || "Archived but failed to delete (HTTP " + deleteResp.status + ")");
    }

    importResult.classList.add("hidden");
    eventDetailSection.classList.add("hidden");
    selectedEventId = null;
    await loadEvents();
    await loadHistory();
  } catch (err) {
    showError(err.message || "Archive failed.");
  }
}

/**
 * Handle Reset button click for the currently selected event.
 * Asks the user whether to archive first, then resets.
 */
async function handleReset() {
  if (!selectedEventId) { showError("No event selected."); return; }

  var choice = await showConfirmModal(
    "Reset Event",
    "Would you like to archive the current data before resetting? Resetting without archiving cannot be undone.",
    [
      { label: "Archive & Reset", value: "archive", className: "btn btn-primary" },
      { label: "Reset Without Archiving", value: "reset", className: "btn btn-accent" },
      { label: "Cancel", value: "cancel", className: "btn btn-primary" },
    ]
  );

  if (choice === "cancel") return;

  var shouldArchive = choice === "archive";

  hideError();
  try {
    var response = await fetch(API_BASE_URL + "/reset", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ event_id: selectedEventId, archive: shouldArchive }),
    });

    if (!response.ok) {
      var errData = await response.json().catch(function() { return {}; });
      throw new Error(errData.error || "Reset failed (HTTP " + response.status + ")");
    }

    importResult.classList.add("hidden");
    var resetEventId = selectedEventId;
    await loadEvents();
    await loadHistory();
    // Re-select the same event to refresh its detail view
    try {
      var evtResp = await fetch(API_BASE_URL + "/events");
      if (evtResp.ok) {
        var evtData = await evtResp.json();
        var events = evtData.events || [];
        var found = events.find(function(e) { return e.event_id === resetEventId; });
        if (found) {
          selectEvent(found);
          return;
        }
      }
    } catch (reloadErr) {
      // Fall through
    }
    eventDetailSection.classList.add("hidden");
    selectedEventId = null;
  } catch (err) {
    showError(err.message || "Reset failed.");
  }
}

/**
 * Handle Delete Event button click.
 * Asks for confirmation, then calls DELETE /events?event_id=X.
 * @param {object} evt - The event object with event_id and event_name.
 */
async function handleDeleteEvent(evt) {
  var choice = await showConfirmModal(
    "Delete Event",
    "Would you like to archive event \"" + escapeHtml(evt.event_name || "") + "\" before deleting? Deleting without archiving cannot be undone.",
    [
      { label: "Archive & Delete", value: "archive", className: "btn btn-primary" },
      { label: "Delete Without Archiving", value: "delete", className: "btn btn-accent" },
      { label: "Cancel", value: "cancel", className: "btn btn-primary" },
    ]
  );

  if (choice === "cancel") return;

  hideError();
  try {
    if (choice === "archive") {
      var resetResp = await fetch(API_BASE_URL + "/reset", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ event_id: evt.event_id, archive: true }),
      });

      if (!resetResp.ok) {
        var archiveErr = await resetResp.json().catch(function() { return {}; });
        throw new Error(archiveErr.error || "Archive failed (HTTP " + resetResp.status + ")");
      }
    }

    var response = await fetch(
      API_BASE_URL + "/events?event_id=" + encodeURIComponent(evt.event_id),
      { method: "DELETE" }
    );

    if (!response.ok) {
      var errData = await response.json().catch(function() { return {}; });
      throw new Error(errData.error || "Failed to delete event (HTTP " + response.status + ")");
    }

    eventDetailSection.classList.add("hidden");
    selectedEventId = null;
    await loadEvents();
    await loadHistory();
  } catch (err) {
    showError(err.message || "Failed to delete event.");
  }
}

// --- Past events history ---

/**
 * Fetch archived events from GET /history and render the history list.
 * Shows event_name, timestamp, match_count, and export/view buttons.
 */
async function loadHistory() {
  try {
    var response = await fetch(API_BASE_URL + "/history");
    if (!response.ok) throw new Error("HTTP " + response.status);
    var data = await response.json();
    var archivedEvents = data.events || [];

    if (archivedEvents.length === 0) {
      historyEmpty.classList.remove("hidden");
      historyList.classList.add("hidden");
      return;
    }

    historyEmpty.classList.add("hidden");
    historyList.classList.remove("hidden");
    historyList.innerHTML = "";

    archivedEvents.sort(function(a, b) {
      return (b.timestamp || "").localeCompare(a.timestamp || "");
    });

    archivedEvents.forEach(function(evt) {
      var card = document.createElement("div");
      card.className = "history-card";

      var dateStr = evt.timestamp ? new Date(evt.timestamp).toLocaleString() : "—";

      card.innerHTML =
        '<div class="history-card-info">' +
        '<span class="history-card-name">' +
        escapeHtml(evt.event_name || "Unknown") +
        ' <span class="event-status-badge-archived">Archived</span>' +
        '</span>' +
        '<span class="history-card-meta">' + dateStr + ' · ' + evt.match_count + ' pairs</span>' +
        '</div>';

      var actionsDiv = document.createElement("div");
      actionsDiv.style.cssText = "display: flex; gap: 6px; align-items: center;";

      var viewLink = document.createElement("a");
      viewLink.href = "results.html?event=" + encodeURIComponent(evt.event_name) +
        "&ts=" + encodeURIComponent(evt.timestamp);
      viewLink.className = "btn btn-primary";
      viewLink.style.cssText = "padding: 4px 12px; font-size: 0.8rem;";
      viewLink.textContent = "View →";
      actionsDiv.appendChild(viewLink);

      var csvBtn = document.createElement("button");
      csvBtn.className = "btn btn-primary";
      csvBtn.style.cssText = "padding: 4px 12px; font-size: 0.8rem;";
      csvBtn.textContent = "CSV";
      csvBtn.addEventListener("click", (function(evtData) {
        return function() { handleExportArchivedCsv(evtData.event_name, evtData.timestamp); };
      })(evt));
      actionsDiv.appendChild(csvBtn);

      card.appendChild(actionsDiv);
      historyList.appendChild(card);
    });
  } catch (err) {
    // Silently fail — history is non-critical
  }
}

// --- Domain Editor ---

/**
 * Validate the current editorDomains list.
 * @returns {string} Error message, or empty string if valid.
 */
function validateDomainList() {
  if (editorDomains.length < 2) {
    return "At least 2 domains are required.";
  }
  if (editorDomains.length > 20) {
    return "At most 20 domains are allowed.";
  }
  var names = [];
  for (var i = 0; i < editorDomains.length; i++) {
    var name = (editorDomains[i].name || "").trim();
    if (!name) {
      return "Domain #" + (i + 1) + " has an empty name.";
    }
    if (name.length > 50) {
      return "Domain \"" + name.slice(0, 20) + "…\" exceeds 50 characters.";
    }
    if (names.indexOf(name) !== -1) {
      return "Duplicate domain name: \"" + name + "\".";
    }
    names.push(name);
  }
  return "";
}

/**
 * Render the Domain Editor section inside the event detail view.
 * Builds an editable list of domain rows with name/emoji inputs,
 * move up/down buttons, remove buttons, and action buttons.
 */
function renderDomainEditor() {
  var container = document.getElementById("domainEditorSection");
  if (!container) return;

  var errorDiv = document.getElementById("domainEditorError");
  var listDiv = document.getElementById("domainEditorList");

  listDiv.innerHTML = "";

  editorDomains.forEach(function(domain, idx) {
    var row = document.createElement("div");
    row.className = "domain-editor-row";

    var orderBtns = document.createElement("div");
    orderBtns.className = "domain-editor-order";

    var upBtn = document.createElement("button");
    upBtn.type = "button";
    upBtn.className = "btn-icon domain-editor-move";
    upBtn.textContent = "▲";
    upBtn.title = "Move up";
    upBtn.disabled = idx === 0;
    upBtn.addEventListener("click", (function(i) {
      return function() { moveDomain(i, -1); };
    })(idx));

    var downBtn = document.createElement("button");
    downBtn.type = "button";
    downBtn.className = "btn-icon domain-editor-move";
    downBtn.textContent = "▼";
    downBtn.title = "Move down";
    downBtn.disabled = idx === editorDomains.length - 1;
    downBtn.addEventListener("click", (function(i) {
      return function() { moveDomain(i, 1); };
    })(idx));

    orderBtns.appendChild(upBtn);
    orderBtns.appendChild(downBtn);

    var nameInput = document.createElement("input");
    nameInput.type = "text";
    nameInput.className = "form-input domain-editor-name";
    nameInput.placeholder = "Domain name";
    nameInput.maxLength = 50;
    nameInput.value = domain.name || "";
    nameInput.addEventListener("input", (function(i) {
      return function(e) {
        editorDomains[i].name = e.target.value;
        clearDomainEditorError();
      };
    })(idx));

    var emojiInput = document.createElement("input");
    emojiInput.type = "text";
    emojiInput.className = "form-input domain-editor-emoji";
    emojiInput.placeholder = "🎯";
    emojiInput.maxLength = 2;
    emojiInput.value = domain.emoji || "";
    emojiInput.addEventListener("input", (function(i) {
      return function(e) { editorDomains[i].emoji = e.target.value; };
    })(idx));

    var removeBtn = document.createElement("button");
    removeBtn.type = "button";
    removeBtn.className = "btn-icon domain-editor-remove";
    removeBtn.textContent = "✕";
    removeBtn.title = "Remove domain";
    removeBtn.addEventListener("click", (function(i) {
      return function() { removeDomain(i); };
    })(idx));

    row.appendChild(orderBtns);
    row.appendChild(nameInput);
    row.appendChild(emojiInput);
    row.appendChild(removeBtn);
    listDiv.appendChild(row);
  });

  // Update count display
  var countEl = document.getElementById("domainEditorCount");
  if (countEl) {
    countEl.textContent = editorDomains.length + " / 20 domains";
  }
}

/**
 * Move a domain row up or down in the list.
 * @param {number} idx - Current index of the domain.
 * @param {number} dir - Direction: -1 for up, +1 for down.
 */
function moveDomain(idx, dir) {
  var newIdx = idx + dir;
  if (newIdx < 0 || newIdx >= editorDomains.length) return;
  var temp = editorDomains[idx];
  editorDomains[idx] = editorDomains[newIdx];
  editorDomains[newIdx] = temp;
  renderDomainEditor();
}

/**
 * Remove a domain row from the editor list.
 * @param {number} idx - Index of the domain to remove.
 */
function removeDomain(idx) {
  editorDomains.splice(idx, 1);
  clearDomainEditorError();
  renderDomainEditor();
}

/**
 * Add a new empty domain row to the editor list.
 */
function addDomain() {
  if (editorDomains.length >= 20) {
    showDomainEditorError("Maximum of 20 domains reached.");
    return;
  }
  editorDomains.push({ name: "", emoji: "" });
  renderDomainEditor();
  // Focus the new name input
  var rows = document.querySelectorAll(".domain-editor-name");
  if (rows.length > 0) rows[rows.length - 1].focus();
}

/**
 * Reset the editor to DEFAULT_DOMAINS.
 */
function resetDomainsToDefaults() {
  editorDomains = DEFAULT_DOMAINS.map(function(d) {
    return { name: d.name, emoji: d.emoji };
  });
  clearDomainEditorError();
  renderDomainEditor();
}

/**
 * Show a validation error in the domain editor.
 * @param {string} msg - Error message to display.
 */
function showDomainEditorError(msg) {
  var el = document.getElementById("domainEditorError");
  if (el) {
    el.textContent = msg;
    el.classList.add("visible");
  }
}

/**
 * Clear the domain editor error message.
 */
function clearDomainEditorError() {
  var el = document.getElementById("domainEditorError");
  if (el) {
    el.textContent = "";
    el.classList.remove("visible");
  }
}

/**
 * Save the current domain editor list via PUT /event-config.
 * Validates client-side first, then sends to the API.
 */
async function saveDomains() {
  clearDomainEditorError();

  // Trim names before validation
  editorDomains.forEach(function(d) { d.name = (d.name || "").trim(); });

  var error = validateDomainList();
  if (error) {
    showDomainEditorError(error);
    return;
  }

  var saveBtn = document.getElementById("domainEditorSaveBtn");
  if (saveBtn) {
    saveBtn.disabled = true;
    saveBtn.textContent = "Saving…";
  }

  try {
    var payload = {
      event_id: selectedEventId,
      domains: editorDomains.map(function(d) {
        return { name: d.name, emoji: d.emoji || "" };
      }),
    };

    // Fetch current event_name to include in the PUT
    var configResp = await fetch(
      API_BASE_URL + "/event-config?event_id=" + encodeURIComponent(selectedEventId)
    );
    if (configResp.ok) {
      var configData = await configResp.json();
      if (configData.event_name) {
        payload.event_name = configData.event_name;
      }
    }

    var response = await fetch(API_BASE_URL + "/event-config", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });

    if (!response.ok) {
      var errData = await response.json().catch(function() { return {}; });
      throw new Error(errData.error || "Failed to save domains (HTTP " + response.status + ")");
    }

    showDomainEditorSuccess("Domains saved successfully.");
  } catch (err) {
    showDomainEditorError(err.message || "Failed to save domains.");
  } finally {
    if (saveBtn) {
      saveBtn.disabled = false;
      saveBtn.textContent = "Save Domains";
    }
  }
}

/**
 * Show a success message in the domain editor.
 * @param {string} msg - Success message to display.
 */
function showDomainEditorSuccess(msg) {
  var el = document.getElementById("domainEditorError");
  if (el) {
    el.textContent = msg;
    el.className = "domain-editor-message message message-success visible";
    setTimeout(function() {
      el.textContent = "";
      el.className = "domain-editor-message message message-error";
      el.classList.remove("visible");
    }, 3000);
  }
}

/**
 * Build the Domain Editor HTML section and append it to the event detail.
 * Called once when an event is selected; subsequent updates use renderDomainEditor().
 */
function buildDomainEditorSection() {
  // Remove existing editor if present
  var existing = document.getElementById("domainEditorSection");
  if (existing) existing.remove();

  var section = document.createElement("div");
  section.id = "domainEditorSection";
  section.className = "mt-lg";

  section.innerHTML =
    '<h3 class="text-center">Interest Domains</h3>' +
    '<p class="text-center" style="color: var(--color-text-muted); font-size: 0.85rem; margin-top: 4px;">' +
    'Configure the interest domains attendees can choose from during signup.</p>' +
    '<div id="domainEditorLoading" class="text-center mt-md">' +
    '<span class="spinner" role="status" aria-label="Loading domains"></span>' +
    '</div>' +
    '<div id="domainEditorContent" class="hidden">' +
    '<div id="domainEditorList" class="mt-md"></div>' +
    '<div class="domain-editor-footer mt-md">' +
    '<span id="domainEditorCount" class="domain-editor-count"></span>' +
    '<div class="domain-editor-actions">' +
    '<button type="button" class="btn btn-primary" id="domainEditorAddBtn" style="font-size: 0.85rem; padding: 6px 14px;">+ Add Domain</button>' +
    '<button type="button" class="btn btn-primary" id="domainEditorResetBtn" style="font-size: 0.85rem; padding: 6px 14px;">Reset to Defaults</button>' +
    '</div>' +
    '</div>' +
    '<div id="domainEditorError" class="domain-editor-message message message-error mt-md" role="alert"></div>' +
    '<div class="text-center mt-md">' +
    '<button type="button" class="btn btn-accent" id="domainEditorSaveBtn">Save Domains</button>' +
    '</div>' +
    '</div>';

  eventDetailSection.appendChild(section);

  // Wire up buttons
  document.getElementById("domainEditorAddBtn").addEventListener("click", addDomain);
  document.getElementById("domainEditorResetBtn").addEventListener("click", resetDomainsToDefaults);
  document.getElementById("domainEditorSaveBtn").addEventListener("click", saveDomains);
}

/**
 * Fetch the event's current domain config and populate the editor.
 * @param {string} eventId - The event ID to fetch domains for.
 */
async function loadDomainEditor(eventId) {
  buildDomainEditorSection();

  var loadingEl = document.getElementById("domainEditorLoading");
  var contentEl = document.getElementById("domainEditorContent");

  try {
    var response = await fetch(
      API_BASE_URL + "/event-config?event_id=" + encodeURIComponent(eventId)
    );
    if (!response.ok) throw new Error("HTTP " + response.status);
    var data = await response.json();

    var domains = data.domains && data.domains.length ? data.domains : DEFAULT_DOMAINS;
    editorDomains = domains.map(function(d) {
      return { name: d.name || "", emoji: d.emoji || "" };
    });
  } catch (err) {
    editorDomains = DEFAULT_DOMAINS.map(function(d) {
      return { name: d.name, emoji: d.emoji };
    });
  }

  if (loadingEl) loadingEl.classList.add("hidden");
  if (contentEl) contentEl.classList.remove("hidden");
  renderDomainEditor();
}

// --- Template Editor ---

/**
 * Substitute placeholder variables in a template string with sample data.
 * Unknown placeholders are left unchanged.
 * @param {string} template - Template string with {placeholder} tokens.
 * @param {object} data - Key-value pairs for substitution.
 * @returns {string} Rendered string.
 */
function substituteTemplatePlaceholders(template, data) {
  return template.replace(/\{(\w+)\}/g, function(match, key) {
    return Object.prototype.hasOwnProperty.call(data, key) ? data[key] : match;
  });
}

/**
 * Simple HTML pretty-printer for display in a textarea.
 * Adds newlines and indentation after opening/closing tags.
 * @param {string} html - Minified HTML string.
 * @returns {string} Indented HTML string.
 */
function prettyPrintHtml(html) {
  if (!html) return "";
  var formatted = "";
  var indent = 0;
  var tokens = html.replace(/>\s*</g, ">\n<").split("\n");
  for (var i = 0; i < tokens.length; i++) {
    var token = tokens[i].trim();
    if (!token) continue;
    if (token.match(/^<\/\w/)) {
      indent = Math.max(indent - 1, 0);
    }
    formatted += "  ".repeat(indent) + token + "\n";
    if (token.match(/^<\w[^>]*[^\/]>$/) && !token.match(/^<(br|hr|img|input|meta|link)/i)) {
      indent++;
    }
  }
  return formatted.trim();
}

/**
 * Build the Template Editor HTML section and append it to the event detail.
 * Creates subject input, body textarea, placeholder reference,
 * live preview panel, and Save/Reset buttons.
 */
function buildTemplateEditorSection() {
  var existing = document.getElementById("templateEditorSection");
  if (existing) existing.remove();

  var section = document.createElement("div");
  section.id = "templateEditorSection";
  section.className = "mt-lg";

  section.innerHTML =
    '<h3 class="text-center">Email Template</h3>' +
    '<p class="text-center" style="color: var(--color-text-muted); font-size: 0.85rem; margin-top: 4px;">' +
    'Customize the match notification email sent to attendees.</p>' +
    '<div id="templateEditorLoading" class="text-center mt-md">' +
    '<span class="spinner" role="status" aria-label="Loading template"></span>' +
    '</div>' +
    '<div id="templateEditorContent" class="hidden">' +
    '<div class="form-group mt-md">' +
    '<label for="templateSubjectInput">Subject</label>' +
    '<input type="text" id="templateSubjectInput" class="form-input" maxlength="200" placeholder="Email subject template">' +
    '<span id="templateSubjectCount" style="font-size: 0.75rem; color: var(--color-text-muted);">0 / 200</span>' +
    '</div>' +
    '<div class="form-group mt-md">' +
    '<label for="templateBodyInput">Body (plain text)</label>' +
    '<textarea id="templateBodyInput" class="form-input" rows="10" maxlength="5000" placeholder="Email body template" style="resize: vertical; font-family: monospace; font-size: 0.85rem;"></textarea>' +
    '<span id="templateBodyCount" style="font-size: 0.75rem; color: var(--color-text-muted);">0 / 5000</span>' +
    '</div>' +
    '<div class="form-group mt-md">' +
    '<label for="templateBodyHtmlInput">Body (HTML) <span style="font-size:0.75rem;color:var(--color-text-muted);">— optional, improves deliverability</span></label>' +
    '<textarea id="templateBodyHtmlInput" class="form-input" rows="12" maxlength="20000" placeholder="HTML email body template" style="resize: vertical; font-family: monospace; font-size: 0.85rem;"></textarea>' +
    '<span id="templateBodyHtmlCount" style="font-size: 0.75rem; color: var(--color-text-muted);">0 / 20000</span>' +
    '</div>' +
    '<div class="mt-md" style="background: var(--color-bg-alt, #f5f5f5); border-radius: 8px; padding: 12px; font-size: 0.82rem;">' +
    '<strong>Available Placeholders:</strong>' +
    '<ul style="margin: 6px 0 0 16px; padding: 0; list-style: disc;">' +
    '<li><code>{recipient_name}</code> — Recipient\'s name</li>' +
    '<li><code>{partner_name}</code> — Matched partner\'s name</li>' +
    '<li><code>{partner_email}</code> — Matched partner\'s email</li>' +
    '<li><code>{shared_domains}</code> — Shared interest domains</li>' +
    '<li><code>{event_name}</code> — Event name</li>' +
    '</ul>' +
    '</div>' +
    '<div class="mt-md">' +
    '<strong>Live Preview:</strong>' +
    '<div id="templatePreviewPanel" style="background: var(--color-bg-alt, #f5f5f5); border: 1px solid var(--color-border, #ddd); border-radius: 8px; padding: 12px; margin-top: 6px; font-size: 0.85rem;">' +
    '<div id="templatePreviewSubject" style="font-weight: bold; margin-bottom: 8px;"></div>' +
    '<pre id="templatePreviewBody" style="white-space: pre-wrap; word-break: break-word; margin: 0; font-family: inherit;"></pre>' +
    '<div id="templatePreviewHtmlWrapper" class="hidden" style="margin-top: 12px; border-top: 1px solid var(--color-border, #ddd); padding-top: 12px;">' +
    '<strong style="font-size: 0.8rem; color: var(--color-text-muted);">HTML Preview:</strong>' +
    '<iframe id="templatePreviewHtml" style="width:100%;border:1px solid var(--color-border,#ddd);border-radius:4px;margin-top:6px;min-height:300px;" sandbox="allow-same-origin"></iframe>' +
    '</div>' +
    '</div>' +
    '</div>' +
    '<div class="domain-editor-footer mt-md">' +
    '<div></div>' +
    '<div class="domain-editor-actions">' +
    '<button type="button" class="btn btn-primary" id="templateEditorResetBtn" style="font-size: 0.85rem; padding: 6px 14px;">Reset to Default</button>' +
    '</div>' +
    '</div>' +
    '<div id="templateEditorError" class="domain-editor-message message message-error mt-md" role="alert"></div>' +
    '<div class="text-center mt-md">' +
    '<button type="button" class="btn btn-accent" id="templateEditorSaveBtn">Save Template</button>' +
    '</div>' +
    '</div>';

  eventDetailSection.appendChild(section);

  // Wire up buttons
  document.getElementById("templateEditorResetBtn").addEventListener("click", resetTemplateToDefault);
  document.getElementById("templateEditorSaveBtn").addEventListener("click", saveTemplate);

  // Wire up live preview on input
  var subjectInput = document.getElementById("templateSubjectInput");
  var bodyInput = document.getElementById("templateBodyInput");

  subjectInput.addEventListener("input", function() {
    updateTemplateCharCount("templateSubjectInput", "templateSubjectCount", 200);
    renderTemplatePreview();
  });
  bodyInput.addEventListener("input", function() {
    updateTemplateCharCount("templateBodyInput", "templateBodyCount", 5000);
    renderTemplatePreview();
  });

  var bodyHtmlInput = document.getElementById("templateBodyHtmlInput");
  if (bodyHtmlInput) {
    bodyHtmlInput.addEventListener("input", function() {
      updateTemplateCharCount("templateBodyHtmlInput", "templateBodyHtmlCount", 20000);
      renderTemplatePreview();
    });
  }
}

/**
 * Update a character count display for a template field.
 * @param {string} inputId - ID of the input/textarea element.
 * @param {string} countId - ID of the count display element.
 * @param {number} max - Maximum allowed characters.
 */
function updateTemplateCharCount(inputId, countId, max) {
  var input = document.getElementById(inputId);
  var countEl = document.getElementById(countId);
  if (input && countEl) {
    var len = input.value.length;
    countEl.textContent = len + " / " + max;
    countEl.style.color = len > max ? "var(--color-error, red)" : "var(--color-text-muted)";
  }
}

/**
 * Fetch the event's current email template and populate the editor.
 * Falls back to DEFAULT_EMAIL_TEMPLATE on error.
 * @param {string} eventId - The event ID to fetch the template for.
 */
async function loadTemplateEditor(eventId) {
  buildTemplateEditorSection();

  var loadingEl = document.getElementById("templateEditorLoading");
  var contentEl = document.getElementById("templateEditorContent");
  var subjectInput = document.getElementById("templateSubjectInput");
  var bodyInput = document.getElementById("templateBodyInput");

  var template = DEFAULT_EMAIL_TEMPLATE;

  try {
    var response = await fetch(
      API_BASE_URL + "/event-config?event_id=" + encodeURIComponent(eventId)
    );
    if (!response.ok) throw new Error("HTTP " + response.status);
    var data = await response.json();

    if (data.email_template &&
        typeof data.email_template.subject === "string" &&
        typeof data.email_template.body === "string") {
      template = data.email_template;
    }
  } catch (err) {
    // Fall back to default template
  }

  if (subjectInput) subjectInput.value = template.subject;
  if (bodyInput) bodyInput.value = template.body;

  var bodyHtmlInput = document.getElementById("templateBodyHtmlInput");
  if (bodyHtmlInput) {
    bodyHtmlInput.value = prettyPrintHtml(template.body_html || "");
  }

  updateTemplateCharCount("templateSubjectInput", "templateSubjectCount", 200);
  updateTemplateCharCount("templateBodyInput", "templateBodyCount", 5000);
  updateTemplateCharCount("templateBodyHtmlInput", "templateBodyHtmlCount", 20000);

  if (loadingEl) loadingEl.classList.add("hidden");
  if (contentEl) contentEl.classList.remove("hidden");

  renderTemplatePreview();
}

/**
 * Render the live preview panel by substituting sample data
 * into the current subject and body template fields.
 */
function renderTemplatePreview() {
  var subjectInput = document.getElementById("templateSubjectInput");
  var bodyInput = document.getElementById("templateBodyInput");
  var bodyHtmlInput = document.getElementById("templateBodyHtmlInput");
  var previewSubject = document.getElementById("templatePreviewSubject");
  var previewBody = document.getElementById("templatePreviewBody");
  var previewHtmlWrapper = document.getElementById("templatePreviewHtmlWrapper");
  var previewHtmlFrame = document.getElementById("templatePreviewHtml");

  if (!subjectInput || !bodyInput || !previewSubject || !previewBody) return;

  var renderedSubject = substituteTemplatePlaceholders(subjectInput.value, SAMPLE_PREVIEW_DATA);
  var renderedBody = substituteTemplatePlaceholders(bodyInput.value, SAMPLE_PREVIEW_DATA);

  previewSubject.textContent = renderedSubject;
  previewBody.textContent = renderedBody;

  var htmlVal = bodyHtmlInput ? bodyHtmlInput.value.trim() : "";
  if (htmlVal && previewHtmlWrapper && previewHtmlFrame) {
    var renderedHtml = substituteTemplatePlaceholders(htmlVal, SAMPLE_PREVIEW_DATA);
    previewHtmlWrapper.classList.remove("hidden");
    var doc = previewHtmlFrame.contentDocument || previewHtmlFrame.contentWindow.document;
    doc.open();
    doc.write(renderedHtml);
    doc.close();
  } else if (previewHtmlWrapper) {
    previewHtmlWrapper.classList.add("hidden");
  }
}

/**
 * Show a message in the template editor (error or success).
 * @param {string} msg - Message text to display.
 * @param {boolean} isSuccess - True for success styling, false for error.
 */
function showTemplateEditorMessage(msg, isSuccess) {
  var el = document.getElementById("templateEditorError");
  if (!el) return;
  el.textContent = msg;
  if (isSuccess) {
    el.className = "domain-editor-message message message-success visible";
    setTimeout(function() {
      el.textContent = "";
      el.className = "domain-editor-message message message-error";
      el.classList.remove("visible");
    }, 3000);
  } else {
    el.className = "domain-editor-message message message-error visible";
  }
}

/**
 * Clear the template editor message.
 */
function clearTemplateEditorMessage() {
  var el = document.getElementById("templateEditorError");
  if (el) {
    el.textContent = "";
    el.classList.remove("visible");
  }
}

/**
 * Validate and save the current email template via PUT /event-config.
 * Client-side validates subject (non-empty, ≤200 chars) and body (non-empty, ≤5000 chars).
 */
async function saveTemplate() {
  clearTemplateEditorMessage();

  if (!selectedEventId) {
    showTemplateEditorMessage("No event selected.", false);
    return;
  }

  var subjectInput = document.getElementById("templateSubjectInput");
  var bodyInput = document.getElementById("templateBodyInput");
  if (!subjectInput || !bodyInput) return;

  var subject = subjectInput.value.trim();
  var body = bodyInput.value.trim();
  var bodyHtmlInput = document.getElementById("templateBodyHtmlInput");
  var bodyHtml = bodyHtmlInput ? bodyHtmlInput.value.trim() : "";

  // Client-side validation
  if (!subject) {
    showTemplateEditorMessage("Subject must not be empty.", false);
    return;
  }
  if (subject.length > 200) {
    showTemplateEditorMessage("Subject must be at most 200 characters.", false);
    return;
  }
  if (!body) {
    showTemplateEditorMessage("Body must not be empty.", false);
    return;
  }
  if (body.length > 5000) {
    showTemplateEditorMessage("Body must be at most 5000 characters.", false);
    return;
  }
  if (bodyHtml.length > 20000) {
    showTemplateEditorMessage("HTML body must be at most 20000 characters.", false);
    return;
  }

  var saveBtn = document.getElementById("templateEditorSaveBtn");
  if (saveBtn) {
    saveBtn.disabled = true;
    saveBtn.textContent = "Saving…";
  }

  try {
    var payload = {
      event_id: selectedEventId,
      email_template: {
        subject: subject,
        body: body,
      },
    };
    if (bodyHtml) {
      payload.email_template.body_html = bodyHtml;
    }

    var response = await fetch(API_BASE_URL + "/event-config", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });

    if (!response.ok) {
      var errData = await response.json().catch(function() { return {}; });
      throw new Error(errData.error || "Failed to save template (HTTP " + response.status + ")");
    }

    showTemplateEditorMessage("Template saved successfully.", true);
  } catch (err) {
    showTemplateEditorMessage(err.message || "Failed to save template.", false);
  } finally {
    if (saveBtn) {
      saveBtn.disabled = false;
      saveBtn.textContent = "Save Template";
    }
  }
}

/**
 * Reset the template editor fields to the DEFAULT_EMAIL_TEMPLATE values.
 */
function resetTemplateToDefault() {
  var subjectInput = document.getElementById("templateSubjectInput");
  var bodyInput = document.getElementById("templateBodyInput");
  var bodyHtmlInput = document.getElementById("templateBodyHtmlInput");

  if (subjectInput) subjectInput.value = DEFAULT_EMAIL_TEMPLATE.subject;
  if (bodyInput) bodyInput.value = DEFAULT_EMAIL_TEMPLATE.body;
  if (bodyHtmlInput) bodyHtmlInput.value = DEFAULT_EMAIL_TEMPLATE.body_html || "";

  updateTemplateCharCount("templateSubjectInput", "templateSubjectCount", 200);
  updateTemplateCharCount("templateBodyInput", "templateBodyCount", 5000);
  updateTemplateCharCount("templateBodyHtmlInput", "templateBodyHtmlCount", 20000);

  clearTemplateEditorMessage();
  renderTemplatePreview();
}

// --- Event listeners ---
createEventBtn.addEventListener("click", handleCreateEvent);
importFileInput.addEventListener("change", handleImportFile);

// --- Init ---
loadEvents();
loadHistory();

