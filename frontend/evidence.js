"use strict";
function evidencePanel(events,mode){
  const names={deposits:"예금 공시",installments:"적금 공시",product_detail:"상품 상세",contracts:"전월세 계약",building:"건축물대장",places:"장소 검색",reference_notes:"자료집 검색"};
  let succeeded=0, failed=0;
  const lines=[];
  for(const event of events){
    const detail=event.detail||{};
    const name=names[event.name]||event.name;
    if(event.event==="enter"){
      const stages={analyze:"요청 분석",plan:"계획 수립",execute:"자료 조회",judge:"조건 비교",respond:"응답 작성"};
      lines.push(stages[event.name]||name);
    }else if(event.event==="decision" && Array.isArray(detail.order)){
      lines.push("조회 계획 · "+detail.order.map(tool=>names[tool]||tool).join(" → "));
    }else if(event.event==="tool_response"){
      const response=detail.response||{};
      if(response.ok){
        succeeded++;
        const items=response.data?.items??response.data?.options;
        lines.push(name+" · 확인 완료"+(Array.isArray(items)?" · "+items.length+"건":""));
      }else{
        failed++;
        lines.push(name+" · 확인 실패 · "+(response.error?.message||"응답 확인 필요"));
      }
    }else if(event.event==="judgment"||event.event==="replan"){
      lines.push((event.event==="replan"?"재계획":"조건 판단")+" · "+(detail.reason||event.name));
    }
  }
  const source=mode==="demo"?"연습 데이터":"외부 연동 모드";
  return '<details><summary>판단 근거 · '+source+' · 조회 성공 '+succeeded+'회 / 실패 '+failed+'회</summary><ol>'+
    lines.map(line=>'<li>'+esc(line)+'</li>').join("")+'</ol></details>';
}
