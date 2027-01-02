# -*- coding: utf-8 -*-
"""操作系统课程语料切分脚本（章节适配分块 + 操作系统术语保护）。

位置：src/data_preprocess/chunk.py（仓库内相对路径，无写死的本地绝对路径）
输入：data/processed/corpus_clean.jsonl
输出：data/processed/chunks.jsonl（--out 可指定其他路径），每行一块，字段统一为：
      chunk_id  唯一编号
      text      拼接/切分后的正文
      chapter   {"module": str, "unit": str}
      sources   来源列表（合并多条时保留全部，统一为 文件名#p页码，供 B 做引用标注）
      pages     与 sources 一一对应的页码列表（整数）；教案题目为 [null]
      doc_type  "slide" / "exercise"
      length    正文字符数

运行（在项目根目录执行）：
  python src/data_preprocess/chunk.py --size 400 --overlap 60 --out data/processed/chunks.jsonl
  python src/data_preprocess/chunk.py --size 300 --overlap 50 --out data/processed/chunks_300.jsonl
"""
import argparse
import json
import os
import re


def find_root():
    """从脚本所在目录向上查找 config.json，定位项目根目录（不依赖绝对路径）。"""
    p = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.isfile(os.path.join(p, "config.json")):
            return p
        up = os.path.dirname(p)
        if up == p:
            raise FileNotFoundError("向上未找到 config.json，请确认脚本位于项目目录内")
        p = up


ROOT = find_root()
with open(os.path.join(ROOT, "config.json"), encoding="utf-8") as f:
    CFG = json.load(f)

# OS 术语表：硬切时避免把这些词从中间劈开（可按课程重点自行增删）
OS_TERMS = [
    "进程同步", "进程互斥", "临界资源", "临界区", "信号量", "生产者", "消费者",
    "处理机调度", "死锁", "银行家算法", "请求分页", "页面置换", "抖动", "工作集",
    "连续分配", "分页存储", "分段存储", "虚拟存储器", "地址变换", "快表",
    "设备控制器", "缓冲区", "磁盘调度", "文件目录", "文件保护", "空闲表", "位示图",
]
SENT_END = "。；！？.!?;"


def load_corpus(path):
    """逐行读取 jsonl。"""
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in line_iter(f)]


def line_iter(f):
    for ln in f:
        if ln.strip():
            yield ln


def group_by_unit(records):
    """按 (module, unit, doc_type) 分组，保持组内原始顺序，防止跨章节合并。"""
    groups = {}
    for r in records:
        key = (r["chapter"]["module"], r["chapter"]["unit"], r["doc_type"])
        groups.setdefault(key, []).append(r)
    return groups


def _safe_cut(text, pos):
    """硬切点 pos 若落在 OS 术语中间，向前/向后挪到术语边界。"""
    for term in OS_TERMS:
        for m in re.finditer(re.escape(term), text):
            if m.start() < pos < m.end():
                # 挪到该术语之前；若太靠前则挪到术语之后
                return m.start() if m.start() > 0 else m.end()
    return pos


def split_long(text, size, overlap):
    """把超长单条按句末标点切成多块，块间留 overlap；无法按句切则术语保护后硬切。"""
    chunks = []
    start = 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            # 在 [start+size//2, end] 内找最近的句末标点作为自然切点
            cut = max((text.rfind(p, start + size // 2, end) for p in SENT_END), default=-1)
            end = (cut + 1) if cut != -1 else _safe_cut(text, end)
        piece = text[start:end].strip()
        if piece:
            chunks.append(piece)
        if end >= len(text):
            break
        start = max(end - overlap, start + 1)  # 回退 overlap，保证前进
    return chunks


def pack_slide_group(group, size, overlap):
    """把同一知识单元的课件逐页文本贪心合并到不超过 size 字，产出若干块。"""
    blocks = []
    buf, sources, pages = "", [], []
    for rec in group:
        parts = split_long(rec["text"], size, overlap) if len(rec["text"]) > size else [rec["text"]]
        for p in parts:
            if buf and len(buf) + len(p) + 1 > size:
                blocks.append((buf.strip(), list(sources), list(pages)))
                # 用上一块尾部 overlap 字作为下一块开头，保留跨块上下文；
                # 若加上 p 会超 size，则放弃重叠，保证单块不超长
                tail = buf.strip()[-overlap:] if overlap > 0 else ""
                if tail and len(tail) + len(p) + 1 <= size:
                    buf = tail
                    sources = [sources[-1]] if sources else []  # 重叠文本沿用上一来源
                    pages = [pages[-1]] if pages else []
                else:
                    buf, sources, pages = "", [], []
            buf = (buf + " " + p).strip()
            sources.append(rec["source"])
            pages.append(rec.get("page"))
    if buf.strip():
        blocks.append((buf.strip(), list(sources), list(pages)))
    return blocks


def main():
    ap = argparse.ArgumentParser(description="按知识单元切分语料，输出带溯源字段的 chunks.jsonl")
    ap.add_argument("--size", type=int, default=CFG["chunk_params_reserved"]["chunk_size"],
                    help="单块最大字数，默认 400")
    ap.add_argument("--overlap", type=int, default=CFG["chunk_params_reserved"]["overlap"],
                    help="块间重叠字数，默认 60")
    ap.add_argument("--corpus", default=os.path.join(ROOT, CFG["paths"]["output"]),
                    help="输入语料路径，默认 data/processed/corpus_clean.jsonl")
    ap.add_argument("--out", default=os.path.join(ROOT, "data/processed/chunks.jsonl"),
                    help="输出块路径，默认 data/processed/chunks.jsonl")
    args = ap.parse_args()

    records = load_corpus(args.corpus)
    groups = group_by_unit(records)

    # 题目一条一块（不合并）；课件页按章节分组贪心合并并保留 sources/pages
    out = []
    for (module, unit, dtype), items in groups.items():
        if dtype == "exercise":
            for r in items:
                out.append({"text": r["text"], "chapter": r["chapter"],
                            "sources": [r["source"]], "pages": [r.get("page")],
                            "doc_type": dtype})
        else:
            for text, sources, pages in pack_slide_group(items, args.size, args.overlap):
                out.append({"text": text, "chapter": {"module": module, "unit": unit},
                            "sources": sources, "pages": pages, "doc_type": dtype})

    for i, r in enumerate(out, 1):
        r["chunk_id"] = f"chunk-{i:04d}"
        r["length"] = len(r["text"])

    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        for r in out:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    lens = [r["length"] for r in out]
    print(f"size={args.size} overlap={args.overlap} -> {len(out)} 块, "
          f"平均 {sum(lens)//len(lens)} 字, 最长 {max(lens)} 字 -> {args.out}")


if __name__ == "__main__":
    main()
