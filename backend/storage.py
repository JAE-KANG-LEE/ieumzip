from contextlib import contextmanager
from datetime import datetime, timezone
import json, sqlite3
from uuid import uuid4
from . import settings

@contextmanager
def db():
    settings.DB.parent.mkdir(exist_ok=True, parents=True)
    con=sqlite3.connect(settings.DB, timeout=15)
    con.row_factory=sqlite3.Row
    try:
        with con:
            yield con
    finally:
        con.close()

def init():
    with db() as c:
        c.executescript("""
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS plans(id TEXT PRIMARY KEY,domain TEXT,title TEXT,start TEXT,end TEXT,notes TEXT,created TEXT);
        CREATE TABLE IF NOT EXISTS logs(id INTEGER PRIMARY KEY,session TEXT,run TEXT,payload TEXT);
        CREATE INDEX IF NOT EXISTS logs_session ON logs(session,id);
        CREATE TABLE IF NOT EXISTS memory(session TEXT,domain TEXT,payload TEXT, PRIMARY KEY(session,domain));
        """)
def utc():
    return datetime.now(timezone.utc).isoformat()
def read(sql,args=()):
    with db() as c:
        return [dict(r) for r in c.execute(sql,args)]
def write(sql,args=()):
    with db() as c:
        return c.execute(sql,args).rowcount
def save_plan(plan, pid=None):
    new=pid is None
    pid=pid or str(uuid4())
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        args=(plan.domain,plan.title,plan.start.isoformat(),plan.end.isoformat(),plan.notes)
        if new:
            c.execute("INSERT INTO plans VALUES(?,?,?,?,?,?,?)",(pid,*args,utc()))
        elif not c.execute("UPDATE plans SET domain=?,title=?,start=?,end=?,notes=? WHERE id=?",(*args,pid)).rowcount:
            return None
        conflicts=c.execute("SELECT id,title FROM plans WHERE id!=? AND start<? AND end>? ORDER BY start",(pid,args[3],args[2])).fetchall()
        return {"plan":dict(c.execute("SELECT * FROM plans WHERE id=?",(pid,)).fetchone()),"overlaps":[dict(r) for r in conflicts]}
def previous(session,domain):
    rows=read("SELECT payload FROM memory WHERE session=? AND domain=?",(session,domain))
    return json.loads(rows[0]["payload"]) if rows else {}
def remember(session,domain,obj):
    write("INSERT OR REPLACE INTO memory VALUES(?,?,?)",(session,domain,json.dumps(obj,ensure_ascii=False)))
class EventBus:
    def __init__(self):
        self.subscribers=[]
    def publish(self,event):
        for subscriber in self.subscribers:
            try:
                subscriber(event)
            except Exception:
                # Execution and the in-request trace must survive a logger outage.
                continue
class LoggingAgent:
    def __call__(self,event):
        if event["event"]=="exit" and event["name"]=="respond":
            from .advanced import inspect_run
            rows=read("SELECT payload FROM logs WHERE session=? AND run=? ORDER BY id",(event["session"],event["run"]))
            issues=inspect_run([json.loads(row["payload"]) for row in rows])
            report={"issues":issues}
            if issues and settings.MODE=="live":
                try:
                    from .brain import model
                    report["diagnosis"]=str(model().invoke("다음 실행 경고의 가능한 원인을 한 문장으로 설명하세요. "+str(issues)).content)[:500]
                except Exception:
                    report["diagnosis"]="모델 진단을 가져오지 못했습니다."
            if issues:
                event["detail"]["실행 점검"]=report
        write("INSERT INTO logs(session,run,payload) VALUES(?,?,?)",(event["session"],event["run"],json.dumps(event,ensure_ascii=False)))
