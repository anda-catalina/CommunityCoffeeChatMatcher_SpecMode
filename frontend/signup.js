/**
 * Anda's Coffee Chat Matcher — Signup Form Handler
 *
 * Handles domain chip selection, client-side validation,
 * API submission, and confirmation/error display.
 */

/* global fetch */

// --- Configuration ---
const API_BASE_URL = window.COFFEE_CHAT_API_URL || "";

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
const eventId = getEventIdFromUrl();

// --- Domain data ---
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
var DOMAINS = [];

// --- State ---
const selectedDomains = new Set();

// --- DOM references ---
const signupForm = document.getElementById("signupForm");
const nameInput = document.getElementById("nameInput");
const emailInput = document.getElementById("emailInput");
const domainChipsContainer = document.getElementById("domainChips");
const submitBtn = document.getElementById("submitBtn");
const confirmationMessage = document.getElementById("confirmationMessage");
const errorMessage = document.getElementById("errorMessage");
const nameError = document.getElementById("nameError");
const emailError = document.getElementById("emailError");
const domainsError = document.getElementById("domainsError");
const consentCheckbox = document.getElementById("consentCheckbox");
const consentError = document.getElementById("consentError");
const disclaimerCheckbox = document.getElementById("disclaimerCheckbox");
const disclaimerError = document.getElementById("disclaimerError");

// --- Initialise domain chips ---
function renderDomainChips() {
  domainChipsContainer.innerHTML = "";
  DOMAINS.forEach((domain) => {
    const chip = document.createElement("button");
    chip.type = "button";
    chip.className = "domain-chip";
    chip.setAttribute("role", "checkbox");
    chip.setAttribute("aria-checked", "false");
    chip.setAttribute("aria-label", domain.name);
    chip.innerHTML =
      '<span class="chip-emoji">' + domain.emoji + "</span> " + domain.name;

    chip.addEventListener("click", () => {
      toggleDomain(domain.name, chip);
    });

    domainChipsContainer.appendChild(chip);
  });
}

/**
 * Fetch the event's domain list from the API and populate DOMAINS.
 * Shows a loading indicator while fetching, falls back to DEFAULT_DOMAINS on error.
 */
async function loadDomains() {
  domainChipsContainer.innerHTML = '<p class="loading-text">Chargement des domaines…</p>';

  if (!eventId) {
    DOMAINS = DEFAULT_DOMAINS;
    renderDomainChips();
    return;
  }

  try {
    var url = API_BASE_URL + "/event-config?event_id=" + encodeURIComponent(eventId);
    var response = await fetch(url);
    if (!response.ok) throw new Error("HTTP " + response.status);
    var data = await response.json();
    DOMAINS = data.domains && data.domains.length ? data.domains : DEFAULT_DOMAINS;
  } catch (err) {
    DOMAINS = DEFAULT_DOMAINS;
  }

  renderDomainChips();
}

function toggleDomain(domainName, chipEl) {
  if (selectedDomains.has(domainName)) {
    selectedDomains.delete(domainName);
    chipEl.classList.remove("selected");
    chipEl.setAttribute("aria-checked", "false");
  } else {
    selectedDomains.add(domainName);
    chipEl.classList.add("selected");
    chipEl.setAttribute("aria-checked", "true");
  }
  clearFieldError(domainsError);
}

// --- Validation helpers ---
const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

function validateName(name) {
  if (!name.trim()) {
    return "Merci de saisir votre nom.";
  }
  if (name.trim().length > 30) {
    return "Le nom doit contenir au maximum 30 caractères.";
  }
  return "";
}

function validateEmail(email) {
  if (!email.trim()) {
    return "Merci de saisir votre adresse e-mail.";
  }
  if (!EMAIL_RE.test(email.trim())) {
    return "Merci de saisir une adresse e-mail valide.";
  }
  if (email.trim().length > 254) {
    return "L’adresse e-mail doit contenir au maximum 254 caractères.";
  }
  return "";
}

function validateDomains() {
  if (selectedDomains.size < 2) {
    return "Merci de sélectionner au moins deux domaines d’intérêt.";
  }
  return "";
}

/**
 * Validate the email consent checkbox.
 * @returns {string} Error message, or empty string if valid.
 */
function validateConsent() {
  if (!consentCheckbox || !consentCheckbox.checked) {
    return "Merci d’accepter le partage de votre e-mail avec la personne avec qui vous serez mis(e) en relation.";
  }
  return "";
}
/**
 * Validate the disclaimer checkbox.
 * @returns {string} Error message, or empty string if valid.
 */
function validateDisclaimer() {
  if (!disclaimerCheckbox || !disclaimerCheckbox.checked) {
    return "Merci de confirmer que vous avez pris connaissance de cette information.";
  }
  return "";
}

