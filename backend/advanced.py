import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
import requests
from . import settings, storage
from .providers import ToolError

def inspect_run(events):
    issues, calls = [], set()
    plan = None
    replans = 0
    for event in events:
        detail = event["detail"]
        name = event["name"]
        if name == "도구 계획":
            plan = detail.get("order", [])
        if event["event"] == "replan":
            replans += 1
        if event["event"] == "tool_request":
            key = (name,json.dumps(detail,sort_keys=True))
            if key in calls:
                issues.append("동일 입력으로 도구 반복 호출 · "+name)
            if plan is not None and name not in plan:
                issues.append("계획에 없는 도구 호출 · "+name)
            calls.add(key)
    if replans >= 2:
        issues.append(f"재계획 {replans}회 반복")
    return list(dict.fromkeys(issues))

def lookup_notes(query):
    import chromadb
    path = os.getenv("RAG_DB_PATH")
    collection = os.getenv("RAG_COLLECTION")
    if not path or not Path(path).is_dir() or not collection:
        raise ToolError("NO_INDEX","연결된 2회차 자료 색인이 없습니다.")
    index = chromadb.PersistentClient(path=path).get_collection(collection)
    count = index.count()
    if not count:
        raise ToolError("NO_INDEX","연결한 자료집에 문서가 없습니다.")
    result = index.query(query_texts=[query],n_results=min(3,count))
    lines = []
    for doc, meta, ident in zip(result["documents"][0],result["metadatas"][0],result["ids"][0]):
        lines.append(str((meta or {}).get("source") or ident)+" · "+str(doc)[:450])
    return "\n".join(lines)

def calendar_request(method, suffix="", **kwargs):
    token = os.getenv("GOOGLE_CALENDAR_ACCESS_TOKEN")
    if not token:
        raise ValueError("Google Calendar 사용 권한이 있는 액세스 토큰이 필요합니다.")
    response = requests.request(method,"https://www.googleapis.com/calendar/v3/calendars/primary/events"+suffix,
                                headers={"Authorization":"Bearer "+token},timeout=12,**kwargs)
    if response.status_code==409 and method=="POST":
        return calendar_request("GET","/"+kwargs["json"]["id"])
    if not response.ok:
        raise ValueError("Google Calendar 인증·권한 또는 일정 정보를 확인하세요.")
    return response.json()

def calendar_agenda():
    now=datetime.now(timezone.utc)
    data=calendar_request("GET",params={"timeMin":now.isoformat(),"timeMax":(now+timedelta(days=30)).isoformat(),
                                       "singleEvents":"true","orderBy":"startTime","maxResults":50})
    return [item.get("summary","일정")+" · "+str(item["start"].get("dateTime") or item["start"].get("date")) for item in data.get("items",[])]

def calendar_save(pid):
    rows=storage.read("SELECT title,start,end FROM plans WHERE id=?",(pid,))
    if not rows: raise ValueError("저장한 계획을 찾을 수 없습니다.")
    plan=rows[0]
    payload={"id":pid.replace("-",""),"summary":plan["title"]}
    for key in ("start","end"):
        payload[key]={"dateTime":plan[key],"timeZone":"Asia/Seoul"}
    busy=calendar_request("GET",params={"timeMin":plan["start"]+"+09:00" if len(plan["start"])==19 else datetime.fromisoformat(plan["start"]).replace(tzinfo=timezone(timedelta(hours=9))).isoformat(),
                                       "timeMax":datetime.fromisoformat(plan["end"]).replace(tzinfo=timezone(timedelta(hours=9))).isoformat(),
                                       "singleEvents":"true","maxResults":250})
    if any(item.get("id")!=payload["id"] and item.get("transparency")!="transparent" and item.get("status")!="cancelled" for item in busy.get("items",[])):
        raise ToolError("OVERLAP","Google 캘린더에 겹치는 일정이 있습니다. 시간을 조정한 후 등록하세요.")
    return calendar_request("POST",json=payload)["id"]
