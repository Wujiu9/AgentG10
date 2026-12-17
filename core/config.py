"""Course-only LLM configuration; never falls back to the commercial API."""
import os
from dataclasses import dataclass, field
from urllib.parse import urlsplit
from dotenv import load_dotenv

COURSE_HOSTS = {'140.114.84.178', '140.114.84.58', '140.114.25.128', '127.0.0.1', 'localhost'}

@dataclass(frozen=True)
class CourseConfig:
    base_url: str
    api_key: str = field(repr=False)
    model: str
    timeout: float
    output_mode: str


def course_config():
    load_dotenv()
    url = os.getenv('LLM_BASE_URL', '').strip().rstrip('/')
    key = os.getenv('LLM_API_KEY', '').strip()
    model = os.getenv('LLM_MODEL', '').strip()
    mode = os.getenv('LLM_OUTPUT_MODE', 'text').strip()
    try:
        u = urlsplit(url)
        valid = (u.scheme in ('http', 'https') and u.hostname in COURSE_HOSTS
                 and u.port == 8000 and u.path == '/v1' and not u.username
                 and not u.password and not u.query and not u.fragment)
    except ValueError:
        valid = False
    if not valid or not key or not model:
        raise ValueError('請設定課程 LLM_BASE_URL、LLM_API_KEY、LLM_MODEL；不會使用商業 API')
    timeout = float(os.getenv('LLM_TIMEOUT', '120'))
    if not 0 < timeout <= 300 or mode not in ('text', 'schema'):
        raise ValueError('LLM_TIMEOUT 須在 0～300 秒內，LLM_OUTPUT_MODE 須為 text 或 schema')
    return CourseConfig(url, key, model, timeout, mode)


def build_model(settings):
    from openai import AsyncOpenAI
    from agents import OpenAIChatCompletionsModel, set_tracing_disabled
    set_tracing_disabled(True)
    client = AsyncOpenAI(base_url=settings.base_url, api_key=settings.api_key,
                         timeout=settings.timeout, max_retries=0)
    return OpenAIChatCompletionsModel(model=settings.model, openai_client=client)
