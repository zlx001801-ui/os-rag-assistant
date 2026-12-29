import json

path = "../../data/教案PPT.jsonl"

total = 0
bad_json = 0
replacement_char = 0
samples = []

with open(path, "r", encoding="utf-8") as f:
    for i, line in enumerate(f, 1):
        total += 1
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except Exception as e:
            bad_json += 1
            if bad_json <= 3:
                print(f"第{i}行 JSON 错误:", e)
            continue

        text = obj.get("text", "")
        if "\ufffd" in text:
            replacement_char += 1
            if len(samples) < 5:
                samples.append((i, obj.get("source"), text[:120]))

print("总行数:", total)
print("JSON解析失败行数:", bad_json)
print("含替换符(乱码)行数:", replacement_char)
print("乱码样例:")
for i, src, txt in samples:
    print(f"  行{i} | {src} | {txt}")