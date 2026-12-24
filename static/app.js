const $=s=>document.querySelector(s), root=$('#root');
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>'&#'+c.charCodeAt(0)+';');
const P=n=>'KSh '+Number(n).toLocaleString('en-US');
const date=(s,o={month:'short',day:'2-digit',year:'numeric'})=>new Date(s+'T00:00').toLocaleDateString('en-US',o);
const I=n=>`<svg viewBox="0 0 24 24">${{
dash:'<path d="M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM14 14h6v6h-6z" fill="currentColor"/>',
members:'<circle cx="9" cy="8" r="3.5"/><path d="M2 20c0-4 3-6 7-6s7 2 7 6M16 5a3 3 0 010 6M18 14c3 .5 4 3 4 6"/>',
trainers:'<circle cx="10" cy="8" r="4"/><path d="M3 21c0-4 3-7 7-7s5 1 6 3M19 12v6M22 14v2"/>',
plans:'<path d="M3 8l5 4 4-7 4 7 5-4-2 11H5z"/>',programs:'<path d="M6 4H5v17h14V4h-1M9 3h6v4H9zM9 14l2 2 4-5"/>',
payments:'<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M3 10h18"/>',
equipment:'<path d="M2 12h20M6 6v12M18 6v12M3 9v6M21 9v6"/>',
classes:'<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4M8 15h.1M12 15h.1M16 15h.1"/>',
attendance:'<path d="M5 8a8 8 0 0114 0M4 16v-3a8 8 0 0116 0v2M8 20v-7a4 4 0 018 0v3a6 6 0 01-1 4M12 13v8"/>',
reports:'<path d="M5 20v-8M12 20V4M19 20V9" stroke-width="4"/>',
settings:'<circle cx="12" cy="12" r="3"/><circle cx="12" cy="12" r="7"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3M5 5l2 2M17 17l2 2M5 19l2-2M17 7l2-2"/>',
search:'<circle cx="11" cy="11" r="7"/><path d="M16 16l5 5"/>',bell:'<path d="M18 16V10a6 6 0 00-12 0v6l-2 2h16zM10 21h4"/>',
bolt:'<path d="M13 2L5 14h6l-1 8 9-13h-6z" fill="currentColor"/>',cash:'<rect x="2" y="6" width="20" height="12" rx="2"/><circle cx="12" cy="12" r="3"/><path d="M6 12h.01M18 12h.01"/>',
out:'<path d="M10 4H4v16h6M9 12h11M16 8l4 4-4 4"/>',plus:'<circle cx="12" cy="12" r="9"/><path d="M8 12h8M12 8v8"/>',
run:'<path d="M4 19h16M6 15l13-2M17 13l-3-9h4"/>',rack:'<path d="M6 3v18M18 3v18M3 8h18M4 21h4M16 21h4"/>'}[n]||''}</svg>`;
const NAV=[['dashboard','Dashboard','dash'],...'members:Members,trainers:Trainers,plans:Membership Plans,programs:Workout Plans,payments:Payments,equipment:Equipment,classes:Class Schedule,attendance:Attendance,reports:Reports,settings:Settings'.split(',').map(x=>{const[a,b]=x.split(':');return[a,b,a]})];
let me, alerts=[], months=6, state={q:'',page:1};

async function api(path,method='GET',body){
  const r=await fetch('/api/'+path,{method,headers:{'Content-Type':'application/json'},body:body&&JSON.stringify(body)});
  const d=await r.json();
  if(r.status==401&&path!='login'){login();throw new Error(d.error)}
  if(!r.ok){toast(d.error);throw new Error(d.error)}
  return d;
}
function toast(m){const t=$('#toast');t.textContent=m;t.style.display='block';clearTimeout(t.t);t.t=setTimeout(()=>t.style.display='none',3000)}
const initials=n=>esc(n.split(' ').map(w=>w[0]).slice(0,2).join(''));
const av=n=>`<span class="av">${initials(n)}</span>`;
const st=s=>`<span class="st ${s}">${s=='Expiring'?'● ':''}${s}</span>`;

