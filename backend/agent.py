import json, time
from uuid import uuid4
from typing import TypedDict
from langgraph.graph import StateGraph,START,END
from . import brain,settings,storage
from .models import Conditions
from .tools import Registry
from .reasoning import best_option,months_before,housing_period,reject_row

class State(TypedDict,total=False):
    conditions:dict
    intent:str
    message:str
    attempt:int
    names:list
    result:dict
    done:bool
    summary:str
    errors:list

LABELS={"capital":"현재 목돈","monthly":"월 저축액(없으면 0원)","target":"목표 보증금","move_date":"이사 예정일",
        "region":"희망 시·도와 시·군·구","rent":"월세 상한(전세만이면 0원)","budget":"보증금 상한"}
DISCLAIMER="공시와 과거 거래를 이용한 학습용 모의계획입니다. 금융 전문가의 개별 조언을 대신하지 않습니다."
def money(x):
    return f"{x:,}원"

from .roles import Planner,Worker

class Run:
    def __init__(self,request,bus):
        self.req=request
        self.session=str(request.session)
        self.domain=request.domain
        self.run_id=str(uuid4())
        self.bus=bus
        self.trace=[]
        self.tools=Registry(self.emit)
        self.options=[]
        self.excluded=[]
        self.failures=[]
        self.memo=storage.previous(self.session,self.domain)
        self.scopes=[]
        self.planner=Planner(self)
        self.worker=Worker(self)
    def emit(self,event,name,detail):
        entry={"seq":len(self.trace)+1,"time":storage.utc(),"session":self.session,"run":self.run_id,"domain":self.domain,"mode":settings.MODE,
               "event":event,"name":name,"detail":detail}
        self.trace.append(entry)
        self.bus.publish(entry)
    def call(self,name,**args):
        response=self.tools.call(name,**args)
        if response["ok"]: return response["data"]
        failure={"tool":name,**response["error"]}
        if failure not in self.failures: self.failures.append(failure)
        return {}
    def analyze(self,s):
        if any(word in self.req.message for word in ("자료집","수업 자료","RAG")):
            return {"conditions":self.memo.get("conditions",{}),"intent":"lookup","done":False}
        try:
            intent,delta,why=brain.analyze(self.req.message,self.memo,self.domain)
        except Exception:
            self.emit("error","LLM",{"reason":"연결·모델 설정 확인 필요"})
            return {"done":True,"message":"언어 모델 연결에 실패했습니다. 서버의 API 키, 모델명, 접속 주소를 확인하세요.","conditions":self.memo.get("conditions",{}),"intent":"error"}
        self.emit("decision","의도 분석",{"intent":intent,"reason":why,"changes":delta})
        c={**self.memo.get("conditions",{}),**self.req.conditions.model_dump(mode="json",exclude_unset=True),**delta}
        c={k:v for k,v in c.items() if v is not None}
        try: c=Conditions(**c).model_dump(mode="json",exclude_none=True)
        except ValueError:
            return {"done":True,"message":"금액·날짜의 범위를 확인하세요.","conditions":{},"intent":"invalid"}
        message=""
        if any(c.get(k) and c[k] not in settings.REGIONS for k in ("region", "alternate")):
            message="검색은 대전광역시 5개 구에서 가능합니다. 희망 지역과 대안 지역을 다시 선택하세요."
        elif intent=="help":
            message="희망 조건을 입력한 뒤 계획을 요청하세요. 다음 대화에서는 바뀐 조건만 말씀해도 됩니다."
        else:
            required=["capital","monthly","target","move_date"] if self.domain=="savings" else ["budget","rent","region"]
            if intent=="lookup": required=[] if self.domain=="savings" else ["region"]
            if intent=="plan" and self.domain=="savings" and c.get("branch"): required.append("region")
            missing=[LABELS[k] for k in required if k not in c]
            if missing: message="계획에 필요한 "+", ".join(missing)+"을 알려주세요."
            elif c.get("move_date") and c["move_date"]<settings.today().isoformat(): message="오늘 이후의 이사 예정일을 입력하세요."
            elif intent=="plan" and self.domain=="savings" and not(c["capital"] or c["monthly"]): message="목돈 또는 월 저축 가능액을 입력하세요."
        return {"conditions":c,"intent":intent,"message":message,"done":bool(message)}
    def judge(self,s):
        r=s["result"]; attempt=s["attempt"]
        more=(attempt==0 if self.domain=="savings" else housing_period(s["conditions"],attempt+1) is not None)
        fatal=any(x["code"] in ("MISSING_KEY","INVALID_KEY","QUOTA","PUBLIC_API_ERROR","PROVIDER_ERROR") for x in self.failures)
        retry=not r["matched"] and more and not fatal and attempt<settings.LIMIT
        why=("조건 충족" if r["matched"] else "인증·호출 상태 확인 필요" if fatal else "다른 후보 범위 탐색" if retry else
             "재계획 상한 도달" if attempt>=settings.LIMIT else "허용된 검색 범위 소진")
        self.emit("judgment","조건 비교",{"reason":why,"matched":r["matched"],"retry":retry,"attempt":attempt})
        if retry: self.emit("replan","재계획",{"reason":why,"next":attempt+1})
        return {"done":not retry,"attempt":attempt+int(retry),"result":{**r,"stop_reason":why,"scopes":self.scopes.copy()}}
    def respond(self,s):
        msg=s.get("message",""); r=s.get("result",{})
        if not msg and r:
            if self.domain=="savings":
                c=s["conditions"]
                msg=f"납입 원금 {money(r['principal'])}, 공시 기본금리 기준 세전 예상액 {money(r['estimate'])}입니다. "
                if not r["picks"]: msg+="적용할 수 있는 금리 옵션을 확인하지 못해 이자를 0원으로 가정했습니다. "
                msg+=f"목표까지 {money(r['gap'])} 부족합니다." if r["gap"] else "세전 추정 기준 목표액에 도달합니다."
                if r["gap"] and r["months"]:
                    msg+=f" 이자 변동을 제외하면 월 {(r['gap']+r['months']-1)//r['months']:,}원을 더 모으는 대안을 검토할 수 있습니다."
            else:
                msg=f"{r['region']} {r['month'][:4]}년 {r['month'][4:]}월 계약 사례에서 조건에 맞는 답사 후보 {len(r['picks'])}건을 확인했습니다."
                survey=r.get("survey",{})
                if survey.get("rows"):
                    c=s["conditions"]
                    msg+=f" 조회한 {survey['rows']}건 중 면적과 두 예산 상한을 만족한 계약은 {survey['budget_count']}건입니다."
                    floor=survey.get("min_deposit")
                    if floor is not None and floor>c["budget"]:
                        msg+=f" 같은 월세 상한과 최소 면적을 유지하면 표본 최저 보증금까지 {money(floor-c['budget'])} 부족합니다."
                if r["requested_month"] and r["requested_month"]!=r["month"]:
                    msg+=f" 요청 기준월 {r['requested_month']}은 최근 완료된 달로 조정했습니다."
                if not r["matched"]: msg+=" 제외 사유를 보고 지역 또는 예산 조건을 조정해 보세요."
            msg+=" "+r["stop_reason"]+"."
        if self.failures: msg+=" 일부 조회 실패 · "+" / ".join(dict.fromkeys(f["message"] for f in self.failures))
        if r and not r["matched"] and settings.MODE=="live" and settings.WORKER_MODEL_ENABLED and not self.failures:
            try:
                focus,question=self.worker.followup(self.req.message,self.domain,r)
                self.emit("decision","응답 구성",{"reason":"검증 결과에 맞는 후속 질문을 선택","focus":focus})
                msg+=" "+question
            except Exception:
                self.emit("error","응답 보조",{"reason":"후속 질문 생성 실패. 검증된 수치로 응답."})
        if r: msg+=" "+DISCLAIMER
        if s.get("intent") in ("plan","lookup"):
            storage.remember(self.session,self.domain,{"conditions":s["conditions"],"last_request":self.req.message,"last_response":msg,"summary":[x.get("name") for x in r.get("picks",[])]})
        return {"summary":msg,"errors":self.failures}
    def graph(self):
        g=StateGraph(State)
        def wrapped(name,fn):
            def do(s):
                self.emit("enter",name,{})
                try: return fn(s)
                finally: self.emit("exit",name,{})
            return do
        for name,fn in [("analyze",self.analyze),("plan",self.planner.plan),("execute",self.worker.execute),("judge",self.judge),("respond",self.respond)]:
            g.add_node(name,wrapped(name,fn))
        g.add_edge(START,"analyze")
        g.add_conditional_edges("analyze",lambda s:"respond" if s["done"] else "plan")
        g.add_conditional_edges("plan",lambda s:"respond" if s["done"] else "execute")
        g.add_conditional_edges("execute",lambda s:"respond" if s["done"] else "judge")
        g.add_conditional_edges("judge",lambda s:"respond" if s["done"] else "plan")
        g.add_edge("respond",END)
        return g.compile()
    def run(self):
        start=time.perf_counter()
        state=self.graph().invoke({"attempt":0,"done":False},{"recursion_limit":36})
        return {"run":self.run_id,"domain":self.domain,"mode":settings.MODE,"summary":state["summary"],"result":state.get("result"),"conditions":state["conditions"],
                "errors":state["errors"],"elapsed_ms":round(1000*(time.perf_counter()-start)),"events":self.trace}
