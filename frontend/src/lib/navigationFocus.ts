/** Keyboard order only; never target disabled/hidden controls when trapping Tab. */
export function drawerFocusTargets(root: ParentNode): HTMLElement[] {
  return Array.from(root.querySelectorAll<HTMLElement>('a[href], button, input, select, textarea, [tabindex]'))
    .filter(el => el.offsetParent !== null && el.tabIndex >= 0
      && !el.matches(':disabled, [hidden], [aria-hidden="true"]')
      && !el.closest('[inert], [hidden], [aria-hidden="true"]'))
}

export function moveDrawerFocus(root: HTMLElement, backwards: boolean): boolean {
  const targets = drawerFocusTargets(root)
  if (!targets.length) return false
  const current = targets.indexOf(root.ownerDocument.activeElement as HTMLElement)
  const next = backwards ? (current > 0 ? current - 1 : targets.length - 1) : (current + 1) % targets.length
  targets[next]!.focus()
  return true
}
