"""Explicit opt-in probes; no model calls during pytest or import."""
import argparse
import json
from core.config import course_config, build_model


def connectivity(client, model):
    ids=[m.id for m in client.models.list().data]
    print('MODELS:',ids)
    if model not in ids: raise ValueError('configured model not in list')
    r=client.chat.completions.create(model=model,messages=[{'role':'user','content':'Reply with exactly API_OK.'}],temperature=0,max_tokens=256)
    text=r.choices[0].message.content or ''
    if 'API_OK' not in text: raise ValueError('API_OK not found in answer')
    print('TEXT: PASS')


def capabilities(client, model):
    tool={'type':'function','function':{'name':'lookup_demo','description':'Return demo code for Taipei. You must call this to learn the code.','parameters':{'type':'object','properties':{'city':{'type':'string'}},'required':['city'],'additionalProperties':False}}}
    result={}
    try:
        r=client.chat.completions.create(model=model,messages=[{'role':'user','content':'Use lookup_demo to look up the code for Taipei. Call the tool now.'}],tools=[tool],tool_choice='auto',parallel_tool_calls=False,temperature=0,max_tokens=512)
        calls=r.choices[0].message.tool_calls or []
        result['TOOL_AUTO']=any(c.function.name=='lookup_demo' and json.loads(c.function.arguments)=={'city':'Taipei'} for c in calls)
    except Exception as e: result['TOOL_AUTO']=type(e).__name__
    try:
        r=client.chat.completions.create(model=model,messages=[{'role':'user','content':'Return JSON with only the field ok set to true.'}],response_format={'type':'json_schema','json_schema':{'name':'probe','strict':True,'schema':{'type':'object','properties':{'ok':{'type':'boolean'}},'required':['ok'],'additionalProperties':False}}},temperature=0,max_tokens=512)
        result['JSON_SCHEMA']=json.loads(r.choices[0].message.content or '')=={'ok':True}
    except Exception as e: result['JSON_SCHEMA']=type(e).__name__
    for k,v in result.items(): print(k+':', 'PASS' if v is True else ('FAIL' if v is False else 'FAIL '+str(v)))
    return result['TOOL_AUTO'] is True and result['JSON_SCHEMA'] is True


def sdk_probe(settings):
    from agents import Agent, Runner, function_tool, RunConfig, ModelSettings
    executed=[]
    @function_tool
    def lookup_demo(city: str) -> str:
        """Look up the demo code for a city."""
        executed.append(city)
        return 'TAIPEI_DEMO_42'
    a=Agent(name='Course API Probe',model=build_model(settings),tools=[lookup_demo],instructions='Call lookup_demo with city Taipei before answering. Return the code from the tool.',model_settings=ModelSettings(parallel_tool_calls=False,max_tokens=512))
    r=Runner.run_sync(a,'What is the code for Taipei?',max_turns=3,run_config=RunConfig(tracing_disabled=True))
    passed=bool(executed) and 'TAIPEI_DEMO_42' in str(r.final_output)
    print('SDK_TOOL_EXECUTION:', 'PASS' if passed else 'FAIL')
    return passed


def main():
    p=argparse.ArgumentParser(); p.add_argument('stage',choices=['connectivity','capabilities','sdk']); args=p.parse_args()
    try:
        settings=course_config()
        print('MODEL:',settings.model,'STAGE:',args.stage)
        if args.stage=='sdk': return 0 if sdk_probe(settings) else 1
        from openai import OpenAI
        with OpenAI(base_url=settings.base_url,api_key=settings.api_key,timeout=settings.timeout,max_retries=0) as client:
            if args.stage=='connectivity': connectivity(client,settings.model); return 0
            return 0 if capabilities(client,settings.model) else 1
    except Exception as e:
        status=getattr(e,'status_code',None)
        print('FAILED:',type(e).__name__,f'HTTP {status}' if isinstance(status,int) else '')
        return 1

if __name__=='__main__': raise SystemExit(main())
