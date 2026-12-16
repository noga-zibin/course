// Small, dependency-free recorder loaded before page scripts. Screenshots are
// loaded and captured only after a person opens the manual report form.
(function () {
  "use strict";
  if (window.SiteBugReporter?.active) return;
  const adminPage = document.currentScript?.dataset.admin === "true";
  const adminUser = document.currentScript?.dataset.adminUser;
  const nativeFetch = window.fetch?.bind(window);
  const stamp = () => new Date().toISOString();
  const logs = [], apiCalls = [], events = [], pages = [];
  const entryOrder = new WeakMap();
  let nextEntry = 0;
  const MAX_DIAGNOSTIC_BYTES = 100_000;
  const secrets = new Set(), automaticSent = new Set(), drafts = new Map();
  let scope = null, sessionId = "", claimed = false, capture = null, capturePromise = null, portalHttpError;
  let overlay = null, control = null, dialog = null, captureBusy = false, opened = 0;
  let dismissConsent = null;
  let tabCaptureHandle;
  let position = {x: 1, y: 1};
  const topLevel = window.parent === window;
  const append = (list, value, limit) => {
    entryOrder.set(value, ++nextEntry);
    list.push(value); if (list.length > limit) list.splice(0, list.length - limit);
  };
  const t = (key, fallback, params = {}) => window.I18n?.t
    ? window.I18n.t(key, params, fallback)
    : fallback.replace(/\{(\w+)\}/g, (part, name) => name in params ? String(params[name]) : part);

  const accountSnapshot = BuildPlayStorage.watchItem("game-platform.accounts.v1");
  const currentSnapshot = BuildPlayStorage.watchItem("game-platform.current-account.v1");
  function rememberedAccounts() {
    try {
      const stored = window.Auth?.accounts?.() || JSON.parse(accountSnapshot() || "[]");
      return Array.isArray(stored) ? stored : [];
    } catch {return [];}
  }
  function identity() {
    try {for (const input of document.querySelectorAll('input[type="password"]')) if (input.value) secrets.add(input.value);} catch { /* Storage restrictions must not stop input redaction. */ }
    try {
      const remembered = rememberedAccounts();
      for (const account of remembered) if (account?.password) secrets.add(account.password);
      if (adminPage) return null;
      return window.Auth?.current?.() || remembered.find(account => account.id === currentSnapshot()) || null;
    } catch {return null;}
  }
  function syncScope() {
    const user = identity(), next = adminPage ? "admin-session" : user?.id || "visitor";
    if (scope !== next) {
      dismissConsent?.();
      scope = next; sessionId = `web-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
      for (const list of [logs, apiCalls, events, pages]) list.length = 0;
      if (dialog) closeDialog();
      append(pages, {at: stamp(), path: path(location.href)}, 30);
    }
    return user;
  }
  function path(value) {
    try {return new URL(String(value), location.href).pathname.replace(/(\/(?:invites|app-sessions)\/)\S+/g, "$1[redacted]");}
    catch {return "[URL]";}
  }
  function redact(value, maximum = 1400) {
    let text;
    try {text = value instanceof Error ? `${value.name}: ${value.message}\n${value.stack || ""}` : typeof value === "string" ? value : JSON.stringify(value, (key, child) => /password|passwd|secret|token|authorization|cookie|credential|api[_-]?key/i.test(key) ? "[redacted]" : child) ?? String(value);}
    catch {text = "[unserializable]";}
    for (const secret of secrets) if (secret) text = text.split(secret).join("[redacted]");
    return text.replace(/\b(?:authorization|proxy-authorization)["']?\s*[:=]\s*["']?(?:Bearer|Basic)\s+[^\s,;"'<>]+/gi, "[redacted]")
      .replace(/\b(?:password|passwd|passcode|secret|(?:access[_-]|refresh[_-]|id[_-])?token|authorization|cookie|code|api[_-]?key)\b["']?\s*[:=]\s*(["'])(.*?)\1/gi, "[redacted]")
      .replace(/\b(?:password|passwd|passcode|secret|(?:access[_-]|refresh[_-]|id[_-])?token|authorization|cookie|credential|code|api[_-]?key)\b["']?\s*[:=]\s*["']?[^\s,;&"'<>]+/gi, "[redacted]")
      .replace(/\b(?:bearer|basic)\s+[^\s,;&"'<>]+/gi, "[redacted]")
      .replace(/\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b/g, "[redacted]")
      .replace(/https?:\/\/[^\s"'<>]+/g, raw => {try {return new URL(raw).origin + path(raw);} catch {return "[URL]";}})
      .slice(0, maximum);
  }
  function clean(value, depth = 0, budget = {left: 16000}) {
    if (budget.left <= 0) return "[truncated]";
    if (depth > 5) return "[nested]";
    if (typeof value === "string" || value instanceof Error) {
      const result = redact(value).slice(0, budget.left); budget.left -= result.length; return result;
    }
    if (Array.isArray(value)) return value.slice(0, 35).map(item => clean(item, depth + 1, budget));
    if (value && typeof value === "object") {
      const result = {};
      for (const [key, child] of Object.entries(value).slice(0, 35)) {
        if (budget.left <= 0) break;
        budget.left -= key.length;
        result[key] = /password|passwd|secret|token|authorization|cookie|credential|api[_-]?key/i.test(key) ? "[redacted]" : clean(child, depth + 1, budget);
      }
      return result;
    }
    return value;
  }
  function recordLog(level, ...values) {
    try {syncScope(); append(logs, {at: stamp(), level, message: values.map(value => redact(value)).join(" ").slice(0, 1800)}, 100);} catch { /* Recording cannot interrupt a page. */ }
  }
  function recordEvent(name, details) {
    try {syncScope(); append(events, {at: stamp(), name, ...(details ? {details: clean(details)} : {})}, 70);} catch { /* Best effort. */ }
  }
  function snapshot(context = {}, automaticError) {
    const user = syncScope();
    const result = {version: 1, sessionId, capturedAt: stamp(), context: clean({platform: "web", path: path(location.href),
      user: user ? {id: user.id, displayName: user.display_name} : null, adminPage,
      viewport: {width: innerWidth, height: innerHeight}, online: navigator.onLine, userAgent: navigator.userAgent,
      webAssets: Array.from(document.scripts).filter(script => script.src).map(script => path(script.src)).slice(0, 25), ...context}),
      ...(automaticError ? {automatic_error: automaticError} : {}),
      logs: [], apiCalls: [], events: [], pages: []};
    const encoder = new TextEncoder();
    const bytesOf = value => encoder.encode(JSON.stringify(value)).length;
    let bytes = bytesOf(result);
    if (bytes > MAX_DIAGNOSTIC_BYTES) {
      result.context = "[truncated]";
      bytes = bytesOf(result);
    }
    const historyBudget = MAX_DIAGNOSTIC_BYTES - bytes;
    const histories = Object.entries({logs, apiCalls, events, pages})
      .map(([name, source]) => ({source, target: result[name], next: source.length - 1}));
    for (;;) {
      let newest, order = 0;
      for (const list of histories) {
        if (list.next < 0) continue;
        const candidate = entryOrder.get(list.source[list.next]) || 0;
        if (candidate > order) {newest = list; order = candidate;}
      }
      if (!newest) break;
      const entry = clean(newest.source[newest.next--]);
      const entryBytes = bytesOf(entry);
      if (entryBytes > historyBudget) continue;
      const cost = entryBytes + (newest.target.length ? 1 : 0);
      if (bytes + cost > MAX_DIAGNOSTIC_BYTES) break;
      newest.target.unshift(entry);
      bytes += cost;
    }
    return result;
  }
  let storageTask = Promise.resolve();
  const outbox = window.BuildPlayBugReportOutbox?.createOutbox(BuildPlayStorage, run => {
    if (navigator.locks) return navigator.locks.request("playroom-portal", run);
    const next = storageTask.then(run);
    storageTask = next.catch(() => {});
    return next;
  },
    () => globalThis.crypto?.randomUUID?.() || `site-${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}-${Math.random().toString(36).slice(2)}`,
    () => navigator.onLine !== false);
  function delivery(user) {
    const reportScope = JSON.stringify(adminUser ? [location.origin, "admin", adminUser] : [location.origin, user?.id ?? null]);
    const send = async (body, id) => {
      const headers = {"Content-Type": "application/json", ...(id ? {"Idempotency-Key": id} : {}),
        ...(adminUser ? {"X-Bug-Report-Admin-User": adminUser} : {}),
        ...(user?.id && user?.password ? {"X-User-Id": user.id, "X-User-Password": user.password} : {})};
      const controller = new AbortController(), timeout = setTimeout(() => controller.abort(), 20_000);
      try {
        const response = await nativeFetch("/bug-reports", {method: "POST", credentials: adminUser ? "same-origin" : "omit",
          headers, body: JSON.stringify(body), signal: controller.signal});
        if (!response.ok) throw Object.assign(new Error(String(response.status)), {status: response.status});
        return await response.json();
      } finally {clearTimeout(timeout);}
    };
    return {reportScope, send};
  }
  function submitReport(body) {
    const {reportScope, send} = delivery(syncScope());
    return outbox ? outbox.submit(reportScope, body, send) : send(body);
  }
  function flushReports(immediate = false) {
    if (!topLevel || claimed || !outbox || !nativeFetch) return;
    const user = syncScope(), activeScope = scope;
    const owners = adminPage ? [user] : [null, ...rememberedAccounts().filter(account => account?.id && account?.password), user];
    const senders = new Map(owners.map(owner => {
      const {reportScope, send} = delivery(owner);
      return [reportScope, send];
    }));
    void outbox.flush(reportScope => senders.get(reportScope), immediate, () => !claimed && scope === activeScope).catch(() => {});
  }
  function ownEndpoint(url) {return /^\/(?:bug-reports|client-errors)\/?$/.test(path(url));}
  function reportHttpError(method, url, status) {
    if (!Number.isInteger(status) || status < 400 || status === 404 || status >= 600 || ownEndpoint(url)) return;
    const safePath = path(url);
    // The review page offers reauthentication for these two reads.
    if (adminPage && status === 401 && method === "GET" &&
        /^\/(?:bug-reports|static\/bug-reports\.html)\/?$/.test(location.pathname) &&
        safePath === "/admin/bug-reports") return;
    if (claimed) portalHttpError?.(method, safePath, status);
    else reportIssue("http_error", {message: `HTTP ${status} ${method} ${safePath}`, url: safePath});
  }
  let serviceWorker;
  try {serviceWorker = navigator.serviceWorker;} catch { /* Unavailable in restricted frames. */ }
  function usesPortalWorker(url) {
    try {return /\/(?:portal-worker|portal-sw)\.js$/.test(serviceWorker?.controller?.scriptURL || "") &&
      new URL(url, location.href).origin === location.origin;}
    catch {return false;}
  }
  serviceWorker?.addEventListener?.("message", event => {
    const data = event.data;
    if (event.source !== serviceWorker.controller || data?.type !== "buildplay-http-error" ||
        typeof data.method !== "string" || typeof data.path !== "string") return;
    reportHttpError(data.method, data.path, data.status);
  });
  function telemetry(kind, message, source) {
    if (!nativeFetch) return;
    // reportIssue has already deduplicated and capped errors before redaction.
    try {void nativeFetch("/client-errors", {method: "POST", credentials: "same-origin", headers: {"Content-Type": "application/json"}, keepalive: true,
      body: JSON.stringify({kind, message: message.slice(0, 500), page: path(source || location.href), user_agent: navigator.userAgent})}).catch(() => {});} catch { /* Reporting failures stay silent. */ }
  }
  function askForReports() {
    return new Promise(resolve => {
      const heading = t("ui.auto.title", "Send automatic error reports?");
      const prompt = element("dialog", {class:"site-bug-dialog", "aria-label":heading, "data-bug-overlay":"true"});
      const decline = element("button", {type:"button", textContent:t("ui.auto.decline", "Don’t send")});
      const accept = element("button", {type:"button", class:"site-bug-send", textContent:t("ui.auto.allow", "Allow automatic reports")});
      prompt.append(element("div", {class:"site-bug-content"},
        element("h2", {textContent:heading}),
        element("p", {textContent:t("ui.auto.details", "An error occurred. Allow BuildPlay to share this and future technical reports with OpenAI for debugging? Reports include error details and your account ID when signed in. They exclude screenshots, chats and contacts.")}),
        element("p", {textContent:t("ui.auto.device", "Your choice applies on this device. Change it in Account.")}),
        decline, accept));
      const finish = answer => {
        dismissConsent = null;
        prompt.remove();
        resolve(answer);
      };
      dismissConsent = () => finish(null);
      decline.onclick = () => finish(false);
      accept.onclick = () => finish(true);
      prompt.oncancel = event => {event.preventDefault();finish(false);};
      const show = () => {
        if (!dismissConsent || claimed) return;
        document.body.append(prompt);
        prompt.showModal();
      };
      if (document.body) show();
      else document.addEventListener("DOMContentLoaded",show,{once:true});
    });
  }
  function reportIssue(kind, error, context = {}) {
    try {
      if (claimed || !/^[a-z][a-z0-9_]{0,31}$/.test(kind)) return;
      syncScope();
      const detail = {kind, message: redact(error?.message || error || kind),
        stack: redact(error?.stack || "", 4000), url: path(error?.url || context.url || location.href)};
      const key = `${scope}:${kind}:${detail.message}:${detail.url}`;
      if (automaticSent.has(key) || automaticSent.size >= 5) return;
      automaticSent.add(key); recordLog("error", detail.message, detail.stack);
      const diagnostics = snapshot(context, detail);
      if (!topLevel) {
        window.parent.postMessage({type: "buildplay-site-client-error-v1", error: detail, diagnostics}, location.origin);
        return;
      }
      if (!nativeFetch || !outbox) return;
      const {reportScope, send} = delivery(syncScope());
      const current = () => !claimed && delivery(syncScope()).reportScope === reportScope;
      const text = `Automatic client error (${kind}): ${detail.message}`;
      void outbox.submit(reportScope, {text, automatic:true, screenshot:null, diagnostics}, send, {
        ask: askForReports, current,
        telemetry: issue => telemetry(issue.kind, issue.message, "/"),
      }).catch(() => {});
    } catch { /* Reporting failures must not interrupt the page. */ }
  }

  // Expose the handshake before other scripts execute. Portal's React reporter
  // takes over its own control and automatic reports after it mounts.
  window.SiteBugReporter = {active: true, recordLog, recordEvent, snapshot, reportIssue,
    rememberSecrets(values) {try {for (const value of values) if (typeof value === "string" && value) secrets.add(value);} catch { /* Redaction remains best effort. */ }},
    claimPortal(httpError) {claimed = true; dismissConsent?.(); portalHttpError = httpError; if (overlay) overlay.remove(); if (dialog) closeDialog();},
    registerCapture(next) {capture = next;}, captureTab, open: openReport};

  for (const level of ["debug", "log", "info", "warn", "error"]) {
    const previous = console[level];
    if (typeof previous !== "function") continue;
    console[level] = function (...args) {recordLog(level, ...args); return previous.apply(console, args);};
  }
  if (nativeFetch) window.fetch = function (input, options) {
    const url = typeof input === "string" || input instanceof URL ? String(input) : input.url;
    if (ownEndpoint(url)) return nativeFetch(input, options);
    syncScope();
    const entry = {at: stamp(), method: String(options?.method || input?.method || "GET").toUpperCase(), path: path(url), state: "pending"};
    const observedByWorker = usesPortalWorker(url);
    append(apiCalls, entry, 70); const start = Date.now();
    return nativeFetch(input, options).then(response => {
      Object.assign(entry, {status: response.status, durationMs: Date.now() - start, state: "complete"});
      if (!observedByWorker) reportHttpError(entry.method, entry.path, response.status);
      return response;
    }, error => {Object.assign(entry, {status: null, durationMs: Date.now() - start, state: "failed"}); recordLog("error", error); throw error;});
  };
  if (window.XMLHttpRequest) {
    const originalOpen = XMLHttpRequest.prototype.open, originalSend = XMLHttpRequest.prototype.send, pending = new WeakMap();
    XMLHttpRequest.prototype.open = function (method, url, ...args) {
      pending.set(this, ownEndpoint(url) ? null : {method: String(method).toUpperCase(), path: path(url), url});
      return originalOpen.call(this, method, url, ...args);
    };
    XMLHttpRequest.prototype.send = function (...args) {
      const request = pending.get(this);
      if (request) {
        const {method, path} = request, entry = {method, path};
        const observedByWorker = usesPortalWorker(request.url);
        syncScope(); entry.at = stamp(); entry.state = "pending"; const start = Date.now(); append(apiCalls, entry, 70);
        this.addEventListener("loadend", () => {
          Object.assign(entry, {status: this.status || null, durationMs: Date.now() - start, state: this.status ? "complete" : "failed"});
          if (!observedByWorker) reportHttpError(method, path, this.status);
        }, {once: true});
      }
      return originalSend.apply(this, args);
    };
  }
  window.addEventListener("error", event => {
    if (event instanceof ErrorEvent) reportIssue("script_error", {message: event.message, stack: event.error?.stack,
      url: event.filename}, {line: event.lineno, column: event.colno});
    else if (["SCRIPT", "LINK"].includes(event.target?.tagName)) reportIssue("resource_error", {message: path(event.target.src || event.target.href), url: event.target.src || event.target.href});
  }, true);
  window.addEventListener("unhandledrejection", event => reportIssue("unhandled_rejection", event.reason));
  window.addEventListener("message", event => {
    if (claimed || event.origin !== location.origin || !Array.from(window.frames).includes(event.source)) return;
    const data = event.data;
    if (data?.type !== "buildplay-site-client-error-v1" || typeof data.error?.message !== "string") return;
    reportIssue(data.error.kind, data.error, {frame: clean(data.diagnostics)});
  });
  document.addEventListener("auth-changed", () => {syncScope(); flushReports(true);});
  if (topLevel && outbox) {
    window.addEventListener("online", () => flushReports(true));
    document.addEventListener("visibilitychange", () => {if (!document.hidden) flushReports(true);});
    setInterval(() => {if (!document.hidden) flushReports();}, 30_000);
    flushReports(true);
  }
  window.addEventListener("storage", syncScope);
  window.addEventListener("hashchange", () => {syncScope(); append(pages, {at: stamp(), path: path(location.href)}, 30);});
  document.addEventListener("click", event => {
    const target = event.target instanceof Element ? event.target.closest("button,a,[role=button]") : null;
    if (target) recordEvent("click", {tag: target.tagName, role: target.getAttribute("role"), label: target.getAttribute("aria-label") || target.getAttribute("data-testid")});
  }, true);

  function element(tag, attributes = {}, ...children) {
    const node = document.createElement(tag);
    for (const [key, value] of Object.entries(attributes)) {
      if (key === "class") node.className = value;
      else if (key.startsWith("aria-") || key.startsWith("data-")) node.setAttribute(key, value);
      else node[key] = value;
    }
    for (const child of children.flat()) if (child != null) node.append(child instanceof Node ? child : String(child));
    return node;
  }
  function place(promote = false) {
    if (!overlay || claimed) return;
    const modals = Array.from(document.querySelectorAll("dialog[open]")).filter(node => {try {return node.matches(":modal");} catch {return true;}});
    const active = document.activeElement?.closest("dialog");
    const parent = (modals.includes(active) ? active : modals[modals.length - 1]) || document.fullscreenElement || document.body;
    if (overlay.parentElement !== parent) parent.appendChild(overlay);
    try {
      if (typeof overlay.showPopover === "function") {
        if (promote && overlay.matches(":popover-open")) overlay.hidePopover();
        if (!overlay.matches(":popover-open")) overlay.showPopover();
      }
    } catch { /* Transient DOM update. */ }
    const screen = window.visualViewport, width = screen?.width || innerWidth, height = screen?.height || innerHeight;
    control.style.left = `${(screen?.offsetLeft || 0) + 5 + position.x * Math.max(0, width - 46)}px`;
    control.style.top = `${(screen?.offsetTop || 0) + 2 + position.y * Math.max(0, height - 36)}px`;
  }
  function mount() {
    if (!topLevel || claimed || overlay) return;
    overlay = element("div", {id: "site-bug-overlay", popover: "manual", "data-bug-overlay": "true"});
    control = element("button", {type: "button", id: "site-bug-button", "data-testid": "bug-report-button",
      "aria-label": t("ui.site_bug.button", "Report a bug or request a feature"), title: t("ui.site_bug.button", "Report a bug or request a feature")});
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    for (const [key, value] of Object.entries({width: "19", height: "19", viewBox: "0 0 24 24", fill: "none", "aria-hidden": "true"})) svg.setAttribute(key, value);
    for (const [tag, attrs] of [["rect", {x: "7", y: "7", width: "10", height: "13", rx: "5"}], ["path", {d: "M9 7V5a3 3 0 0 1 6 0v2M12 8v11M3 9h4m10 0h4M2 14h5m10 0h5M4 20l4-3m8 0 4 3M8 3 6 1m10 2 2-2", "stroke-linecap": "round"}]]) {
      const shape = document.createElementNS(svg.namespaceURI, tag);
      for (const [key, value] of Object.entries({...attrs, stroke: "#c6f432", "stroke-width": "1.8"})) shape.setAttribute(key, value);
      svg.appendChild(shape);
    }
    control.append(svg); overlay.append(control);
    let drag = null, suppressClick = false;
    control.addEventListener("pointerdown", event => {
      if (!event.isPrimary || event.button !== 0) return;
      const box = control.getBoundingClientRect(); drag = {id: event.pointerId, x: event.clientX, y: event.clientY, left: box.left, top: box.top, moved: false};
      suppressClick = false; control.setPointerCapture(event.pointerId);
    });
    const move = event => {
      if (!drag || drag.id !== event.pointerId) return;
      const dx = event.clientX - drag.x, dy = event.clientY - drag.y;
      if (!drag.moved && dx * dx + dy * dy <= 25) return;
      drag.moved = true; suppressClick = true; event.preventDefault();
      const screen = window.visualViewport, width = screen?.width || innerWidth, height = screen?.height || innerHeight;
      position = {x: Math.max(0, Math.min(1, (drag.left + dx - (screen?.offsetLeft || 0) - 5) / Math.max(1, width - 46))),
        y: Math.max(0, Math.min(1, (drag.top + dy - (screen?.offsetTop || 0) - 2) / Math.max(1, height - 36)))}; place();
    };
    control.addEventListener("pointermove", move);
    control.addEventListener("pointerup", event => {
      if (!drag || drag.id !== event.pointerId) return;
      move(event); const moved = drag.moved; drag = null; suppressClick = true; event.preventDefault();
      if (control.hasPointerCapture(event.pointerId)) control.releasePointerCapture(event.pointerId);
      if (moved) recordEvent("bug_control_moved");
      else {const box = control.getBoundingClientRect(); if (event.clientX >= box.left && event.clientX <= box.right && event.clientY >= box.top && event.clientY <= box.bottom) void openReport();}
    });
    control.addEventListener("pointercancel", () => {drag = null; suppressClick = true;});
    control.addEventListener("pointercancel", () => {drag = null; suppressClick = true;});
    control.addEventListener("click", event => {if (suppressClick && event.detail !== 0) {suppressClick = false; return;} void openReport();});
    place();
    const observer = new MutationObserver(() => place()); observer.observe(document.body, {childList: true, subtree: true, attributes: true, attributeFilter: ["open"]});
    document.addEventListener("toggle", event => {if (event.target !== overlay) place(true);}, true);
    document.addEventListener("fullscreenchange", () => place(true)); window.addEventListener("resize", () => place());
    window.visualViewport?.addEventListener("resize", () => place()); window.visualViewport?.addEventListener("scroll", () => place());
  }
  async function captureTab() {
    const media = navigator.mediaDevices;
    const hasPrivateContent = () => document.querySelector('input[type="password"],[data-private="true"]');
    if (!topLevel || navigator.userActivation?.isActive === false ||
        !media?.getDisplayMedia || !media.setCaptureHandleConfig || hasPrivateContent()) return null;

    let stream, video, timer;
    try {
      if (!tabCaptureHandle) {
        const handle = crypto.randomUUID();
        media.setCaptureHandleConfig({handle, permittedOrigins: [location.origin]});
        tabCaptureHandle = handle;
      }
      // Call directly from the user's action, before loading the DOM capture bundle.
      stream = await media.getDisplayMedia({video: {displaySurface: "browser"}, audio: false,
        preferCurrentTab: true, selfBrowserSurface: "include", monitorTypeSurfaces: "exclude", surfaceSwitching: "exclude"});
      // Picker options are hints. Verify the chosen tab before reading any pixels.
      const [track] = stream.getVideoTracks();
      const isCurrentTab = () => track?.getCaptureHandle?.()?.handle === tabCaptureHandle;
      if (!isCurrentTab() || hasPrivateContent()) return null;

      video = document.createElement("video");
      video.muted = true;
      video.playsInline = true;
      video.srcObject = stream;
      const playing = await Promise.race([video.play().then(() => true), new Promise(resolve => {
        timer = setTimeout(() => resolve(false), 8000);
      })]);
      if (!playing) return null;
      const {videoWidth: width, videoHeight: height} = video;
      if (!width || !height || !isCurrentTab() || hasPrivateContent()) return null;
      const scale = Math.min(1, 1280 / width, 1600 / height);
      const frame = document.createElement("canvas");
      frame.width = Math.max(1, Math.round(width * scale));
      frame.height = Math.max(1, Math.round(height * scale));
      const context = frame.getContext("2d");
      if (!context) return null;
      context.drawImage(video, 0, 0, frame.width, frame.height);
      return frame;
    } catch {
      return null;
    } finally {
      clearTimeout(timer);
      for (const track of stream?.getTracks() ?? []) track.stop();
      if (video) video.srcObject = null;
    }
  }
  function loadCapture() {
    if (capture) return Promise.resolve(capture);
    if (capturePromise) return capturePromise;
    capturePromise = new Promise((resolve, reject) => {
      const script = element("script", {src: "/static/app/site-bug-capture.js?v=2"});
      script.onload = () => capture ? resolve(capture) : reject(new Error(t("ui.site_bug.capture_unavailable", "Screenshot unavailable. You can still send the report.")));
      script.onerror = () => reject(new Error(t("ui.site_bug.capture_unavailable", "Screenshot unavailable. You can still send the report.")));
      document.head.appendChild(script);
    }).catch(error => {capturePromise = null; throw error;});
    return capturePromise;
  }
  function closeDialog() {
    opened++;
    if (dialog) {try {dialog.close();} catch { /* Already closed. */ } dialog.remove(); dialog = null;}
    place(); control?.focus();
  }
  async function openReport() {
    if (claimed || !topLevel || captureBusy) return;
    if (dialog?.open) {dialog.querySelector("textarea")?.focus(); return;}
    syncScope(); const capturedScope = scope; captureBusy = true; control?.setAttribute("aria-busy", "true");
    let screenshot = null, captureFailed = false, timer;
    try {
      const frame = await captureTab();
      syncScope();
      if (scope !== capturedScope || claimed) return;
      screenshot = await Promise.race([loadCapture().then(fn => fn(frame)), new Promise((_, reject) => {
        timer = setTimeout(() => reject(new Error(t("ui.site_bug.capture_unavailable", "Screenshot unavailable. You can still send the report."))), 8000);
      })]);
    }
    catch (error) {captureFailed = true; recordLog("warn", "screenshot_capture", error);}
    finally {clearTimeout(timer); captureBusy = false; control?.removeAttribute("aria-busy");}
    syncScope(); if (scope !== capturedScope || claimed) return;
    const current = ++opened, capturedAt = stamp();
    dialog = element("dialog", {class: "site-bug-dialog", "data-bug-overlay": "true", "aria-label": t("ui.site_bug.title", "Report a bug or feature request")});
    const title = element("h2", {textContent: t("ui.site_bug.title", "Report a bug or feature request")});
    const close = element("button", {type: "button", class: "site-bug-close", textContent: "×", "aria-label": t("ui.site_bug.close_dialog", "Close dialog")});
    close.addEventListener("click", closeDialog);
    const content = element("div", {class: "site-bug-content"});
    const text = element("textarea", {id: "site-bug-text", maxLength: 10000, rows: 5, value: drafts.get(scope) || ""});
    const send = element("button", {type: "button", class: "site-bug-send", textContent: t("ui.site_bug.send", "Send report")});
    const failure = element("p", {role: "alert", class: "site-bug-error", hidden: true});
    let submitting = false;
    const ready = () => {send.disabled = submitting || text.value.trim().length < 5;};
    text.addEventListener("input", () => {drafts.set(capturedScope, text.value); ready();}); ready();
    content.append(element("p", {textContent: t("ui.site_bug.help", "Describe what happened, what you expected, or the feature you would like.")}));
    let includeImage = true;
    if (screenshot) {
      const image = element("img", {class: "site-bug-screenshot", src: screenshot, alt: t("ui.site_bug.screenshot_alt", "Screenshot captured before opening this report")});
      const toggle = element("button", {type: "button", textContent: t("ui.site_bug.remove_image", "Remove screenshot")});
      toggle.addEventListener("click", () => {
        includeImage = !includeImage;
        image.hidden = !includeImage;
        toggle.textContent = includeImage ? t("ui.site_bug.remove_image", "Remove screenshot") : t("ui.site_bug.restore_image", "Restore screenshot");
      });
      content.append(image, toggle);
    }
    if (captureFailed) content.append(element("p", {class: "site-bug-capture-note", textContent: t("ui.site_bug.capture_unavailable", "Screenshot unavailable. You can still send the report.")}));
    content.append(element("label", {htmlFor: text.id, textContent: t("ui.site_bug.field", "Bug or feature request")}), text, failure, send);
    // Standalone and admin pages may have no profile menu.
    if (outbox) {
      const {reportScope} = delivery(syncScope());
      const preference = element("button", {type:"button", hidden:true});
      content.append(preference);
      void outbox.decision(reportScope).then(value => {
        if (!value) return;
        const display = allowed => {
          preference.textContent = allowed ? t("ui.auto.off", "Turn off automatic reports") : t("ui.auto.allow", "Allow automatic reports");
          preference.hidden = false;
          preference.onclick = async () => {
            if (delivery(syncScope()).reportScope !== reportScope) return;
            preference.disabled = true;
            try {await outbox.setDecision(reportScope, !allowed);display(!allowed);}
            catch {failure.hidden = false;failure.textContent = t("ui.auto.error", "Could not access AI preferences. Please try again.");}
            finally {preference.disabled = false;}
          };
        };
        display(value !== "deny");
      }).catch(() => {});
    }
    const form = Array.from(content.childNodes);
    const approve = element("button", {type: "button", class: "site-bug-send", textContent: t("ui.site_bug.allow", "Allow and send")});
    const cancel = element("button", {type: "button", textContent: t("ui.action.cancel", "Cancel")});
    cancel.addEventListener("click", () => {content.replaceChildren(...form); text.focus();});
    send.addEventListener("click", () => {
      if (send.disabled) return;
      content.replaceChildren(element("p", {textContent: t("ui.site_bug.ai_notice", "Allow BuildPlay to share this report, any screenshot or files, account details and diagnostic logs with OpenAI for review and repair? Offline reports send when you reconnect.")}), cancel, approve);
      cancel.focus();
    });
    approve.addEventListener("click", async () => {
      if (send.disabled || !nativeFetch) return;
      content.replaceChildren(...form);
      syncScope(); if (scope !== capturedScope) return;
      const submittedText = text.value.trim();
      submitting = true; ready(); send.textContent = t("ui.site_bug.sending", "Sending…"); failure.hidden = true;
      try {
        let safeText = submittedText;
        for (const secret of secrets) safeText = safeText.split(secret).join("[redacted]");
        const report = await submitReport({text: safeText, screenshot: includeImage ? screenshot : null, automatic: false, diagnostics: snapshot({screenshotCapturedAt: capturedAt})});
        if ((drafts.get(capturedScope) || "").trim() === submittedText) drafts.delete(capturedScope);
        if (current !== opened || scope !== capturedScope || !dialog) return;
        const done = element("button", {type: "button", textContent: t("ui.action.close", "Close")}); done.addEventListener("click", closeDialog);
        const message = report?.id ? t("ui.site_bug.sent", "Thanks! Your report was sent.")
          : t("ui.site_bug.queued", "Report saved on this device. It will send when you reconnect.");
        content.replaceChildren(element("p", {role: "status", textContent: message}));
        if (report?.id) content.append(element("p", {class: "site-bug-muted", textContent: t("ui.site_bug.report_id", "Report {id}", {id: report.id})}));
        const href = report?.id && identity()?.password ? "/portal#feedback=" + encodeURIComponent(report.id) : "/portal#feedback";
        content.append(element("a", {href, textContent: t("ui.site_bug.feedback", "View my feedback")}), done);
      } catch (error) {
        recordLog("warn", "bug_report_upload", error);
        if (current !== opened || scope !== capturedScope) return;
        failure.textContent = t("ui.site_bug.send_failed", "The report could not be sent. Your text is saved here; try again."); failure.hidden = false;
        submitting = false; send.textContent = t("ui.site_bug.send", "Send report"); ready();
      }
    });
    dialog.append(element("div", {class: "site-bug-heading"}, title, close), content);
    dialog.addEventListener("cancel", event => {event.preventDefault(); closeDialog();});
    (document.fullscreenElement || document.body).append(dialog); dialog.showModal(); text.focus(); place();
  }
  document.addEventListener("i18n-changed", () => {
    if (control) {control.setAttribute("aria-label", t("ui.site_bug.button", "Report a bug or request a feature")); control.title = t("ui.site_bug.button", "Report a bug or request a feature");}
  });
  syncScope();
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", mount, {once: true}); else mount();
})();
