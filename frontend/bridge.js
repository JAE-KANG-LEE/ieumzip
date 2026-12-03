"use strict";
function startBridge(){
  const form=$("bridgeForm"), result=$("bridgeResult");
  const day=offset=>{
    const date=new Date(cfg.today+"T12:00:00Z");
    date.setUTCDate(date.getUTCDate()+offset);
    return date.toISOString().slice(0,10);
  };
  const fields=[
    ["liquid","현재 사용 가능한 현금",700],["keep","유지할 비상금",300],
    ["old","돌려받을 기존 보증금",4500],["cost","잔금일 이사 비용",150],
    ["total","희망 보증금",4500],["percent","계약금 비율 (%)",10],
    ["sign","계약금 지급일",day(10)],["close","잔금 지급일",day(40)],
    ["refund","기존 보증금 반환 예정일",day(45)]
  ];
  for(const [name,title,value] of fields){
    const label=document.createElement("label"), input=document.createElement("input");
    label.textContent=title;input.name=name;input.required=true;input.value=value;
    input.type=typeof value==="number"?"number":"date";
    input.min=input.type==="date"?cfg.today:name==="percent"||name==="total"?"1":"0";
    if(input.type==="number")input.max=name==="percent"?100:10000000;
    label.append(input);$("bridgeFields").append(label);
  }
  form.oninput=()=>{result.replaceChildren();form.elements.close.setCustomValidity("");};
  form.onsubmit=e=>{
    e.preventDefault();
    const v=Object.fromEntries(new FormData(form));
    if(v.close<v.sign){form.elements.close.setCustomValidity("잔금일은 계약일 이후 또는 같은 날이어야 합니다.");form.reportValidity();return;}
    const cashAt=date=>Number(v.liquid)-Number(v.keep)+(v.refund<=date?Number(v.old):0);
    const down=Number(v.total)*Number(v.percent)/100;
    const sign=cashAt(v.sign)-down, close=cashAt(v.close)-Number(v.total)-Number(v.cost);
    const limit=Math.max(0,Math.floor(Math.min(cashAt(v.sign)*100/Number(v.percent),cashAt(v.close)-Number(v.cost))));
    const fmt=n=>Math.abs(n).toLocaleString("ko-KR",{maximumFractionDigits:2})+"만원";
    const balance=n=>fmt(n)+(n<0?" 부족":" 여유");
    result.replaceChildren();
    const line=(tag,t)=>{const el=document.createElement(tag);el.textContent=t;result.append(el);};
    line("h3",sign>=0&&close>=0?"입력한 일정으로 지급 가능":"지급 일정 조정 필요");
    line("p",v.sign+" 계약금 "+fmt(down)+" 지급 기준 · "+balance(sign));
    line("p",v.close+" 잔금 "+fmt(v.total-down)+" 및 이사 비용 지급 기준 · "+balance(close));
    if(v.refund>v.close && Number(v.old)>0){
      const after=cashAt(v.refund)-Number(v.total)-Number(v.cost);
      line("p","잔금일을 반환 예정일("+v.refund+")로 협의한다면 잔금 시점에 "+balance(after)+"가 생깁니다."+(sign<0?" 계약금 부족은 별도로 해결해야 합니다.":""));
    }
    line("strong","현재 일정에서 가능한 최대 보증금 "+fmt(limit));
    if(limit>0&&cfg.scope!=="savings"){
      const btn=document.createElement("button");btn.className="secondary";btn.textContent="이 한도로 전월세 후보 찾기";
      btn.onclick=async()=>{await showPage("planner");switchDomain("housing");fill({...conditions(),budget:limit*10000});window.scrollTo(0,0);};
      result.append(document.createElement("br"),btn);
    }
  };
}
