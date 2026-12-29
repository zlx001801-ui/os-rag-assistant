import json, glob, os
from collections import Counter

for path in glob.glob("data/*.jsonl"):
    print("文件:", os.path.basename(path))
    types = Counter()
    hits = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            obj = json.loads(line)
            types[obj.get("doc_type")] += 1
            text = str(obj.get("text", ""))
            if "作业" in text or "截止" in text or "学习通" in text:
                if len(hits) < 5:
                    hits.append(obj)
    print("类型分布:", types)
    for h in hits:
        print("  ", h.get("doc_type"), "|", h.get("source"), "|", h.get("text", "")[:100])