import { afterEach, describe, expect, it } from 'vitest'
import { drawerFocusTargets, moveDrawerFocus } from '../src/lib/navigationFocus'

afterEach(() => document.body.replaceChildren())
function fixture() {
  const root=document.createElement('aside')
  root.innerHTML='<a href="/">Home</a><button>Close</button><a href="/settings">Settings</a><button disabled>Logout</button><button hidden>Hidden</button><button tabindex="-1">Skip</button>'
  document.body.append(root)
  for(const el of root.querySelectorAll('a,button')) Object.defineProperty(el,'offsetParent',{get:()=>el.hasAttribute('hidden')?null:root})
  return root
}
describe('drawer keyboard targets',()=>{
  it('excludes a disabled last button instead of letting Tab escape the dialog',()=>{
    const targets=drawerFocusTargets(fixture())
    expect(targets.map(el=>el.textContent)).toEqual(['Home','Close','Settings'])
  })
  it('excludes aria-hidden targets and returns no candidates for empty drawer',()=>{
    const root=fixture();root.querySelector('a')!.setAttribute('aria-hidden','true')
    expect(drawerFocusTargets(root).map(el=>el.textContent)).toEqual(['Close','Settings'])
    root.replaceChildren();expect(drawerFocusTargets(root)).toEqual([])
  })
  it.each([
    [false,['Close','Settings','Home']],
    [true,['Settings','Close','Home']],
  ] as const)('cycles every keyboard step, backwards=%s',(backwards,expected)=>{
    const root=fixture();root.querySelector<HTMLElement>('a')!.focus()
    for(const label of expected){
      expect(moveDrawerFocus(root,backwards)).toBe(true)
      expect(document.activeElement?.textContent).toBe(label)
      expect(root.contains(document.activeElement)).toBe(true)
    }
  })
  it('recovers focus from outside in either direction and leaves an empty drawer alone',()=>{
    const root=fixture(),outside=document.createElement('button');document.body.append(outside)
    outside.focus();expect(moveDrawerFocus(root,false)).toBe(true)
    expect(document.activeElement?.textContent).toBe('Home')
    outside.focus();expect(moveDrawerFocus(root,true)).toBe(true)
    expect(document.activeElement?.textContent).toBe('Settings')
    root.replaceChildren();outside.focus()
    expect(moveDrawerFocus(root,false)).toBe(false);expect(document.activeElement).toBe(outside)
  })
})
