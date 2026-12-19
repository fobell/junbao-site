// Minimal DOM harness for the real dashboard renderer. No external requests.
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict')
const nodes={},el=id=>nodes[id]??={value:'',selectedIndex:0}
const data=JSON.parse(fs.readFileSync(0,'utf8'))
const context={document:{getElementById:el,querySelectorAll:()=>[]},window:{},location:{search:''},setTimeout(){},clearTimeout(){},fetch:async()=>({json:async()=>data})}
el('range').value='28'
vm.runInNewContext(fs.readFileSync('ui.js','utf8'),context)
setImmediate(()=>{
 assert.match(el('cards').innerHTML,/661/)
 assert.match(el('rows').innerHTML,/&lt;b&gt;/)
 assert.equal(el('count').textContent,'视频明细 · 2')
 assert.match(el('accounts').innerHTML,/长片 h 估算 28 /)
 assert.match(el('period').textContent,/日报合计/)
 el('kind').value='VIDEO_ON_DEMAND';el('kind').onchange()
 assert.equal(el('count').textContent,'视频明细 · 1')
 el('kind').value='SHORTS';el('kind').onchange()
 assert.equal(el('count').textContent,'视频明细 · 1')
 el('channel').value='BoomToBankrupt';el('channel').onchange()
 assert.equal(el('count').textContent,'视频明细 · 0')
 el('range').value='7';el('kind').value='';el('range').onchange()
 assert.match(el('cards').innerHTML,/728/)
 const end=data.daily.at(-1)[2],start=data.daily.at(-28)[2]
 const k='BoomToBankrupt',m=[717,63,45,68,5,3]
 data.rollup[k]={periods:{'7':{start,end,total:m,types:{VIDEO_ON_DEMAND:m},videos:{[k]:m}}},days:{[end]:m}}
 el('range').onchange()
 assert.match(el('period').textContent,/Analytics 区间汇总/)
 assert.match(el('cards').innerHTML,/717/)
 assert.match(el('rows').innerHTML,/717/)
 el('kind').value='VIDEO_ON_DEMAND';el('kind').onchange()
 assert.match(el('cards').innerHTML,/717/)
 console.log('renderer OK')
})