function login(signup){
  me=null;
  const field=(n,l,t='text',x='')=>`<label>${l}<input name="${n}" type="${t}" required ${x}></label>`;
  root.innerHTML=`<form class="card login"><h1>FitCore</h1><p class="mut">Gym System · ${signup?'Create an account':'Admin sign in'}</p>
  ${signup?field('name','Full name'):''}${field('username','Username','text','autocomplete="username"')}${field('password','Password','password',signup?'minlength="8" autocomplete="new-password"':'autocomplete="current-password"')}${signup?field('confirm','Confirm password','password','autocomplete="new-password"'):''}
  <button class="btn">${signup?'Sign up':'Sign in'}</button><p class="mut" style="text-align:center;margin-top:14px">${signup?'Already have an account?':'No account?'} <button type="button" class="link" id="swap">${signup?'Sign in':'Sign up'}</button></p></form>`;
  $('#swap').onclick=()=>login(!signup);
  root.firstChild.onsubmit=async e=>{e.preventDefault();const v=Object.fromEntries(new FormData(e.target));
    if(!signup){await api('login','POST',v);return start()}
    if(v.password!=v.confirm)return toast('Passwords do not match');
    await api('signup','POST',v);login();toast('Account created. An admin must approve it before you can sign in.')};
}
async function accounts(){
  const rows=await api('users');
  if(page()!='settings')return;
  $('#accounts')?.remove();
  $('#view').insertAdjacentHTML('beforeend',`<div class="card scroll" id="accounts" style="max-width:640px;margin-top:16px"><div class="head"><h2>Accounts</h2></div><table><tr><th>Name</th><th>Username</th><th>Status</th><th></th></tr>${rows.map(u=>`<tr><td>${esc(u.name)}</td><td>${esc(u.username)}</td><td>${u.approved?'Approved':'Waiting'}</td><td style="text-align:right">${u.approved?'':`<button class="link" data-ok="${u.id}">Approve</button> &nbsp; `}${u.you?'<small>You</small>':`<button class="mut" data-rm="${u.id}">Remove</button>`}</td></tr>`).join('')}</table></div>`);
  const act=async(id,method)=>{await api('users/'+id,method,{});toast('Saved');refresh();accounts()};
  document.querySelectorAll('[data-ok]').forEach(b=>b.onclick=()=>act(b.dataset.ok,'PUT'));
  document.querySelectorAll('[data-rm]').forEach(b=>b.onclick=()=>{if(confirm('Remove this account?'))act(b.dataset.rm,'DELETE')});
}
async function start(){
  me=await api('me');
  root.innerHTML=`<aside><div class="logo"><i>${I('equipment')}</i><div><b>${esc(me.settings.gym_name)}</b><span>Gym System</span></div></div><div class="panel">ADMIN PANEL</div>
  <nav>${NAV.map(([k,l,i])=>`<a href="#${k}" data-k="${k}">${I(i)}${l}</a>`).join('')}</nav>
  <div class="peak"><div>${I('equipment')}<h2 style="font-size:16px;margin-top:6px">Peak Hours</h2><small id="peak">${esc(me.live.peak)}</small><div class="bar"><i id="capbar" style="width:${me.live.capacity}%"></i></div><small><span id="cap" style="color:var(--g)">${me.live.capacity}%</span> Capacity<br>Today</small></div><a href="#classes">View Schedule ›</a></div>
  <div class="me">${av(me.name)}<div><b>${esc(me.name)}</b><br><small class="dot" style="display:flex;flex-direction:row-reverse;justify-content:flex-end;gap:6px">Administrator</small></div><button id="out" title="Sign out">${I('out')}</button></div></aside>
  <main><header><div class="title"><h1 id="h"></h1><div class="mut" id="sub"></div></div>
  <div class="search">${I('search')}<input id="gs" placeholder="Search members, plans, equipment..." autocomplete="off"><div class="drop" id="res"></div></div>
  <div class="bell"><button id="bell" title="Notifications">${I('bell')}</button><div class="drop" id="alerts"></div></div>
  <div class="user">${av(me.name)}<div><b>${esc(me.name)}</b><br><small>Admin</small></div>⌄</div></header><div id="view"></div></main>`;
  $('#out').onclick=async()=>{await api('logout','POST',{});login()};
  $('#gs').oninput=async e=>{const v=e.target.value,r=await api('search?q='+encodeURIComponent(v));if(v!=e.target.value)return;
    $('#res').innerHTML=r.map(x=>`<a href="#${x.page}" data-q="${esc(x.label)}">${esc(x.label)} <small>· ${x.type}</small></a>`).join('')};
  $('#res').onclick=e=>{const a=e.target.closest('a');if(!a)return;e.preventDefault();state={q:a.dataset.q,page:1};$('#res').innerHTML='';$('#gs').value='';
    const h=a.getAttribute('href');if(location.hash==h)render();else{state.keep=1;location.hash=h}};
  $('#bell').onclick=()=>{const d=$('#alerts');d.innerHTML=d.innerHTML?'':(alerts.length?alerts:['No alerts']).map(a=>`<div>${esc(a)}</div>`).join('')};
  render();
}
const page=()=>location.hash.slice(1)||'dashboard';
window.onhashchange=()=>{if(!me)return;state=state.keep?{q:state.q,page:1}:{q:'',page:1};render()};
async function refresh(){
  const [a,m]=await Promise.all([api('alerts'),api('me')]);alerts=a;me=m;
  $('#bell').classList.toggle('has',a.length>0);
  $('#peak').textContent=m.live.peak;$('#cap').textContent=m.live.capacity+'%';$('#capbar').style.width=m.live.capacity+'%';
}
async function render(){
  refresh();
  const p=page(), item=NAV.find(n=>n[0]==p)||(p=='enrolments'?['programs','Enrolments']:NAV[0]);
  document.querySelectorAll('nav a').forEach(a=>a.classList.toggle('on',a.dataset.k==item[0]));
  $('#h').textContent=item[1];
  $('#sub').textContent=p=='dashboard'?`Welcome back, ${me.name}. Here's what's happening at ${me.settings.gym_name} today.`:`Manage ${item[1].toLowerCase()}`;
  if(p=='dashboard')return dashboard();
  if(p=='reports')return reports();
  if(p=='settings')return settings();
  if(me.schema[p])return list(p);
  location.hash='dashboard';
}
let shown='';
async function dashboard(auto){
  const d=await api('dashboard?months='+months), s=d.stats;
  if(page()!='dashboard')return;
  const snap=JSON.stringify(d);if(auto&&snap==shown)return;shown=snap;
  $('#peak').textContent=d.live.peak;$('#cap').textContent=d.live.capacity+'%';$('#capbar').style.width=d.live.capacity+'%';
  const stat=(i,l,v,c,n,to)=>`<div class="card stat"><i>${I(i)}</i><div>${l}<b class="${i=='cash'?'money':''}">${v}</b><span class="up ${c<0?'neg':''}">${c<0?'↓':'↑'} ${Math.abs(c)}%</span><small>${n}</small></div><a class="dots" href="#${to}">•••</a></div>`;
  const max=Math.max(...d.revenue.map(r=>r.value),1)*1.08;
  const eqi=n=>/tread/i.test(n)?'run':/squat|cable/i.test(n)?'rack':/leg/i.test(n)?'reports':'equipment';
  $('#view').innerHTML=`<div class="date">${I('classes')}${date(d.date,{weekday:'long',month:'long',day:'numeric',year:'numeric'})}</div>
  <div class="stats">${stat('members','Total Members',s.members[0].toLocaleString(),s.members[1],'vs last month','members')}${stat('bolt','Active Today',s.active[0],s.active[1],'vs yesterday','attendance')}${stat('cash','Monthly Revenue',P(s.revenue[0]),s.revenue[1],'vs last month','payments')}${stat('reports','Total Trainers',s.trainers[0],s.trainers[1],s.trainers[2]+' new this month','trainers')}</div>
  <div class="grid">
  <section class="card"><div class="head"><div><h2>Members</h2><small>Recent member activity</small></div><a class="link" href="#members">View All ›</a></div>
   <div class="scroll"><table><tr><th>Member</th><th>Plan</th><th>Expires</th><th>Status</th><th></th></tr>${d.members.map(m=>`<tr><td><div class="who">${av(m.name)}<div><b>${esc(m.name)}</b><small>ID: ${m.code} • Joined ${date(m.joined,{month:'short',year:'numeric'})}</small></div></div></td><td><span class="tag">${m.plan}</span></td><td>${date(m.expires)}</td><td>${st(m.status)}</td><td><button data-edit="${m.id}">•••</button></td></tr>`).join('')}</table></div>
   <div class="foot"><button class="btn" id="add">${I('plus')}Add New Member</button><small>Showing ${d.members.length} of ${s.members[0].toLocaleString()} members</small></div></section>
  <section class="card"><div class="head"><div><h2>Workout Plans</h2><small>Active programs overview</small></div><a class="link" href="#programs">View All ›</a></div>
   <div class="programs">${d.programs.map(p=>`<div class="prog"><span class="pic">${I('equipment')}</span><div><b>${esc(p.name)}</b><small>${p.weeks} Weeks • ${p.level}</small><div class="bar"><i style="width:${Math.min(p.progress,100)}%"></i></div><div class="row"><small>${p.members} members</small><em>${p.progress}%</em></div></div><a class="dots" href="#programs">•••</a></div>`).join('')}</div></section>
  <section class="card"><div class="head"><div><h2>Equipment Status</h2><small>Live floor equipment overview</small></div><a class="link" href="#equipment">View All ›</a></div>
   <div class="equip">${d.equipment.map(e=>`<div class="eq"><i>${I(eqi(e.name))}</i><div><b>${esc(e.name)}</b><small>${e.units} ${e.unit_label}</small><small class="dot ${e.status.split(' ')[0]}">${e.status}</small></div></div>`).join('')}</div>
   <div class="foot"><small class="dot">${d.units[0]} of ${d.units[1]} equipment available</small><small>Last checked just now</small></div></section>
  <section class="card"><div class="head"><div><h2>Revenue Overview</h2><small>Monthly collections</small></div><select id="range" style="width:auto"><option value="6">Last 6 Months</option><option value="12">Last 12 Months</option></select></div>
   <div class="rev"><div class="chart"><div style="text-align:right;margin-bottom:8px"><span style="color:var(--g)">■</span> Revenue &nbsp; <b>${P(s.revenue[0])}</b> <span style="color:var(--g)">${s.revenue[1]>0?'+':''}${s.revenue[1]}%</span></div>
   <div class="bars">${d.revenue.map(r=>`<div title="${r.label}: ${P(r.value)}"><i style="height:${r.value/max*100}%"></i></div>`).join('')}</div><div class="months">${d.revenue.map(r=>`<span><small>${r.label}</small></span>`).join('')}</div></div>
   <div class="side"><small>✓ Collected</small><b>${P(s.revenue[0])}</b><small>◷ Pending</small><b>${P(d.pending)}</b></div></div></section></div>`;
  $('#range').value=months;$('#range').onchange=e=>{months=+e.target.value;dashboard()};
  $('#add').onclick=()=>form('members');
  document.querySelectorAll('[data-edit]').forEach(b=>b.onclick=()=>form('members',d.members.find(m=>m.id==b.dataset.edit)));
}
async function list(p){
  $('#view').innerHTML=`<div class="card" style="margin-top:16px"><div class="tools"><input id="q" placeholder="Search..." value="${esc(state.q)}">${p=='programs'?'<a class="btn alt" href="#enrolments">Enrol members</a>':''}<a class="btn alt" href="/api/export/${p}">Export CSV</a><button class="btn" id="add">${I('plus')}${p=='attendance'?'Check In':'Add New'}</button></div><div id="tbl"></div></div>`;
  $('#q').oninput=e=>{state.q=e.target.value;state.page=1;table(p)};
  $('#add').onclick=()=>form(p);
  table(p);
}
async function table(p){
  const q=state.q, d=await api(`${p}?page=${state.page}&q=${encodeURIComponent(q)}`);
  if(page()!=p||q!=state.q)return;
  const cols=me.schema[p][1], pages=Math.max(1,Math.ceil(d.total/d.size));
  const cell=(r,[k,,t])=>t=='member'?`${esc(r.member_name)} <small>${esc(r.member_code)}</small>`:t=='date'?date(r[k]):k=='price'||k=='amount'?P(r[k]):esc(r[k]);
  if(state.page>pages){state.page=pages;return table(p)}
  $('#tbl').innerHTML=`<div class="scroll"><table><tr>${cols.map(c=>`<th>${c[1]}</th>`).join('')}${p=='members'?'<th>Status</th>':p=='programs'?'<th>Members</th><th>Progress</th>':''}<th></th></tr>${d.rows.map((r,i)=>`<tr>${cols.map(c=>`<td>${cell(r,c)}</td>`).join('')}${p=='members'?`<td>${st(r.status)}</td>`:p=='programs'?`<td>${r.members}</td><td>${r.progress}%</td>`:''}<td style="text-align:right;white-space:nowrap"><button class="link" data-e="${i}">Edit</button> &nbsp; <button class="mut" data-d="${r.id}">Delete</button></td></tr>`).join('')}</table></div>
  <div class="foot"><small>${d.total.toLocaleString()} records · page ${state.page} of ${pages}</small><span><button class="btn alt" id="prev" ${state.page<2?'disabled':''}>‹ Prev</button> <button class="btn alt" id="next" ${state.page>=pages?'disabled':''}>Next ›</button></span></div>`;
  $('#prev').onclick=()=>{state.page--;table(p)};$('#next').onclick=()=>{state.page++;table(p)};
  document.querySelectorAll('[data-e]').forEach(b=>b.onclick=()=>form(p,d.rows[b.dataset.e]));
  document.querySelectorAll('[data-d]').forEach(b=>b.onclick=async()=>{if(!confirm('Delete this record?'+(p=='members'?' Their payments and attendance are deleted too.':'')))return;await api(p+'/'+b.dataset.d,'DELETE');toast('Deleted');table(p);refresh()});
}
async function form(p,row){
  me=await api('me');
  const dlg=$('#dlg'), now=new Date().toTimeString().slice(0,5);
  const field=([k,l,t,o])=>{
    if(t=='auto')return'';
    const v=row?row[k]:t=='date'?me.today:k=='time'?now:'';
    if(t=='select')return`<label>${l}<select name="${k}">${o.map(x=>`<option ${x==v?'selected':''}>${x}</option>`).join('')}</select></label>`;
    if(t=='member')return`<label>${l}<input id="find" placeholder="Type name or ID to search" autocomplete="off"><select name="${k}" required>${row?`<option value="${v}">${esc(row.member_name)} (${esc(row.member_code)})</option>`:''}</select></label>`;
    return`<label>${l}<input name="${k}" type="${t}" ${t=='number'?'min="0"':''} value="${esc(v)}" ${['phone','perks'].includes(k)?'':'required'}></label>`};
  dlg.innerHTML=`<form><h2>${row?'Edit':'Add'} · ${me.schema[p][0]}</h2>${me.schema[p][1].map(field).join('')}<div class="acts"><button type="button" class="btn alt" id="x">Cancel</button><button class="btn">Save</button></div></form>`;
  $('#x').onclick=()=>dlg.close();
  const find=$('#find');
  if(find){const load=async()=>{const r=await api('members?q='+encodeURIComponent(find.value));dlg.querySelector('[name=member_id]').innerHTML=r.rows.map(m=>`<option value="${m.id}">${esc(m.name)} (${m.code})</option>`).join('')};find.oninput=load;if(!row)load()}
  dlg.querySelector('form').onsubmit=async e=>{e.preventDefault();await api(p+(row?'/'+row.id:''),row?'PUT':'POST',Object.fromEntries(new FormData(e.target)));dlg.close();toast('Saved');render()};
  dlg.showModal();
}
async function reports(){
  const d=await api('reports');
  $('#view').innerHTML=`<div class="grid" style="margin-top:16px">${Object.entries(d).map(([t,rows])=>{const max=Math.max(...rows.map(r=>r.value),1);
   return`<section class="card" style="padding:16px"><h2>${t}</h2>${rows.map(r=>`<div style="margin-top:12px"><div class="row"><small>${esc(r.label)}</small><b>${r.value.toLocaleString()}</b></div><div class="bar"><i style="width:${r.value/max*100}%"></i></div></div>`).join('')}</section>`}).join('')}</div>`;
}
function settings(){
  const s=me.settings, f=(k,l,t='text',v=s[k],x='')=>`<label>${l}<input name="${k}" type="${t}" value="${esc(v)}" ${x}></label>`;
  $('#view').innerHTML=`<form class="card" style="max-width:480px;padding:20px;margin-top:16px">${f('gym_name','Gym name')}${f('max_capacity','Maximum people (gym capacity)','number')}${f('password','New password (leave empty to keep)','password','','minlength="8" autocomplete="new-password"')}<button class="btn">Save settings</button></form>`;
  $('#view form').onsubmit=async e=>{e.preventDefault();await api('settings','PUT',Object.fromEntries(new FormData(e.target)));await start();toast('Settings saved')};
  accounts();
}
setInterval(()=>{if(me&&page()=='dashboard'&&!document.hidden&&!$('#dlg').open&&document.activeElement?.tagName!='SELECT')dashboard(true)},5000);
api('me').then(start).catch(()=>{});
// Close the notification and search lists on outside clicks and page changes.
function closeDrops(keep){for(const [id,box] of [['alerts','.bell'],['res','.search']]){const d=$('#'+id);if(d&&!keep?.closest(box))d.innerHTML=''}}
document.addEventListener('click',e=>closeDrops(e.target),true);
window.addEventListener('hashchange',()=>closeDrops());
