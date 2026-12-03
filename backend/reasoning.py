"""Rule-based constraint judgment. All projected interest is gross simple interest."""
from datetime import date
from decimal import Decimal
from .settings import today,plus_month,REGIONS
from .providers import month_for

def months_before(move):
    start=today()
    end=date.fromisoformat(move)
    n=(end.year-start.year)*12+end.month-start.month
    return max(0,n-int(plus_month(start,n)>end))

def best_option(options,c,months):
    picks={}; excluded=[]
    for r in options:
        n,rate,kind=r["term"],r["rate"],r["kind"]
        amount=c["capital"] if kind=="deposit" else c["monthly"]
        reason=None
        if not n or rate is None: reason="기간·기본금리 미확인"
        elif n>months: reason="이사일까지 만기 미도래"
        elif r["interest"]!="단리": reason="단리 비교 범위 밖"
        elif r["restricted"]: reason="개별 가입 자격 확인 필요"
        elif r["limit"] is not None and amount>int(r["limit"]): reason="공시 납입 한도 초과"
        elif kind=="saving" and r["limit"] is not None and amount*n>int(r["limit"]): reason="공시 한도의 적용 단위 확인 필요"
        if reason:
            excluded.append(f"{r['name']} · {reason}")
            continue
        exposure=Decimal(amount)*n if kind=="deposit" else Decimal(amount)*n*(n+1)/2
        interest=int(exposure*Decimal(str(rate))/1200)
        if kind not in picks or picks[kind]["interest_won"]<interest:
            picks[kind]={**r,"interest_won":interest}
    principal=c["capital"]+months*c["monthly"]
    estimate=principal+sum(x["interest_won"] for x in picks.values())
    return {"picks":list(picks.values()),"principal":principal,"estimate":estimate,"months":months,
            "gap":max(0,c["target"]-estimate),"excluded":list(dict.fromkeys(excluded))}
def housing_period(c,attempt):
    region=c["region"]
    month=month_for(c.get("query_month"))
    if attempt and c.get("alternate") and c["alternate"]!=region:
        region=c["alternate"]
        attempt-=1
    if attempt and c.get("query_month"):
        return None
    day=date(int(month[:4]),int(month[4:]),1)
    return region,plus_month(day,-attempt).strftime("%Y%m")
def reject_row(r,c):
    if any(r.get(k) is None for k in ("deposit","rent","area","address")):
        return "금액·면적·지번 누락"
    if r["deposit"]>c["budget"]: return "보증금 초과"
    if r["rent"]>c["rent"]: return "월세 초과"
    if r["area"]<(c.get("area") or 0): return "최소 면적 미달"
    return ""
