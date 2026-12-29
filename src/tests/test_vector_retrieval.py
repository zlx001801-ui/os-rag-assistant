import json
import os
import numpy as np
from sentence_transformers import SentenceTransformer
import faiss
from openai import OpenAI
from dotenv import load_dotenv

# 0. 设置 HuggingFace 国内镜像（防止模型下载卡住）
os.environ["HF_ENDPOINT"] = "https://hf-mirror.com"

load_dotenv()
client = OpenAI(api_key=os.getenv("DEEPSEEK_API_KEY"), base_url="https://api.deepseek.com")

# 1. 加载数据
docs = []
with open("data/教案PPT.jsonl", "r", encoding="utf-8") as f:
    for line in f:
        if line.strip():
            docs.append(json.loads(line))
print(f"加载了 {len(docs)} 条数据")

# 2. 加载 Embedding 模型
print("正在加载向量模型 BAAI/bge-small-zh-v1.5 ...")
model = SentenceTransformer("BAAI/bge-small-zh-v1.5")
print("模型加载完成")

# 3. 给所有文档生成向量
texts = [d.get("text", "") for d in docs]
print("正在生成向量...")
embeddings = model.encode(texts, normalize_embeddings=True, show_progress_bar=True)
embeddings = np.array(embeddings, dtype="float32")
print("向量形状:", embeddings.shape)

# 4. 建 FAISS 索引（内积等价于归一化后的余弦相似度）
index = faiss.IndexFlatIP(embeddings.shape[1])
index.add(embeddings)
print("向量库条数:", index.ntotal)

# 5. 向量检索函数
def vector_retrieve(query, top_k=3):
    q_vec = model.encode([query], normalize_embeddings=True)
    q_vec = np.array(q_vec, dtype="float32")
    scores, indices = index.search(q_vec, top_k)
    results = []
    for score, idx in zip(scores[0], indices[0]):
        if idx == -1:
            continue
        results.append((float(score), docs[idx]))
    return results

# 6. 拼 Prompt 生成
PROMPT_TEMPLATE = """你是一个操作系统课程答疑助手。请遵守以下规则：
1. 如果用户问的是本课程的考核要求、作业截止时间、课件出处、习题位置等课程专属信息，你必须严格依据下面提供的课程资料回答；资料里没有相关内容时，直接回答“根据现有课程资料无法确定”，不要编造。
2. 如果用户问的是操作系统的通用知识点，可以结合你自己的通用知识正常回答。
3. 如果回答用到了课程资料，请在回答末尾注明依据来自哪份资料。

课程资料：
{context}

用户问题：{question}
"""

def answer(question):
    hits = vector_retrieve(question, top_k=3)
    context = "\n\n".join(
        f"【资料{i+1}：{d.get('source', '未知')}】\n{d.get('text', '')}"
        for i, (_, d) in enumerate(hits)
    )
    prompt = PROMPT_TEMPLATE.format(context=context, question=question)
    resp = client.chat.completions.create(
        model="deepseek-chat",
        messages=[{"role": "user", "content": prompt}],
    )
    return resp.choices[0].message.content, hits

if __name__ == "__main__":
    tests = [
        "进程和线程的区别是什么？",
        "死锁的四个必要条件是什么？",
        "课程总评成绩怎么算？",
    ]
    for q in tests:
        print("=" * 60)
        print("问题：", q)
        ans, hits = answer(q)
        print("检索到片段数：", len(hits))
        for score, d in hits:
            print(f"  相似度={score:.3f} | 来源={d.get('source')} | {d.get('text','')[:80]}")
        print("回答：", ans)