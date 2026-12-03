from dataclasses import dataclass
from time import perf_counter
import json
from typing import Literal
from pydantic import BaseModel, Field, ValidationError, ConfigDict
from . import providers as p
class Args(BaseModel):
    model_config=ConfigDict(extra="forbid")
class Products(Args):
    group: Literal["020000","030300"]="020000"
class Product(Args):
    product_id:str=Field(pattern=r"^(deposit|saving):(020000|030300):[^:]+:[^:]+:[1-9]\d*$")
class Contract(Args):
    region:str=Field(min_length=2,max_length=40)
    query_month:str | None=Field(None,pattern=r"^\d{4}(0[1-9]|1[0-2])$")
class Building(Args):
    address:str=Field(min_length=2,max_length=120)
class Place(Args):
    query:str=Field(min_length=1,max_length=80)
    x:str|None=None
    y:str|None=None
@dataclass
class Entry:
    description:str
    args:type[Args]
    fn:object
    output:str
class SavedPlan(Args):
    plan_id:str=Field(pattern=r"^[a-f0-9-]{36}$")

class ReferenceQuery(Args):
    query:str=Field(min_length=1,max_length=2000)

class Registry:
    def __init__(self,emit):
        self.emit,self.cache=emit,{}
        finance=p.Finance()
        from .advanced import lookup_notes,calendar_agenda,calendar_save
        self.items={
            "calendar_list":Entry("캘린더 일정을 확인할 때",Args,lambda:{"events":calendar_agenda()},"events"),
            "calendar_save":Entry("사용자가 저장 계획을 캘린더에 등록할 때",SavedPlan,lambda plan_id:{"id":calendar_save(plan_id)},"id"),
            "reference_notes":Entry("사용자가 자료집 검색을 요청할 때",ReferenceQuery,lambda query:{"text":lookup_notes(query)},"text"),
            "deposits":Entry("목돈을 만기까지 예치할 후보가 필요할 때",Products,lambda group:finance.search("deposit",group),"items[id,name,bank], pages_read/pages_total"),
            "installments":Entry("매월 같은 금액을 저축할 적금 후보가 필요할 때",Products,lambda group:finance.search("saving",group),"items[id,name,bank], pages_read/pages_total"),
            "product_detail":Entry("앞서 받은 상품 ID로 만기·기본금리·가입조건을 판단할 때",Product,finance.detail,"options[term,rate,interest,limit,eligibility,bank,name,kind,asof]"),
            "contracts":Entry("희망 지역과 월의 아파트 전월세 계약 사례를 찾을 때",Contract,p.contracts,"items[id,address,name,deposit,rent,area,contract], month,total"),
            "building":Entry("계약 사례의 지번으로 건물 용도와 위치를 확인할 때",Building,p.building,"address,x,y,use,floors,evidence"),
            "places":Entry("방문 지점이나 후보 주변 지하철역의 위치·거리가 필요할 때",Place,p.places,"items[name,address,distance,url]")}
    def catalog(self):
        return [{"type":"function","function":{"name":k,"description":v.description,"parameters":v.args.model_json_schema()}} for k,v in self.items.items()]
    def call(self,name,**args):
        token=(name,json.dumps(args,sort_keys=True,ensure_ascii=False))
        if token in self.cache:
            self.emit("cache",name,{"args":args})
            return self.cache[token]
        self.emit("tool_request",name,args)
        start=perf_counter()
        try:
            tool=self.items[name]
            params=tool.args.model_validate(args).model_dump()
            result=tool.fn(**params)
            if result.get("items")==[]:
                raise p.ToolError("NO_DATA","조회한 후보가 없습니다.")
            out={"ok":True,"data":result}
        except p.ToolError as error:
            out={"ok":False,"error":{"code":error.code,"message":error.message}}
        except (ValidationError,KeyError,ValueError):
            out={"ok":False,"error":{"code":"INVALID_DATA","message":"입력 또는 공급자 데이터 형식을 확인하세요."}}
        except Exception:
            out={"ok":False,"error":{"code":"UPSTREAM_ERROR","message":"외부 서비스에 연결하지 못했습니다."}}
        self.cache[token]=out
        self.emit("tool_response",name,{"elapsed_ms":round((perf_counter()-start)*1000),"response":out})
        return out