function showFieldError(el, msg) {
  el.textContent = msg;
}

function clearFieldError(el) {
  el.textContent = "";
}

function clearAllErrors() {
  clearFieldError(nameError);
  clearFieldError(emailError);
  clearFieldError(domainsError);
  if (consentError) clearFieldError(consentError);
  if (disclaimerError) clearFieldError(disclaimerError);
  hideMessage(errorMessage);
}

// --- Message display ---
function showMessage(el, text, useHTML) {
  if (useHTML) {
    el.innerHTML = text;
  } else {
    el.textContent = text;
  }
  el.classList.add("visible");
}

function hideMessage(el) {
  el.textContent = "";
  el.classList.remove("visible");
}

// --- Form submission ---
signupForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  clearAllErrors();
  hideMessage(confirmationMessage);

  // Client-side validation
  const nameVal = nameInput.value;
  const emailVal = emailInput.value;

  const nameErr = validateName(nameVal);
  const emailErr = validateEmail(emailVal);
  const domainsErr = validateDomains();
  const consentErr = validateConsent();
  const disclaimerErr = validateDisclaimer();

  let hasError = false;

  if (nameErr) {
    showFieldError(nameError, nameErr);
    hasError = true;
  }
  if (emailErr) {
    showFieldError(emailError, emailErr);
    hasError = true;
  }
  if (domainsErr) {
    showFieldError(domainsError, domainsErr);
    hasError = true;
  }
  if (consentErr) {
    showFieldError(consentError, consentErr);
    hasError = true;
  }
  if (disclaimerErr) {
    showFieldError(disclaimerError, disclaimerErr);
    hasError = true;
  }

  if (hasError) return;

  // Disable button to prevent double-submission
  submitBtn.disabled = true;
  submitBtn.textContent = "Inscription…";

  try {
    const payload = {
      event_id: eventId,
      name: nameVal.trim(),
      email: emailVal.trim(),
      domains: Array.from(selectedDomains),
    };

    const response = await fetch(API_BASE_URL + "/signup", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });

    const data = await response.json();
    if (response.status === 201) {
      signupForm.classList.add("hidden");
      var pageHeader = document.querySelector(".page-header");
      if (pageHeader) pageHeader.classList.add("hidden");
      showMessage(
        confirmationMessage,
        '<div class="confirmation-content">' +
        '<h2 class="confirmation-title">Vous êtes inscrit(e) !</h2>' +
        '<p class="confirmation-note">' +
        'Le matching sera réalisé en live pendant la session <strong>DEV212</strong> lors de l\'AWS Summit à Paris.' +
        '</p>' +
        'Vous recevrez ensuite un email avec votre partenaire de coffee chat.' +
        '</p>' +
        '<p class="confirmation-session">' +
        '<div class="speaker-card">' +
        '<img src="speaker.png" alt="Anda-Catalina Giraud" class="speaker-photo">' +
        '<a href="https://www.linkedin.com/in/anda-catalina/" target="_blank" rel="noopener noreferrer" class="speaker-name" style="text-decoration: none;">Anda-Catalina Giraud <svg xmlns="http://www.w3.org/2000/svg" width="14" height="14" viewBox="0 0 24 24" fill="currentColor" style="vertical-align: middle; margin-left: 4px;"><path d="M19 0h-14c-2.761 0-5 2.239-5 5v14c0 2.761 2.239 5 5 5h14c2.762 0 5-2.239 5-5v-14c0-2.761-2.238-5-5-5zm-11 19h-3v-11h3v11zm-1.5-12.268c-.966 0-1.75-.79-1.75-1.764s.784-1.764 1.75-1.764 1.75.79 1.75 1.764-.783 1.764-1.75 1.764zm13.5 12.268h-3v-5.604c0-3.368-4-3.113-4 0v5.604h-3v-11h3v1.765c1.396-2.586 7-2.777 7 2.476v6.759z"/></svg></a>' +
        '</div>' +
        '</p>' +
        '<p class="confirmation-details">Rendez-vous à 14h à la Developer Community Zone<br>' +
        '<span class="confirmation-note">DEV212 : "Des cartes perforées à l\'IA : la nouvelle posture des développeurs"</span>' +
        '</p>' +
        '</div>',
        true
      );
    } else if (response.status === 409) {
      showMessage(
        errorMessage,
        "Cette adresse e-mail est déjà inscrite. Chaque personne ne peut s'inscrire qu'une seule fois."
      );
    } else if (response.status === 400) {
      showMessage(
        errorMessage,
        data.error || "Veuillez vérifier vos informations et réessayer."
      );
    } else {
      showMessage(
        errorMessage,
        "Une erreur est survenue. Veuillez réessayer plus tard."
      );
    }
  } catch (err) {
    showMessage(
      errorMessage,
      "Impossible de contacter le serveur. Vérifiez votre connexion et réessayez."
    );
  } finally {
    submitBtn.disabled = false;
    submitBtn.textContent = "S'inscrire";
  }
});

