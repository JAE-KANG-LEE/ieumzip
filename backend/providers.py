"""External adapters. Monetary inputs/outputs are KRW; never log request URLs with keys."""
import os
import re
import xml.etree.ElementTree as ET
from decimal import Decimal
import requests
from .settings import REGIONS, MODE, today, plus_month

class ToolError(Exception):
    def __init__(self, code, message):
        self.code, self.message = code, message
        super().__init__(message)

def key(name):
    value=os.getenv(name)
    if not value:
        raise ToolError("MISSING_KEY",f"{name} 설정이 필요합니다.")
    return value

def fetch(url,params,headers=None):
    response=requests.get(url,params=params,headers=headers,timeout=(4,9))
    if response.status_code in (401,403):
        raise ToolError("INVALID_KEY","키 또는 API 이용 권한을 확인하세요.")
    if response.status_code==429:
        raise ToolError("QUOTA","호출 한도에 도달했습니다.")
    response.raise_for_status()
    return response

def number(value):
    if value is None or str(value).strip() in ("","-"):
        return None
    return Decimal(str(value).replace(",","").strip())

def month_for(query_month):
    latest=plus_month(today().replace(day=1),-1).strftime("%Y%m")
    return min(query_month or latest,latest)

def sample_products(kind, group):
    bank="모아은행" if group=="020000" else "모아저축은행"
    term=[6,12] if group=="020000" else [3,6,12]
    return [{"id":f"{kind}:{group}:demo:{n}:1","bank":bank,"name":f"연습 {n}개월 "+("정기예금" if kind=="deposit" else "정액적금"),
             "term":n,"rate":2.7+n/20,"limit":None,"interest":"단리","eligibility":"연습용 조건","restricted":False,
             "special":"","join":"온라인·영업점","asof":"연습 자료","kind":kind} for n in term]

def fss_page(kind,group,page,company=None):
    if MODE=="demo":
        return sample_products(kind,group),1
    endpoint={"deposit":"depositProductsSearch","saving":"savingProductsSearch"}[kind]
    params={"auth":key("FSS_KEY"),"topFinGrpNo":group,"pageNo":page}
    if company: params["financeCd"]=company
    data=fetch(f"https://finlife.fss.or.kr/finlifeapi/{endpoint}.json",params).json()["result"]
    if data.get("err_cd")!="000":
        raise ToolError("PROVIDER_ERROR","금감원 인증·요청 상태를 확인하세요.")
    options={}
    for o in data.get("optionList") or []:
        options.setdefault((o["fin_co_no"],o["fin_prdt_cd"]),[]).append(o)
    rows=[]
    for b in data.get("baseList") or []:
        company,code=b["fin_co_no"],b["fin_prdt_cd"]
        for o in options.get((company,code),[{}]):
            if kind=="saving" and o.get("rsrv_type_nm")!="정액적립식":
                continue
            term=number(o.get("save_trm"))
            rows.append({"id":f"{kind}:{group}:{company}:{code}:{page}","bank":b["kor_co_nm"],"name":b["fin_prdt_nm"],
                "term":int(term) if term else None,"rate":o.get("intr_rate"),"interest":o.get("intr_rate_type_nm"),"limit":b.get("max_limit"),
                "eligibility":b.get("join_member"),"restricted":str(b.get("join_deny"))!="1","special":b.get("spcl_cnd"),
                "join":b.get("join_way"),"asof":b.get("dcls_month"),"kind":kind})
    return rows,int(data.get("max_page_no") or 1)

class Finance:
    def __init__(self):
        self.pages={}
    def page(self,kind,group,page,company=None):
        k=(kind,group,page,company)
        if k not in self.pages:
            self.pages[k]=fss_page(*k)
        return self.pages[k]
    def search(self,kind,group="020000"):
        rows,pages=self.page(kind,group,1)
        combined=list(rows)
        for page in range(2,min(pages,4)+1):
            combined.extend(self.page(kind,group,page)[0])
        unique={x["id"]:{"id":x["id"],"name":x["name"],"bank":x["bank"]} for x in combined}
        return {"items":list(unique.values()),"pages_read":min(4,pages),"pages_total":pages,"group":group}
    def detail(self,product_id):
        kind,group,company,code,_=product_id.split(":")
        first,pages=self.page(kind,group,1,company)
        options=[]
        for page in range(1,min(4,pages)+1):
            rows=first if page==1 else self.page(kind,group,page,company)[0]
            # Filtering by company changes pagination, not product identity.
            options=[x for x in rows if x["id"].rsplit(":",1)[0]==f"{kind}:{group}:{company}:{code}"]
            if options: break
        if not options:
            raise ToolError("NOT_FOUND","공시 상품을 찾지 못했습니다.")
        return {"options":options}

