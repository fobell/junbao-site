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
 el('kind').value='SHORTS';el('kind').onchange()
 assert.equal(el('count').textContent,'视频明细 · 1')
 el('channel').value='BoomToBankrupt';el('channel').onchange()
 assert.equal(el('count').textContent,'视频明细 · 0')
 el('range').value='7';el('kind').value='';el('range').onchange()
 assert.match(el('cards').innerHTML,/728/)
 console.log('renderer OK')
})
