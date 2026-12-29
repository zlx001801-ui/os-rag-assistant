import json

docs = []
with open("../../data/教案PPT.jsonl", "r", encoding="utf-8") as f:
    for line in f:
        if line.strip():
            docs.append(json.loads(line))

# 直接看 PPT 里有没有这些词
for kw in ["进程", "线程", "死锁", "调度", "内存"]:
    hits = [d for d in docs if kw in d.get("text", "")]
    print(f"包含「{kw}」的条数: {len(hits)}")
    if hits:
        print("  例子:", hits[0].get("source"), "|", hits[0].get("text", "")[:100])