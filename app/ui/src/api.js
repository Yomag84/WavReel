// Bridge to the Python backend (window.pywebview.api). Resolves once pywebview is injected.
let readyPromise = null

export function bridge() {
  if (!readyPromise) {
    readyPromise = new Promise((resolve) => {
      if (window.pywebview?.api) return resolve(window.pywebview.api)
      window.addEventListener('pywebviewready', () => resolve(window.pywebview.api), { once: true })
    })
  }
  return readyPromise
}

export async function call(name, ...args) {
  const api = await bridge()
  return api[name](...args)
}
