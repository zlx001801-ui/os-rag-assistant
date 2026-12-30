import json
import os
import glob
import numpy as np
from sentence_transformers import SentenceTransformer
import faiss
from openai import OpenAI
from dotenv import load_dotenv

# 强制离线加载模型，避免联网报错
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"

load_dotenv()

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE_DIR, "data")

# 全局只加载一次
_docs = []
_model = None
_index = None
_client = None

PROMPT = """你是一个操作系统课程答疑助手。请遵守以下规则：
1. 如果问的是本课程的考核要求、作业截止时间、课件出处、习题位置等课程专属信息，必须严格依据提供的课程资料回答；资料没有就回答“根据现有课程资料无法确定”。作业内容、布置时间、截止时间与提交方式严格依据作业信息回答；没有就回答‘根据现有课程资料无法确定’。
2. 如果问的是操作系统通用知识点，可以结合你自己的通用知识正常回答，但优先参考资料。
3. 回答末尾只需注明知识点出处（课件来源，如文件名#页码）。如果检索到的课件片段不足以回答，请明确说明；不要编造页码或出处。

【课件片段】
{slides}

【作业信息】
{homework}

用户问题：{question}
"""

def init_rag():
    global _docs, _model, _index, _client
    if _model is not None:
        return

    # 1. 读取数据
    docs = []
    for path in glob.glob(os.path.join(DATA_DIR, "*.jsonl")):
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    docs.append(json.loads(line))
    _docs = docs

    # 2. 模型 + 向量库
    _model = SentenceTransformer("BAAI/bge-small-zh-v1.5", local_files_only=True)
    texts = [d.get("text", "") for d in _docs]
    embeddings = _model.encode(texts, normalize_embeddings=True, show_progress_bar=False)
    embeddings = np.array(embeddings, dtype="float32")
    _index = faiss.IndexFlatIP(embeddings.shape[1])
    _index.add(embeddings)

    # 3. DeepSeek 客户端
    _client = OpenAI(api_key=os.getenv("DEEPSEEK_API_KEY"), base_url="https://api.deepseek.com")

def retrieve(query, top_k=20):
    init_rag()
    q = _model.encode([query], normalize_embeddings=True)
    q = np.array(q, dtype="float32")
    scores, indices = _index.search(q, top_k)
    out = []
    for s, i in zip(scores[0], indices[0]):
        if i != -1:
            out.append((float(s), _docs[i]))
    return out

def format_quiz(d):
    q = d.get("question", "")
    opts = d.get("options", {})
    opt_lines = "\n".join(f"  {k}. {v}" for k, v in opts.items())
    ans = d.get("answer", "")
    return f"- 来源: {d.get('source')}\n  题干: {q}\n{opt_lines}\n  答案: {ans}"

def is_course_info_question(question: str) -> bool:
    keywords = ["考核", "成绩", "总评", "占比", "分值", "截止", "作业", "提交", "学习通", "教案", "课时", "安排", "考试方式", "闭卷", "机试"]
    return any(k in question for k in keywords)

def answer(question):
    init_rag()
    hits = retrieve(question, top_k=20)

    slide_docs = [d for _, d in hits if d.get("doc_type") == "slide"][:6]
    homework_docs = [d for _, d in hits if d.get("doc_type") == "homework"][:3]

    # 关键词兜底：问题里出现“作业/学习通/截止/提交”时，把全部作业都纳入上下文
    if any(k in question for k in ["作业", "学习通", "截止", "提交"]):
        all_homework = [d for d in _docs if d.get("doc_type") == "homework"]
        existing_ids = {d.get("id") for d in homework_docs}
        for d in all_homework:
            if d.get("id") not in existing_ids:
                homework_docs.append(d)

    slide_ctx = "\n".join(
        f"- {d.get('source')}: {d.get('text')}" for d in slide_docs
    ) if slide_docs else "（未检索到相关课件片段）"

    homework_ctx = "\n".join(
        f"- {d.get('source')}: {d.get('text')}" for d in homework_docs
    ) if homework_docs else "（未检索到作业信息）"

    prompt = PROMPT.format(slides=slide_ctx, homework=homework_ctx, question=question)

    resp = _client.chat.completions.create(
        model="deepseek-chat",
        messages=[{"role": "user", "content": prompt}],
        temperature=0.2,
    )
    text = resp.choices[0].message.content
    return text, hits