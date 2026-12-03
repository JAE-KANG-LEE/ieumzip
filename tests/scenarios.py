"""Recreate demo execution evidence on an isolated database."""
import os,sys,json,tempfile
from pathlib import Path
from uuid import uuid4
from unittest.mock import patch
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root))
os.environ.update(DATA_MODE="demo",PLANNER_SCOPE="both")
from backend import settings,providers
from backend.main import app
from fastapi.testclient import TestClient
from contextlib import nullcontext
def generate():
    out=root/"evidence"
    with tempfile.TemporaryDirectory() as tmp:
        settings.DB=Path(tmp)/"demo.sqlite"
        with TestClient(app) as client:
            for domain in ("savings","housing"):
                base=({"capital":10000000,"monthly":500000,"target":13000000,"move_date":settings.plus_month(settings.today(),6).isoformat(),"branch":True,"region":"대전 유성구"}
                      if domain=="savings" else {"region":"대전 유성구","budget":13000000,"rent":450000,"station_m":800})
                retry=({"move_date":settings.plus_month(settings.today(),3).isoformat(),"target":11000000} if domain=="savings" else {"budget":10000000,"alternate":"대전 중구"})
                impossible={"target":99000000} if domain=="savings" else {"budget":10}
                records=[]
                for case,changes,msg in [("정상",{},"계획"),("재계획",retry,"계획"),("상한",impossible,"계획"),("도구 실패",{},"계획"),("도구 불필요",{},"안녕"),("되묻기",{},"계획")]:
                    ctx=(patch.object(providers,"places",side_effect=providers.ToolError("NO_DATA","시험용 장소 검색 실패")) if case=="도구 실패" else nullcontext())
                    with ctx,patch.object(settings,"LIMIT",1):
                        body={"domain":domain,"session":str(uuid4()),"conditions":{} if case=="되묻기" else {**base,**changes},"message":msg}
                        r=client.post("/api/chat",json=body).json()
                    e=r["events"]
                    passed={"정상":bool((r["result"] or {}).get("matched")),"재계획":bool((r["result"] or {}).get("matched")) and any(x["event"]=="replan" for x in e),
                        "상한":(r["result"] or {}).get("stop_reason")=="재계획 상한 도달","도구 실패":bool(r["errors"]),"도구 불필요":not any(x["event"]=="tool_request" for x in e),"되묻기":"알려주세요" in r["summary"]}[case]
                    log_dir = out / "scenario-runs" / domain
                    log_dir.mkdir(parents=True, exist_ok=True)
                    trace_path = log_dir / f"{case}.json"
                    trace_path.write_text(json.dumps({"request": body, "response": r, "expected_met": passed}, ensure_ascii=False, indent=2), encoding="utf-8")
                    assert passed, (domain,case,r["summary"])
                    records.append({"scenario":case,"request":body,"actual":r["summary"],"elapsed_ms":r["elapsed_ms"],"expected_met":passed,"events":len(e),"replans":sum(x["event"]=="replan" for x in e)})
                    if case in ("정상","재계획"):
                        (out/f"{domain}-{'normal' if case=='정상' else 'replan'}.json").write_text(json.dumps(r,ensure_ascii=False,indent=2),encoding="utf-8")
                (out/f"{domain}-scenarios.json").write_text(json.dumps(records,ensure_ascii=False,indent=2),encoding="utf-8")
if __name__=="__main__": generate()
