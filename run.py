"""Run either individual assignment or both from the same source tree."""
import argparse,os
from pathlib import Path
from dotenv import load_dotenv
import uvicorn

if __name__=="__main__":
    parser=argparse.ArgumentParser(description="이음집 개발 서버")
    parser.add_argument("--agent",choices=["savings","housing","both"])
    parser.add_argument("--mode",choices=["demo","live"])
    parser.add_argument("--port",type=int,default=8000)
    args=parser.parse_args()
    os.chdir(Path(__file__).resolve().parent)
    load_dotenv()
    if args.agent: os.environ["PLANNER_SCOPE"]=args.agent
    if args.mode: os.environ["DATA_MODE"]=args.mode
    scope=os.getenv("PLANNER_SCOPE","both")
    mode=os.getenv("DATA_MODE","demo")
    os.environ.setdefault("PLANNER_DB",f"data/{scope}-{mode}.sqlite3")
    uvicorn.run("backend.main:app",host="127.0.0.1",port=args.port)
