# -*- coding: utf-8 -*-
"""操作系统课程题库清洗脚本（6 份 .doc 题库 + 学习通作业题）。

位置：src/data_preprocess/clean_quiz.py（仓库内相对路径，无写死的本地绝对路径）
输入：data/raw/quiz/ 下的 6 份 os试题库*.doc（~~元数据 / ^^题干或答案 / A-D 选项）
      + data/processed/corpus_clean.jsonl 中的学习通作业题（沿用同一套章节归类）
输出：data/processed/quiz_clean.jsonl，每题一条 JSON，字段与主语料统一：
      id, text, chapter{module,unit}, source, doc_type="quiz", page=null
      另附题目专用字段：question, options, answer, question_type, score

运行（在项目根目录执行）：
  python src/data_preprocess/clean_quiz.py
  python src/data_preprocess/clean_quiz.py --quiz-dir data/raw/quiz --out data/processed/quiz_clean.jsonl

依赖：tencent_docx（读取旧版 .doc）；若换环境需安装对应 .doc 解析依赖
"""
import argparse
import json
import os
import re
from collections import Counter

from tencent_docx import Document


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
CFG = json.load(open(os.path.join(ROOT, "config.json"), encoding="utf-8"))

# 单选题答案行：^^A / ^^ A / ^^C
ANS_RE = re.compile(r"^`?\^\^\s*([A-D])\s*$")
# 题干标记行
STEM_RE = re.compile(r"^`?\^\^\s*(.*)$")
# 行内选项标记，如 "A、利用率    B、可靠性" 或 "D，短作业优先"
OPT_MARK = re.compile(r"(?:^|\s)([A-D])\s*[、.．，]\s*")


def norm(s):
    """去制表符、控制符与多余空白，规范中文标点间距。"""
    s = s.replace("\t", " ").replace("\r", " ").replace("`", " ")
    s = re.sub(r"[\x00-\x1f\x7f]", "", s)
    s = re.sub(r"[ \u3000]+", " ", s).strip()
    s = re.sub(r"\s*([，。；：、])\s*\1+", r"\1", s)
    return s


def module_of(unit):
    """按节号首位映射知识单元，与 clean.py 保持同一套 config 配置。"""
    if not unit:
        return "未分类"
    sec = unit.split("-")[0].split(".")[0]
    return CFG["module_by_section"].get(sec, "未分类")


def parse_line(raw, opts):
    """解析一行：拆分题干片段与选项。选项允许任意顺序、一行多个或用 \\t 分隔。

    返回题干片段列表；选项直接写入 opts。
    """
    # 优先用原始制表符分段（题库常用 \\t 分隔选项，个别题目漏掉 B、等字母标记）
    cells = [c.strip() for c in raw.replace("\r", "").split("\t") if c.strip()]
    if not cells:
        return []
    stem_parts = []
    bare_cells = []  # (位于第几个 cell, 无字母标记的文本)
    for ci, cell in enumerate(cells):
        clean_cell = norm(cell)
        if not clean_cell:
            continue
        ms = list(OPT_MARK.finditer(clean_cell))
        if ms:
            prefix = clean_cell[: ms[0].start()].strip()
            if prefix:
                stem_parts.append(prefix)
            for i, m in enumerate(ms):
                s = m.end()
                e = ms[i + 1].start() if i + 1 < len(ms) else len(clean_cell)
                content = norm(clean_cell[s:e])
                if content:
                    opts[m.group(1)] = content
        else:
            bare_cells.append((ci, clean_cell))
    # 无标记裸段暂归入题干材料；单选选项缺字母标记的情况在题块级统一处理
    for _, text in bare_cells:
        stem_parts.append(text)
    return stem_parts


