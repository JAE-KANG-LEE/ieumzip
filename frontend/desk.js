"use strict";
function initDesk(){
  const openPlanner = async next => {
    if (busy) return;
    await showPage("planner");
    switchDomain(next);
    window.scrollTo(0,0);
  };
  $("goSaving").hidden = cfg.scope === "housing";
  $("goHousing").hidden = cfg.scope === "savings";
  $("goSaving").onclick = () => openPlanner("savings");
  $("goHousing").onclick = () => openPlanner("housing");
  $("begin").onclick = () => openPlanner(cfg.scope === "housing" ? "housing" : "savings");
  $("planSearch").oninput=safe(()=>showPage("saved"));
  $("planSort").onchange=safe(()=>showPage("saved"));
  const key = "ieum-moving-check-v1-" + cfg.scope + "-" + cfg.mode;
  let checked = [];
  try {const stored = JSON.parse(localStorage.getItem(key)); if(Array.isArray(stored)) checked = stored;} catch {}
  const tasks = ["이사 예정일 정하기","목돈과 월 저축액 정리","비상금·이사 비용 확보","예산에 맞는 계약 사례 확인","답사 일정 저장"];
  const update = () => {
    const selected = [...$("tasks").querySelectorAll("input:checked")].map(input => input.value);
    $("doneBar").value = selected.length;
    $("doneCount").textContent = tasks.length+"개 중 "+selected.length+"개 완료";
    try {localStorage.setItem(key,JSON.stringify(selected));} catch {}
  };
  tasks.forEach(task => {
    const label = document.createElement("label");
    const input = document.createElement("input");
    input.type="checkbox"; input.value=task; input.checked=checked.includes(task);
    label.append(input, task); $("tasks").append(label);
  });
  $("tasks").onchange=update; update();
  const numberField=(id,title,value,unit,max)=>'<label>'+title+' ('+unit+')<input type="number" min="0" max="'+max+'" step="1" id="'+id+'" value="'+value+'"></label>';
  $("commonInputs").innerHTML=numberField("cash","현재 목돈",1000,"만원",10000000)+numberField("reserve","남겨둘 비상금",300,"만원",10000000)+numberField("moveCost","이사 비용",150,"만원",10000000);
  for(const [id,title,monthly,term] of [["a","계획 A",60,12],["b","계획 B",80,12]]){
    const card=document.createElement("article");
    card.innerHTML='<h3>'+title+'</h3><div class="calcGrid">'+numberField(id+"pay","월 저축액",monthly,"만원",10000000)+numberField(id+"term","저축 기간",term,"개월",600)+'</div><small>사용 가능 보증금</small><output id="'+id+'result"></output>';
    if(cfg.scope!=="savings"){
      const apply=document.createElement("button");
      apply.type="button";apply.className="secondary";apply.id=id+"apply";
      apply.textContent="이 예산으로 전월세 탐색";
      apply.onclick=async()=>{
        const budget=Number(apply.dataset.budget);
        if(!Number.isFinite(budget)||budget<=0)return;
        await openPlanner("housing");
        fill({...conditions(),budget});
        toast(title+"의 사용 가능 보증금을 적용했습니다.");
      };
      card.append(apply);
    }
    $("scenarios").append(card);
  }
  const calc=()=>{
    const read=id=>$(id).value!=="" && $(id).validity.valid ? $(id).valueAsNumber : NaN;
    const available=["a","b"].map(id=>{
      const net=read("cash")+read(id+"pay")*read(id+"term")-read("reserve")-read("moveCost");
      $(id+"result").textContent=Number.isFinite(net)?(net<0?"0만원 · 준비비 "+(-net).toLocaleString()+"만원 부족":net.toLocaleString()+"만원"):"입력값 확인";
      const apply=$(id+"apply");
      if(apply){apply.disabled=!Number.isFinite(net)||net<=0;apply.dataset.budget=String(net*10000);}
      return Math.max(0,net);
    });
    const diff=available[1]-available[0];
    $("difference").textContent=!Number.isFinite(diff)?"금액과 기간에 범위 내 정수를 입력하세요.":diff===0?"두 계획의 사용 가능 보증금이 같습니다.":"계획 "+(diff>0?"B":"A")+"의 보증금이 "+Math.abs(diff).toLocaleString()+"만원 더 많습니다.";
  };
  document.querySelector(".sim").oninput=calc;calc();
}