def public_rows(service,params):
    raw=fetch("https://apis.data.go.kr/1613000/"+service,{"serviceKey":key("DATA_GO_KR_KEY"),**params}).content
    tree=ET.fromstring(raw)
    code=tree.findtext(".//resultCode")
    if code not in ("00","000","0"):
        raise ToolError("PUBLIC_API_ERROR","공공데이터 인증·활용신청 상태를 확인하세요.")
    return [{v.tag:(v.text or "").strip() for v in item} for item in tree.findall(".//items/item")],int(tree.findtext(".//totalCount") or 0)

def contracts(region,query_month=None):
    region = region.strip()
    if region not in REGIONS:
        raise ToolError("BAD_REGION", "대전광역시의 구를 선택하세요.")
    month=month_for(query_month)
    if MODE=="demo":
        items=[]
        base=900 if region=="대전 중구" else 1200
        for i in range(3):
            items.append({"id":f"{region}-{month}-{i}","name":["가상 봄뜰","가상 여울","가상 나루"][i],"address":f"{region} 연습동 {101+i}",
                          "deposit":(base+300*i)*10000,"rent":(35+5*i)*10000,"area":33+8*i,"contract":month+"15"})
        return {"items":items,"month":month,"total":3}
    code = REGIONS[region]
    results=[]
    for page in range(1,5):
        items,total=public_rows("RTMSDataSvcAptRent/getRTMSDataSvcAptRent",{"LAWD_CD":code,"DEAL_YMD":month,"pageNo":page,"numOfRows":100})
        for i,x in enumerate(items):
            def won(field):
                n=number(x.get(field))
                return int(n*10000) if n is not None else None
            address=" ".join([region,x.get("umdNm",""),x.get("jibun","")]).strip() if x.get("jibun") else None
            results.append({"id":f"{code}-{month}-{page}-{i}","name":x.get("aptNm"),"address":address,"deposit":won("deposit"),"rent":won("monthlyRent"),
                            "area":float(x["excluUseAr"]) if x.get("excluUseAr") else None,"contract":f"{month}{x.get('dealDay','').zfill(2)}"})
        if page*100>=total:
            break
    return {"items":results,"total":total,"month":month,"district_code":code}

def kakao(endpoint,params):
    return fetch("https://dapi.kakao.com/v2/local/"+endpoint+".json",params,{"Authorization":"KakaoAK "+key("KAKAO_REST_KEY")}).json()["documents"]

def building(address):
    if MODE=="demo":
        if "연습동" not in address:
            raise ToolError("NOT_FOUND","연습 주소가 아닙니다.")
        return {"address":address,"x":"127.35","y":"36.35","use":"공동주택","floors":[15],"evidence":"연습용 건축물대장"}
    matches=kakao("search/address",{"query":address})
    if len(matches)!=1 or not matches[0].get("address"):
        raise ToolError("AMBIGUOUS","지번을 한 필지로 확인할 수 없습니다.")
    loc=matches[0]; land=loc["address"]; code=land["b_code"]
    if not code or not land["main_address_no"]:
        raise ToolError("NO_ADDRESS","지번 코드가 부족합니다.")
    rows,total=public_rows("BldRgstHubService/getBrTitleInfo",{"sigunguCd":code[:5],"bjdongCd":code[5:],"platGbCd":"1" if land.get("mountain_yn")=="Y" else "0",
        "bun":land["main_address_no"].zfill(4),"ji":(land.get("sub_address_no") or "0").zfill(4),"numOfRows":50,"pageNo":1})
    if not rows:
        raise ToolError("NO_REGISTER","해당 필지의 대장을 확인할 수 없습니다.")
    return {"address":address,"x":loc["x"],"y":loc["y"],"use":" · ".join(sorted({x["mainPurpsCdNm"] for x in rows if x.get("mainPurpsCdNm")})),
            "floors":sorted({int(x["grndFlrCnt"]) for x in rows if x.get("grndFlrCnt","").isdigit()}),"evidence":f"필지 단위 대장 {len(rows)}/{total}건"}

def places(query, x=None, y=None):
    if MODE=="demo":
        return {"items":[{"name":("연습 지하철역" if x else query+" 연습 지점"),"address":"연습용 가상 위치","distance":450 if x else None,"url":None}]}
    params={"query":query,"size":5}
    if x and y:
        params.update(x=x,y=y,sort="distance",radius=20000,category_group_code="SW8")
    docs=kakao("search/keyword",params)
    docs = [row for row in docs if row.get("address_name", "").split()[:1] in (["대전"], ["대전광역시"])]
    if not docs:
        raise ToolError("NO_DATA","일치하는 장소가 없습니다.")
    return {"items":[{"name":x["place_name"],"address":x["address_name"],"distance":int(x["distance"]) if x.get("distance") else None,"url":x["place_url"]} for x in docs]}
