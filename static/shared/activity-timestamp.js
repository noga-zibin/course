// Shared by the Portal bundle and standalone website pages.
(function (root) {
  "use strict";

  function calendarDay(value) {
    return Date.UTC(value.getFullYear(), value.getMonth(), value.getDate());
  }

  function formatActivityTimestamp(stamp, locale, {
    today = calendarDay(new Date()),
    translate = label => label,
    style = "activity",
  } = {}) {
    if (stamp == null || stamp === "") return "";
    const date = new Date(stamp);
    if (Number.isNaN(date.getTime())) return "";
    if (style === "deadline") return date.toLocaleString(locale);
    if (style === "call-detail") {
      return date.toLocaleString(locale, {
        weekday: "long", year: "numeric", month: "long", day: "numeric",
        hour: "numeric", minute: "2-digit", second: "2-digit",
      });
    }

    const days = (today - calendarDay(date)) / 86_400_000;
    if (style === "day-heading") {
      if (days === 0) return translate("Today");
      if (days === 1) return translate("Yesterday");
      return date.toLocaleDateString(locale, {year: "numeric", month: "short", day: "numeric"});
    }
    if (days === 0 || style === "time") return date.toLocaleTimeString(locale, {hour: "numeric", minute: "2-digit"});
    if (days === 1) return translate("Yesterday");
    if (days > 1 && days <= 6) return date.toLocaleDateString(locale, {weekday: "long"});
    return date.toLocaleDateString(locale, {
      month: "short",
      day: "numeric",
      ...(date.getFullYear() !== new Date(today).getUTCFullYear() ? {year: "numeric"} : {}),
    });
  }

  const api = {calendarDay, formatActivityTimestamp};
  if (typeof module === "object" && module.exports) module.exports = api;
  else root.BuildPlayTimestamps = api;
})(globalThis);
