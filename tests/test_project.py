import json, os, tempfile, unittest
from pathlib import Path
from uuid import uuid4
from unittest.mock import patch
os.environ["DATA_MODE"]="demo"
os.environ["PLANNER_SCOPE"]="both"
from fastapi.testclient import TestClient
from backend import settings,storage,providers
from backend.main import app
from backend.tools import Registry
from backend.agent import Run
from backend.models import Chat

def savings(): return {"capital":10000000,"monthly":500000,"target":13000000,"move_date":settings.plus_month(settings.today(),6).isoformat(),"branch":True,"region":"대전 유성구"}
def housing(): return {"region":"대전 유성구","budget":13000000,"rent":450000,"station_m":800}
class Project(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.old=settings.DB;settings.DB=Path(self.temp.name)/"db"
        self.client=TestClient(app).__enter__();self.sid=str(uuid4())
    def tearDown(self):
        self.client.__exit__(None,None,None);settings.DB=self.old;self.temp.cleanup()
    def ask(self,domain,c,msg="계획 만들어줘",sid=None):
        r=self.client.post("/api/chat",json={"session":sid or self.sid,"domain":domain,"conditions":c,"message":msg})
        self.assertEqual(r.status_code,200,r.text)
        return r.json()
    def test_savings_normal(self):
        r=self.ask("savings",savings());self.assertTrue(r["result"]["matched"])
        self.assertEqual(r["result"]["principal"],13000000)
        self.assertEqual(len(r["result"]["picks"]),2);self.assertTrue(r["result"]["branches"])
    def test_savings_replan(self):
        c={**savings(),"move_date":settings.plus_month(settings.today(),3).isoformat(),"target":11000000}
        r=self.ask("savings",c);self.assertTrue(r["result"]["matched"])
        self.assertTrue(any(e["event"]=="replan" for e in r["events"]))
    def test_housing_normal(self):
        r=self.ask("housing",housing());self.assertTrue(r["result"]["matched"])
        self.assertEqual(r["result"]["picks"][0]["station"]["distance"],450)
    def test_housing_replan(self):
        r=self.ask("housing",{**housing(),"budget":10000000,"alternate":"대전 중구"})
        self.assertEqual(r["result"]["region"],"대전 중구");self.assertTrue(r["result"]["matched"])
    def test_upper_bound(self):
        with patch.object(settings,"LIMIT",1):
            r=self.ask("housing",{**housing(),"budget":1})
        self.assertEqual(r["result"]["stop_reason"],"재계획 상한 도달")
        self.assertEqual(sum(e["event"]=="replan" for e in r["events"]),1)
    def test_failure_partial(self):
        with patch.object(providers,"places",side_effect=providers.ToolError("NO_DATA","지점 없음")):
            r=self.ask("savings",savings())
        self.assertTrue(r["errors"]);self.assertTrue(r["result"]["picks"])
    def test_help_and_clarify(self):
        for domain in ["housing","savings"]:
            for msg in ["안녕","계획 만들어줘"]:
                r=self.ask(domain,{},msg);self.assertFalse(any(e["event"]=="tool_request" for e in r["events"]))
    def test_memory_update_isolation(self):
        orig=self.ask("savings",savings())
        r=self.ask("savings",{},"목표 1500만원");self.assertEqual(r["conditions"],{**orig["conditions"],"target":15000000})
        self.assertNotIn("capital",self.ask("savings",{},"계획",str(uuid4()))["conditions"])
        self.assertNotIn("capital",self.ask("housing",{})["conditions"])
    def test_lookup(self):
        r=self.ask("savings",{},"정기예금 목록만");self.assertIn("연습",r["summary"])
        self.assertEqual([e["name"] for e in r["events"] if e["event"]=="tool_request"],["deposits"])
    def test_logger_optional(self):
        bus=storage.EventBus()
        r=Run(Chat(session=self.sid,domain="savings",message="계획",conditions=savings()),bus).run()
        self.assertTrue(r["result"]["matched"]);self.assertFalse(self.client.get("/api/logs").json())
    def test_logs(self):
        r=self.ask("housing",housing())
        path="/api/logs/"+self.sid;self.assertEqual(self.client.get(path).json(),r["events"])
        self.assertEqual(self.client.put(path,json={}).status_code,405)
        self.assertTrue(self.client.delete(path).json()["deleted"]);self.assertEqual(self.client.get(path).status_code,404)
    def test_plan_crud_conflict(self):
        c={"domain":"savings","title":"이사","start":"2027-06-01T16:00","end":"2027-06-01T17:00","notes":"연습"}
        a=self.client.post("/api/plans",json=c).json();p="/api/plans/"+a["plan"]["id"]
        self.assertEqual(self.client.get(p).json()["title"],c["title"])
        self.assertEqual(len(self.client.post("/api/plans",json=c).json()["overlaps"]),1)
        self.assertEqual(self.client.put(p,json={**c,"title":"답사"}).json()["plan"]["title"],"답사")
        self.assertEqual(self.client.post("/api/plans",json={**c,"end":c["start"]}).status_code,422)
        self.assertEqual(self.client.delete(p).status_code,200)
    def test_registry_failure_and_cache(self):
        events=[];r=Registry(lambda *a:events.append(a))
        for name,args in {"deposits":{"group":"x"},"installments":{"group":"x"},"product_detail":{"product_id":"bad"},"contracts":{"region":"x"},"building":{"address":""},"places":{"query":""}}.items():
            self.assertFalse(r.call(name,**args)["ok"])
        a=r.call("deposits");b=r.call("deposits");self.assertEqual(a,b);self.assertEqual(events[-1][0],"cache")
    def test_unknown_values(self):
        from backend.reasoning import best_option,reject_row
        row={**providers.sample_products("deposit","020000")[0],"rate":None}
        r=best_option([row],savings(),6);self.assertFalse(r["picks"]);self.assertTrue(r["excluded"])
        self.assertTrue(reject_row({"deposit":None},housing()))
    def test_future_reference(self):
        r=self.ask("housing",{**housing(),"query_month":"209901"})
        self.assertLess(r["result"]["month"],r["result"]["requested_month"])
    def test_live_adapters(self):
        # Mocked wire payloads verify transformation; this is not a production-key test.
        class Response:
            def __init__(self,data): self.payload=data
            def json(self): return self.payload
        fss={"result":{"err_cd":"000","max_page_no":1,"baseList":[{"fin_co_no":"01","fin_prdt_cd":"A","kor_co_nm":"은행","fin_prdt_nm":"예금","join_deny":"1"}],
             "optionList":[{"fin_co_no":"01","fin_prdt_cd":"A","intr_rate":2.5,"intr_rate_type_nm":"단리","save_trm":"6"}]}}
        with patch.object(providers,"MODE","live"),patch.object(providers,"key",return_value="fake"),patch.object(providers,"fetch",return_value=Response(fss)) as f:
            service=providers.Finance();item=service.search("deposit")["items"][0];r=service.detail(item["id"])
            self.assertEqual(r["options"][0]["rate"],2.5);self.assertEqual(f.call_args.args[1]["financeCd"],"01")
        row={"umdNm":"도룡동","jibun":"1-2","deposit":"1,200","monthlyRent":"35","excluUseAr":"32","dealDay":"1","aptNm":"테스트"}
        with patch.object(providers,"MODE","live"),patch.object(providers,"public_rows",return_value=([row],1)):
            r=providers.contracts("대전 유성구")["items"][0]
            self.assertEqual(r["deposit"],12000000);self.assertTrue(r["address"].endswith("1-2"))
    def test_no_secret_on_failure(self):
        with patch.object(providers,"MODE","live"),patch.dict(os.environ,{"FSS_KEY":""}):
            r=Registry(lambda *a:None).call("deposits")
            self.assertEqual(r["error"]["code"],"MISSING_KEY")
if __name__=="__main__":unittest.main()
