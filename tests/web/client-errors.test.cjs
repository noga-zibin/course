const { test } = require("node:test");
const assert = require("node:assert/strict");
const vm = require("node:vm");
const fs = require("node:fs");
const path = require("node:path");

const source = fs.readFileSync(path.join(__dirname, "../../static/common.js"), "utf8");
// The reporting code, without the rest of the page's helpers.
const reporting = source.slice(
  source.indexOf("function showPageError"),
  source.indexOf("async function fetchAdminCollection"),
);

function setup() {
  const listeners = {},
    sent = [],
    banner = { textContent: "", hidden: true };
  const context = vm.createContext({
    I18n: require('./i18n-stub.cjs'),
    window: { addEventListener: (type, fn) => (listeners[type] = fn) },
    document: {
      getElementById: () => banner,
      querySelector: () => null,
      body: { prepend() {} },
    },
    el: () => banner,
    location: { pathname: "/static/portal.html" },
    navigator: { userAgent: "Test UA" },
    fetch: (url, options) => {
      sent.push({ url, ...options, body: JSON.parse(options.body) });
      return Promise.resolve({ ok: true });
    },
  });
  vm.runInContext(reporting, context);
  const delegated = [];
  context.SiteBugReporter = {reportIssue(kind,error){delegated.push({kind,...error});}};
  return { listeners, sent, delegated, banner, context };
}

test("a failed recorder load cannot bypass consent", () => {
  const { listeners, sent, banner, context } = setup();
  delete context.SiteBugReporter;
  listeners.error({message:"script failed"});
  listeners.unhandledrejection({reason:new Error("offline")});
  assert.equal(banner.hidden,true);
  assert.deepEqual(sent,[]);
});

test("fallback errors delegate to the consent-aware recorder without sending directly", () => {
  const { listeners, delegated, sent } = setup();
  listeners.error({message:"x is not a function",filename:"/static/portal.js?v=56",lineno:10});
  listeners.unhandledrejection({reason:new Error("boom")});
  assert.deepEqual(delegated.map(row=>[row.kind,row.message]),[
    ["script_error","x is not a function (portal.js:10)"],["unhandled_rejection","boom"],
  ]);
  assert.deepEqual(sent,[]);
});

test("error reports remove remembered credentials before truncation and after account switches", () => {
  const { listeners, delegated, context } = setup();
  const previous = "previous-user-password", current = "current-user-password";
  context.Auth = { accounts: () => [{password: previous}, {password: current}, {}] };
  listeners.unhandledrejection({reason: new Error(`request failed: ${previous}; response: ${current}`)});
  assert.equal(delegated[0].message, "request failed: <redacted>; response: <redacted>");
  context.reportClientError("script_error", "x".repeat(490) + current);
  assert.equal(delegated[1].message, "x".repeat(490) + "<redacted>");
  assert.ok(!JSON.stringify(delegated).includes(previous));
  assert.ok(!JSON.stringify(delegated).includes(current));
});

test("error reports remove password inputs and labeled URL or JSON secrets", () => {
  const {delegated, context} = setup();
  context.document.querySelectorAll = () => [{value:"console-password"}];
  context.reportClientError("script_error", 'console-password /auth?token=url-secret&v=2 {"password":"json-secret"} Bearer access-secret');
  const message = delegated[0].message;
  for (const secret of ["console-password", "url-secret", "json-secret", "access-secret"])
    assert.ok(!message.includes(secret), message);
  assert.ok(message.includes("v=2"));
});

test("the same error is reported once, and at most five per page load", () => {
  const { listeners, delegated, context } = setup();
  for (let i = 0; i < 3; i++) listeners.error({ message: "same", filename: "a.js", lineno: 1 });
  assert.equal(delegated.length, 1);
  for (let i = 0; i < 10; i++) context.reportClientError("script_error", `different ${i}`);
  assert.equal(delegated.length, 5);
});

test("reporting never throws, even when the recorder does", () => {
  const { context } = setup();
  context.SiteBugReporter.reportIssue = () => {
    throw new Error("offline");
  };
  assert.doesNotThrow(() => context.reportClientError("script_error", "x"));
});