def parse_block(meta, lines, source, include_answer=False):
    """解析单个题块（~~ 元数据 + ^^ 题干/答案 + 选项行），返回结构化题目字典。"""
    parts = [p.strip() for p in meta[2:].split("|")]
    qtype = parts[0] if len(parts) > 0 else ""
    unit = parts[1] if len(parts) > 1 else "教案题目"
    score = parts[3] if len(parts) > 3 else ""
    stem, opts, answer = [], {}, ""

    for raw in lines:
        line = norm(raw)
        if not line:
            continue
        m_ans = ANS_RE.match(line)
        if m_ans:
            answer = m_ans.group(1)
            continue
        m_stem = STEM_RE.match(line)
        if m_stem:
            body = norm(m_stem.group(1))
            if body:
                stem.append(body)
            continue
        stem += parse_line(raw, opts)

    question = " ".join(stem).strip()
    text = question + (" " + " ".join(f"{k}、{opts[k]}" for k in sorted(opts)) if opts else "")
    if include_answer and answer:
        text += f" 答案：{answer}"
    return {
        "chapter": {"module": module_of(unit), "unit": unit},
        "source": source,
        "doc_type": "quiz",
        "question_type": "single" if qtype == "01" else ("essay" if qtype == "02" else "unknown"),
        "score": score,
        "question": question,
        "options": opts,
        "answer": answer,
        "text": text,
        "page": None,
    }


def main():
    ap = argparse.ArgumentParser(description="清洗 6 份 .doc 题库，输出统一字段的 quiz_clean.jsonl")
    ap.add_argument("--quiz-dir", default=os.path.join(ROOT, "data", "raw", "quiz"),
                    help="6 份 os试题库*.doc 所在目录，默认 data/raw/quiz")
    ap.add_argument("--corpus", default=os.path.join(ROOT, "data/processed/corpus_clean.jsonl"),
                    help="主语料路径（复用其中学习通作业题的章节归类），默认 data/processed/corpus_clean.jsonl")
    ap.add_argument("--out", default=os.path.join(ROOT, "data/processed/quiz_clean.jsonl"),
                    help="输出 JSONL 路径，默认 data/processed/quiz_clean.jsonl")
    ap.add_argument("--include-answer", action="store_true", help="是否把答案拼进检索文本 text")
    args = ap.parse_args()

    files = sorted(
        os.path.join(args.quiz_dir, f) for f in os.listdir(args.quiz_dir)
        if f.startswith("os试题库") and f.lower().endswith(".doc")
    )
    assert len(files) == 6, f"预期 6 份题库，实际 {len(files)}；请检查 --quiz-dir"
    questions = []
    stats = Counter()

    # 步骤 1：逐份读取 .doc，按 ~~ 切题块，^^ 与选项行分别归入答案/题干/选项
    for path in files:
        fn = os.path.basename(path)
        doc = Document(path)
        blocks = []
        for para in doc.paragraphs:
            line = para.text.strip()
            if not line:
                continue
            if line.startswith("~~"):
                blocks.append([line, []])
            elif blocks:
                blocks[-1][1].append(line)
            else:
                stats["lead_noise"] += 1
        for idx, (meta, lines) in enumerate(blocks, 1):
            rec = parse_block(meta, lines, f"{fn}#第{idx}题", include_answer=args.include_answer)
            if not rec["question"]:
                stats["empty_question"] += 1
                continue
            rec["id"] = f"quiz-{len(questions)+1:04d}"
            questions.append(rec)
            stats["parsed"] += 1
            if rec["answer"]:
                stats["with_answer"] += 1
            if rec["question_type"] == "single" and len(rec["options"]) == 4:
                stats["single_4opts"] += 1
            elif rec["question_type"] == "single":
                stats["single_opt_abnormal"] += 1
            if rec["chapter"]["module"] == "未分类":
                stats["unclassified"] += 1

    # 步骤 2：追加学习通作业题，复用 clean.py 的清洗与章节归类结果，保证两份数据口径一致
    if os.path.exists(args.corpus):
        with open(args.corpus, encoding="utf-8") as f:
            for line in f:
                if not line.strip():
                    continue
                c = json.loads(line)
                if not c.get("source", "").startswith("学习通作业.txt#"):
                    continue
                questions.append({
                    "chapter": c["chapter"],
                    "source": c["source"],
                    "doc_type": "quiz",
                    "question_type": "essay",
                    "score": "",
                    "question": re.sub(r"^\d+\s*[.、．]\s*", "", c["text"]).strip(),
                    "options": {},
                    "answer": "",
                    "text": c["text"],
                    "page": None,
                    "id": f"quiz-{len(questions)+1:04d}",
                })
                stats["xuexitong"] += 1

    # 步骤 3：统一字段后写 JSONL
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        for r in questions:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    print("输出:", args.out)
    print("统计:", dict(stats))
    print("模块分布:", dict(Counter(r["chapter"]["module"] for r in questions)))
    print("题型分布:", dict(Counter(r["question_type"] for r in questions)))


if __name__ == "__main__":
    main()
