// Helpers shared by the debug pages. Data is always rendered with textContent (never
// innerHTML), since games' code and match states are arbitrary text.

"use strict";

// Pages that don't load i18n.js get English: the fallback text passed to I18n.t. (When
// i18n.js loads after this file, its own I18n replaces this one.)
if (typeof I18n === "undefined") {
  const fill = (text, params) => text.replace(/\{(\w+)\}/g, (match, name) => (name in params ? params[name] : match));
  globalThis.I18n = {
    t: (key, params = {}, fallback = key) => fill(fallback, params),
    plural: (key, count, params = {}, fallbacks = {}) =>
      fill((count === 1 ? fallbacks.one : fallbacks.many) ?? key, { count, ...params }),
    number: (value) => String(value),
    date: (value) => new Date(value).toLocaleString(),
    locale: () => "en",
    revision: () => 0,
  };
}

/** Creates an element. [attrs] values go to properties, except "class" and data-*. */
function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (value === undefined || value === null || value === false) continue;
    if (key === "class") node.className = value;
    else if (key.startsWith("data-") || key.startsWith("aria-")) node.setAttribute(key, value);
    else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else node[key] = value;
  }
  for (const child of children.flat(Infinity)) {
    if (child === undefined || child === null || child === false) continue;
    node.append(child instanceof Node ? child : String(child));
  }
  return node;
}

/** Shows [text] in a banner under the top bar; an empty [text] hides it. */
function showPageError(text) {
  let banner = document.getElementById("page-error");
  if (!banner) {
    banner = el("div", { id: "page-error", class: "page-error" });
    const header = document.querySelector(".topbar");
    if (header) header.after(banner);
    else document.body.prepend(banner);
  }
  banner.textContent = text;
  banner.hidden = !text;
}

const clientErrorsSent = new Set();
const automaticClientErrorsSent = new Set();

