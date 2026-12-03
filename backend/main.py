import json
import os
from contextlib import asynccontextmanager
from threading import Lock
from uuid import UUID
from fastapi import FastAPI,HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.openapi.docs import get_swagger_ui_html
from . import settings,storage
from .agent import Run
from .models import Chat,Plan
from .tools import Registry

@asynccontextmanager
async def lifespan(app):
    storage.init()
    yield
app=FastAPI(title="이음집 · 이사 계획 API",lifespan=lifespan,docs_url=None,redoc_url=None)
app.add_middleware(CORSMiddleware,allow_origins=["http://localhost:5500","http://127.0.0.1:5500"],allow_methods=["*"],allow_headers=["Content-Type"])
bus=storage.EventBus()
if os.getenv("ENABLE_LOGGER","1")!="0": bus.subscribers.append(storage.LoggingAgent())
locks=[Lock() for _ in range(64)]
@app.exception_handler(RequestValidationError)
async def invalid(req,error):
    return JSONResponse({"detail":"입력값의 형식이나 범위를 확인하세요."},status_code=422)
def one(value):
    if not value: raise HTTPException(404,"기록을 찾을 수 없습니다.")
    return value
@app.get("/api/config")
def config():
    return {"mode":settings.MODE,"scope":settings.SCOPE,"regions":list(settings.REGIONS),"today":settings.today().isoformat(),"limit":settings.LIMIT}
@app.get("/api/tools")
def tools():
    registry=Registry(lambda *args:None)
    return [{**x["function"],"output":registry.items[x["function"]["name"]].output,"type":("local" if x["function"]["name"] in {"reference_notes","calendar_list","calendar_save"} else "external")} for x in registry.catalog()]
@app.post("/api/chat")
def chat(body:Chat):
    if settings.SCOPE not in ("both",body.domain): raise HTTPException(400,"이 실행 모드에서 지원하지 않는 플래너입니다.")
    with locks[body.session.int%len(locks)]: return Run(body,bus).run()
@app.get("/api/plans")
def plans(): return storage.read("SELECT * FROM plans ORDER BY start,id")
@app.post("/api/plans",status_code=201)
def create(body:Plan): return storage.save_plan(body)
@app.get("/api/plans/{pid}")
def detail(pid:UUID): return one(storage.read("SELECT * FROM plans WHERE id=?",(str(pid),)))[0]
@app.put("/api/plans/{pid}")
def update(pid:UUID,body:Plan): return one(storage.save_plan(body,str(pid)))
@app.delete("/api/plans/{pid}")
def delete(pid:UUID): return {"deleted":one(storage.write("DELETE FROM plans WHERE id=?",(str(pid),)))}
@app.get("/api/logs")
def logs():
    return storage.read("SELECT session,COUNT(*) AS events,COUNT(DISTINCT run) AS runs,MAX(id) AS latest FROM logs GROUP BY session ORDER BY latest DESC")
@app.get("/api/logs/{sid}")
def log(sid:UUID):
    return [json.loads(x["payload"]) for x in one(storage.read("SELECT payload FROM logs WHERE session=? ORDER BY id",(str(sid),)))]
@app.delete("/api/logs/{sid}")
def drop(sid:UUID):
    with locks[sid.int%len(locks)]:
        return {"deleted":one(storage.write("DELETE FROM logs WHERE session=?",(str(sid),)))}
@app.get("/api/calendar")
def calendar_list():
    result=Registry(lambda *args:None).call("calendar_list")
    if not result["ok"]: raise HTTPException(400,"캘린더 연결 및 권한을 확인하세요.")
    return {"items":result["data"]["events"]}

@app.post("/api/plans/{pid}/calendar")
def calendar_register(pid:UUID):
    result=Registry(lambda *args:None).call("calendar_save",plan_id=str(pid))
    if not result["ok"]: raise HTTPException(400,result["error"]["message"] if result["error"]["code"]=="OVERLAP" else "저장한 계획과 캘린더 권한을 확인하세요.")
    return result["data"]

app.mount("/api-doc-assets",StaticFiles(directory=settings.ROOT/"frontend"/"vendor"/"swagger"),name="swagger-assets")
@app.get("/docs",include_in_schema=False)
def swagger():
    return get_swagger_ui_html(openapi_url="/openapi.json",title="이음집 API",swagger_js_url="/api-doc-assets/swagger-ui-bundle.js",swagger_css_url="/api-doc-assets/swagger-ui.css",swagger_favicon_url="/api-doc-assets/favicon-32x32.png")
app.mount("/",StaticFiles(directory=settings.ROOT/"frontend",html=True),name="ui")
