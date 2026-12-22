import '@testing-library/jest-dom/vitest'

// Node 25+ defines its own localStorage global, which is undefined unless Node
// is started with --localstorage-file, and it shadows the one jsdom provides.
// Supply an in-memory Storage when that happens so tests behave the same on
// every Node version CI or a developer might use.
if (typeof globalThis.localStorage?.clear !== 'function') {
  const store = new Map<string, string>()
  const storage = {
    get length() { return store.size },
    key: (i: number) => [...store.keys()][i] ?? null,
    getItem: (k: string) => (store.has(String(k)) ? store.get(String(k)) : null),
    setItem: (k: string, v: string) => { store.set(String(k), String(v)) },
    removeItem: (k: string) => { store.delete(String(k)) },
    clear: () => { store.clear() },
  }
  Object.defineProperty(globalThis, 'localStorage', { value: storage, configurable: true, writable: true })
}
