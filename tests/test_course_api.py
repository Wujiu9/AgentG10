import pytest
from core import config
from travel_agents.planner_agent import parse_draft
from tests.test_agents import draft, evidence, request

@pytest.fixture
def env(monkeypatch):
    monkeypatch.setattr(config,'load_dotenv',lambda:None)
    for k,v in {'LLM_BASE_URL':'http://140.114.84.178:8000/v1','LLM_API_KEY':'test-key','LLM_MODEL':'qwen3-14b','LLM_TIMEOUT':'120','LLM_OUTPUT_MODE':'text'}.items(): monkeypatch.setenv(k,v)
    return monkeypatch

def test_config(env):
    c=config.course_config(); assert c.model=='qwen3-14b'; assert c.output_mode=='text'; assert 'test-key' not in repr(c)

@pytest.mark.parametrize('url',['','https://api.openai.com/v1','http://140.114.84.178:8085/v1','http://140.114.84.178:8000/v1?x=1','http://user@140.114.84.178:8000/v1'])
def test_no_fallback(env,url):
    env.setenv('LLM_BASE_URL',url); env.setenv('OPENAI_API_KEY','ignored')
    with pytest.raises(ValueError): config.course_config()

def test_missing_key(env):
    env.delenv('LLM_API_KEY'); env.setenv('OPENAI_API_KEY','ignored')
    with pytest.raises(ValueError): config.course_config()

def test_json_text():
    d=draft(); assert parse_draft(d.model_dump_json())==d
    assert parse_draft('```json\n'+d.model_dump_json()+'\n```')==d

def test_bad_json():
    with pytest.raises(ValueError): parse_draft('not a plan')

def test_sdk_course_model(env):
    pytest.importorskip('agents')
    from agents import OpenAIChatCompletionsModel, RunConfig
    from travel_agents.planner_agent import build_planner
    m=config.build_model(config.course_config()); assert isinstance(m,OpenAIChatCompletionsModel)
    a=build_planner(m,evidence(),request(),RunConfig(tracing_disabled=True),output_mode='text')
    assert a.model is m and a.output_type is str