function resetChips() {
  selectedDomains.clear();
  const chips = domainChipsContainer.querySelectorAll(".domain-chip");
  chips.forEach((chip) => {
    chip.classList.remove("selected");
    chip.setAttribute("aria-checked", "false");
  });
}

// --- Init ---

/**
 * If no event_id is present in the URL, hide the signup form
 * and show a friendly message telling the user they need a valid event link.
 */
if (!eventId) {
  signupForm.classList.add("hidden");
  var pageHeader = document.querySelector(".page-header");
  if (pageHeader) pageHeader.classList.add("hidden");
  showMessage(
    confirmationMessage,
    '<div class="confirmation-content">' +
    '<p style="color: var(--color-text-muted);">Pour vous inscrire, vous avez besoin d\'un lien personnalisé pour votre événement.</p>' +
    '<p style="color: var(--color-text-muted); margin-top: 8px;">Contactez l\'organisateur de votre événement pour obtenir le lien d\'inscription.</p>' +
    '</div>',
    true
  );
}

loadDomains();

// --- Match status check ---

/**
 * Check if matching has already been run for this event.
 * If matches exist, hide the form and show a thank-you message.
 */
async function checkMatchStatus() {
  if (!eventId) return;

  try {
    var response = await fetch(API_BASE_URL + "/results?event_id=" + encodeURIComponent(eventId));
    if (!response.ok) {
      signupForm.classList.remove("hidden");
      return;
    }
    var data = await response.json();
    var matches = data.matches || [];
    if (matches.length === 0) {
      signupForm.classList.remove("hidden");
      return;
    }

    // Matching is done — hide the form and show the info message
    signupForm.classList.add("hidden");
    var pageHeader = document.querySelector(".page-header");
    if (pageHeader) pageHeader.classList.add("hidden");
    confirmationMessage.className = "message";
    confirmationMessage.style.cssText = "display: block; background: rgba(255,255,255,0.07); color: var(--color-text); padding: var(--space-xl) var(--space-lg); text-align: center;";
    confirmationMessage.innerHTML =
      '<div class="confirmation-content">' +
      '<p style="font-size: 1.2em;">☕ Le matching est terminé !</p>' +
      '<p style="margin-top: 8px;">Merci d\'avoir participé. Vous devriez recevoir un e-mail avec votre partenaire de coffee chat.</p>' +
      '<p style="margin-top: 12px; color: var(--color-text-muted);">💡 Tu organises un event ? Je cherche 5 événements pour tester ça gratuitement. ' +
      '<a href="https://tally.so/r/woe6Wp" target="_blank" rel="noopener noreferrer" style="color: var(--color-accent);">Inscris-toi ici</a>.</p>' +
      '</div>';
  } catch (err) {
    // Silently ignore — show the form if the check fails
    signupForm.classList.remove("hidden");
  }
}

checkMatchStatus();

// --- Event banner ---

/**
 * Fetch the configured event name from GET /event-config?event_id=X
 * and update the event banner text. Falls back to
 * "Anda's Coffee Chat Matcher" if the endpoint is unavailable or no event_id.
 */
async function loadEventBanner() {
  var bannerText = document.querySelector(".event-banner-text");
  if (!bannerText) return;

  if (!eventId) {
    var banner = document.getElementById("eventBanner");
    if (banner) banner.classList.add("hidden");
    return;
  }

  try {
    var url = API_BASE_URL + "/event-config?event_id=" + encodeURIComponent(eventId);
    var response = await fetch(url);
    if (!response.ok) throw new Error("HTTP " + response.status);
    var data = await response.json();
    var eventName = data.event_name || "";
    // Hide banner if event name is the default app name or empty
    if (!eventName || eventName === "Anda's Coffee Chat Matcher") {
      var banner = document.getElementById("eventBanner");
      if (banner) banner.classList.add("hidden");
      return;
    }
    bannerText.textContent = eventName;
  } catch (err) {
    var banner = document.getElementById("eventBanner");
    if (banner) banner.classList.add("hidden");
  }
}

(function initEventBanner() {
  var banner = document.getElementById("eventBanner");
  if (banner && window.SHOW_EVENT_BANNER === false) {
    banner.classList.add("hidden");
  }
  loadEventBanner();
})();
