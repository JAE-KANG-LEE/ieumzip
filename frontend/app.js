"use strict";
const $ = id => document.getElementById(id);
const esc = value => String(value ?? "").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const won = value => Number(value).toLocaleString("ko-KR")+"원";
const apiBase=location.port==="5500" ? "http://127.0.0.1:8000" : "";
let cfg, domain="savings", page="home", editing=null, last={}, drafts={}, busy=false, version=0, toastTimer;
const session=()=>{const k="ieum-session-"+cfg.scope+"-"+cfg.mode;let s=sessionStorage.getItem(k);if(!s){s=crypto.randomUUID();sessionStorage.setItem(k,s)}return s};
async function api(url,method="GET",body){
  const r=await fetch(apiBase+"/api/"+url,{method,headers:{"Content-Type":"application/json"},body:body?JSON.stringify(body):undefined});
  if(!r.ok){let msg;try{msg=(await r.json()).detail}catch{}throw Error(typeof msg==="string"?msg:"요청을 처리할 수 없습니다.")}
  return r.json();
}
function toast(msg){$("status").textContent=msg;clearTimeout(toastTimer);toastTimer=setTimeout(()=>$("status").textContent="",6000)}
function safe(fn){return async(...args)=>{try{await fn(...args)}catch(e){toast(e.message||"연결 오류")}}}
const types={capital:["현재 목돈","만원"],monthly:["월 저축액","만원"],target:["목표 보증금","만원"],move_date:["이사 예정일","date"],budget:["보증금 상한","만원"],rent:["월세 상한","만원"],area:["최소 전용면적","㎡"],region:["희망 지역","region"],alternate:["대안 지역","region"],station_m:["역까지 최대 직선거리","m"],query_month:["거래 기준월","month"],branch:["지점 위치 조회","branch"]};
const keys={savings:["capital","monthly","target","move_date","branch","region"],housing:["region","alternate","budget","rent","area","station_m","query_month"]};
function field(k,v){
  const [label,unit]=types[k]; let input;
  if(unit==="region" || unit==="branch"){
    const opts=unit==="region"?cfg.regions:["조회","생략"];
    input='<select id="f-'+k+'"><option value="">선택</option>'+opts.map(o=>'<option '+(o===v?'selected':'')+'>'+esc(o)+'</option>').join("")+'</select>';
  }else{
    const type=["date","month"].includes(unit)?unit:"number";
    input='<input id="f-'+k+'" type="'+type+'" '+(type==="number"?'min="0" step="any"':'')+' value="'+esc(v??"")+'">';
  }
  return '<label>'+label+(["만원","㎡","m"].includes(unit)?' <small>('+unit+')</small>':'')+input+'</label>';
}
function conditions(){
  const c={};
  for(const k of keys[domain]){
    const v=$("f-"+k).value;if(v==="")continue;
    const unit=types[k][1];
    c[k]=unit==="만원"?Math.round(Number(v)*10000):["㎡","m"].includes(unit)?Number(v):unit==="branch"?v==="조회":unit==="month"?v.replace("-",""):v;
  }
  return c;
}
function fill(c={}){
  $("fields").innerHTML=keys[domain].map(k=>{
    let v=c[k];const unit=types[k][1];
    if(v!=null){if(unit==="만원")v=v/10000;if(unit==="branch")v=v?"조회":"생략";if(unit==="month")v=v.slice(0,4)+"-"+v.slice(4)}
    return field(k,v)
  }).join("");preview();
}
function preview(){
  const c=conditions();let values=[], metric="—",sub="",legend="";
  if(domain==="savings"){
    let months=0;
    if(c.move_date){let a=new Date(cfg.today+"T12:00"),b=new Date(c.move_date+"T12:00");months=(b.getFullYear()-a.getFullYear())*12+b.getMonth()-a.getMonth();let check=new Date(a.getFullYear(),a.getMonth()+months+1,0,12);check.setDate(Math.min(a.getDate(),check.getDate()));months=Math.max(0,months-Number(check>b))}
    if(c.capital!=null&&c.monthly!=null&&c.move_date){
      values=Array(Math.min(months+1,12)).fill(0);
      values=values.map((_,i)=>(c.capital+Math.round(months*i/Math.max(1,values.length-1))*c.monthly));
      metric=won(c.capital+c.monthly*months);sub=months+"개월 납입 · 이자 반영 전";legend="현재 목돈 → 이사 예정일의 누적 원금";
    }else sub="목돈과 납입 기간을 입력하세요.";
  }else{
    metric=c.budget==null?"—":won(c.budget);sub=c.rent==null?"월세 상한을 입력하세요.":"월세 "+won(c.rent)+" 이하";legend=c.region||"희망 지역을 선택하세요.";
  }
  $("metric").textContent=metric;$("metricSub").textContent=sub;$("legend").textContent=legend;
  $("chart").hidden=!values.length;$("chart").innerHTML=values.map(v=>'<i style="height:'+Math.max(1,Math.round(100*v/Math.max(1,...values)))+'%"></i>').join("");
}
function switchDomain(next){
  if(busy)return;
  if($("fields").children.length)drafts[domain]=conditions();
  domain=next;document.querySelectorAll("[data-domain]").forEach(b=>{b.classList.toggle("on",b.dataset.domain===domain);b.hidden=cfg.scope!=="both"&&b.dataset.domain!==cfg.scope});
  const s=domain==="savings";
  $("formTitle").textContent=s?"저축 조건":"답사 조건";$("summaryLabel").textContent=s?"이사일 예상 원금":"답사 예산";
  $("sourceTitle").textContent=s?"계산 기준":"조회 기준";
  $("sourceNote").textContent=s?"이사 전에 만기가 오는 단리 상품의 기본금리를 사용합니다. 우대금리와 세금은 예상액에서 제외합니다.":"입력한 지역 아파트의 과거 계약과 건축물대장을 확인합니다. 기준월을 비우면 최근 완료된 달부터 조회합니다.";
  $("prompt").value="";fill(drafts[domain]);renderResult();
}
const labels={enter:"단계 시작",exit:"단계 종료",decision:"판단 근거",tool_request:"도구 호출",tool_response:"도구 응답",cache:"결과 재사용",replan:"재계획",judgment:"조건 판정",error:"오류"};
function trace(events){
  return (events||[]).map(e=>'<details><summary>'+esc(e.seq)+'. '+esc(labels[e.event]||e.event)+' · '+esc(e.name)+'</summary><pre>'+esc(JSON.stringify(e.detail,null,2))+'</pre></details>').join("");
}
function renderResult(){
  const x=last[domain],out=$("output");out.hidden=!x;if(!x)return;
  const r=x.result, s=domain==="savings";let rows="";
  if(r){
    rows=r.picks.map(p=>'<div class="listing"><strong>'+esc(p.name)+'</strong><br><small>'+esc(s?
      [p.bank,p.term+"개월",p.rate+"% 기본금리","세전 이자 "+won(p.interest_won),"공시 "+p.asof,p.eligibility].join(" · "):
      ["계약 "+p.contract,p.address,"보증금 "+won(p.deposit),"월세 "+won(p.rent),p.area+"㎡",p.building.use,p.station?p.station.name+" "+p.station.distance+"m":""].filter(Boolean).join(" · "))+'</small></div>').join("");
    if(!s && r.survey){
      const a=r.survey, c=x.conditions;
      const lines=[r.region+" · "+r.month.slice(0,4)+"년 "+r.month.slice(4)+"월"+(a.district_code?" · 조회 코드 "+a.district_code:""),
        "가져온 계약 "+a.rows+"건 / 제공기관 응답 "+(a.total??"미확인")+"건 · 면적 및 필수정보 통과 "+a.area_count+"건 · 두 예산 한도 충족 "+a.budget_count+"건"];
      if(a.min_deposit!=null) lines.push("월세 한도를 유지할 때 표본의 최저 보증금 "+won(a.min_deposit)+(a.min_deposit>c.budget?" · 현재보다 "+won(a.min_deposit-c.budget)+" 더 필요":""));
      if(a.min_rent!=null) lines.push("보증금 한도를 유지할 때 표본의 최저 월세 "+won(a.min_rent)+(a.min_rent>c.rent?" · 현재보다 매월 "+won(a.min_rent-c.rent)+" 더 필요":""));
      rows='<section class="note"><div><strong>지역 계약 표본 비교</strong>'+lines.map(t=>'<p>'+esc(t)+'</p>').join("")+'<small>각 최저값은 서로 다른 계약일 수 있습니다. 역 거리와 건물 상세는 아래 답사 후보에서 확인하세요.</small></div></section>'+rows;
    }
    rows+=(r.branches||[]).map(b=>'<div class="listing">방문 후보 · '+esc(b.name)+' · '+esc(b.address)+'</div>').join("");
    rows+='<details><summary>조회 범위와 제외 사유</summary>'+[...(r.scopes||[]),...(r.excluded||[])].map(t=>'<p>'+esc(t)+'</p>').join("")+'</details>';
  }
  out.innerHTML='<div class="heading"><h2>분석 결과</h2><span class="pill">'+(x.mode==="demo"?"연습 데이터":"외부 API")+'</span></div>'+(s&&r?.months!=null?'<p>원금 계산 · 목돈 '+won(x.conditions.capital)+' + 월 '+won(x.conditions.monthly)+' × '+esc(r.months)+'개월</p>':'')+'<p>'+esc(x.summary)+'</p>'+rows+
    (r?'<div class="buttons"><button id="save" class="primary">계획 저장</button>'+(s&&cfg.scope==="both"?'<button id="handoff" class="secondary">예상 원금으로 전월세 탐색 →</button>':'')+'</div>':'')+
    evidencePanel(x.events,x.mode);
  if($("save"))$("save").onclick=()=>edit(null);
  if($("handoff"))$("handoff").onclick=()=>{
    drafts.housing={...drafts.housing,budget:r.principal,region:x.conditions.region??drafts.housing?.region};
    switchDomain("housing");$("conditions").scrollIntoView({behavior:"smooth"});toast("세전 이자를 제외한 원금을 보증금 상한에 반영했습니다.");
  };
}
function example(){
  const d=new Date(cfg.today+"T12:00");const day=d.getDate();d.setDate(1);d.setMonth(d.getMonth()+6);const lastDay=new Date(d.getFullYear(),d.getMonth()+1,0).getDate();d.setDate(Math.min(day,lastDay));
  const date=[d.getFullYear(),String(d.getMonth()+1).padStart(2,"0"),String(d.getDate()).padStart(2,"0")].join("-");
  fill(domain==="savings"?{capital:10000000,monthly:500000,target:13000000,move_date:date,region:"대전 유성구",branch:true}:
    {region:"대전 유성구",alternate:"대전 중구",budget:10000000,rent:420000,area:30,station_m:800});
}
async function submit(ev){
  ev.preventDefault();if(busy)return;busy=true;$("submit").disabled=true;$("submit").textContent="조건을 확인하고 있어요…";
  const c=conditions(),prior=last[domain]?.conditions??{};
  for(const k of keys[domain])if(!(k in c)&&k in prior)c[k]=null;
  try{
    const x=await api("chat","POST",{domain,session:session(),message:$("prompt").value.trim()||"입력한 조건으로 계획을 만들어줘",conditions:c});
    last[domain]=x;fill(x.conditions);renderResult();$("output").scrollIntoView({behavior:"smooth",block:"start"});
  }finally{busy=false;$("submit").disabled=false;$("submit").innerHTML='계획 분석하기 <b>→</b>'}
}
function planNotes(x){
  const c=x.conditions,r=x.result;
  const conditionsText=Object.entries(c).map(([k,v])=>{
    const [label,unit]=types[k]||[k,""];return label+" "+(unit==="만원"?won(v):unit==="branch"?(v?"조회":"생략"):String(v));
  }).join(" · ");
  const picks=r.picks.map(v=>x.domain==="savings"
    ?[v.bank,v.name,v.term+"개월",v.rate+"%","세전 예상이자 "+won(v.interest_won)].join(" · ")
    :[v.name,v.address,"계약 "+v.contract,"보증금 "+won(v.deposit),"월세 "+won(v.rent),v.area+"㎡"].join(" · "));
  return [conditionsText,x.summary,...picks,...(r.branches||[]).map(b=>b.name+" · "+b.address),
    (x.mode==="demo"?"연습 데이터":"외부 API 조회")+" · 실행 "+x.run].join("\n");
}
function edit(p){
  editing=p;
  const x=last[domain];const date=p?.start?.slice(0,10)||x?.conditions.move_date||cfg.today;
  $("title").value=p?.title||(domain==="savings"?"이사 자금 마련":"전월세 답사")+" 계획";
  $("start").value=p?.start?.slice(0,16)||date+"T10:00";$("end").value=p?.end?.slice(0,16)||date+"T11:00";
  $("notes").value=p?.notes??planNotes(x);
  $("editor").showModal();
}
async function showPage(next){
  if(busy&&next!=="planner")return;
  page=next;const v=++version;
  for(const name of ["home","planner","saved","logs"])$(name).hidden=name!==next;
  document.querySelectorAll("[data-page]").forEach(b=>b.classList.toggle("active",b.dataset.page===next));
  if(next==="saved"){
    const allPlans=await api("plans");if(v!==version)return;
    const query=$("planSearch").value.trim().toLocaleLowerCase();
    const plans=allPlans.filter(p=>(p.title+" "+p.notes).toLocaleLowerCase().includes(query));
    if($("planSort").value==="start")plans.sort((a,b)=>a.start.localeCompare(b.start));
    if($("planSort").value==="name")plans.sort((a,b)=>a.title.localeCompare(b.title,"ko"));
    $("planList").innerHTML=plans.length?"":(allPlans.length?'<div class="card">검색 결과가 없습니다.</div>':'<div class="card">저장한 계획이 없습니다.</div>');
    for(const p of plans){
      const el=document.createElement("article");el.className="card listing";
      el.innerHTML='<div class="rowhead"><h2>'+esc(p.title)+'</h2><span class="pill">'+(p.domain==="savings"?"이사 자금":"답사")+'</span></div><p>'+esc(p.start.replace("T"," "))+' → '+esc(p.end.replace("T"," "))+'</p><details><summary>상세 내용</summary><pre>'+esc(p.notes)+'</pre></details><div class="buttons"><button class="secondary">수정</button><button class="text">삭제</button></div>';
      const [change,del]=el.querySelectorAll("button");change.onclick=()=>edit(p);del.onclick=safe(async()=>{if(confirm("이 계획을 삭제할까요?")){await api("plans/"+p.id,"DELETE");await showPage(next)}});const calendar=document.createElement("button");calendar.className="secondary";calendar.textContent="Google 캘린더 등록";
      calendar.onclick=safe(async()=>{await api("plans/"+p.id+"/calendar","POST");toast("캘린더에 등록된 계획입니다.")});el.querySelector(".buttons").append(calendar);$("planList").append(el)
    }
  }else if(next==="logs"){
    const logs=await api("logs");if(v!==version)return;
    $("logList").innerHTML=logs.length?"":'<div class="card">실행 기록이 없습니다.</div>';
    for(const l of logs){
      const el=document.createElement("article");el.className="card listing";
      el.innerHTML='<h3>세션 '+esc(l.session.slice(0,8))+'</h3><span>'+l.runs+'회 실행 · '+l.events+'개 이벤트</span><div class="buttons"><button class="secondary">상세 보기</button><button class="text">삭제</button></div><div class="history"></div>';
      const [open,del]=el.querySelectorAll("button");open.onclick=safe(async()=>el.querySelector(".history").innerHTML=trace(await api("logs/"+l.session)));
      del.onclick=safe(async()=>{if(confirm("이 세션의 실행 기록을 삭제할까요?")){await api("logs/"+l.session,"DELETE");await showPage(next)}});$("logList").append(el);
    }
  }
}
$("agenda").onclick=safe(async()=>{const data=await api("calendar");$("agendaList").textContent=data.items.join("\n")||"30일 이내 일정 없음";});
$("fields").oninput=preview;$("example").onclick=example;$("conditions").onsubmit=safe(submit);
$("editForm").onsubmit=safe(async e=>{e.preventDefault();const p={domain:editing?.domain||domain,title:$("title").value,start:$("start").value,end:$("end").value,notes:$("notes").value};
  const x=await api("plans"+(editing?"/"+editing.id:""),editing?"PUT":"POST",p);$("editor").close();await showPage("saved");
  toast(x.overlaps.length?"저장 완료 · 겹치는 일정 "+x.overlaps.map(i=>i.title).join(", "):"계획을 저장했습니다.");
});
$("closeDialog").onclick=()=>$("editor").close();
$("reset").onclick=()=>{if(busy)return;sessionStorage.removeItem("ieum-session-"+cfg.scope+"-"+cfg.mode);last={};drafts={};fill({});$("prompt").value="";renderResult();toast("새 대화를 시작합니다.")};
document.querySelectorAll("[data-domain]").forEach(b=>b.onclick=()=>switchDomain(b.dataset.domain));
document.querySelectorAll("[data-page]").forEach(b=>b.onclick=safe(()=>showPage(b.dataset.page)));
document.querySelector(".brand").onclick=safe(()=>showPage("home"));
safe(async()=>{cfg=await api("config");$("mode").textContent=cfg.mode==="demo"?"연습 모드":"실제 조회";switchDomain(cfg.scope==="housing"?"housing":"savings");initDesk();startBridge()})();
