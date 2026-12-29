import os
from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()
api_key = os.getenv("DEEPSEEK_API_KEY")

if not api_key:
    print("没读到 DEEPSEEK_API_KEY，请检查 .env 是否在项目根目录、变量名是否一致")
    exit()

client = OpenAI(api_key=api_key, base_url="https://api.deepseek.com")

print("正在调用 DeepSeek...")
resp = client.chat.completions.create(
    model="deepseek-chat",
    messages=[
        {"role": "user", "content": "用一句话解释什么是操作系统的进程"}
    ]
)

print("回答：")
print(resp.choices[0].message.content)