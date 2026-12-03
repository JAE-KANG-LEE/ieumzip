from . import brain,settings
from .reasoning import best_option,months_before,housing_period,reject_row

class Planner:
    def __init__(self,run):
        self.run=run

    def plan(self,s):
        c=s["conditions"]
        if any(word in self.run.req.message for word in ("자료집","수업 자료","RAG")):
            self.run.emit("decision","도구 계획",{"order":["reference_notes"],"reason":"자료집 검색 요청"})
            return {"names":["reference_notes"]}
        if s["intent"]=="lookup":
            if self.run.domain=="housing": needed=["contracts"]
            else:
                msg=self.run.req.message
                needed=["installments"] if "적금" in msg and "예금" not in msg else ["deposits"] if "예금" in msg and "적금" not in msg else ["deposits","installments"]
        elif self.run.domain=="savings":
            needed=[n for n,k in [("deposits","capital"),("installments","monthly")] if c[k]]
            needed+=["product_detail"]+(["places"] if c.get("branch") else [])
        else:
            needed=["contracts","building"]+(["places"] if c.get("station_m") is not None else [])
        try:
            if len(needed)==1:
                order,reason=needed,"요청에 필요한 단일 도구 선택"
            else:
                order,reason=brain.select_tools(self.run.req.message,c,needed,self.run.tools,self.run.domain,s["attempt"])
        except Exception:
            return {"done":True,"message":"모델이 도구 계획을 작성하지 못했습니다. 연결 상태를 확인하세요."}
        if s["intent"]=="plan" and set(needed)-set(order):
            self.run.emit("decision","계획 검증",{"reason":"제약 판단에 필요한 도구가 빠져 계획을 다시 요청","missing":sorted(set(needed)-set(order))})
            try:
                order,reason=brain.select_tools(self.run.req.message+" | 제약 검증 필수 도구 "+", ".join(needed),c,needed,self.run.tools,self.run.domain,s["attempt"])
            except Exception:
                order=[]
            if set(needed)-set(order):
                return {"done":True,"message":"조건 검증에 필요한 도구를 계획하지 못했습니다. 조건을 확인하고 다시 시도하세요."}
        priority={"deposits":0,"installments":0,"product_detail":1,"contracts":0,"building":1,"places":2}
        order.sort(key=lambda n:priority[n])
        self.run.emit("decision","도구 계획",{"order":order,"reason":reason,"attempt":s["attempt"]})
        return {"names":order}
class Worker:
    def __init__(self,run):
        self.run=run

    def followup(self,req,domain,result):
        return brain.followup(req,domain,result)

    def savings(self,s):
        c=s["conditions"]; group="030300" if s["attempt"] else "020000"
        ids=[]; branches=[]
        for name in s["names"]:
            if name in ("deposits","installments"):
                info=self.run.call(name,group=group)
                if info: self.run.scopes.append(f"{name} · {group} · {info['pages_read']}/{info['pages_total']}페이지 · 상위 24개 상품 검토")
                ids.extend(x["id"] for x in info.get("items",[])[:24])
            elif name=="product_detail":
                for pid in ids:
                    self.run.options.extend(self.run.call(name,product_id=pid).get("options",[]))
            elif name=="places":
                result=best_option(self.run.options,c,months_before(c["move_date"]))
                for bank in dict.fromkeys(r["bank"] for r in result["picks"]):
                    branches.extend(self.run.call(name,query=c["region"]+" "+bank).get("items",[])[:1])
        out=best_option(self.run.options,c,months_before(c["move_date"]))
        return {**out,"branches":branches,"matched":bool(out["picks"]) and out["gap"]==0}
    def housing(self,s):
        c=s["conditions"]; region,month=housing_period(c,s["attempt"])
        info=self.run.call("contracts",region=region,query_month=month)
        rows=info.get("items",[])
        self.run.scopes.append(f"{region} {month} · {len(rows)}/{info.get('total',0)}건 조회 · 조건 통과 후보 중 최대 8곳 상세 검토")
        comparable = [row for row in rows if all(row.get(key) is not None for key in ("deposit","rent","area","address")) and row["area"] >= (c.get("area") or 0)]
        within_rent = [row["deposit"] for row in comparable if row["rent"] <= c["rent"]]
        within_deposit = [row["rent"] for row in comparable if row["deposit"] <= c["budget"]]
        survey = {"district_code":info.get("district_code"), "total":info.get("total"),
                  "rows":len(rows), "area_count":len(comparable),
                  "budget_count":sum(row["deposit"]<=c["budget"] and row["rent"]<=c["rent"] for row in comparable),
                  "min_deposit":min(within_rent, default=None), "min_rent":min(within_deposit, default=None)}
        picks=[];checked=0
        for row in sorted(rows,key=lambda r:(r.get("rent") or 0,r.get("deposit") or 0)):
            reason=reject_row(row,c)
            if reason:
                self.run.excluded.append(f"{row['name']} · {reason}"); continue
            if checked>=8: break
            checked+=1
            detail=self.run.call("building",address=row["address"])
            if not detail:
                self.run.excluded.append(f"{row['name']} · 건물 상세 확인 실패"); continue
            place=None
            if "places" in s["names"]:
                stations=self.run.call("places",query="지하철역",x=detail["x"],y=detail["y"]).get("items",[])
                place=next((p for p in stations if p["distance"] is not None and p["distance"]<=c["station_m"]),None)
                if not place:
                    self.run.excluded.append(f"{row['name']} · 지정 반경 내 지하철역 미확인"); continue
            picks.append({**row,"building":detail,"station":place})
            if len(picks)==3: break
        return {"picks":picks,"matched":bool(picks),"excluded":list(dict.fromkeys(self.run.excluded))[:30],"region":region,"month":month,
                "requested_month":c.get("query_month"),"sample_size":len(rows),"survey":survey}
    def execute(self,s):
        if "reference_notes" in s["names"]:
            data=self.run.call("reference_notes",query=self.run.req.message)
            return {"done":True,"message":data.get("text","연결된 자료에서 답을 확인하지 못했습니다.")}
        if s["intent"]=="lookup":
            found=[]
            for name in s["names"]:
                args={"region":s["conditions"]["region"],"query_month":s["conditions"].get("query_month")} if name=="contracts" else {"group":"020000"}
                data=self.run.call(name,**args)
                found.extend(x for x in data.get("items",[])[:6])
            names=" · ".join(x["name"] for x in found if x.get("name"))
            return {"done":True,"message":"조회한 목록: "+(names or "확인된 항목 없음")}
        result=self.savings(s) if self.run.domain=="savings" else self.housing(s)
        return {"result":result}