function redactClientError(message) {
  let text = String(message ?? "");
  const accounts = typeof Auth !== "undefined" ? Auth.accounts() : [];
  const secrets = [...accounts.map(account => account.password),
    ...Array.from(document.querySelectorAll?.('input[type="password"]') || [], input => input.value)];
  for (const secret of secrets) if (typeof secret === "string" && secret)
    text = text.split(secret).join("<redacted>");
  return text.replace(/\b(?:authorization|proxy-authorization)["']?\s*[:=]\s*["']?(?:Bearer|Basic)\s+[^\s,;"'<>]+/gi, "Authorization: <redacted>")
    .replace(/\b(?:password|passwd|passcode|secret|(?:access[_-]|refresh[_-]|id[_-])?token|authorization|cookie|credential|code|api[_-]?key)\b["']?\s*[:=]\s*["']?[^\s,;&"'<>]+/gi, "<redacted>")
    .replace(/\bbearer\s+[^\s,;&"'<>]+/gi, "<redacted>")
    .replace(/\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]+\b/g, "<redacted token>")
    .replace(/https?:\/\/[^\s"'<>]+/g, raw => { try { const url = new URL(raw); return url.origin + url.pathname; } catch { return "<url>"; } });
}

/** Tells the server about an error that happened in this page (POST /client-errors), so it
 * reaches the server's log instead of only this browser's console. Best effort: never
 * throws, sends each message once, and at most 5 per page load. [kind] is a short
 * snake_case name; never put a password or token in [message]. */
function reportClientError(kind, message) {
  try {
    const text = redactClientError(message).slice(0, 500);
    const key = `${kind}:${text}`;
    if (clientErrorsSent.has(key) || clientErrorsSent.size >= 5) return;
    clientErrorsSent.add(key);
    fetch("/client-errors", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      keepalive: true,
      body: JSON.stringify({
        kind,
        message: text,
        page: location.pathname,
        user_agent: navigator.userAgent,
      }),
    }).catch(() => {});
  } catch {
    // Reporting must never cause an error of its own.
  }
}
globalThis.reportClientError = reportClientError;

// This fallback also reports a failure to load the early shared recorder. The
// recorder owns global events when it loaded successfully; neither path opens
// a dialog or displays an error-report banner to the visitor.
function reportUnexpectedClientError(kind, error, stack) {
  const message = redactClientError(error?.message ?? error).slice(0, 500);
  reportClientError(kind, message);
  if (automaticClientErrorsSent.has(`${kind}:${message}`) || automaticClientErrorsSent.size >= 5) return;
  automaticClientErrorsSent.add(`${kind}:${message}`);
  try {
    const text = `Automatic client error (${kind}): ${message}`;
    fetch("/bug-reports", {
      method: "POST", headers: {"Content-Type": "application/json"}, keepalive: true,
      body: JSON.stringify({automatic: true, text,
        screenshot: null, diagnostics: {version: 1,
          automatic_error: {kind, message, stack: redactClientError(stack || error?.stack || "").slice(0, 1000), url: location.pathname},
          logs: Array.from(clientErrorsSent, text => ({level: "error", message: text})).slice(-5),
          context: {page: location.pathname, userAgent: navigator.userAgent}}}),
    }).catch(() => {});
  } catch { /* An unavailable reporting transport must stay silent. */ }
}
if (!globalThis.SiteBugReporter?.active) {
  window.addEventListener("error", event => {
    const tag = event.target?.tagName;
    if (!event.message && tag !== "SCRIPT" && tag !== "LINK") return;
    const file = String(event.filename || event.target?.src || event.target?.href || "").split("?")[0].split("#")[0].split("/").pop();
    reportUnexpectedClientError("script_error", `${event.message || "Resource could not be loaded"} (${file}:${event.lineno || 0})`, event.error?.stack);
  }, true);
  window.addEventListener("unhandledrejection", event => reportUnexpectedClientError("unhandled_rejection", event.reason));
}

/** Every item of one admin collection (/v2/admin/{kind}), fetched in bounded
 * pages of 100: the server never builds a whole-dataset response. */
async function fetchAdminCollection(kind) {
  const items = [];
  let cursor = null;
  do {
    const params = new URLSearchParams({ limit: "100" });
    if (cursor) params.set("cursor", cursor);
    const response = await fetch(`/v2/admin/${kind}?${params}`);
    if (!response.ok) throw new Error(`GET /v2/admin/${kind}: ${response.status}`);
    const result = await response.json();
    items.push(...result.items);
    cursor = result.next_cursor;
  } while (cursor);
  return items;
}

/** Latest version of each game, in creation order. */
function latestGames(allData) {
  const latest = new Map();
  for (const game of allData.game_versions) latest.set(game.id, game);
  return [...latest.values()];
}

function userNames(allData) {
  return new Map(allData.users.map((user) => [user.id, user.display_name]));
}

function shortId(id) {
  return id.length > 8 ? id.slice(0, 8) : id;
}

let toastTimer;
function toast(message) {
  let node = document.getElementById("toast");
  if (!node) {
    node = el("div", { id: "toast", class: "toast" });
    document.body.append(node);
  }
  node.textContent = message;
  node.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (node.hidden = true), 1500);
}

/** A short id that shows the full id on hover and copies it on click. */
function idChip(id) {
  return el("span", {
    class: "id",
    title: I18n.t("ui.common.copy_id_title", { id }, `${id}\n(click to copy)`),
    textContent: shortId(id),
    onclick: (event) => {
      event.stopPropagation();
      navigator.clipboard.writeText(id).then(() => toast(I18n.t("ui.common.copied", { text: id }, `Copied ${id}`)));
    },
  });
}

/** Shows [text] in full and copies it on click. */
function copyable(text) {
  return el("span", {
    class: "id",
    title: I18n.t("ui.common.click_to_copy", {}, "Click to copy"),
    textContent: text,
    onclick: (event) => {
      event.stopPropagation();
      navigator.clipboard.writeText(text).then(() => toast(I18n.t("ui.common.copied", { text }, `Copied ${text}`)));
    },
  });
}

function formatTime(iso) {
  if (!iso) return "";
  // An older open page can load this script without the new dependency.
  if (!globalThis.BuildPlayTimestamps) return I18n.date(iso, {dateStyle: "medium", timeStyle: "medium"});
  return globalThis.BuildPlayTimestamps.formatActivityTimestamp(iso, I18n.locale(), {
    translate: label => I18n.t("ui.time.yesterday", {}, label),
  });
}

// API calls

class ApiError extends Error {
  constructor(status, detail) {
    super(ApiError.describe(detail));
    this.status = status;
    this.detail = detail;
  }

  /** FastAPI's 422 details are lists of {loc, msg}; others are strings. */
  static describe(detail) {
    if (Array.isArray(detail)) {
      return detail
        .map((item) => `${(item.loc ?? []).slice(1).join(".") || "body"}: ${item.msg}`)
        .join("; ");
    }
    return typeof detail === "string" ? detail : JSON.stringify(detail);
  }
}

const VISITOR_KEY = "game-platform.visitor.v1";
const visitorSnapshot = BuildPlayStorage.watchItem(VISITOR_KEY);
function visitorId() {
  const existing = visitorSnapshot();
  if (existing && /^[A-Za-z0-9_-]{1,128}$/.test(existing)) return existing;
  const value = globalThis.crypto?.randomUUID?.() || `portal-${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}`;
  void BuildPlayStorage.setItem(VISITOR_KEY, value).catch(() => {});
  return value;
}

/** Calls the API as [user] ({id, password} or null); throws ApiError on failure. */
async function apiRequest(method, path, { body, user, signal } = {}) {
  const headers = {"X-Visitor-Id": visitorId()};
  const campaignCode = experimentCampaignCode();
  if (campaignCode) headers["X-Campaign-Code"] = campaignCode;
  if (user) {
    headers["X-User-Id"] = user.id;
    headers["X-User-Password"] = user.password;
  }
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const response = await fetch(path, {
    method,
    headers,
    signal,
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const text = await response.text();
  let data = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = text;
  }
  if (!response.ok) {
    const detail = data && data.detail !== undefined ? data.detail : response.statusText;
    throw new ApiError(response.status, detail);
  }
  return data;
}

const EXPERIMENT_CAMPAIGN_KEY = "game-platform.experiment-campaign.v1";

const campaignSnapshot = BuildPlayStorage.watchItem(EXPERIMENT_CAMPAIGN_KEY);
function experimentCampaignCode() {
  const code = campaignSnapshot();
  return code && /^[a-z0-9][a-z0-9-]{0,49}$/.test(code) ? code : null;
}
function rememberExperimentCampaign() {
  const code = new URLSearchParams(location.search).get("campaign");
  if (code && /^[a-z0-9][a-z0-9-]{0,49}$/.test(code) && !campaignSnapshot()) {
    void BuildPlayStorage.setItem(EXPERIMENT_CAMPAIGN_KEY, code)
      .catch(error => {
        console.warn("Campaign attribution could not be saved in this browser.", error);
      });
  }
}

rememberExperimentCampaign();

// "Act as": a select of every user, used by the console. The chosen user
// is remembered across pages (the console uses the same key).

const ACTING_USER_KEY = "game-platform.user-id";

/** Fills [select] with [users] and calls [onChange] when the choice changes. */
async function setUpActAs(select, users, onChange) {
  let current = select.value || "";
  try {
    current = select.value || await BuildPlayStorage.getItem(ACTING_USER_KEY) || "";
  } catch {
    // Denied storage: the choice just isn't remembered across pages.
  }
  select.replaceChildren(
    el("option", { value: "", textContent: I18n.t("ui.common.choose_user", {}, "(choose a user)") }),
    ...users.map((user) => el("option", { value: user.id, textContent: user.display_name })),
  );
  select.value = users.some((user) => user.id === current) ? current : "";
  select.onchange = async () => {
    try {
      await BuildPlayStorage.setItem(ACTING_USER_KEY, select.value);
    } catch {}
    onChange();
  };
}

/** The chosen user ({id, display_name, password}), or null. */
function actingUser(select, users) {
  return users.find((user) => user.id === select.value) ?? null;
}

/** The state_changed message for a viewer; see README.md for each field.
 * For a server game, [view] is the public rules state or the viewer's filtered state; the
 * client renders it instead of [state] (which then carries the same view
 * for portal matches). A player only ever acts for
 * themselves: whether it is their turn is [my_player_index] being in
 * [turn_of_player_indices]. The message also carries a derived
 * [acting_for_player_index] for older game clients that read it to know
 * when it is their turn: the viewer's own seat when it is in the turn,
 * else null. It grants no authority to act for another seat — the move
 * API still only lets a player act for their own seat. */
function stateChangedMessage({ state, players, turn, status, endReason, moveCount, mySeat, view }) {
  const message = {
    type: "state_changed",
    state,
    players,
    turn_of_player_indices: turn,
    status,
    end_reason: endReason,
    move_count: moveCount,
    my_player_index: mySeat,
    // Derived legacy field: the viewer's own seat when it is in the turn,
    // else null. Older game clients read this to know when it is their
    // turn; it grants no authority to act for another seat.
    acting_for_player_index:
      mySeat !== null && Array.isArray(turn) && turn.includes(mySeat) ? mySeat : null,
  };
  if (view !== undefined) message.view = view;
  return message;
}

function statusClass(status) {
  if (status >= 200 && status < 300) return "ok";
  if (status >= 400 && status < 500) return "warn";
  return "error";
}

/** Common app navigation; page-specific wallet/notification controls stay in place. */
function syncPortalNavigationLinks() {
  const source = new URLSearchParams(location.search);
  const navigationKeys = ['layout'];
  document.querySelectorAll(
    '.topbar[data-app-page] .app-home-link, .app-brand[href]',
  ).forEach(link => {
    const target = new URL(link.getAttribute('href') || '/', location.href);
    for (const key of navigationKeys) {
      target.searchParams.delete(key);
      if (source.has(key)) target.searchParams.set(key, source.get(key));
    }
    link.href = target.pathname + target.search + target.hash;
  });
}
window.syncPortalNavigationLinks = syncPortalNavigationLinks;
function setUpAppTopbar() {
  const bar = document.querySelector?.('.topbar[data-app-page]');
  const current = bar?.dataset?.appPage;
  if (!current) return;
  const brand = bar.querySelector('h1');
  if (bar.dataset.appBrand) {
    brand.removeAttribute('data-i18n');
    brand.textContent = bar.dataset.appBrand;
  } else {
    brand.setAttribute('data-i18n', 'ui.app_name');
  }
  syncPortalNavigationLinks();
}

/** Treat the platform name in every page header as a home link. */
function linkTopbarBrandToPortal() {
  if (typeof document === "undefined" || typeof document.querySelectorAll !== "function") return;
  document.querySelectorAll(".topbar h1").forEach((heading) => {
    if (heading.closest("a.app-home-link")) return;
    const link = el("a", {
      class: "app-home-link",
      href: heading.closest(".topbar")?.dataset?.appHomeHref || "/",
      "aria-label": heading.closest(".topbar")?.dataset?.appBrand
        ? `${heading.closest(".topbar").dataset.appBrand} home`
        : I18n.t("ui.portal.home_aria", {}, "BuildPlay home"),
      "data-i18n-aria-label": heading.closest(".topbar")?.dataset?.appBrand ? null : "ui.portal.home_aria",
      title: I18n.t("ui.common.back_to_games", {}, "Back to games"),
      "data-i18n-title": "ui.common.back_to_games",
    });
    heading.parentNode.insertBefore(link, heading);
    link.append(heading);
  });
}
linkTopbarBrandToPortal();
setUpAppTopbar();

/** Dock beside the page when 280px of navigation leaves at least 620px to work. */
function setUpSidebarDrawer() {
  const sidebar=document.querySelector('.portal-shell > .sidebar');
  if (!sidebar) return;
  const main=document.querySelector('.work'), openers=[];
  const wide=window.matchMedia('(min-width: 900px)');
  let opened=false, returnFocus=null;
  const pinned=()=>Boolean(document.querySelector('.portal-shell'))&&document.documentElement?.dataset.portalLayout==='left'&&wide.matches;
  sidebar.id ||= 'app-sidebar';
  const close=el('button',{type:'button',class:'sidebar-close',onclick:()=>setOpen(false)});
  sidebar.prepend(close);
  const backdrop=el('button',{type:'button',class:'sidebar-backdrop',tabIndex:-1,onclick:()=>setOpen(false)});
  document.body.append(backdrop);
  function render() {
    // Top navigation has no drawer. Clear its state when a layout
    // switch hides it, including the modal state that makes the main inert.
    const immersive=document.body.classList.contains('match-immersive');
    if (document.documentElement?.dataset.portalNavigation === 'modern'||immersive) opened=false;
    // A docked drawer must not retain the main's second grid column while
    // native play uses the whole screen. Clear modal/inert state as well.
    const visible=!immersive&&(opened||pinned());
    const modal=visible && !wide.matches;
    document.body.classList.toggle('sidebar-open',visible);
    document.body.classList.toggle('sidebar-docked',wide.matches);
    document.body.classList.toggle('sidebar-modal',modal);
    sidebar.inert=!visible;
    sidebar.setAttribute('aria-hidden',String(!visible));
    sidebar.setAttribute('role',wide.matches?'complementary':'dialog');
    const layout=document.documentElement?.dataset?.portalLayout;
    sidebar.setAttribute('aria-label',['left','hamburger'].includes(layout)?I18n.t("ui.common.sidebar_portal",{},"Portal navigation and your matches"):I18n.t("ui.common.sidebar_matches",{},"Your matches"));
    if (modal) sidebar.setAttribute('aria-modal','true');
    else sidebar.removeAttribute('aria-modal');
    main.inert=modal;
    for (const button of openers) button.setAttribute('aria-expanded',String(visible));
  }
  function setOpen(value,opener) {
    if (pinned() && !value) return;
    const wasVisible = opened || pinned();
    const rect = sidebar.animate ? sidebar.getBoundingClientRect() : null;
    sidebar.getAnimations?.().forEach(animation => animation.cancel());
    opened=Boolean(value);
    const changed = wasVisible !== (opened || pinned());
    if (opened) returnFocus=opener || document.activeElement;
    render();
    if (changed && rect && document.querySelector('.portal-shell') && !window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
      const geometry = opened ? {} : {position:'fixed', top:`${rect.top}px`, left:`${rect.left}px`, width:`${rect.width}px`, height:`${rect.height}px`, zIndex:120};
      sidebar.animate?.([
        {...geometry, visibility:'visible', opacity:opened ? .3 : 1, transform:opened ? 'translateX(-24px)' : 'translateX(0)'},
        {...geometry, visibility:'visible', opacity:opened ? 1 : 0, transform:opened ? 'translateX(0)' : 'translateX(-24px)'}
      ], {duration:220, easing:'ease-out'});
    }
    if (opened) close.focus();
    else if (returnFocus) { returnFocus.focus({preventScroll:true}); returnFocus=null; }
  }
  for (const toolbar of [document.querySelector('.topbar'),document.querySelector('.match-toolbar')].filter(Boolean)) {
    const button=el('button',{type:'button',class:'sidebar-toggle',textContent:'☰','aria-controls':sidebar.id,'aria-expanded':'false'});
    button.addEventListener('click',()=>setOpen(!opened,button));
    toolbar.prepend(button);openers.push(button);
  }
  const labelControls=()=>{
    const closeText=I18n.t("ui.common.close_sidebar",{},"Close sidebar");
    close.setAttribute('aria-label',closeText);
    close.textContent=I18n.t("ui.common.close_sidebar_button",{},"← Close sidebar");
    backdrop.setAttribute('aria-label',closeText);
    for (const button of openers) button.setAttribute('aria-label',I18n.t("ui.common.open_sidebar",{},"Open sidebar"));
    render();
  };
  labelControls();
  document.addEventListener('i18n-changed',labelControls);
  sidebar.addEventListener('click',event=>{
    if (!wide.matches && event.target.closest('.list-item, #new-game, #show-creator')) setOpen(false);
  });
  document.addEventListener('keydown',event=>{
    if (!opened) return;
    if (event.key==='Escape') {event.preventDefault();setOpen(false);}
    if (event.key==='Tab' && !wide.matches) {
      const controls=[...sidebar.querySelectorAll('button:not([disabled]),a[href],summary,input:not([disabled]),select,textarea,[tabindex="0"]')].filter(node=>node.getClientRects().length);
      const first=controls[0],last=controls.at(-1);
      if (event.shiftKey && document.activeElement===first) {event.preventDefault();last?.focus();}
      else if (!event.shiftKey && document.activeElement===last) {event.preventDefault();first?.focus();}
    }
  });
  wide.addEventListener('change',()=>{render();if(opened && !wide.matches)close.focus();});
  document.addEventListener('portal-layout-change',render);
  document.addEventListener('portal-match-layout-change',render);
  setOpen(false);
}
if (document.readyState==='complete'||document.readyState==='interactive') setUpSidebarDrawer();
else document.addEventListener?.('DOMContentLoaded',setUpSidebarDrawer,{once:true});
