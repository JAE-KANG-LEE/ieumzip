"""Exercise the real LangChain/OpenAI SDK against an in-memory HTTP transport."""
import json,sys
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
from langchain_openai import ChatOpenAI
import httpx
from backend import brain
from backend.tools import Registry

class LiveProtocol(TestCase):
    def test_model_analysis_selection_and_followup(self):
        seen=[]
        def reply(req):
            payload=json.loads(req.content)
            tools=payload["tools"]
            name=tools[0]["function"]["name"]
            args={"Analysis":{"intent":"plan","changes":{"monthly":400000},"reason":"월 저축액 변경"},
                  "deposits":{"group":"020000"},"ResponseChoice":{"focus":"budget"}}[name]
            seen.append(name)
            body={"id":"chatcmpl-test","object":"chat.completion","created":1,"model":"transport-test",
                  "choices":[{"index":0,"finish_reason":"tool_calls","message":{"role":"assistant","content":None,
                  "tool_calls":[{"id":"call-test","type":"function","function":{"name":name,"arguments":json.dumps(args)}}]}}]}
            return httpx.Response(200,json=body)
        with httpx.Client(transport=httpx.MockTransport(reply)) as client:
            llm=ChatOpenAI(api_key="test-only",base_url="https://mock.invalid/v1",model="transport-test",http_client=client,max_retries=0)
            with patch.object(brain,"MODE","live"),patch.object(brain,"model",return_value=llm):
                intent,delta,reason=brain.analyze("월 저축액을 40만원으로",{},"savings")
                self.assertEqual((intent,delta),("plan",{"monthly":400000}))
                plan,_=brain.select_tools("예금 목록만",{},["deposits"],Registry(lambda *args:None),"savings",0)
                self.assertEqual(plan,["deposits"])
                f,_=brain.followup("계획","savings",{"matched":False,"stop_reason":"상한"})
                self.assertEqual(f,"budget")
                self.assertEqual(len(seen),3)
