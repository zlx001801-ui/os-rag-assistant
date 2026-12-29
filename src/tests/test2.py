import json, os

# 自动找到项目根目录（src 的上一级）
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE_DIR, "data")

print("当前数据目录：", DATA_DIR)
print("目录存在吗：", os.path.exists(DATA_DIR))

for name in os.listdir(DATA_DIR):
    if name.endswith(".jsonl"):
        path = os.path.join(DATA_DIR, name)
        print("=" * 40, name)
        with open(path, "r", encoding="utf-8") as f:
            for i, line in enumerate(f):
                if i >= 3:
                    break
                obj = json.loads(line)
                print(obj)
    if name.endswith(".jsonl"):
        path = os.path.join(DATA_DIR, name)
        print("=" * 40, name)
        with open(path, "r", encoding="utf-8") as f:
            for i, line in enumerate(f):
                if i >= 3: break
                obj = json.loads(line)
                print(obj)