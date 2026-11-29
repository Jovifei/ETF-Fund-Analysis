import { expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import DecisionSummary from '../src/components/DecisionSummary.vue'

const rows=(prefix:number)=>Array.from({length:13},(_,i)=>({ts_code:`${prefix+i}.SH`,name:`合成标的${i}`,grade:'中性观察'}))

it('eagerly renders mobile card bodies only when requested',async()=>{
  vi.stubGlobal('IntersectionObserver', class { observe() {} disconnect() {} })
  try {
    const wrapper=mount(DecisionSummary,{props:{board:{generation:7,rows:rows(500000)},filter:'',horizon:1},global:{stubs:{RouterLink:{props:['to'],template:'<a :href="to"><slot/></a>'}}}})
    expect(wrapper.findAll('.mobile-decision-row').every(row=>row.attributes('aria-busy')==='true')).toBe(true)
    await wrapper.setProps({eager:true})
    expect(wrapper.findAll('.mobile-decision-row').every(row=>row.attributes('aria-busy')==='false')).toBe(true)
    expect(wrapper.findAll('.mobile-metrics')).toHaveLength(6)
    wrapper.unmount()
  } finally { vi.unstubAllGlobals() }
})
it('visits every current-batch row once, keeps generation links and resets on batch/filter changes',async()=>{
  const source=rows(500000),wrapper=mount(DecisionSummary,{attachTo:document.body,props:{board:{generation:7,rows:source},filter:'',horizon:1},global:{stubs:{RouterLink:{props:['to'],template:'<a :href="to"><slot/></a>'}}}})
  const seen:string[]=[]
  for(let page=0;page<3;page++){
    const links=wrapper.findAll('.mobile-instrument')
    expect(links).toHaveLength(page<2?6:1)
    for(const link of links){seen.push(link.get('.mono').text());expect(link.attributes('href')).toContain('generation=7')}
    if(page<2){await wrapper.findAll('nav button')[1].trigger('click');await flushPromises();expect(document.activeElement).toBe(wrapper.get('.mobile-instrument').element)}
  }
  expect(seen).toEqual(source.map(row=>row.ts_code))
  expect(wrapper.findAll('nav button')[1].attributes('disabled')).toBeDefined()
  await wrapper.setProps({board:{generation:8,rows:rows(600000)}})
  await flushPromises()
  expect(document.activeElement).toBe(wrapper.get('input[aria-label="筛选决策标的"]').element)
  expect(wrapper.get('.mobile-instrument .mono').text()).toBe('600000.SH')
  expect(wrapper.get('.mobile-instrument').attributes('href')).toContain('generation=8')
  await wrapper.setProps({filter:'no-match'})
  expect(wrapper.findAll('.mobile-instrument')).toHaveLength(0)
  expect(wrapper.text()).toContain('没有匹配标的')
  wrapper.unmount()
})

it('keeps focus on a stable named control when a focused card is replaced by a new batch',async()=>{
  const wrapper=mount(DecisionSummary,{attachTo:document.body,props:{board:{generation:7,rows:rows(500000)},filter:'',horizon:1},global:{stubs:{RouterLink:{props:['to'],template:'<a :href="to"><slot/></a>'}}}})
  await wrapper.findAll('nav button')[1].trigger('click')
  await flushPromises()
  const oldLink=wrapper.get<HTMLAnchorElement>('.mobile-instrument')
  oldLink.element.focus()
  expect(document.activeElement).toBe(oldLink.element)
  await wrapper.setProps({board:null})
  await flushPromises()
  const filter=wrapper.get('input[aria-label="筛选决策标的"]')
  expect(document.activeElement).toBe(filter.element)
  expect(wrapper.findAll('.mobile-instrument')).toHaveLength(0)
  await wrapper.setProps({board:{generation:8,rows:rows(600000)}})
  expect(document.activeElement).toBe(filter.element)
  expect(wrapper.get('.mobile-instrument').attributes('href')).toContain('generation=8')
  expect(wrapper.text()).not.toContain('500006.SH')
  wrapper.unmount()
})

it('does not steal focus from outside the cards when the batch changes',async()=>{
  const wrapper=mount(DecisionSummary,{attachTo:document.body,props:{board:{generation:7,rows:rows(500000)},filter:'',horizon:1},global:{stubs:{RouterLink:{props:['to'],template:'<a :href="to"><slot/></a>'}}}})
  const control=wrapper.get<HTMLSelectElement>('select[aria-label="研究期限"]')
  control.element.focus()
  await wrapper.setProps({board:{generation:8,rows:rows(600000)}})
  expect(document.activeElement).toBe(control.element)
  wrapper.unmount()
})
