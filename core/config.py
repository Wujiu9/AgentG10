import os
from dotenv import load_dotenv

def model_name():
    load_dotenv()
    if not os.getenv('OPENAI_API_KEY') or not os.getenv('OPENAI_MODEL'):
        raise ValueError('請在本機 .env 設定 OPENAI_API_KEY 與 OPENAI_MODEL')
    return os.environ['OPENAI_MODEL']
