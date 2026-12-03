"""키 없이 자금 도구와 세션 로거를 독립 실행해 JSON 검증 기록을 출력한다."""
import json
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["DATA_MODE"] = "demo"
from backend import providers, settings, storage
from backend.tools import Registry


def verify():
    checks = []
    trace = []
    def check(item, condition):
        checks.append({"item": item, "status": "통과" if condition else "실패"})
    def record(kind, name, detail):
        trace.append({"event": kind, "name": name, "detail": detail})

    registry = Registry(record)
    for tool in ("deposits", "installments"):
        rows = registry.call(tool)
        check(tool + " 정상 응답", rows["ok"] and bool(rows["data"]["items"]))
        item = rows["data"]["items"][0]["id"]
        detail = registry.call("product_detail", product_id=item)
        check(tool + " 목록 ID로 상세 조회", detail["ok"] and bool(detail["data"]["options"]))
        registry.call("product_detail", product_id=item)
        check(tool + " 동일 인자 재사용", trace[-1]["event"] == "cache")
        bad = registry.call(tool, group="invalid")
        check(tool + " 인자 검증", bad.get("error", {}).get("code") == "INVALID_DATA")
    bad = registry.call("product_detail", product_id="")
    check("상세 조회 입력 검증", bad.get("error", {}).get("code") == "INVALID_DATA")
    with patch.object(providers, "MODE", "live"), patch.dict(os.environ, {"FSS_KEY": ""}):
        result = Registry(record).call("deposits")
        check("키 누락 오류 반환", result.get("error", {}).get("code") == "MISSING_KEY")
    with tempfile.TemporaryDirectory() as tmp, patch.object(settings, "DB", Path(tmp) / "test.sqlite"):
        storage.init()
        bus = storage.EventBus()
        bus.publish({"event": "enter"})
        check("구독자 없는 발행", not storage.read("SELECT id FROM logs"))
        bus.subscribers.append(storage.LoggingAgent())
        for session in ("session-a", "session-b"):
            for event in trace:
                bus.publish(dict(event, session=session, run=session))
        for session in ("session-a", "session-b"):
            rows = storage.read("SELECT payload FROM logs WHERE session=? ORDER BY id", (session,))
            saved = [json.loads(row["payload"]) for row in rows]
            check(session + " 로거 수집·순서·세션 분리", saved == [dict(e, session=session, run=session) for e in trace])
    return {"mode": "도구 및 로거 단위 검증 · 데모 응답과 키 누락 입력", "checks": checks, "events": trace}


if __name__ == "__main__":
    result = verify()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    sys.exit(any(c["status"] == "실패" for c in result["checks"]))
