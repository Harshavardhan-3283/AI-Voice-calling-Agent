/**
 * Voice AI CRM — Embeddable Website Lead Capture Form Script
 * Under 5KB unminified, zero dependencies.
 * Automatically injects honeypot bot trap, captures proof of consent,
 * validates Indian mobile numbers, and posts to /api/v1/public/leads.
 */
(function () {
  "use strict";
  var OWN_SCRIPT = document.currentScript;

  var MESSAGES = {
    en: {
      submitting: "Submitting...",
      success: "Thank you! Our AI assistant will call you shortly.",
      err_consent: "Please agree to receive a call to continue.",
      err_phone: "Please enter a valid 10-digit Indian mobile number.",
      err_name: "Please enter your name.",
      err_general: "Submission failed. Please try again or contact us directly.",
    },
    te: {
      submitting: "పంపుతోంది...",
      success: "ధన్యవాదాలు! మా AI అసిస్టెంట్ కొద్దిసేపట్లో మీకు కాల్ చేస్తుంది.",
      err_consent: "కొనసాగడానికి దయచేసి కాల్ అనుమతించండి.",
      err_phone: "దయచేసి సరైన 10 అంకెల మొబైల్ నంబర్ నమోదు చేయండి.",
      err_name: "దయచేసి మీ పేరు నమోదు చేయండి.",
      err_general: "సమర్పణ విఫలమైంది. దయచేసి మళ్లీ ప్రయత్నించండి.",
    },
  };

  function normalisePhone(val) {
    if (!val) return null;
    var digits = String(val).replace(/\D/g, "");
    if (digits.length === 12 && digits.indexOf("91") === 0) {
      digits = digits.substring(2);
    } else if (digits.length === 11 && digits.indexOf("0") === 0) {
      digits = digits.substring(1);
    }
    if (digits.length === 10 && /^[6-9]/.test(digits)) {
      return digits;
    }
    return null;
  }

  function initForm(form) {
    if (form.__leadFormInitialized) return;
    form.__leadFormInitialized = true;

    var scriptTag = OWN_SCRIPT || document.querySelector("script[data-api-key]");
    var apiKey =
      form.getAttribute("data-api-key") ||
      (scriptTag ? scriptTag.getAttribute("data-api-key") : null) ||
      (form.querySelector("input[name='api_key']") ? form.querySelector("input[name='api_key']").value : "");

    var rawApiUrl =
      form.getAttribute("data-api-url") ||
      (scriptTag ? scriptTag.getAttribute("data-api-url") : null) ||
      window.location.origin;
    rawApiUrl = String(rawApiUrl).replace(/\/+$/, "");
    var apiUrl = rawApiUrl.indexOf("/api/v1/public/leads") !== -1
      ? rawApiUrl
      : rawApiUrl + "/api/v1/public/leads";

    var projectId =
      form.getAttribute("data-project-id") ||
      (scriptTag ? scriptTag.getAttribute("data-project-id") : null) ||
      (form.querySelector("input[name='project_id']") ? form.querySelector("input[name='project_id']").value : "") ||
      "";

    var lang = (form.getAttribute("data-lang") || (scriptTag ? scriptTag.getAttribute("data-lang") : null) || "en").toLowerCase();
    var msg = MESSAGES[lang] || MESSAGES.en;

    // 1. Inject hidden honeypot field
    var hpField = form.querySelector("input[name='hp']");
    if (!hpField) {
      hpField = document.createElement("input");
      hpField.type = "text";
      hpField.name = "hp";
      hpField.tabIndex = -1;
      hpField.autocomplete = "off";
      hpField.setAttribute("aria-hidden", "true");
      hpField.style.cssText = "position:absolute!important;left:-9999px!important;width:1px!important;height:1px!important;opacity:0!important;";
      form.appendChild(hpField);
    }

    // Status message container
    var statusEl = form.querySelector(".lead-form-status");
    if (!statusEl) {
      statusEl = document.createElement("div");
      statusEl.className = "lead-form-status";
      statusEl.style.cssText = "margin-top:12px;font-size:14px;display:none;padding:10px 14px;border-radius:6px;";
      form.appendChild(statusEl);
    }

    function showStatus(text, isError) {
      statusEl.textContent = text;
      statusEl.style.display = "block";
      statusEl.style.backgroundColor = isError ? "#FEE2E2" : "#D1FAE5";
      statusEl.style.color = isError ? "#991B1B" : "#065F46";
      statusEl.style.border = isError ? "1px solid #F87171" : "1px solid #34D399";
    }

    form.addEventListener("submit", function (e) {
      e.preventDefault();

      if (!apiKey) {
        showStatus("Configuration error: API key missing on form.", true);
        return;
      }

      var nameInput = form.querySelector("input[name='name'], input#name");
      var phoneInput = form.querySelector("input[name='phone'], input#phone");
      var emailInput = form.querySelector("input[name='email'], input#email");
      var reqInput = form.querySelector("input[name='requirement'], textarea[name='requirement'], select[name='requirement']");
      var projInput = form.querySelector("input[name='project_name'], select[name='project_name']");
      var consentCheckbox = form.querySelector("input[name='consent_given'], input#consent_given, input[type='checkbox']");

      var name = nameInput ? nameInput.value.trim() : "";
      var phoneRaw = phoneInput ? phoneInput.value.trim() : "";
      var email = emailInput ? emailInput.value.trim() : "";
      var req = reqInput ? reqInput.value.trim() : "";
      var proj = projInput ? projInput.value.trim() : "";
      var hp = hpField ? hpField.value.trim() : "";

      if (!name) {
        showStatus(msg.err_name, true);
        if (nameInput) nameInput.focus();
        return;
      }

      var cleanPhone = normalisePhone(phoneRaw);
      if (!cleanPhone) {
        showStatus(msg.err_phone, true);
        if (phoneInput) phoneInput.focus();
        return;
      }

      var consentGiven = consentCheckbox ? consentCheckbox.checked : true;
      if (!consentGiven) {
        showStatus(msg.err_consent, true);
        if (consentCheckbox) consentCheckbox.focus();
        return;
      }

      var submitBtn = form.querySelector("button[type='submit'], input[type='submit']");
      var originalBtnText = submitBtn ? (submitBtn.innerText || submitBtn.value) : "";
      if (submitBtn) {
        submitBtn.disabled = true;
        if (submitBtn.innerText) submitBtn.innerText = msg.submitting;
        else submitBtn.value = msg.submitting;
      }

      var consentLabel = consentCheckbox && consentCheckbox.parentElement ? consentCheckbox.parentElement.textContent.trim() : "";
      var consentText = consentLabel || "I agree to be contacted by an AI voice agent regarding property details.";

      var payload = {
        name: name,
        phone: cleanPhone,
        email: email || null,
        requirement: req || null,
        project_id: projectId || null,
        project_name: proj || null,
        preferred_language: lang || null,
        platform_source: (form.getAttribute("data-platform-source") || (scriptTag ? scriptTag.getAttribute("data-platform-source") : null) || "Embed Widget"),
        hp: hp,
        consent_given: true,
        consent_text: consentText.substring(0, 600),
        timestamp: new Date().toISOString(),
      };

      fetch(apiUrl, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-Api-Key": apiKey,
          "Accept": "application/json",
        },
        body: JSON.stringify(payload),
      })
        .then(function (res) {
          return res.json().then(function (data) {
            return { ok: res.ok, status: res.status, data: data };
          });
        })
        .then(function (resObj) {
          if (submitBtn) {
            submitBtn.disabled = false;
            if (submitBtn.innerText) submitBtn.innerText = originalBtnText;
            else submitBtn.value = originalBtnText;
          }

          if (resObj.ok) {
            showStatus(msg.success, false);
            form.reset();
            if (typeof window.onLeadSubmitted === "function") {
              window.onLeadSubmitted(resObj.data);
            }
          } else {
            var errMsg = (resObj.data && (resObj.data.detail || resObj.data.message)) || msg.err_general;
            showStatus(errMsg, true);
          }
        })
        .catch(function () {
          if (submitBtn) {
            submitBtn.disabled = false;
            if (submitBtn.innerText) submitBtn.innerText = originalBtnText;
            else submitBtn.value = originalBtnText;
          }
          showStatus(msg.err_general, true);
        });
    });
  }

  function autoInit() {
    var forms = document.querySelectorAll("form[data-lead-form], form#lead-form");
    for (var i = 0; i < forms.length; i++) {
      initForm(forms[i]);
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", autoInit);
  } else {
    autoInit();
  }

  window.initLeadForm = initForm;
})();
