import os
from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()
api_key = os.getenv("DEEPSEEK_API_KEY")
client = OpenAI(api_key=api_key, base_url="https://api.deepseek.com")

# 先假装这是凤丹检索出来的 3 段课程资料，后面换成真的 retrieve()
FAKE_CONTEXT = """
【资料1：教案_考核方式.docx】
课程总评成绩由平时成绩（40%）和期末考试成绩（60%）组成。平时成绩包括考勤（10%）、课后作业（20%）和课堂参与（10%）。

【资料2：作业截止时间汇总.txt】
第1章作业截止时间为第3周周五23:59；第2章作业截止时间为第5周周五23:59；第3章作业截止时间为第7周周五23:59。

【资料3：PPT_第2章_进程管理.pptx】
进程是资源分配的基本单位，线程是CPU调度的基本单位。同一进程内的线程共享地址空间和文件描述符。
"""

# 这就是 Prompt 模板：区分“课程专属信息”和“通用知识点”
PROMPT_TEMPLATE = """你是一个操作系统课程答疑助手。请遵守以下规则：
1. 如果用户问的是本课程的考核要求、作业截止时间、课件出处、习题位置等课程专属信息，你必须严格依据下面提供的课程资料回答；资料里没有相关内容时，直接回答“根据现有课程资料无法确定”，不要编造。
2. 如果用户问的是操作系统的通用知识点（例如进程和线程的区别、死锁条件），可以结合你自己的通用知识正常回答。
3. 如果回答用到了课程资料，请在回答末尾注明依据来自哪份资料。

课程资料：
{context}

用户问题：{question}
"""

def answer_question(question: str) -> str:
    prompt = PROMPT_TEMPLATE.format(context=FAKE_CONTEXT, question=question)
    resp = client.chat.completions.create(
        model="deepseek-chat",
        messages=[{"role": "user", "content": prompt}],
    )
    return resp.choices[0].message.content

if __name__ == "__main__":
    tests = [
        "课程总评成绩怎么算？",
        "第2章作业什么时候截止？",
        "进程和线程的区别是什么？",
        "期末考试具体在哪天？",
    ]
    for q in tests:
        print("=" * 50)
        print("问题：", q)
        print("回答：", answer_question(q))