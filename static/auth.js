// Accounts and login, shared by the site's pages.
//
// The browser remembers every logged-in account on this device:
// [{id, display_name, password, linked: [{kind, identifier, linked_at}]}].
// The password is the API credential (X-User-Password); it never leaves the browser
// except in API request headers.

"use strict";

// Pages that don't load i18n.js get English: the fallback text passed to I18n.t.
if (typeof I18n === "undefined") {
  globalThis.I18n = {
    t: (key, params = {}, fallback = key) =>
      fallback.replace(/\{(\w+)\}/g, (match, name) => (name in params ? params[name] : match)),
  };
}

const Auth = (() => {
  const ACCOUNTS_KEY = "game-platform.accounts.v1";
  const CURRENT_KEY = "game-platform.current-account.v1";

  const accountSnapshot = BuildPlayStorage.watchItem(ACCOUNTS_KEY);
  const currentSnapshot = BuildPlayStorage.watchItem(CURRENT_KEY);
  let selectionRevision = 0;
  const dailyLoginDays = new Map(), dailyLoginPending = new Map(), dailyLoginRetryAfter = new Map();

  function load() {
    try {
      const stored = JSON.parse(accountSnapshot()) ?? [];
      const accounts = stored.map(({referral_code: _retiredCode, ...account}) => account);
      if (stored.some(account => Object.hasOwn(account, "referral_code"))) save(accounts);
      return accounts;
    } catch {
      return [];
    }
  }

  function save(accounts) {
    // Denied storage still permits a login for the lifetime of this page.
    void BuildPlayStorage.setItem(ACCOUNTS_KEY, JSON.stringify(accounts)).catch(() => {});
  }

  function changed() {
    document.dispatchEvent(new CustomEvent("auth-changed"));
  }

  /** All remembered accounts, oldest first. */
  function accounts() {
    return load();
  }

  /** The current account, or null when logged out. Never throws: denied
   * storage reads as logged out (or the in-memory current account). */
  function current() {
    const id = currentSnapshot();
    return load().find((account) => account.id === id) ?? null;
  }

  function setCurrent(id) {
    const write = id ? BuildPlayStorage.setItem(CURRENT_KEY, id) : BuildPlayStorage.removeItem(CURRENT_KEY);
    void write.catch(() => {});
    selectionRevision++;
    closeDialog();
    changed();
  }

  /** Stores an /auth/* response (or a POST /users response) and makes it current.
   * Drops the merged-away account from the local list, if the login merged one:
   * it still exists server-side, marked as replaced by the surviving account,
   * so keeping a separate local entry would just duplicate the survivor. */
  function upsert(response, signOutId = null) {
    const rest = load().filter(
      (account) =>
        account.id !== signOutId && account.id !== response.user_id && account.id !== response.merged_from_user_id
    );
    rest.push({
      id: response.user_id,
      display_name: response.display_name,
      picture_url: response.picture_url ?? "",
      password: response.password,
      linked: response.linked_accounts ?? [],
      verified_login_bonus_granted: response.verified_login_bonus_granted === true,
      is_verified: response.is_verified ?? (response.linked_accounts ?? []).some(link => ["google", "email", "phone"].includes(link.kind)),
      free_tokens_granted: response.free_tokens_granted,
      last_token_grant_day: response.last_token_grant_day,
      token_balance: response.token_balance,
    });
    save(rest);
    // This browser has an account now, so a remembered invite has done its job.
    forgetMatchAttribution();
    setCurrent(response.user_id);
    return response;
  }

  function setPicture(id, picture) {
    const all = load(), account = all.find(a => a.id === id);
    if (!account || !picture || account.picture_url === picture) return false;
    account.picture_url = picture;
    save(all);
    return true;
  }

  /** Forgets one login without choosing another remembered account. */
  function remove(id) {
    const wasCurrent = current()?.id === id;
    const rest = load().filter((account) => account.id !== id);
    save(rest);
    if (wasCurrent) setCurrent("visitor");
    else changed();
  }

  function removeAll() {
    save([]);
    setCurrent("visitor");
  }

  /** Headers for apiRequest's {user}: the account itself works. */
  function headers(account) {
    return { ...(typeof visitorId === "function" ? {"X-Visitor-Id": visitorId()} : {}),
      ...(account ? {"X-User-Id": account.id, "X-User-Password": account.password} : {}) };
  }

  /** A retained verified session earns at most one reward per UTC visit day. */
  async function claimDailyLogin() {
    const account = current(), day = new Date().toISOString().slice(0, 10);
    if (!account || typeof navigator !== "undefined" && navigator.onLine === false || document.hidden) return;
    if (account.is_verified === false || account.last_token_grant_day >= day || account.free_tokens_granted >= 100 || dailyLoginDays.get(account.id) === day || (dailyLoginRetryAfter.get(account.id) ?? 0) > Date.now()) return;
    if (dailyLoginPending.has(account.id)) return dailyLoginPending.get(account.id);
    const revision = selectionRevision;
    const active = () => revision === selectionRevision && current()?.id === account.id && current()?.password === account.password;
    const remember = response => {
      const all = load(), stored = all.find(item => item.id === account.id);
      if (!stored) return;
      for (const key of ["is_verified", "free_tokens_granted", "last_token_grant_day", "token_balance"])
        if (response[key] !== undefined) stored[key] = response[key];
      save(all);
    };
    const pending = (async () => {
      try {
        const verified = account.is_verified === true || account.linked?.some(link => ["google", "email", "phone"].includes(link.kind));
        if (!verified) {
          const restored = await apiRequest("GET", "/auth/me", { user: account });
          if (!active() || !restored) return;
          remember(restored);
          if (!restored.is_verified || restored.free_tokens_granted >= 100 || restored.last_token_grant_day >= day) { dailyLoginDays.set(account.id, day); return; }
        }
        const granted = await apiRequest("POST", "/auth/daily-login", { user: account });
        if (!active() || typeof granted?.token_balance !== "number") return;
        dailyLoginDays.set(account.id, day);dailyLoginRetryAfter.delete(account.id);remember(granted);changed();
      } catch {
        if (active()) dailyLoginRetryAfter.set(account.id, Date.now() + 60000);
      } finally {
        if (dailyLoginPending.get(account.id) === pending) dailyLoginPending.delete(account.id);
      }
    })();
    dailyLoginPending.set(account.id, pending);return pending;
  }

  // Remember only the latest match or invitation. Personal referral links have
  // retired; remove old browser attribution instead of applying it to signups.
  const INVITE_KEY = "game-platform.invite-token.v1";
  const MATCH_KEY = "game-platform.invite-match.v1";
  const LEGACY_INVITER_KEY = "game-platform.invited-by.v1";
  const inviteSnapshot = BuildPlayStorage.watchItem(INVITE_KEY);
  const matchSnapshot = BuildPlayStorage.watchItem(MATCH_KEY);
  const validTarget = value => typeof value === "string" && /^[A-Za-z0-9_-]{1,128}$/.test(value);

  function matchTargetInUrl(raw) {
    try {
      const url = new URL(raw, location.origin);
      if (url.origin !== location.origin || url.username || url.password) return null;
      const pathInvite = /^\/match\/([a-z]+)\/?$/.exec(url.pathname) || /^\/i\/([A-Za-z0-9_-]+)$/.exec(url.pathname);
      if (pathInvite) return {key: INVITE_KEY, value: pathInvite[1]};
      const hash = new URLSearchParams(url.hash.slice(1));
      for (const [kind, key] of [["invite", INVITE_KEY], ["match", MATCH_KEY]]) {
        const value = hash.get(kind) || url.searchParams.get(kind);
        if (validTarget(value)) return {key, value};
      }
      const next = url.searchParams.get("next");
      if (next) {
        const target = new URL(next, location.origin);
        if (target.origin === location.origin && !target.searchParams.has("next")) return matchTargetInUrl(target.href);
      }
    } catch {}
    return null;
  }

  function rememberMatchAttribution() {
    try {
      void BuildPlayStorage.removeItem(LEGACY_INVITER_KEY).catch(() => {});
      const raw = location.href || `${location.origin}${location.pathname || "/portal"}${location.search || ""}${location.hash || ""}`;
      const target = matchTargetInUrl(raw);
      if (!target || load().some(account => account.password === target.value)) return;
      void BuildPlayStorage.removeItem(target.key === INVITE_KEY ? MATCH_KEY : INVITE_KEY).catch(() => {});
      void BuildPlayStorage.setItem(target.key, target.value).catch(() => {});
    } catch {}
  }

  function forgetMatchAttribution() {
    for (const key of [LEGACY_INVITER_KEY, INVITE_KEY, MATCH_KEY]) {
      void BuildPlayStorage.removeItem(key).catch(() => {});
    }
  }

  function newAccountBody(body) {
    const {invited_by_user_id: _retiredInviter, referral_code: _retiredCode, invite_token: _oldInvite, invite_match_id: _oldMatch, ...clean} = body;
    try {
      const token = inviteSnapshot(), match = matchSnapshot();
      const safe = value => validTarget(value) && !load().some(account => account.password === value);
      if (safe(token)) return {...clean, invite_token: token};
      if (safe(match)) return {...clean, invite_match_id: match};
    } catch {}
    return clean;
  }

  rememberMatchAttribution();
  window.addEventListener?.("hashchange", rememberMatchAttribution);
  window.addEventListener?.("popstate", rememberMatchAttribution);

  /** Sends a logged-out visitor to the login page, and back here after.
   * Every account page requires a login — a guest account counts and takes
   * seconds — so a visitor with no account never lands on a page that can
   * only refuse them. Exempt: the login page itself. Runs only in a real
   * page context (test harnesses load this file with a stub location). */
  function requireLogin() {
    const exempt = ["/", "/static/welcome.html"];
    if (
      typeof location.pathname !== "string" ||
      typeof location.replace !== "function" ||
      exempt.includes(location.pathname) ||
      current()
    )
      return;
    const back = location.pathname + location.search + location.hash;
    location.replace(`/?next=${encodeURIComponent(back)}`);
  }

  requireLogin();

  // Logging out (the last account removed) leaves the visitor logged out
  // on this page: send them to the login page the same way, and back here
  // if they log in again.
  document.addEventListener?.("auth-changed", requireLogin);

  // Login dialog

  let configPromise = null;
  function authConfig() {
    configPromise ??= apiRequest("GET", "/auth/config").catch(() => ({
      google_client_id: "",
      phone_login_enabled: false,
      phone_call_enabled: false,
      email_login_enabled: false,
    }));
    return configPromise;
  }

  // The dialog being filled in, for the Google callback.
  let pendingDialog = null;

  function dialogActive(dialog) {
    return pendingDialog === dialog && dialog.revision === selectionRevision
      && (current()?.id ?? null) === (dialog.account?.id ?? null);
  }

  window.addEventListener?.("storage", event => {
    if (event.key === CURRENT_KEY || event.key === null ||
        (event.key === ACCOUNTS_KEY && pendingDialog && !dialogActive(pendingDialog))) {
      selectionRevision++;
      closeDialog();
      changed();
    }
  });

  let googleLoading = null;
  function ensureGoogle(clientId, dialog) {
    googleLoading ??= new Promise((resolve, reject) => {
      if (window.google?.accounts?.id) return resolve();
      const script = document.createElement("script");
      script.src = "https://accounts.google.com/gsi/client";
      script.async = true;
      script.defer = true;
      script.onload = resolve;
      script.onerror = () => reject(new Error(I18n.t("ui.auth.google_script_failed", {}, "Couldn't load Google's login script")));
      document.head.appendChild(script);
    });
    return googleLoading.then(() => {
      if (!dialogActive(dialog)) return;
      window.google.accounts.id.initialize({
        client_id: clientId,
        callback: (response) => { if (dialogActive(dialog)) return dialog.onGoogle(response.credential); },
        auto_select: false,
      });
    });
  }


  function toast(text) {
    let box = document.getElementById("auth-toast");
    if (!box) {
      box = el("div", { id: "auth-toast", class: "auth-toast" });
      document.body.appendChild(box);
    }
    box.textContent = text;
    box.hidden = false;
    clearTimeout(box._timer);
    box._timer = setTimeout(() => (box.hidden = true), 6000);
  }

  /** Opens the login dialog. In "link" mode the credential is linked to the current
   * account instead of logging in. Existing progress requires a separate decision. */
  function openDialog(mode = "login") {
    closeDialog();
    const account = current();
    const revision = selectionRevision;
    mode = account ? "link" : "login";
    if (account && !window.confirm(I18n.t("ui.auth.confirm_link", {}, "All linked login methods open the same BuildPlay account, with the same profile, matches and tokens. Continue?"))) return;
    if (revision !== selectionRevision || (current()?.id ?? null) !== (account?.id ?? null)) return;
    const dialog = {
      mode,
      account,
      revision,
      returnFocus: document.activeElement,
      root: el("div", { class: "auth-dialog-backdrop" }),
      message: el("div", { class: "message", role: "alert" }),
    };
    pendingDialog = dialog;

    const box = el("div", { class: "auth-dialog", role: "dialog", "aria-modal": "true", "aria-labelledby": "auth-dialog-title" });
    const title = el("h2", {
      id: "auth-dialog-title",
      textContent: mode === "link" ? I18n.t("ui.auth.link_title", { name: account.display_name }, `Link a login to ${account.display_name}`) : I18n.t("ui.auth.log_in", {}, "Log in"),
    });
    const close = el("button", { type: "button", class: "auth-close", textContent: "×", "aria-label": I18n.t("ui.action.close", {}, "Close") });
    close.onclick = closeDialog;
    dialog.root.onclick = (event) => {
      if (event.target === dialog.root) closeDialog();
    };
    const bonus = el("p", {
      id: "auth-verified-bonus", class: "muted", hidden: !!account,
      textContent: I18n.t("ui.auth.verified_bonus", {}, "Get 10 tokens with your first verified login, then 10 on each later day you visit, up to 100 free tokens total. Days do not need to be consecutive. Guests receive no free tokens."),
    });
    box.append(close, title, bonus, dialog.message);
    if (account && !account.verified_login_bonus_granted) {
      // Old remembered accounts lack the flag, and another device may have
      // claimed it since our last login. Keep the offer hidden until checked.
      apiRequest("GET", "/auth/me", { user: account }).then(profile => {
        if (!dialogActive(dialog)) return;
        const granted = profile.verified_login_bonus_granted;
        if (typeof granted !== "boolean") return;
        const all = load(), stored = all.find(user => user.id === account.id);
        if (stored) {
          stored.verified_login_bonus_granted = stored.verified_login_bonus_granted === true || granted;
          save(all);
        }
        if (pendingDialog === dialog && current()?.id === account.id)
          bonus.hidden = granted || stored?.verified_login_bonus_granted === true;
      }).catch(() => {});
    }
    if (mode === "link") {
      box.append(
        el("p", { class: "muted", textContent: I18n.t("ui.auth.merge_note", {}, "If the other account has matches or tokens, you’ll choose whether to merge after verification.") })
      );
    }
    const methods = el("div", { class: "auth-methods" });
    box.append(methods);
    dialog.root.append(box);
    document.body.append(dialog.root);
    close.focus();
    // Disabling a focused submit button can return focus to the document.
    // Keep Escape and the focus trap active until this dialog is closed.
    dialog.onKeydown = (event) => {
      if (event.key === "Escape") {
        event.preventDefault();
        event.stopPropagation();
        closeDialog();
      } else if (event.key === "Tab") {
        const controls = [...box.querySelectorAll("button:not([disabled]),input:not([disabled]),a[href],select,textarea,iframe,[tabindex='0']")]
          .filter(node => node.getClientRects().length && !node.closest("[hidden],[inert]"));
        const first = controls[0], last = controls.at(-1);
        const outside = !box.contains(document.activeElement);
        if (event.shiftKey && (document.activeElement === first || outside)) {
          event.preventDefault();
          last?.focus();
        } else if (!event.shiftKey && (document.activeElement === last || outside)) {
          event.preventDefault();
          first?.focus();
        }
      }
    };
    document.addEventListener("keydown", dialog.onKeydown, true);

    dialog.onGoogle = async (idToken) => {
      if (!dialogActive(dialog)) return;
      try {
        const response = await apiRequest("POST", "/auth/google", {
          user: mode === "link" ? account : null,
          body: mode === "link" ? { id_token: idToken } : newAccountBody({ id_token: idToken }),
        });
        finishLogin(dialog, response);
      } catch (error) {
        dialogFailed(dialog, error);
      }
    };


    authConfig().then((config) => {
      if (!dialogActive(dialog)) return;
      if (config.google_client_id) {
        const holder = el("div", { class: "auth-method" });
        methods.append(holder);
        ensureGoogle(config.google_client_id, dialog)
          .then(() => {
            if (!dialogActive(dialog)) return;
            window.google.accounts.id.renderButton(holder, {
              theme: "outline",
              size: "large",
              width: 280,
            });
          })
          .catch((error) => dialogFailed(dialog, error));
      }
      if (config.phone_login_enabled) {
        methods.append(codeMethod(dialog, "phone", I18n.t("ui.auth.phone", {}, "Phone number"), "+15551234567", "/auth/phone", "phone_number", I18n.t("ui.auth.text_me_code", {}, "Text me a code"), config.phone_call_enabled));
      }
      if (config.email_login_enabled) {
        methods.append(codeMethod(dialog, "email", I18n.t("ui.auth.email", {}, "Email"), "player@example.com", "/auth/email", "email", I18n.t("ui.auth.email_me_code", {}, "Email me a code")));
      }
      // A guest has no verified credential to link. Offering guest creation
      // here silently switched accounts instead of protecting this account.
      if (mode === "login") methods.append(guestMethod(dialog));
      if (!methods.children.length) {
        dialog.message.textContent = I18n.t("ui.auth.no_methods", {}, "No login methods are configured on this server yet.");
        dialog.message.className = "message error";
      }
      if (document.activeElement === close) methods.querySelector("input")?.focus();
    });
  }

  function closeDialog() {
    if (!pendingDialog) return;
    const dialog = pendingDialog;
    pendingDialog = null;
    document.removeEventListener("keydown", dialog.onKeydown, true);
    dialog.root.remove();
    if (dialog.returnFocus?.isConnected && dialog.returnFocus.getClientRects().length && !dialog.returnFocus.closest("[hidden],[inert]"))
      dialog.returnFocus.focus({ preventScroll: true });
    else document.querySelector(".auth-menu-button")?.focus({ preventScroll: true });
  }

  function dialogFailed(dialog, error, message = dialog.message) {
    if (!dialogActive(dialog)) return;
    message.textContent =
      error instanceof ApiError ? error.message : String(error?.message ?? error);
    message.className = "message error";
  }

  function finishLogin(dialog, response) {
    if (!dialogActive(dialog)) return;
    if (response.merge_ticket) {
      const methods = dialog.root.querySelector(".auth-methods");
      const title = dialog.root.querySelector("h2");
      title.textContent = I18n.t("ui.auth.merge_title", {}, "Merge these accounts?");
      const choose = async action => {
        if (!dialogActive(dialog) || dialog.resolving) return;
        dialog.resolving = true;
        const result = apiRequest("POST", "/auth/link/resolve", {
          user: dialog.account, body: {ticket: response.merge_ticket, action},
        });
        if (action === "keep") {
          closeDialog();
          result.catch(() => {});
          return;
        }
        try {
          const auth = await result;
          if (dialogActive(dialog)) upsert(auth, action === "switch" ? dialog.account.id : null);
        } catch (error) {
          dialogFailed(dialog, error);
          dialog.resolving = false;
        }
      };
      const stay = el("button", {textContent: I18n.t("ui.auth.merge_stay", {}, "Stay on current account"), onclick: () => choose("keep")});
      methods.replaceChildren(
        el("p", {textContent: dialog.account.display_name + " + " + response.display_name}),
        el("p", {textContent: I18n.t("ui.auth.merge_warning", {}, "Merging adds both token balances and combines all matches and logins into one account. This cannot be undone, even if you unlink a login later.")}),
        ...(!dialog.account.linked?.length ? [el("p", {textContent: I18n.t("ui.auth.switch_guest", {}, "If you switch, you may lose access to this guest account.")})] : []),
        el("button", {textContent: I18n.t("ui.auth.merge_confirm", {}, "Merge accounts permanently"), onclick: () => choose("merge")}),
        stay,
        el("button", {textContent: I18n.t("ui.auth.merge_switch", {}, "Sign out and switch accounts"), onclick: () => choose("switch")})
      );
      stay.focus();
      return;
    }
    upsert(response);
    if (pendingDialog === dialog) closeDialog();
    if (response.merged_from_user_id) {
      toast(I18n.t("ui.auth.merged_toast", { name: response.display_name }, `Merged your other account into ${response.display_name}.`));
    }
  }

  /** A phone/email code form. Posts to [base]/start then [base]/verify. */
  function codeMethod(dialog, kind, label, placeholder, base, field, sendLabel, canCall = false) {
    const input = el("input", { type: kind === "phone" ? "tel" : "email", placeholder, "aria-label": label });
    const codeInput = el("input", { inputmode: "numeric", placeholder: "123456", "aria-label": I18n.t("ui.auth.code", {}, "Code"), hidden: true, style: "width: 120px" });
    const message = el("div", { class: "message", role: "status" });
    let verificationId = null;

    const send = async (channel = "sms") => {
      if (!dialogActive(dialog) || sendButton.disabled) return;
      sendButton.disabled = true;
      if (callButton) callButton.disabled = true;
      codeInput.disabled = true;
      verifyButton.disabled = true;
      let sent = false;
      message.textContent = "";
      message.className = "message";
      try {
        const started = await apiRequest("POST", `${base}/start`, {
          body: {
            [field]: input.value,
            ...(kind === "phone" ? { delivery_method: channel } : {}),
          },
        });
        if (!dialogActive(dialog)) return;
        if (kind === "email" && started.user_id && started.password) {
          if (dialog.mode === "link") throw new Error(I18n.t("ui.auth.review_sign_out", {}, "Sign out before using a shared review account."));
          input.value = "";
          finishLogin(dialog, started);
          return;
        }
        verificationId = started.verification_id;
        codeInput.hidden = false;
        verifyButton.hidden = false;
        sendButton.textContent = I18n.t("ui.auth.send_again", {}, "Send again");
        message.textContent = I18n.t("ui.auth.code_sent", { minutes: Math.round(started.expires_in_seconds / 60) }, `Code sent — it expires in ${Math.round(started.expires_in_seconds / 60)} minutes.`);
        message.className = "message ok";
        sent = true;
      } catch (error) {
        dialogFailed(dialog, error, message);
      } finally {
        if (dialogActive(dialog)) {
          sendButton.disabled = false;
          if (callButton) callButton.disabled = false;
          codeInput.disabled = false;
          verifyButton.disabled = false;
          if (sent) codeInput.focus();
        }
      }
    };
    const sendButton = el("button", {
      type: "submit",
      textContent: sendLabel,
    });
    if (kind === "email") input.addEventListener("input", () => {
      if (!verificationId) sendButton.textContent = input.value.trim().toLowerCase().endsWith("@review.buildplay.fun")
        ? I18n.t("ui.auth.log_in", {}, "Log in") : sendLabel;
    });
    const callButton = kind === "phone" && canCall
      ? el("button", {
          type: "button",
          textContent: I18n.t("ui.auth.call_me", {}, "Call me with a code"),
          onclick: () => send("call"),
        })
      : null;
    const verifyButton = el("button", { type: "button", class: "primary", textContent: I18n.t("ui.auth.verify", {}, "Verify"), hidden: true });
    verifyButton.onclick = async () => {
      if (!dialogActive(dialog)) return;
      message.textContent = "";
      message.className = "message";
      try {
        const body = { verification_id: verificationId, code: codeInput.value };
        const response = await apiRequest("POST", `${base}/verify`, {
          user: dialog.mode === "link" ? dialog.account : null,
          body: dialog.mode === "link" ? body : newAccountBody(body),
        });
        finishLogin(dialog, response);
      } catch (error) {
        dialogFailed(dialog, error, message);
      }
    };
    const form = el("form", { class: "auth-method" },
      el("label", { class: "inline" }, `${label} `, input),
      el("div", { class: "inline-row" },
        sendButton,
        ...(callButton ? [callButton] : []),
        codeInput,
        verifyButton
      ),
      message
    );
    form.addEventListener("submit", event => {
      event.preventDefault();
      send("sms");
    });
    codeInput.addEventListener("keydown", event => {
      if (event.key !== "Enter") return;
      event.preventDefault();
      verifyButton.click();
    });
    return form;
  }

  function guestMethod(dialog) {
    const input = el("input", { placeholder: I18n.t("ui.auth.guest_name", {}, "Guest name"), "aria-label": I18n.t("ui.auth.guest_name", {}, "Guest name") });
    const button = el("button", { type: "submit", textContent: I18n.t("ui.auth.continue_as_guest", {}, "Continue as guest") });
    const form = el("form", { class: "auth-method" },
      el("label", { class: "inline" }, `${I18n.t("ui.auth.guest", {}, "Guest")} `, input),
      button,
      el("p", { class: "muted", textContent: I18n.t("ui.auth.guest_bonus_note", {}, "Play as a guest without free tokens. Verify your login later to receive 10 tokens and daily visit rewards, up to 100 free tokens total.") })
    );
    form.addEventListener("submit", async event => {
      event.preventDefault();
      if (!dialogActive(dialog) || button.disabled) return;
      button.disabled = true;
      try {
        finishLogin(dialog, await createGuest(input.value));
      } catch (error) {
        dialogFailed(dialog, error);
      } finally {
        button.disabled = false;
      }
    });
    return form;
  }

  async function createGuest(displayName = "") {
    const name = displayName.trim() || I18n.t("ui.auth.guest_default_name", { number: accounts().length + 1 }, `Guest ${accounts().length + 1}`);
    const user = await apiRequest("POST", "/users", {
      body: newAccountBody({ display_name: name }),
    });
    return {
      user_id: user.id,
      display_name: user.display_name,
      password: user.password,
      linked_accounts: [],
      merged_from_user_id: null,
    };
  }

  /** An <img> for a stored picture URL, or null when there is none. */
  function avatarImg(url) {
    return url ? el("img", { class: "auth-avatar", src: url, alt: "", referrerPolicy: "no-referrer" }) : null;
  }

  // Account menu for the top bar

  /** Renders the account menu into [container]; call again after auth changes. */
  function renderMenu(container) {
    const account = current();
    const all = accounts();
    const key = JSON.stringify([account?.id, all.map(user => [user.id, user.display_name, user.picture_url, user.linked]), I18n.revision?.() ?? 0]);
    if (container._authRenderKey === key && container.querySelector(".auth-menu-button")) return container;
    const panelWasOpen = container.querySelector(".auth-menu-panel")?.hidden === false;
    // A profile picture or translation can arrive during a poll while the
    // menu is in use. Restore the same action after replacing its DOM.
    const focusedAction = container.contains(document.activeElement)
      && container._authAccountId === account?.id
      ? document.activeElement.dataset.authAction : null;
    container._authMenuResizeObserver?.disconnect();
    container.replaceChildren();
    const button = el("button", {
      type: "button",
      class: "auth-menu-button",
      "aria-expanded": String(panelWasOpen),
      "aria-controls": `${container.id || "auth-menu"}-actions`,
      "data-auth-action": "toggle",
    },
      avatarImg(account?.picture_url) || el("span", {
        class: "auth-avatar auth-avatar-placeholder",
        "aria-hidden": "true",
        textContent: Array.from(account?.display_name?.trim() || "")[0]?.toLocaleUpperCase() || "○",
      }),
      el("span", { class: "auth-menu-label", textContent: account ? account.display_name : I18n.t("ui.auth.log_in", {}, "Log in") })
    );
    const panel = el("div", { id: `${container.id || "auth-menu"}-actions`, class: "auth-menu-panel", hidden: true });
    panel.hidden = !panelWasOpen;
    panel.inert = !panelWasOpen;
    panel.setAttribute("aria-hidden", String(!panelWasOpen));
    const positionPanel = () => {
      if (panel.hidden) return;
      // Right alignment can put a wrapped mobile header's menu off-screen.
      // Measure without a previous correction, then keep both edges visible.
      // Start from the reading direction's trailing edge. In RTL, measuring a
      // right-anchored menu beside a left-side avatar first scrolls the page
      // horizontally, so its viewport bounds no longer describe its placement.
      const rtl = document.documentElement.dir === "rtl";
      panel.style.right = rtl ? "auto" : "0px";
      panel.style.left = rtl ? "0px" : "auto";
      const bounds = panel.getBoundingClientRect();
      const viewport = document.documentElement;
      const left = Math.max(8, Math.min(bounds.left, viewport.clientWidth - bounds.width - 8));
      if (rtl) panel.style.left = `${left - bounds.left}px`;
      else panel.style.right = `${bounds.left - left}px`;
      // offsetTop excludes the reveal animation's temporary translation.
      const top = container.getBoundingClientRect().top + panel.offsetTop;
      panel.style.maxHeight = `${Math.max(0, viewport.clientHeight - top - 8)}px`;
    };
    const hidePanel = () => {
      button.setAttribute("aria-expanded", "false");
      panel.inert = true;
      panel.setAttribute("aria-hidden", "true");
      panel.hidden = true;
    };
    button.onclick = (event) => {
      event.stopPropagation();
      panel.hidden = !panel.hidden;
      panel.inert = panel.hidden;
      panel.setAttribute("aria-hidden", String(panel.hidden));
      button.setAttribute("aria-expanded", String(!panel.hidden));
      positionPanel();
    };
    container.onkeydown = event => {
      if (event.key === "Escape" && !panel.hidden) {
        event.preventDefault();
        event.stopPropagation();
        hidePanel();
        button.focus({ preventScroll: true });
      }
    };
    container._hideAuthMenu = hidePanel;
    container._positionAuthMenu = positionPanel;
    if (!container._authCloseBound) {
      container._authCloseBound = true;
      document.addEventListener("click", event => {
        if (!container.contains(event.target)) container._hideAuthMenu?.();
      });
      window.addEventListener("resize", () => container._positionAuthMenu?.());
    }

    if (account) {
      panel.append(el("div", { class: "auth-menu-heading" },
        avatarImg(account.picture_url),
        I18n.t("ui.auth.logged_in_as", { name: account.display_name }, `Logged in as ${account.display_name}`)));
      if (account.linked.length) {
        panel.append(
          el("div", { class: "auth-menu-section" },
            el("div", { class: "muted", textContent: I18n.t("ui.auth.linked_logins", {}, "Linked logins") }),
            ...account.linked.map(({kind, identifier, google_email}) => {
              const name = kind === "google" ? "Google" : kind === "phone" ? I18n.t("ui.auth.phone", {}, "Phone number")
                : kind === "email" ? I18n.t("ui.auth.email", {}, "Email") : kind;
              const label = [name, google_email || identifier].filter(Boolean).join(" · ");
              const canUnlink = identifier && kind !== "review";
              const unlink = async () => {
                const warning = [
                  I18n.t("ui.auth.unlink_title", {}, "Unlink this login?"), label, I18n.t("ui.auth.unlink_new", {}, "Your matches and tokens stay here. Signing in with this login after unlinking will create a new account."), I18n.t("ui.auth.unlink_again", {}, "To link it back, choose “Link a login method” below and verify it again."),
                  account.linked.length === 1 ? I18n.t("ui.auth.unlink_last", {}, "This is your last login. Link another before signing out or you may lose access.") : "",
                ].filter(Boolean).join("\n\n");
                if (!window.confirm(warning)) return;
                const revision = selectionRevision;
                try {
                  const result = await apiRequest("POST", "/auth/unlink", {user: account, body: {kind, identifier}});
                  if (revision === selectionRevision && current()?.id === account.id) upsert(result);
                } catch (error) { toast(error.message); }
              };
              return el("div", {class: "auth-linked"}, label,
                canUnlink ? el("button", {type:"button", "aria-label":I18n.t("ui.auth.unlink_label", {name:label}, "Unlink {name}"), textContent:"×", onclick:unlink}) : null);
            })
          )
        );
      }
      panel.append(
        el("button", { type: "button", "data-auth-action": "link", textContent: I18n.t("ui.auth.link_method", {}, "Link a login method"), onclick: () => { hidePanel(); openDialog("link"); } }),
        // Feedback about the website, on pages that load the feedback dialog (the portal).
        window.FeedbackDialog ? el("button", {
          type: "button",
          class: "feedback-menu-item",
          "data-auth-action": "feedback",
          textContent: I18n.t("ui.feedback.send_feedback", {}, "Send feedback"),
          onclick: () => {
            hidePanel();
            window.FeedbackDialog.open({ target: { type: "platform", id: "", name: "" }, chooseKind: true,
              user: current() ?? account, page: location.pathname + location.hash });
          },
        }) : null
      );
    }
    if (!account && all.length > 0) {
      panel.append(el("div", { class: "auth-menu-heading", textContent: I18n.t("ui.auth.switch_account", {}, "Switch account") }));
      for (const other of all) {
        if (account && other.id === account.id) continue;
        panel.append(
          el("button", {
            type: "button",
            "data-auth-action": `switch:${other.id}`,
            textContent: other.display_name,
            onclick: () => setCurrent(other.id),
          })
        );
      }
    }
    if (!account) panel.append(
      el("button", { type: "button", "data-auth-action": "login", textContent: I18n.t("ui.auth.log_in", {}, "Log in"), onclick: () => { hidePanel(); openDialog("login"); } })
    );
    if (account) {
      panel.append(
        el("button", { type: "button", "data-auth-action": "logout", textContent: I18n.t("ui.auth.log_out_name", { name: account.display_name }, `Log out ${account.display_name}`), onclick: () => remove(account.id) }),
        el("button", { type: "button", "data-auth-action": "logout-all", textContent: I18n.t("ui.auth.log_out_all", {}, "Log out of all accounts"), onclick: removeAll })
      );
    }
    container.append(button, panel);
    positionPanel();
    if (typeof ResizeObserver !== "undefined") {
      const observer = new ResizeObserver(positionPanel);
      observer.observe(panel);
      const header = container.closest(".topbar");
      if (header) observer.observe(header);
      container._authMenuResizeObserver = observer;
    }
    container._authRenderKey = key;
    container._authAccountId = account?.id;
    if (focusedAction) {
      Array.from(container.querySelectorAll("[data-auth-action]"))
        .find(node => node.dataset.authAction === focusedAction)?.focus({preventScroll: true});
    }
    return container;
  }

  document.addEventListener?.("auth-changed", () => { void claimDailyLogin(); });
  document.addEventListener?.("visibilitychange", () => { if (!document.hidden) void claimDailyLogin(); });
  window.addEventListener?.("focus", () => { void claimDailyLogin(); });
  window.addEventListener?.("online", () => { void claimDailyLogin(); });
  if (typeof setInterval === "function") setInterval(() => { void claimDailyLogin(); }, 60000);
  void claimDailyLogin();

  return {
    accounts,
    current,
    setCurrent,
    upsert,
    remove,
    removeAll,
    headers,
    claimDailyLogin,
    setPicture,
    newAccountBody,
    createGuest,
    openDialog,
    closeDialog,
    renderMenu,
    toast,
  };
})();
