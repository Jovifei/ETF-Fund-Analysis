// Observe existing reads only. Failed reads settle too; no alternate generation
// or data job is started to make an anchor available.
export function waitForOverviewLayout(signal: AbortSignal): Promise<void> {
  const ready = () => document.querySelector('[data-overview-layout="ready"]') !== null
  if (signal.aborted || ready()) return Promise.resolve()
  return new Promise(resolve => {
    const observer = new MutationObserver(() => { if (ready()) finish() })
    // Snapshot metadata and dependent reads can each take the 20-second API timeout.
    const timer = window.setTimeout(finish, 45000)
    function finish() {
      observer.disconnect()
      window.clearTimeout(timer)
      signal.removeEventListener('abort', finish)
      resolve()
    }
    signal.addEventListener('abort', finish, { once: true })
    observer.observe(document.documentElement, { subtree: true, childList: true, attributes: true, attributeFilter: ['data-overview-layout'] })
    if (signal.aborted || ready()) finish()
  })
}
