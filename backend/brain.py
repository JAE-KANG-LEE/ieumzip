import json, os, re
from datetime import date
from typing import Literal
from pydantic import BaseModel,Field
from langchain_openai import ChatOpenAI
from .models import Conditions
from .settings import MODE,REGIONS,plus_month,today

class Analysis(BaseModel):
    intent:Literal["plan","help","lookup"]
    changes:Conditions
    reason:str=Field(max_length=250)

def model():
    if gms_key := os.getenv("GMS_API_KEY"):
        return ChatOpenAI(
            model="claude-haiku-5-5",
            api_key=gms_key,
            base_url="https://gms.ssafy.io/gmsapi/api.anthropic.com/v1",
            default_headers={"x-api-key": gms_key},
            timeout=25,
            max_retries=0,
        )
    if not os.getenv("OPENAI_API_KEY") or not os.getenv("OPENAI_MODEL"):
        raise ValueError("LLM 설정 필요")
    return ChatOpenAI(model=os.environ["OPENAI_MODEL"],api_key=os.environ["OPENAI_API_KEY"],base_url=os.getenv("OPENAI_BASE_URL") or None,timeout=25,max_retries=0)

def analyze(text,previous,domain):
    if MODE=="live":
        sys=f"""한국 이사 계획 입력 분석. 오늘 {today()}. 도메인 {domain}. 금액은 원, 면적 m², 거리는 m.
        changes에는 이번 메시지가 실제로 변경한 필드만 기입. 누락된 값은 null. 금액을 추정하지 마라.
        capital 목돈, monthly 월저축, target 목표금액, budget 보증금 상한, rent 월세 상한.
        region,alternate는 대전 내 지역은 대전 유성구 같은 형식으로 기록한다. 다른 도시를 언급하면 입력 지명을 그대로 유지해 범위 검증을 받는다.. alternate는 사용자가 허용한 경우만. 이전 조건 {json.dumps(previous,ensure_ascii=False)}.
        단순 상품 목록 또는 거래 사례 목록만 요청하면 lookup, 조건을 판단·추천하면 plan. 인사/사용법만 help. 판단 이유는 사용자에게 공개할 한 문장."""
        a=model().with_structured_output(Analysis,method="function_calling").invoke([("system",sys),("human",text)])
        return a.intent,a.changes.model_dump(exclude_none=True,mode="json"),a.reason
    if re.fullmatch(r"\s*(안녕(하세요)?|사용법|도움말)[.!? ]*",text):
        return "help",{},"인사·사용법에는 외부 조회가 필요하지 않습니다."
    changes={}
    patterns={"capital":"목돈|보유금|현재 자금","monthly":"월저축|월 저축|매달","budget":"보증금","target":"목표액|목표","rent":"월세"}
    for k,label in patterns.items():
        m=re.search(r"(?:"+label+r")\s*([0-9,]+(?:\.\d+)?)\s*(억|만)?\s*원",text)
        if m:
            changes[k]=int(float(m[1].replace(",",""))*{"억":1e8,"만":1e4,None:1}[m[2]])
    m=re.search(r"(\d+)개월\s*(뒤|후)",text)
    if m and int(m[1])<=600: changes["move_date"]=plus_month(today(),int(m[1])).isoformat()
    for r in REGIONS:
        if r in text: changes["region"]=r
    intent="lookup" if any(t in text for t in ("목록만","사례만","상품만")) else "plan"
    return intent,changes,"연습 모드에서 입력 폼과 지원 문구의 조건을 읽었습니다."

def select_tools(text,conditions,names,registry,domain,attempt):
    if MODE!="live":
        return names,"조건과 이전 조회 결과에 따라 연습용 규칙으로 선택했습니다."
    catalog=[x for x in registry.catalog() if x["function"]["name"] in names]
    payload=json.dumps({"요청":text,"영역":domain,"조건":conditions,"재계획회차":attempt},ensure_ascii=False)
    reply=model().bind_tools(catalog).invoke([("system","현재 조건을 검증할 도구들을 선택하여 tool calls로 요청하세요. 후보→상세→필요한 보조 정보 순서. 런타임이 실제 ID와 인자를 바인딩합니다. 도구 설명에 맞게 고르세요."),("human",payload)])
    chosen=list(dict.fromkeys(c["name"] for c in reply.tool_calls if c["name"] in names))
    if not chosen:
        raise ValueError("도구 선택 없음")
    return chosen,"요청과 도구 설명을 바탕으로 선택한 작업: "+", ".join(chosen)

class ResponseChoice(BaseModel):
    focus:Literal["budget","date","region","conditions"]
def followup(text,domain,result):
    """Model chooses a grounded next question. Numeric facts stay in the verified answer."""
    choice=model().with_structured_output(ResponseChoice,method="function_calling").invoke([
        ("system","실행 결과와 요청을 보고 후속 질문의 초점을 한 가지 선택하세요."),
        ("human",json.dumps({"request":text,"domain":domain,"matched":result["matched"],"reason":result["stop_reason"]},ensure_ascii=False))])
    return choice.focus,{"budget":"다른 예산으로도 비교할까요?","date":"일정을 바꾼 경우도 살펴볼까요?","region":"다른 지역의 후보도 살펴볼까요?","conditions":"바꾸고 싶은 조건이 있나요?"}[choice.focus]
