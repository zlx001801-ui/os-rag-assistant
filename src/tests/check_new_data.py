import os, json, glob

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DATA_DIR = os.path.join(BASE_DIR, "data")

for path in glob.glob(os.path.join(DATA_DIR, "*.jsonl")):
    print("=" * 60)
    print("文件:", os.path.basename(path))
    n = 0
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            n += 1
            if n <= 2:
                obj = json.loads(line)
                print("  doc_type:", obj.get("doc_type"))
                print("  source:", obj.get("source"))
                print("  text:", str(obj.get("text", ""))[:100])
    print("总条数:", n)