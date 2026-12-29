import json, os, glob
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
import numpy as np
from sentence_transformers import SentenceTransformer
import faiss
from openai import OpenAI
from dotenv import load_dotenv

os.environ["HF_ENDPOINT"] = "https://hf-mirror.com"
load_dotenv()

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE_DIR, "data")

# 1. 合并读取所有 jsonl
docs = []
for path in glob.glob(os.path.join(DATA_DIR, "*.jsonl")):
    print("读取:", os.path.basename(path))
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                docs.append(json.loads(line))
print("总条数:", len(docs))
from collections import Counter
print("类型分布:", Counter(d.get("doc_type") for d in docs))

# 2. 向量化
print("加载向量模型...")
model = SentenceTransformer("BAAI/bge-small-zh-v1.5", local_files_only=True)
texts = [d.get("text", "") for d in docs]
embeddings = model.encode(texts, normalize_embeddings=True, show_progress_bar=True)
embeddings = np.array(embeddings, dtype="float32")
index = faiss.IndexFlatIP(embeddings.shape[1])
index.add(embeddings)
print("向量库条数:", index.ntotal)

# 3. 检索
def retrieve(query, top_k=20):
    q = model.encode([query], normalize_embeddings=True)
    q = np.array(q, dtype="float32")
    scores, indices = index.search(q, top_k)
    out = []
    for s, i in zip(scores[0], indices[0]):
        if i != -1:
            out.append((float(s), docs[i]))
    return out

# 4. 生成
client = OpenAI(api_key=os.getenv("DEEPSEEK_API_KEY"), base_url="https://api.deepseek.com")

PROMPT = """你是一个操作系统课程答疑助手。请遵守以下规则：
1. 如果问的是本课程的考核要求、作业截止时间、课件出处、习题位置等课程专属信息，必须严格依据提供的课程资料回答；资料没有就回答“根据现有课程资料无法确定”。
2. 如果问的是操作系统通用知识点，可以结合你自己的通用知识正常回答，但优先参考资料。
3. 3. 回答末尾请注明：知识点出处（课件来源）以及对应复习题。如果有 quiz 片段命中，请按“题目 + 全部选项 + 答案”的格式列出 3~5 道，不要省略选项；没有就写“未检索到对应习题”。

【课件片段】
{slides}

【习题片段】
{quizzes}

用户问题：{question}
"""

def answer(question):
    hits = retrieve(question, top_k=20)

    slide_docs = [d for _, d in hits if d.get("doc_type") == "slide"][:5]
    quiz_docs = [d for _, d in hits if d.get("doc_type") == "quiz"][:8]

    slide_ctx = "\n".join(
        f"- {d.get('source')}: {d.get('text')}" for d in slide_docs
    ) if slide_docs else "（未检索到相关课件片段）"

    def format_quiz(d):
        q = d.get("question", "")
        opts = d.get("options", {})
        opt_str = " ".join(f"{k}. {v}" for k, v in opts.items())
        ans = d.get("answer", "")
        return f"- {d.get('source')}: {q} 选项：{opt_str} 答案：{ans}"

    quiz_ctx = "\n".join(format_quiz(d) for d in quiz_docs) if quiz_docs else "（未检索到相关习题）"

    prompt = PROMPT.format(slides=slide_ctx, quizzes=quiz_ctx, question=question)
    resp = client.chat.completions.create(
        model="deepseek-chat",
        messages=[{"role": "user", "content": prompt}],
    )
    return resp.choices[0].message.content, hits

if __name__ == "__main__":
    tests = [
        "进程是什么？",
    ]
    for q in tests:
        print("=" * 60)
        print("问题:", q)
        ans, hits = answer(q)
        print("命中类型:", Counter(d.get("doc_type") for _, d in hits))
        for s, d in hits:
            print(f"  {s:.3f} | {d.get('doc_type')} | {d.get('source')} | {d.get('text','')[:60]}")
        print("回答:\n", ans)