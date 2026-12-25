// @ts-check

/**
 * @typedef {object} DeviceStorage
 * @property {(key: string) => Promise<string | null>} getItem
 * @property {(key: string, value: string) => Promise<void>} setItem
 * @property {(key: string) => Promise<void>} removeItem
 * @property {() => Promise<string[]>} keys
 * @property {(key: string) => () => string | null} watchItem
 */

/* Shared by the Portal bundle and classic site scripts. All application code
 * must use the asynchronous storage API. Direct access has delayed iOS input
 * for seconds. Native builds perform file operations on a storage Worklet.
 * Browsers keep the existing origin store so pages, tabs, and older saves agree. */
(function (/** @type {typeof globalThis & {BuildPlayStorage?: DeviceStorage}} */ root) {
  "use strict";
  if (!root.BuildPlayStorage) {
    /** @type {Map<string, { value: string | null }>} */
    const watched = new Map();
    /** @param {string} key @param {string | null} value */
    function update(key, value) {
      const entry = watched.get(key);
      if (entry) entry.value = value;
    }
    /** @param {string} key */
    async function getItem(key) {
      const value = root.localStorage?.getItem(key) ?? null;
      update(key, value);
      return value;
    }
    /** @param {string} key @param {string} value */
    async function setItem(key, value) {
      // Watched controls retain their latest choice in memory if a browser
      // denies persistence. The returned promise still reports the disk error.
      update(key, value);
      const store = root.localStorage;
      if (!store) throw new Error("Device storage unavailable");
      store.setItem(key, value);
    }
    /** @param {string} key */
    async function removeItem(key) {
      update(key, null);
      root.localStorage?.removeItem(key);
    }
    async function keys() {
      const store = root.localStorage;
      return store ? Object.keys(store) : [];
    }
    // Synchronous rendering and error redaction read a small in-memory view.
    // The web backend can hydrate it immediately from the window's origin store.
    /** @param {string} key */
    function watchItem(key) {
      let entry = watched.get(key);
      if (!entry) {
        entry = {value: null};
        watched.set(key, entry);
        void getItem(key).catch(() => {});
      }
      return () => entry.value;
    }
    const fallback = /** @type {{addEventListener?: Window['addEventListener']}} */ (root);
    const eventTarget = root.window ?? fallback;
    eventTarget.addEventListener?.("storage", event => {
      if (event.storageArea && event.storageArea !== root.localStorage) return;
      const changed = event.key == null ? watched.keys() : [event.key];
      for (const key of changed) {
        if (watched.has(key)) void getItem(key).catch(() => update(key, null));
      }
    });
    root.BuildPlayStorage = {getItem, setItem, removeItem, keys, watchItem};
  }
  if (typeof module !== "undefined" && module.exports) module.exports = root.BuildPlayStorage;
})(globalThis);
