/**
 * Anda's Coffee Chat Matcher — Admin Auth Gate
 *
 * Simple client-side passphrase check for admin/results pages.
 * Not a security boundary — just prevents casual access by participants.
 * Shows an inline password form instead of a browser prompt().
 */

const ADMIN_PASSPHRASE = "coffeeparis26";

/**
 * Check if the user has already authenticated this session.
 * If not, show a passphrase form overlay.
 */
function checkAdminAccess() {
  if (sessionStorage.getItem("admin_auth") === "true") {
    document.body.classList.remove("auth-pending");
    return;
  }

  // Build auth overlay
  var overlay = document.createElement("div");
  overlay.id = "authOverlay";
  overlay.style.cssText =
    "position:fixed;inset:0;z-index:9999;display:flex;align-items:center;" +
    "justify-content:center;background:var(--color-bg, #faf7f2);visibility:visible;";

  var card = document.createElement("div");
  card.style.cssText =
    "background:var(--color-surface, #fff);border:1px solid var(--color-border, #e0d5c7);" +
    "border-radius:12px;padding:32px;max-width:380px;width:90%;text-align:center;" +
    "box-shadow:0 8px 32px rgba(0,0,0,0.1);";

  var title = document.createElement("h2");
  title.textContent = "☕ Accès Admin";
  title.style.cssText = "margin:0 0 8px;color:var(--color-text, #3e2723);font-size:1.5rem;";

  var subtitle = document.createElement("p");
  subtitle.textContent = "Entrez le mot de passe pour continuer.";
  subtitle.style.cssText = "margin:0 0 20px;color:var(--color-text-muted, #8d6e63);font-size:0.9rem;";

  var inputWrap = document.createElement("div");
  inputWrap.style.cssText = "position:relative;margin-bottom:12px;";

  var input = document.createElement("input");
  input.type = "password";
  input.placeholder = "Mot de passe";
  input.autocomplete = "current-password";
  input.style.cssText =
    "width:100%;padding:10px 44px 10px 14px;font-size:1rem;border:1px solid var(--color-border, #e0d5c7);" +
    "border-radius:8px;background:var(--color-bg, #faf7f2);color:var(--color-text, #3e2723);" +
    "box-sizing:border-box;outline:none;";

  var toggleBtn = document.createElement("button");
  toggleBtn.type = "button";
  toggleBtn.textContent = "👁";
  toggleBtn.title = "Afficher / masquer";
  toggleBtn.setAttribute("aria-label", "Afficher ou masquer le mot de passe");
  toggleBtn.style.cssText =
    "position:absolute;right:8px;top:50%;transform:translateY(-50%);background:none;" +
    "border:none;cursor:pointer;font-size:1.1rem;padding:4px;opacity:0.6;";
  toggleBtn.addEventListener("click", function() {
    if (input.type === "password") {
      input.type = "text";
      toggleBtn.textContent = "🙈";
    } else {
      input.type = "password";
      toggleBtn.textContent = "👁";
    }
    input.focus();
  });

  inputWrap.appendChild(input);
  inputWrap.appendChild(toggleBtn);

  var errorMsg = document.createElement("p");
  errorMsg.style.cssText =
    "color:var(--color-error, #c62828);font-size:0.85rem;margin:0 0 12px;min-height:1.2em;";

  var submitBtn = document.createElement("button");
  submitBtn.type = "button";
  submitBtn.textContent = "Accéder";
  submitBtn.style.cssText =
    "width:100%;padding:10px;font-size:1rem;font-weight:700;border:none;border-radius:8px;" +
    "background:linear-gradient(135deg, #bf6c2a, #a85a1e);color:#fff;cursor:pointer;";

  function tryAuth() {
    if (input.value === ADMIN_PASSPHRASE) {
      sessionStorage.setItem("admin_auth", "true");
      overlay.remove();
      document.body.classList.remove("auth-pending");
    } else {
      errorMsg.textContent = "Mot de passe incorrect.";
      input.value = "";
      input.focus();
    }
  }

  submitBtn.addEventListener("click", tryAuth);
  input.addEventListener("keydown", function(e) {
    if (e.key === "Enter") tryAuth();
  });

  card.appendChild(title);
  card.appendChild(subtitle);
  card.appendChild(inputWrap);
  card.appendChild(errorMsg);
  card.appendChild(submitBtn);
  overlay.appendChild(card);
  document.body.appendChild(overlay);

  input.focus();
}

checkAdminAccess();
