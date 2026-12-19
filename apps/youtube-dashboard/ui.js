const $=id=>document.getElementById(id), names=['BoomToBankrupt','PlainlyCuriousLab']
const esc=x=>String(x??'—').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;')
const num=(n,d=0)=>n==null?'—':Number(n).toLocaleString('zh-CN',{maximumFractionDigits:d})
const duration=s=>s==null?'—':Math.floor(Math.round(s)/60)+':'+String(Math.round(s)%60).padStart(2,'0')
const date=(s,i)=>new Date(Date.parse(s)+86400000*i).toISOString().slice(0,10)
const cls=k=>k===names[0]?'a':'b'
let data,timer
const studioUrl=ch=>'https://studio.youtube.com/channel/'+encodeURIComponent(ch.id)+'/monetization/overview'
function progress(k,label,value,goal,unit=''){
 const amount=num(value)+' / '+num(goal)+unit,percent=num(value*100/goal,1)+'%'
 return '<div class="meter"><span>'+label+'</span><strong>'+amount+'</strong><b class="'+cls(k)+'">'+percent+'</b>'+
  '<progress class="'+cls(k)+'" aria-label="@'+k+' '+label+'" aria-valuetext="'+amount+'" max="'+goal+'" value="'+Math.min(value,goal)+'"></progress></div>'
}
function earnProgress(k,ch){
 const e=ch.earn
 const reading=e?progress(k,'有效观看时长',e.hours,4000,' 小时'):'<div class="pending">有效观看时长 · 待核对</div>'
 const cutoff=e?'<time datetime="'+esc(e.asOf)+'">截至 '+esc(e.asOf)+'</time>':''
 return reading+'<div class="earnSource"><small><a rel="noopener noreferrer" target="_blank" href="'+studioUrl(ch)+'">Studio 获利 ↗</a> · 近 365 天</small>'+
  cutoff+'<button type="button" data-earn="'+k+'" aria-label="'+(e?'更新':'填写')+' @'+k+' 获利记录">'+(e?'更新记录':'填写记录')+'</button></div>'
}
function totals(rows){
 let views=0,min=0,seconds=0,pct=0,net=0,usd=0,valid=rows.length>0
 for(const [,,,,v,m,s,p,g,l,r] of rows){
  views+=v;min+=m;seconds+=v*s;pct+=v*p;net+=g-l;usd+=r||0
  if(r==null) valid=false
 }
 return [views,min/60,net,views?seconds/views:null,views?pct/views:null,valid?usd:null,valid&&views?usd*1000/views:null]
}
function plot(canvas,series,days,index){
 const w=canvas.clientWidth,h=135,c=canvas.getContext('2d'),css=getComputedStyle(document.body)
 canvas.width=w*2;canvas.height=h*2;c.scale(2,2)
 const vals=series.flatMap(s=>s.values.map(x=>x?.[index]).filter(x=>x!=null))
 c.fillStyle=css.getPropertyValue('--muted');c.font='11px system-ui'
 if(!vals.length){c.fillText('暂无报表',8,68);return}
 let max=Math.max(1,...vals),min=Math.min(0,...vals)
 const x=i=>42+(w-54)*i/Math.max(1,days.length-1),y=v=>12+97*(max-v)/(max-min)
 for(let v of new Set([max,0,min])){
  c.fillText(num(v,1),0,y(v)+3);c.strokeStyle=css.getPropertyValue('--line');c.beginPath();c.moveTo(42,y(v));c.lineTo(w,y(v));c.stroke()
 }
 c.fillText(days[0].slice(5),40,131);c.fillText(days.at(-1).slice(5),w-36,131)
 for(let s of series){
  c.strokeStyle=c.fillStyle=css.getPropertyValue('--'+s.color);c.lineWidth=2;c.beginPath()
  let prev=false
  s.values.forEach((a,i)=>{
   if(!a){prev=false;return}
   const yy=y(a[index]);if(prev)c.lineTo(x(i),yy);else c.moveTo(x(i),yy)
   c.fillRect(x(i)-1,yy-1,2,2);prev=true
  });c.stroke()
 }
 canvas.onpointermove=e=>{
  let i=Math.max(0,Math.min(days.length-1,Math.round((e.offsetX-42)*(days.length-1)/(w-54))))
  canvas.title=days[i]+'  '+series.map(s=>s.label+' '+num(s.values[i]?.[index],2)).join(' / ')
  canvas.nextElementSibling.textContent=canvas.title
 }
}
function render(){
 if(!data)return
 const {channels,daily,today,rollup={}}=data,keys=names.filter(k=>!$('channel').value||$('channel').value===k),kind=$('kind').value
 const videos=data.videos.filter(v=>keys.includes(v.k)),byId=new Map(videos.map(v=>[v.id,v]))
 const range=$('range').value
 const dates=keys.map(k=>rollup[k]?.periods?.[range]?.end||daily.findLast(r=>r[0]===k&&!r[1])?.[2]).filter(Boolean)
 const end=dates.sort()[0]||date(today,-1)
 const firstDays=keys.map(k=>rollup[k]?.periods?.[range]?.start||daily.find(r=>r[0]===k&&!r[1])?.[2]).filter(Boolean)
 const start=+range?date(end,1-Number(range)):firstDays.sort()[0]||end
 const period=k=>{
  const p=rollup[k]?.periods?.[range]
  return p?.end===end&&(!+range||p.start===start)?p:null
 }
 const all=[],byVideo=new Map(),byDay=new Map()
 for(const row of daily){
  const [k,id,d,t]=row
  if(!keys.includes(k)) continue
  const v=byId.get(id)
  if(v&&['SHORTS','VIDEO_ON_DEMAND'].includes(t))v.type=t
  if(d<start||d>end||(kind&&t!==kind))continue
  if(id){
   if(!byVideo.has(id))byVideo.set(id,[])
   byVideo.get(id).push(row)
  }else{
   all.push(row)
   if(!byDay.has(d))byDay.set(d,[])
   byDay.get(d).push(row)
  }
 }
 // Use the unsegmented day report for the trend and whole-period queries
 // for the cards. Keep daily revenue separate when monetary access exists.
 const summary=[]
 let exact=true
 for(const k of keys){
  const rows=all.filter(r=>r[0]===k),p=period(k),m=kind?p?.types[kind]:p?.total
  if(m)summary.push([k,'',end,kind,...m,totals(rows)[5]])
  else if(rows.length){summary.push(...rows);exact=false}
 }
 $('period').textContent=dates.length?'太平洋时间 · '+start+' 至 '+end+' · '+(exact?'Analytics 区间汇总':'日报合计，等待区间汇总'):'等待 Analytics 报表'
 $('sync').disabled=!!(data.busy||data.retryAt||(!data.notion&&!Object.keys(channels).length));$('sync').textContent=data.busy?'同步中…':'立即同步'
 $('msg').textContent=[!data.ready?'Google 授权尚未配置。配置完成后，请分别绑定两个频道。':'',data.retryAt?'暂停同步至 '+new Date(data.retryAt*1000).toLocaleString():'',location.search.includes('auth=failed')?'授权失败，请核对所选频道与授权范围。':'',...data.warnings].join(' ')
 let subs=0,complete=true
 $('accounts').innerHTML=keys.map(k=>{
  const ch=channels[k],s=ch?.stats,n=s?.subscriberCount
  if(n==null)complete=false;else subs+=Number(n)
  const info=ch?.last?'<small class="syncInfo">累计 '+num(s.viewCount)+' 播放 · '+num(s.videoCount)+' 条公开 · <span>同步 '+new Date(ch.last*1000).toLocaleString('zh-CN',{hour12:false})+'</span></small>'+
   (n==null?'<div class="pending">订阅不可见</div>':progress(k,'订阅人数',+n,1000)):ch?'等待首次同步':'<small>待授权</small>'
  return '<article><header><b class="'+cls(k)+'">@'+k+'</b><form method="post" action="/oauth"><button name="k" value="'+k+'" '+(data.ready?'':'disabled')+'>'+(ch?'重新授权':'绑定频道')+'</button></form></header>'+
  info+(ch?earnProgress(k,ch):'')+'<div class="err">'+esc(ch?.error||'')+'</div></article>'
 }).join('')
 const [views,h,net,avg,pct,rev,rpm]=totals(summary)
 let cards=[['总订阅',complete?num(subs):'—'],['净增订阅',num(net)],['区间播放',num(views)],['观看时长（小时）',num(h,1)],['平均观看',duration(avg)],['平均观看比例',pct==null?'—':num(pct,1)+'%']]
 if(rev!=null)cards.push(['收益 USD',num(rev,2)],['RPM USD',num(rpm,2)])
 $('cards').innerHTML=cards.map(([label,val],i)=>'<article><small>'+label+'</small><h2>'+(!summary.length&&i?'—':val)+'</h2></article>').join('')
 const days=[]
 for(let d=start;d<=end;d=date(d,1))days.push(d)
 const series=($('mode').selectedIndex?['合并']:keys).map(k=>({label:k,color:k==='合并'?'a':cls(k),values:days.map(d=>{
  const rows=(k==='合并'?keys:[k]).flatMap(ch=>{
   const m=!kind&&rollup[ch]?.days[d]
   return m?[[ch,'',d,'',...m,null]]:(byDay.get(d)||[]).filter(r=>r[0]===ch)
  })
  return rows.length?totals(rows):null
 })}))
 $('charts').innerHTML=['播放量','观看小时','净增订阅'].map(t=>'<div>'+t+'<canvas></canvas><small></small></div>').join('')
 document.querySelectorAll('canvas').forEach((c,i)=>plot(c,series,days,i))
 $('note').textContent='Analytics 自动同步普通观看时长，空缺表示报表尚未返回。获利进度按 Studio 获利页的核对记录显示，不受筛选影响。'
 const list=videos.filter(v=>!kind||v.type===kind).sort((a,b)=>($('sort').selectedIndex?((b.delta[1]??-Infinity)-(a.delta[1]??-Infinity)):0)||b.date.localeCompare(a.date))
 $('count').textContent='视频明细 · '+list.length
 $('empty').textContent=list.length?'':Object.keys(channels).length?'当前筛选下没有视频':'频道授权并同步后，这里会显示视频数据。'
 $('rows').innerHTML=list.map(v=>{
  const rows=byVideo.get(v.id)||[],m=period(v.k)?.videos[v.id]
  const [views,h,net,avg,pct,r,rpm]=totals(m?[[v.k,v.id,end,v.type,...m,totals(rows)[5]]]:rows)
  const label=v.issue||v.title.slice(0,21)+(v.title.length>21?'…':'')
  const first='<a rel="noopener noreferrer" target="_blank" title="'+esc(v.title)+'" href="https://www.youtube.com/watch?v='+encodeURIComponent(v.id)+'">'+esc(v.date.slice(0,10))+' · '+esc(label)+' ↗</a>'+(v.issue?'':'<br><small>'+esc(v.id)+'</small>')
  const fields=[first,'<b class="'+cls(v.k)+'">'+(v.k===names[0]?'Boom':'Plainly')+'</b>',(v.type==='SHORTS'?'Shorts':v.type?'长片':'待判')+' · '+esc(v.duration.replace(/^PT/,'')),({public:'公开',private:'私密',unlisted:'不公开'})[v.state]||esc(v.state),num(v.views),...v.delta.map(x=>num(x)),...(m||rows.length?[num(views),num(h,2),duration(avg),pct==null?'—':num(pct,1)+'%',num(net)]:Array(5).fill('—')),num(v.likes)+' / '+num(v.comments),esc(v.backup),v.period?num(v.imp)+' / '+num(v.ctr,2)+'% · '+esc(v.period):'—',num(r,2)+' / '+num(rpm,2)]
  return '<tr>'+fields.map(f=>'<td>'+f+'</td>').join('')+'</tr>'
 }).join('')
}
async function load(){
 clearTimeout(timer)
 try{
  const res=await fetch('/api/data')
  if(res.status===401)return location.replace('/login')
  data=await res.json();render()
 }catch{$('msg').textContent='加载失败，请重试'}
 timer=setTimeout(load,data?.busy?4000:180000)
}
for(const id of ['range','kind','channel','mode','sort'])$(id).onchange=render
$('accounts').onclick=event=>{
 const k=event.target.dataset.earn
 if(!k)return
 const ch=data.channels[k],fields=$('earnForm').elements
 $('earnChannel').textContent='@'+k
 $('earnLink').href=studioUrl(ch)
 fields.k.value=k
 fields.channelId.value=ch.id
 fields.asOf.max=data.today
 fields.asOf.min=ch.earn?.asOf||''
 fields.asOf.value=ch.earn?.asOf||''
 fields.hours.value=ch.earn?.hours??''
 $('earnError').textContent=''
 $('earnDialog').showModal()
}
$('earnCancel').onclick=()=>$('earnDialog').close()
$('earnForm').onsubmit=async event=>{
 event.preventDefault()
 const body=new URLSearchParams(new FormData(event.currentTarget))
 $('earnSave').disabled=true
 try{
  const res=await fetch('/api/earn',{method:'POST',body})
  if(res.status===401)return location.replace('/login')
  if(res.status===409){$('earnError').textContent='频道或截止日期与最新记录不符，请刷新后核对。';return}
  if(!res.ok)throw Error()
  $('earnDialog').close()
  await load()
 }catch{$('earnError').textContent='保存失败，请核对日期和整小时数后重试。'}
 finally{$('earnSave').disabled=false}
}
$('sync').onclick=async()=>{
 $('sync').disabled=true
 try{
  const res=await fetch('/api/sync',{method:'POST'})
  if(res.status===401)return location.replace('/login')
  if(!res.ok)throw Error()
  await load()
 }catch{$('msg').textContent='同步请求未成功，请重试';$('sync').disabled=false}
}
$('upload').onclick=async()=>{
 try{
  const res=await fetch('/api/csv?period='+$('from').value+'/'+$('to').value,{method:'POST',body:await $('file').files[0].text()})
  if(res.status===401)return location.replace('/login')
  if(!res.ok)throw Error()
  $('result').textContent='已更新 '+(await res.json()).count+' 条';load()
 }catch{$('result').textContent='请检查日期、CSV 表头及视频 ID'}
}
window.onresize=render
load()
