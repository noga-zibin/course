/* Durable player reports shared by the Portal and standalone pages. Storage
 * contains the submitted evidence and its scope, never authentication headers. */
(function (root) {
  "use strict";
  const prefix = "buildplay.bug-report.v1.";
  function storageIsFull(error) {
    return error?.name === "QuotaExceededError" || error?.name === "NS_ERROR_DOM_QUOTA_REACHED";
  }

  const consentKey = scope => "buildplay.automatic-consent.v1." + scope;
  const transientStatus = status => [408, 502, 503, 504].includes(status);
  const gameFailureStages = new Set(["presentation_evaluation", "scene_preparation", "move_handling"]);
  function safeGameFailureStage(kind, stage) {
    return kind === "game_error" && gameFailureStages.has(stage) ? stage : undefined;
  }
  // Accept raw stack frames and the offset-only format of queued reports.
  function sourceOffsets(stack) {
    return Array.from(String(stack || "").matchAll(/(?:^|:)([1-9]\d{0,8}):(\d{1,9})\)?\s*$/gm),
      match => match[1] + ":" + match[2]).slice(0, 12);
  }
  function ignoreAutomaticError({kind, message, stack, status, name}) {
    if (transientStatus(status) || /^HTTP (408|502|503|504)\b/i.test(message)) return true;
    if (kind === "script_error" && !sourceOffsets(stack).length) return true;
    if (kind !== "script_error" && kind !== "unhandled_rejection") return false;
    return name === "ApiTimeoutError" ||
      /^(?:(?:Uncaught )?(?:TypeError|Error): )?(?:failed to fetch|network request failed|networkerror when attempting to fetch resource\.?|load failed|the internet connection appears to be offline\.?)$/i.test(message);
  }

  // Match route shapes only. Never copy a path or one of its segments into a report.
  const operations = [
    [/^\/health$/, "service_health"],
    [/^\/(?:auth\/config|storage\/capabilities)$/, "platform_startup"],
    [/^\/i18n\/(?:locales|(?:bundle|games)\/[a-zA-Z0-9-]+)$/, "localization"],
    [/^\/(?:games(?:\/(?:popular|ratings|versions))?|v2\/games(?:\/(?:popular|carousels(?:\/[a-zA-Z0-9_-]+)?))?)$/, "game_catalog"],
    [/^\/v2\/builder\/games$/, "game_catalog"],
    [/^\/games\/[a-zA-Z0-9_-]+\/versions\/\d+\/cover$/, "game_cover"],
    [/^\/users\/me\/(?:attention|notifications(?:\/[a-zA-Z0-9_-]+\/(?:clear|read|dismiss))?)$/, "notifications"],
    [/^\/push\/(?:config|native-subscriptions|subscriptions(?:\/[a-zA-Z0-9_-]+)?)$/, "notifications"],
    [/^\/v2\/live-ticket$/, "live_updates"],
    [/^\/matches(?:\/[a-zA-Z0-9_-]+(?:\/(?:game|history|moves|previous-opponents|join|start|leave|rematch|share|invites|reactions))?)?$/, "matches"],
    [/^\/v2\/(?:match-rows|matches(?:\/[a-zA-Z0-9_-]+\/history)?)$/, "matches"],
    [/^\/matches\/random-opponent\/bracket$/, "matches"],
    [/^\/(?:daily-seed\/start|matches\/[a-zA-Z0-9_-]+\/(?:invite-opponent|decline-rematch|maybeLeave|playerLeft|players\/[a-zA-Z0-9_-]+))$/, "matches"],
    [/^\/invites\/(?:[a-zA-Z0-9_-]+(?:\/(?:accept|revoke))?|\[redacted\])$/, "invites"],
    [/^\/v2\/users\/me\/invites$/, "invites"],
    [/^\/messenger\/rooms(?:\/[a-zA-Z0-9_-]+(?:\/(?:info|consent|mute|messages(?:\/[a-zA-Z0-9_-]+)?|calls(?:\/[a-zA-Z0-9_-]+(?:\/(?:join|matches|decline))?)?|attachments\/[a-zA-Z0-9_-]+(?:\/[a-zA-Z0-9_-]+)?))?)?$/, "messaging"],
    [/^\/messenger\/(?:presence|push-delivered|acknowledge|call-history|guest-block|blocks\/[a-zA-Z0-9_-]+|contacts(?:\/refresh)?|match-changes)$/, "messaging"],
    [/^\/(?:store\/(?:catalog|purchase)|users\/me\/(?:(?:cosmetics|equipped)\/[a-zA-Z0-9_-]+|store\/(?:look|collections\/[a-zA-Z0-9_-]+\/claim)))$/, "store"],
    [/^\/(?:users(?:\/[a-zA-Z0-9_-]+(?:\/merge)?)?|users\/me\/(?:deletion-request|analytics\/page\/[a-zA-Z0-9_-]+)|me\/avatar)$/, "account"],
    [/^\/v2\/users\/me\/referred-users$/, "account"],
    [/^\/(?:users\/me\/daily\/(?:freeze|revive)|me\/(?:achievements\/showcase|pass\/claim))$/, "rewards"],
    [/^\/(?:users\/me\/(?:recent|saved)-games\/[a-zA-Z0-9_-]+|games\/[a-zA-Z0-9_-]+\/vote)$/, "game_library"],
    [/^\/(?:v2\/)?users\/me\/recent-games$/, "game_library"],
    [/^\/users\/me\/saved-games$/, "game_library"],
    [/^\/v2\/users\/me\/saved-games(?:\/[a-zA-Z0-9_-]+)?$/, "game_library"],
    [/^\/friends\/[a-zA-Z0-9_-]+$/, "friends"],
    [/^\/(?:feedback|me\/feedback\/[a-zA-Z0-9_-]+(?:\/messages)?|me\/feedback-approvals\/[a-zA-Z0-9_-]+|users\/me\/safety-reports)$/, "feedback"],
    [/^\/personal-agent(?:\/decision)?$/, "personal_agent"],
  ];
  const signInSteps = [
    [/^\/auth\/email\/start$/, "email_start"],
    [/^\/auth\/email\/verify$/, "email_verify"],
    [/^\/auth\/email\/magic\/start$/, "email_magic_start"],
    [/^\/auth\/email\/magic\/consume$/, "email_magic_consume"],
    [/^\/auth\/phone\/start$/, "phone_start"],
    [/^\/auth\/phone\/verify$/, "phone_verify"],
    [/^\/auth\/google$/, "google_sign_in"],
    [/^\/auth\/google\/redirect$/, "google_redirect"],
    [/^\/auth\/google\/redirect\/exchange$/, "google_redirect_exchange"],
    [/^\/auth\/app-sessions$/, "app_session_start"],
    [/^\/auth\/app-sessions\/[a-zA-Z0-9_-]+\/complete$/, "app_session_complete"],
    [/^\/auth\/app-sessions\/[a-zA-Z0-9_-]+\/exchange$/, "app_session_exchange"],
    [/^\/auth\/daily-login$/, "daily_login"],
    [/^\/auth\/unlink$/, "unlink"],
    [/^\/auth\/link\/browser$/, "browser_link"],
    [/^\/auth\/link\/resolve$/, "link_resolve"],
    [/^\/auth\/oauth\/[a-zA-Z0-9_-]+\/link$/, "oauth_link"],
    [/^\/auth\/oauth\/[a-zA-Z0-9_-]+\/link\/complete$/, "oauth_link_complete"],
    [/^\/auth\/oauth\/[a-zA-Z0-9_-]+\/native$/, "oauth_native_start"],
    [/^\/auth\/oauth\/[a-zA-Z0-9_-]+\/native\/exchange$/, "oauth_native_exchange"],
    [/^\/auth\/browser-session\/save$/, "browser_session_save"],
    [/^\/auth\/browser-session\/restore$/, "browser_session_restore"],
    [/^\/auth\/browser-session\/forget$/, "browser_session_forget"],
  ];
  const httpMethods = new Set(["GET", "PUT", "POST", "DELETE", "PATCH", "HEAD", "OPTIONS"]);
  const invitationActions = [
    [/^\/invites\/[^/]+\/accept\/?$/, "invite_accept"],
    [/^\/invites\/[^/]+\/revoke\/?$/, "invite_revoke"],
    [/^\/matches\/[^/]+\/invites\/?$/, "invite_create"],
    [/^\/matches\/[^/]+\/invite-opponent\/?$/, "invite_opponent"],
  ];
  const invitationLabels = new Set(invitationActions.map(([, label]) => label));
  const inviteAcceptResponseClasses = new Set(["empty", "unreadable", "malformed", "incomplete", "unrecognized"]);
  const operationLabels = new Set(["sign_in", ...operations.map(([, label]) => label), ...invitationLabels]);
  function invitationConflictAction(method, pathname, status) {
    if (status === 409 && method.toUpperCase() === "POST") {
      return invitationActions.find(([route]) => route.test(pathname))?.[1];
    }
  }
  const signInStepLabels = new Set(signInSteps.map(([, label]) => label));
  // Match the generated server ID. Caller-supplied trace strings can contain arbitrary text.
  function safeRequestId(value) {
    return typeof value === "string" && value.length === 16 && /^[a-f0-9]+$/.test(value) ? value : undefined;
  }
  function safeHttpFailure(failure) {
    if (!Number.isInteger(failure?.status) || failure.status < 400 || failure.status >= 600) return undefined;
    const signInStep = failure.status === 403 && failure.method === "POST" &&
      failure.operation === "sign_in" && signInStepLabels.has(failure.signInStep) ? failure.signInStep : undefined;
    const invitation = failure.status === 409 && failure.method === "POST" && invitationLabels.has(failure.operation);
    const readConflict = failure.status === 409 && failure.method === "GET" &&
      operationLabels.has(failure.operation) && !invitationLabels.has(failure.operation);
    const requestId = (signInStep || invitation || readConflict) && safeRequestId(failure.requestId);
    const inviteAcceptResponseClass = invitation && failure.operation === "invite_accept" &&
      inviteAcceptResponseClasses.has(failure.inviteAcceptResponseClass) ? failure.inviteAcceptResponseClass : undefined;
    return {
      method: httpMethods.has(failure.method) ? failure.method : "UNKNOWN",
      status: failure.status,
      operation: operationLabels.has(failure.operation) &&
        (!invitationLabels.has(failure.operation) || invitation) ? failure.operation : "unknown",
      ...(signInStep ? {signInStep} : {}),
      ...(requestId ? {requestId} : {}),
      ...(inviteAcceptResponseClass ? {inviteAcceptResponseClass} : {}),
    };
  }
  function classifyHttpFailure(method, path, status, metadata) {
    const pathname = path.replace(/\/$/, "");
    const signInStep = signInSteps.find(([route]) => route.test(pathname))?.[1];
    const operation = signInStep ? "sign_in" : operations.find(([route]) => route.test(pathname))?.[1];
    return safeHttpFailure({method, status, operation,
      signInStep: metadata && signInStep, requestId: metadata?.requestId});
  }

  // Do not persist console text, arbitrary error messages, URLs, UI labels,
  // chat/contact content, headers or screenshots in automatic reports.
  function technicalReport(body) {
    const {automatic_error: error, context = {}, apiCalls = [], events = []} = body.diagnostics;
    const kind = /^[a-z][a-z0-9_]{0,31}$/.test(error.kind) ? error.kind : "unexpected_error";
    const http = /^HTTP ([45]\d\d) (GET|PUT|POST|DELETE|PATCH|HEAD|OPTIONS)(?=\s|$)(?: (\/[^?#\s]*))?/.exec(error.message);
    // Older observers still hand off a string when the web assets update separately.
    const failure = kind === "http_error" ? safeHttpFailure(error.httpFailure) ??
      (http ? classifyHttpFailure(http[2], http[3] || "", Number(http[1])) : undefined) : undefined;
    const message = failure ? `HTTP ${failure.status} ${failure.method}` +
      (failure.operation === "service_health" && failure.status !== 429 &&
        !(failure.method === "GET" && failure.status === 409) ? " /health" : "")
      : (String(error.stack || "").match(/^(TypeError|RangeError|ReferenceError|SyntaxError|URIError)\b/)?.[1] || kind);
    // Preserve source offsets for debugging without including filenames or thrown values.
    const locations = failure ? [] : sourceOffsets(error.stack);
    const bundle = typeof document !== "undefined" && document.querySelector?.("script[data-portal-entry]")?.getAttribute("src")
      ?.match(/^\/static\/app\/_expo\/static\/js\/web\/index-([0-9a-f]{32})\.js$/)?.[1];
    const gameFailureStage = context.platform === "web" ? safeGameFailureStage(kind, error.gameFailureStage) : undefined;
    const diagnostics = {
      version: 1, capturedAt: new Date().toISOString(),
      automatic_error: {kind, message, stack: locations.join("\n"), ...failure,
        ...(gameFailureStage ? {gameFailureStage} : {})},
      context: {platform: ["web","android","ios"].includes(context.platform) ? context.platform : "unknown",
        online: (context.online ?? context.network) === true, embedded: !!context.frame,
        ...(bundle ? {portalBundle: bundle} : {})},
      apiCalls: apiCalls.slice(-30).map(call => ({status: Number.isInteger(call.status) && call.status >= 100 ? call.status : null,
        durationMs: Number.isFinite(call.durationMs) ? call.durationMs : undefined})),
      eventCount: events.length, logs: [], events: [], pages: [],
    };
    return {automatic:true, screenshot:null, text:"Automatic client error (" + kind + "): " + message, diagnostics};
  }

  function createOutbox(storage, exclusive, makeId, isOnline, onDecision) {
    const inFlight = new Map();

    const prompts = new Map();
    async function decision(scope, account) {
      if (account) return (await account.read()).automatic ?? null;
      const value = await storage.getItem(consentKey(scope));
      return value?.startsWith("allow:") ? value : value === "deny" ? value : null;
    }
    async function setDecision(scope, allow, account) {
      const remote = account && (await account.change("automatic", allow)).automatic;
      return exclusive(async () => {
        const value = remote ?? (allow ? "allow:" + makeId() : "deny");
        // Only visitors use device storage as the source of consent.
        if (!account) await storage.setItem(consentKey(scope), value);
        else await storage.removeItem(consentKey(scope)).catch(() => {});
        onDecision?.(scope, allow);
        if (!allow) {
          for (const key of await storage.keys()) {
            if (!key.startsWith(prefix + "auto.")) continue;
            let entry;
            try { entry = await read(key); }
            catch (error) {
              if (error instanceof SyntaxError) continue;
              throw error;
            }
            if (entry?.scope === scope) await storage.removeItem(key);
          }
        }
        return value;
      });
    }
    async function authorize(scope, ask, current, account) {
      const saved = await decision(scope, account);
      if (saved || !current()) return saved;
      if (!prompts.has(scope)) {
        const prompt = Promise.resolve().then(async () => {
          if (!current()) return null;
          const answer = await ask();
          if (!current() || typeof answer !== "boolean") return null;
          return await decision(scope, account) || setDecision(scope, answer, account);
        }).finally(() => prompts.delete(scope));
        prompts.set(scope, prompt);
      }
      return prompts.get(scope);
    }

    async function read(key) {
      const raw = await storage.getItem(key);
      return raw ? JSON.parse(raw) : null;
    }

    function deliver(key, senderFor, immediate = false, isCurrent = () => true) {
      if (inFlight.has(key)) return inFlight.get(key);
      const pending = (async () => {
        const entry = await read(key);
        if (!entry || !isCurrent() || !isOnline()) return null;
        // Discard noise and expired local grants even without a signed-in sender.
        if (entry.body.automatic && (ignoreAutomaticError(entry.body.diagnostics.automatic_error) ||
            !entry.grant?.startsWith("allow:") ||
            (!entry.accountGrant && entry.grant !== await decision(entry.scope)))) {
          await exclusive(() => storage.removeItem(key));
          return null;
        }
        if (!isCurrent()) return null;
        const send = senderFor(entry.scope);
        if (!send) return null;
        // Device-only grants never authorize account-wide reporting. Recheck
        // remote grants on every attempt, including retries from other tabs.
        if (entry.body.automatic && (Boolean(entry.accountGrant) !== Boolean(send.consents) ||
            (entry.accountGrant && entry.grant !== await decision(entry.scope, send.consents)))) {
          await exclusive(() => storage.removeItem(key));
          return null;
        }
        if (!isCurrent()) return null;
        if (entry.retryAt > Date.now() && !(immediate && entry.networkFailure)) return null;
        let receipt;
        try {
          receipt = await send(entry.body, entry.id);
        } catch (error) {
          const status = error?.status;
          // Retry authentication, timeouts, transaction conflicts and rate
          // limits. Invalid evidence needs correction by the sender.
          if (status >= 400 && status < 500 && ![401, 403, 408, 409, 429].includes(status)) {
            await exclusive(() => storage.removeItem(key));
            throw error;
          }
          const attempts = (entry.attempts || 0) + 1;
          const delay = status === 429 ? 60 * 60_000 : Math.min(5 * 60_000, 15_000 * 2 ** Math.min(attempts - 1, 5));
          await exclusive(async () => {
            // A different tab may have acknowledged the same delivery.
            if (await storage.getItem(key)) {
              await storage.setItem(key, JSON.stringify({...entry, attempts, retryAt: Date.now() + delay, networkFailure: !status}));
            }
          }).catch(() => {}); // The original report is already durable.
          return null;
        }
        // A failed cleanup can safely be retried with the same server key.
        await exclusive(() => storage.removeItem(key)).catch(() => {});
        return receipt;
      })().finally(() => inFlight.delete(key));
      inFlight.set(key, pending);
      return pending;
    }

    async function submit(scope, body, send, consent) {
      let grant;
      if (body.automatic) {
        if (!consent || ignoreAutomaticError(body.diagnostics.automatic_error)) return null;
        body = technicalReport(body);
        grant = await authorize(scope, consent.ask, consent.current, send.consents);
        if (!grant?.startsWith("allow:") || (!send.consents && grant !== await decision(scope)) || !consent.current()) return null;
        consent.telemetry?.(body.diagnostics.automatic_error);
      }
      const id = makeId();
      const key = prefix + (body.automatic ? "auto." : "manual.") + id;
      const saved = await exclusive(async () => {
        if (grant && ((!send.consents && grant !== await decision(scope)) || !consent.current())) return "cancel";
        const keys = (await storage.keys()).filter(item => item.startsWith(prefix));
        if (keys.length >= 5) return "queue";
        try {
          await storage.setItem(key, JSON.stringify({id, scope, body, grant, accountGrant: grant && !!send.consents}));
          return "saved";
        } catch (error) {
          if (!storageIsFull(error)) throw error;
          return "storage";
        }
      });
      if (saved === "cancel") return null;
      if (saved !== "saved") {
        if (grant && (grant !== await decision(scope, send.consents) || !consent.current())) return null;
        // The caller retains the draft on error. A queued result would clear it
        // and claim that an entry which could not be written will send later.
        if (!isOnline()) throw new Error(saved === "queue"
          ? "The saved bug report queue is full. Reconnect and try sending the report again."
          : "Device storage is full. Reconnect and try sending the report again.");
        return send(body, id);
      }
      return deliver(key, entryScope => entryScope === scope ? send : undefined);
    }

    async function flush(senderFor, immediate = false, isCurrent = () => true) {
      if (!isOnline() || !isCurrent()) return;
      for (const key of await storage.keys()) {
        if (!isCurrent() || !isOnline()) return;
        if (key.startsWith(prefix)) await deliver(key, senderFor, immediate, isCurrent).catch(() => {});
      }
    }

    return {submit, flush, decision, setDecision};
  }
  const api = {createOutbox, ignoreAutomaticError, transientStatus, classifyHttpFailure, safeGameFailureStage, safeHttpFailure,
    invitationConflictAction, safeRequestId};
  if (typeof module !== "undefined" && module.exports) module.exports = {
    ...api, operations, signInSteps, invitationActions, httpMethods, operationLabels, signInStepLabels, invitationLabels,
  };
  else root.BuildPlayBugReportOutbox = api;
})(globalThis);
