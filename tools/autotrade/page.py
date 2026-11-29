"""
page.py - builds autotrade.html: the locked page where Salman types the 10 stocks for the month.

The page saves the list as lists/current.json (and lists/history/YYYY-MM.json) in the PRIVATE bot repo
(default usmangemini6-spec/AUTOTrade) through the GitHub API. The bot (AutoTrade, self-hosted runner)
reads that file, buys each stock at market (8% of the portfolio), places the stop and target, and sells
everything on the last US trading day of the month.

Safety: the page itself holds no data. Saving needs a fine-grained GitHub key that only Salman has
(this repo's public visitors cannot write anything). The key is kept only on the device, encrypted
with a password of his choosing (same AES-GCM / PBKDF2 scheme as portfolio.html).

Run:  python tools/autotrade/page.py      -> writes autotrade.html in the site root
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", ".."))
for p in (os.path.join(HERE, "..", "cycles"), os.path.join(HERE, "..", "..", "..", "..")):
    p = os.path.normpath(p)
    if os.path.exists(os.path.join(p, "site_layout.py")) and p not in sys.path:
        sys.path.append(p)

PAGE_FILE = "autotrade.html"
DEFAULT_BOT_REPO = "usmangemini6-spec/AUTOTrade"

CSS = r"""body{margin:0;padding:14px;background:#faf6ef;color:#0f172a;font-family:'Inter','Segoe UI',system-ui,sans-serif}
.wrap{max-width:1100px;margin:0 auto}
.card{background:#fff;border:1px solid #e7dcc8;border-radius:12px;padding:14px 18px;margin-bottom:14px}
.lock{max-width:440px;margin:40px auto;text-align:center}
.lock h2{margin:0 0 6px;color:#1f5f2a} .lock p{color:#64748b;margin:0 0 14px}
input,select{box-sizing:border-box;padding:8px 10px;border:1px solid #e7dcc8;border-radius:8px;font-size:1rem;background:#fff}
.lock input{width:100%;margin-bottom:10px}
.btn{cursor:pointer;border:1px solid #e7dcc8;background:#f6ecdc;border-radius:8px;padding:8px 14px;font-weight:600;font-size:.95rem}
.btn.g{background:#1f5f2a;color:#fff;border-color:#1f5f2a} .btn:disabled{opacity:.5;cursor:default}
.err{color:#b91c1c;min-height:1.2em;margin:6px 0} .ok{color:#15803d}
h2.sec{margin:0 0 10px;font-size:1.05rem;color:#1f5f2a}
table{border-collapse:collapse;width:100%;font-size:.92rem} th,td{border:1px solid #e7dcc8;padding:6px 8px;text-align:left}
th{background:#f6ecdc} td input{width:100%}
td.n{width:34px;text-align:center;color:#64748b} td.x{width:40px;text-align:center}
.row{display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin:10px 0}
.muted{color:#64748b;font-size:.88rem} .rules li{margin:4px 0}
.msg{padding:10px 12px;border-radius:8px;margin:10px 0} .msg.ok{background:#f0fdf4;border:1px solid #bbf7d0}
.msg.bad{background:#fef2f2;border:1px solid #fecaca;color:#991b1b}
.modal{position:fixed;inset:0;background:rgba(0,0,0,.35);display:flex;align-items:center;justify-content:center;z-index:2000}
.modal .box{background:#fff;border-radius:12px;padding:18px 20px;max-width:520px;width:92%}
.modal input{width:100%;margin:6px 0}
"""

JS = r"""
(function(){
const $=s=>document.querySelector(s);
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const b64=s=>Uint8Array.from(atob(s),c=>c.charCodeAt(0));
const tob64=u=>btoa(String.fromCharCode(...new Uint8Array(u)));
const utf8b64=s=>btoa(unescape(encodeURIComponent(s)));
const KEY='salgo_at_gh', REPOKEY='salgo_at_repo';
let TOKEN=null, REPO=localStorage.getItem(REPOKEY)||'__DEFAULT_REPO__', CUR=null;
const TICK=/^[A-Z][A-Z0-9.\-]{0,9}$/;

async function kdf(pw,salt){const base=await crypto.subtle.importKey('raw',new TextEncoder().encode(pw),'PBKDF2',false,['deriveKey']);
  return crypto.subtle.deriveKey({name:'PBKDF2',salt,iterations:310000,hash:'SHA-256'},base,{name:'AES-GCM',length:256},false,['encrypt','decrypt']);}
async function encrypt(obj,pw){const s=crypto.getRandomValues(new Uint8Array(16)),n=crypto.getRandomValues(new Uint8Array(12));
  const c=await crypto.subtle.encrypt({name:'AES-GCM',iv:n},await kdf(pw,s),new TextEncoder().encode(JSON.stringify(obj)));
  return [tob64(s),tob64(n),tob64(c)].join('.');}
async function decrypt(blob,pw){const [s,n,c]=blob.split('.');
  const pt=await crypto.subtle.decrypt({name:'AES-GCM',iv:b64(n)},await kdf(pw,b64(s)),b64(c));
  return JSON.parse(new TextDecoder().decode(pt));}

const gh=(path,opt={})=>fetch('https://api.github.com/repos/'+REPO+path,{...opt,cache:'no-store',headers:{'Authorization':'Bearer '+TOKEN,
  'Accept':'application/vnd.github+json','X-GitHub-Api-Version':'2022-11-28',...(opt.headers||{})}});

async function getFile(path){const r=await gh('/contents/'+path+'?ref=main&n='+Date.now());
  if(r.status===404) return null; if(!r.ok) throw new Error('GitHub answered '+r.status+' reading '+path);
  const j=await r.json(); return {sha:j.sha,text:decodeURIComponent(escape(atob(j.content.replace(/\n/g,''))))};}
async function putFile(path,text,msg){const old=await getFile(path);
  const r=await gh('/contents/'+path,{method:'PUT',body:JSON.stringify({message:msg,content:utf8b64(text),branch:'main',...(old?{sha:old.sha}:{})})});
  if(!r.ok){const t=await r.text();throw new Error(r.status===401?'GitHub key not valid or expired. Disconnect and connect again.':
    r.status===403||r.status===404?'GitHub key cannot write to '+REPO+' (needs Contents: Read and write on that repository).':'GitHub answered '+r.status+': '+t.slice(0,200));}}

// ---------- lock screen
function lockScreen(){
  const has=!!localStorage.getItem(KEY);
  $('#app').style.display='none'; $('#lock').style.display='block';
  $('#lock').innerHTML=has?`<h2>Private page</h2><p>Type your AutoTrade password to open it.</p>
    <form id="lf"><input id="pw" type="password" autocomplete="current-password" placeholder="Password"><div class="err" id="err"></div>
    <button class="btn g">Open</button></form><p class="muted" style="margin-top:14px"><a href="#" id="forget">Forget this device</a></p>`
   :`<h2>Connect this device</h2><p>Needed once per device (phone, PC). Nothing is sent anywhere except GitHub.</p>
    <ol style="text-align:left" class="muted"><li>Open <a href="https://github.com/settings/personal-access-tokens/new" target="_blank" rel="noopener">GitHub &gt; New fine-grained token</a>.</li>
    <li>Name: <b>SAlgo AutoTrade</b>. Expiration: up to 1 year.</li>
    <li>Repository access: <b>Only select repositories</b> &gt; your private bot repo (<b>${esc(REPO)}</b>).</li>
    <li>Permissions &gt; Repository: <b>Contents: Read and write</b>. Nothing else.</li>
    <li>Generate, copy the key and paste it below.</li></ol>
    <form id="cf"><input id="repo" value="${esc(REPO)}" placeholder="owner/repo">
    <input id="tok" type="password" placeholder="github_pat_..." autocomplete="off">
    <input id="np" type="password" placeholder="Choose a password for this page" autocomplete="new-password">
    <input id="np2" type="password" placeholder="Same password again" autocomplete="new-password">
    <div class="err" id="err"></div><button class="btn g">Connect</button></form>`;
  if(has){
    $('#lf').onsubmit=async e=>{e.preventDefault();$('#err').textContent='Opening...';
      try{TOKEN=(await decrypt(localStorage.getItem(KEY),$('#pw').value)).token;await openApp();}
      catch(x){TOKEN=null;$('#err').textContent='Wrong password.';}};
    $('#forget').onclick=e=>{e.preventDefault();if(confirm('Remove the saved GitHub key from this device?')){localStorage.removeItem(KEY);lockScreen();}};
  }else{
    $('#cf').onsubmit=async e=>{e.preventDefault();const er=$('#err');
      const repo=$('#repo').value.trim(),k=$('#tok').value.trim(),p1=$('#np').value,p2=$('#np2').value;
      if(!/^[\w.-]+\/[\w.-]+$/.test(repo)){er.textContent='Repository must look like owner/name.';return;}
      if(!k){er.textContent='Paste the GitHub key.';return;}
      if(p1.length<8){er.textContent='Password needs at least 8 characters.';return;}
      if(p1!==p2){er.textContent='The two passwords are different.';return;}
      er.textContent='Checking the key...'; REPO=repo; TOKEN=k;
      try{const r=await gh('');
        if(!r.ok){TOKEN=null;er.textContent=r.status===401?'Key not valid.':'This key cannot see '+repo+' ('+r.status+').';return;}
        const j=await r.json(); if(!j.private){TOKEN=null;er.textContent=repo+' is PUBLIC. Make it private first: the bot repo must not be public.';return;}
        if(!(j.permissions&&j.permissions.push)){TOKEN=null;er.textContent='Key can read but not write. Give it Contents: Read and write.';return;}
        localStorage.setItem(REPOKEY,repo); localStorage.setItem(KEY,await encrypt({token:k},p1)); await openApp();
      }catch(x){TOKEN=null;er.textContent='Could not reach GitHub: '+x.message;}};
  }
}

// ---------- the form
function months(){const d=new Date(),out=[];for(let i=0;i<3;i++){const x=new Date(d.getFullYear(),d.getMonth()+i,1);
  out.push(x.getFullYear()+'-'+String(x.getMonth()+1).padStart(2,'0'));}return out;}
function rowHtml(i,s={}){return `<tr><td class="n">${i+1}</td>
  <td><input class="tk" value="${esc(s.ticker||'')}" placeholder="e.g. ASML" maxlength="10" autocapitalize="characters"></td>
  <td><input class="tg" value="${esc(s.target??'')}" placeholder="optional" inputmode="decimal"></td>
  <td><input class="sp" value="${esc(s.stop_pct??'')}" placeholder="10" inputmode="decimal"></td>
  <td class="x"><button class="btn rm" type="button" title="Remove">&times;</button></td></tr>`;}
function setRows(list){const tb=$('#rows');tb.innerHTML=list.map((s,i)=>rowHtml(i,s)).join('');
  tb.querySelectorAll('.rm').forEach((b,i)=>b.onclick=()=>{const l=readRows(true);l.splice(i,1);setRows(l.length?l:[{}]);});}
function readRows(raw){return [...document.querySelectorAll('#rows tr')].map(tr=>({ticker:tr.querySelector('.tk').value.trim().toUpperCase(),
  target:tr.querySelector('.tg').value.trim().replace(/[$,]/g,''),stop_pct:tr.querySelector('.sp').value.trim().replace('%','')}))
  .filter(r=>raw||r.ticker||r.target||r.stop_pct);}
function validate(){const rows=readRows(false),errs=[],seen=new Set(),out=[];
  if(!rows.length) errs.push('Type at least one stock.');
  if(rows.length>20) errs.push('At most 20 stocks.');
  rows.forEach((r,i)=>{const n='Row '+(i+1)+': ';
    if(!TICK.test(r.ticker)) errs.push(n+'ticker "'+r.ticker+'" is not valid.');
    else if(seen.has(r.ticker)) errs.push(n+r.ticker+' is listed twice.'); seen.add(r.ticker);
    const o={ticker:r.ticker};
    if(r.target!==''){const v=parseFloat(r.target);if(!(v>0))errs.push(n+'target must be a number above 0.');else o.target=v;}
    if(r.stop_pct!==''){const v=parseFloat(r.stop_pct);if(!(v>=1&&v<=50))errs.push(n+'stop % must be between 1 and 50.');else o.stop_pct=v;}
    out.push(o);});
  return {errs,stocks:out};}

async function fromStrategy1(){try{const r=await fetch('strategy1.html?n='+Date.now(),{cache:'no-store'});const t=await r.text();
  const doc=new DOMParser().parseFromString(t,'text/html');const hd=[...doc.querySelectorAll('thead th')].map(x=>x.textContent.trim().toLowerCase());
  const iT=hd.indexOf('target price'),iP=hd.indexOf('price target');
  const list=[...doc.querySelectorAll('tbody tr')].map(tr=>{const td=tr.querySelectorAll(':scope>td');
    const m=(td[0]?.textContent||'').trim().match(/^([A-Z0-9.\-]+)\s+-/); if(!m) return null;
    let tg=parseFloat(td[iT]?.textContent)||0; if(!(tg>0)) tg=parseFloat(td[iP]?.textContent)||0;
    return {ticker:m[1],target:tg>0?Math.round(tg*100)/100:''};}).filter(Boolean);
  if(!list.length) throw new Error('no stocks found'); setRows(list);
  msg('ok','Copied '+list.length+' stocks from Strategy 1 (target = your Target Price, else the analyst Price Target). Check and change anything before saving.');
}catch(e){msg('bad','Could not read Strategy 1: '+e.message);}}

function msg(cls,t){$('#msg').className='msg '+cls;$('#msg').textContent=t;$('#msg').style.display='block';}

function showCurrent(){const el=$('#current');
  if(!CUR){el.innerHTML='<p class="muted">No list saved yet.</p>';return;}
  el.innerHTML=`<p>Month <b>${esc(CUR.month)}</b> &middot; saved ${esc((CUR.submitted_utc||'').replace('T',' ').replace('Z',' UTC'))}</p>
   <table><tr><th>#</th><th>Stock</th><th>Target</th><th>Stop</th></tr>${(CUR.stocks||[]).map((s,i)=>`<tr><td class="n">${i+1}</td><td>${esc(s.ticker)}</td>
   <td>${s.target?'$'+esc(s.target):'<span class="muted">none (stop or month end)</span>'}</td><td>${esc(s.stop_pct??10)}% below buy</td></tr>`).join('')}</table>`;}

async function openApp(){
  $('#lock').style.display='none'; $('#app').style.display='block';
  $('#repoName').textContent=REPO;
  const ms=months(); $('#month').innerHTML=ms.map(m=>`<option>${m}</option>`).join('');
  const today=new Date(); if(today.getDate()>=20) $('#month').value=ms[1];
  try{const f=await getFile('lists/current.json'); CUR=f?JSON.parse(f.text):null;}catch(e){CUR=null;msg('bad',e.message);}
  showCurrent();
  if(CUR&&ms.includes(CUR.month)){ $('#month').value=CUR.month; setRows(CUR.stocks.length?CUR.stocks:[{}]); }
  else setRows(Array.from({length:10},()=>({})));
}

async function save(){
  const {errs,stocks}=validate(); if(errs.length){msg('bad',errs.join(' '));return;}
  const month=$('#month').value;
  if(stocks.length!==10&&!confirm('You entered '+stocks.length+' stocks (usually 10). Save anyway?')) return;
  const lines=stocks.map(s=>s.ticker+(s.target?' target $'+s.target:'')+(s.stop_pct?' stop '+s.stop_pct+'%':'')).join('\n');
  if(!confirm('Save this list for '+month+'?\n\n'+lines+'\n\nThe bot will BUY each one at market price (8% of the portfolio each) once '+month+' trading starts, and sell everything on the last trading day of '+month+'.')) return;
  const body=JSON.stringify({month,submitted_utc:new Date().toISOString().replace(/\.\d+Z$/,'Z'),source:'autotrade.html',stocks},null,2)+'\n';
  $('#save').disabled=true; msg('ok','Saving to GitHub...');
  try{
    await putFile('lists/current.json',body,'Monthly list '+month+' ('+stocks.length+' stocks)');
    await putFile('lists/history/'+month+'.json',body,'History: list '+month);
    CUR=JSON.parse(body); showCurrent();
    msg('ok','Saved. The bot reads it at its next run: within about 30 minutes while the US market is open (15 minutes after the open at the earliest). You will get an email for every buy.');
  }catch(e){msg('bad','Not saved: '+e.message);}
  finally{$('#save').disabled=false;}
}

$('#add').onclick=()=>{const l=readRows(true);if(l.length>=20)return;l.push({});setRows(l);};
$('#s1').onclick=fromStrategy1; $('#save').onclick=save;
$('#lockbtn').onclick=()=>{TOKEN=null;lockScreen();};
lockScreen();
})();
"""

BODY = r"""
<div class="wrap">
<div class="card lock" id="lock"></div>
<div id="app" style="display:none">
  <div class="card">
    <div class="row" style="justify-content:space-between;margin:0"><h2 class="sec" style="margin:0">Stocks for the month</h2>
      <span class="muted">Bot repo: <b id="repoName"></b> &middot; <a href="#" id="lockbtn">Lock</a></span></div>
    <div class="row"><label>Month <select id="month"></select></label>
      <button class="btn" id="s1" type="button">Copy from Strategy 1</button>
      <button class="btn" id="add" type="button">+ Add row</button></div>
    <table><thead><tr><th>#</th><th>Ticker</th><th>Target price ($, optional)</th><th>Stop loss % below buy (empty = 10)</th><th></th></tr></thead>
      <tbody id="rows"></tbody></table>
    <div id="msg" class="msg" style="display:none"></div>
    <div class="row"><button class="btn g" id="save" type="button">Save list for the bot</button></div>
  </div>
  <div class="card"><h2 class="sec">List the bot has now</h2><div id="current"></div></div>
  <div class="card"><h2 class="sec">What the bot does with it</h2><ul class="rules">
    <li>From the first US trading day of the chosen month (15 minutes after the open), it buys every stock at <b>market price</b>, <b>8% of the portfolio</b> each. Fractional shares when a whole share does not fit.</li>
    <li>Right after each buy it places a <b>stop loss</b> (your % or 10% below the buy price) and, if you typed one, a <b>target</b> sell. When one fills, the other is cancelled.</li>
    <li>On the <b>last US trading day of the month</b> it sells everything still held, at market.</li>
    <li>A list saved for next month waits until that month. A stock already held is not bought again. Every action is emailed to you.</li>
    <li>Saving a new list in the middle of the month buys only the stocks not already held.</li>
  </ul><p class="muted">This page keeps nothing on the website. The list is saved in your private bot repository on GitHub, using the GitHub key stored (encrypted) on this device only.</p></div>
</div>
</div>
"""


def page_html(bot_repo=DEFAULT_BOT_REPO):
    try:
        from site_layout import site_header_css, site_header_html
        hcss, hhtml = site_header_css(), site_header_html(PAGE_FILE, "AutoTrade", "Private - monthly list for the trading bot")
    except Exception:
        hcss, hhtml = "", '<h1 style="color:#1f5f2a">AutoTrade</h1>'
    js = JS.replace("__DEFAULT_REPO__", bot_repo)
    return ("<!DOCTYPE html>\n<html lang=\"en\">\n<head>\n<meta charset=\"UTF-8\">\n"
            "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">\n"
            "<meta name=\"robots\" content=\"noindex,nofollow\">\n"
            "<title>SAlgo - AutoTrade</title>\n"
            f"<style>{hcss}\n{CSS}</style>\n</head>\n<body>\n{hhtml}\n{BODY}\n<script>{js}</script>\n</body>\n</html>\n")


if __name__ == "__main__":
    out = os.path.join(ROOT, PAGE_FILE)
    with open(out, "w", encoding="utf-8") as f:
        f.write(page_html())
    print("wrote", out)
