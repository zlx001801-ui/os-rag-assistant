# -*- coding: utf-8 -*-
"""操作系统课程语料清洗脚本（课件 + 教案 + 学习通作业）。

位置：src/data_preprocess/clean.py（仓库内相对路径，无写死的本地绝对路径）
输入：data/raw/ 下的原始课件（.pptx / 旧版 .ppt）、教案.docx、学习通作业.txt
输出：data/processed/corpus_clean.jsonl，每行一条 JSON，字段统一为：
      id       唯一编号，如 "slide-0001" / "exercise-0001"
      text     清洗后的正文
      chapter  {"module": 知识单元, "unit": 课件节号}
      source   来源定位，统一为 "文件名#p页码"；教案为 "教案.docx#第N讲-作业N"；学习通为 "学习通作业.txt#第N题"
      doc_type "slide"（课件页）或 "exercise"（教案题 / 学习通题）
      page     幻灯片页码（整数）；教案题目与学习通作业题无页码，为 null

运行（在项目根目录执行）：
  python src/data_preprocess/clean.py
  python src/data_preprocess/clean.py --raw-dir data/raw --out data/processed/corpus_clean.jsonl

依赖：python-pptx、python-docx、olefile
配置：config.json（章节映射、噪声正则、最小长度阈值）
"""
import argparse
import json
import os
import re
import struct

import olefile
from docx import Document
from pptx import Presentation


def find_root():
    """从脚本所在目录向上查找 config.json，定位项目根目录。

    这样无论脚本放在 src/data_preprocess/ 还是 scripts/clean_data/，
    只要与 config.json 同属一个项目就能运行，不依赖机器的绝对目录。
    """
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


# ---------------- 1. 抽取：把不同格式变成 (文本, 来源定位, 页码) 列表 ----------------

def _shape_text(sh):
    """把一个形状里的文字取出来：组合形状递归、文本框取 text、表格按行拼。"""
    parts = []
    if sh.shape_type == 6:  # 组合形状，里面还套着子形状
        for sub in sh.shapes:
            parts += _shape_text(sub)
    elif sh.has_text_frame:
        t = sh.text_frame.text.strip()
        if t:
            parts.append(t)
    elif sh.has_table:
        for row in sh.table.rows:
            parts.append(" | ".join(c.text.strip() for c in row.cells))
    return parts


def extract_pptx(path):
    """用 python-pptx 按页抽取 .pptx，返回 [(页文本, '文件名#p页码', 页码), ...]。"""
    fn = os.path.basename(path)
    prs = Presentation(path)
    out = []
    for idx, slide in enumerate(prs.slides, 1):
        lines = []
        for sh in slide.shapes:
            lines += _shape_text(sh)
        page_text = "\n".join(lines)
        if page_text.strip():
            out.append((page_text, f"{fn}#p{idx}", idx))
    return out


def _walk_records(buf, start, end, out):
    """递归遍历 PowerPoint Document 流：容器记录下钻，文本原子记录收集。"""
    pos = start
    while pos + 8 <= end:
        ver, typ, ln = struct.unpack_from("<HHI", buf, pos)
        body = pos + 8
        if body + ln > end:
            break
        if ver & 0x000F == 0x000F:      # 容器记录，递归进入
            _walk_records(buf, body, body + ln, out)
        elif typ in (0x0FA0, 0x0FA8):   # TextCharsAtom(utf-16-le) / TextBytesAtom(latin1)
            raw = buf[body:body + ln]
            try:
                s = raw.decode("utf-16-le") if typ == 0x0FA0 else raw.decode("latin1")
            except UnicodeDecodeError:
                s = ""
            if s.strip():
                out.append(s)
        pos = body + ln


def _top_records(buf, start, end):
    """按字节顺序遍历一层记录，yield (ver, typ, body, body+ln)。"""
    pos = start
    while pos + 8 <= end:
        ver, typ, ln = struct.unpack_from("<HHI", buf, pos)
        body = pos + 8
        if body + ln > end:
            break
        yield ver, typ, body, body + ln
        pos = body + ln


def extract_ppt(path):
    """旧版 .ppt(OLE2) 按幻灯片页抽取，返回 [(页文本, '文件名#p页码', 页码), ...]。

    顶层记录中 typ=0x03EE (RT_Slide) 与幻灯片一一对应，顺序即播放页码；
    只扫描 Slide 容器内的文本原子，天然排除母版(0x03F8)与备注(0x03F0)噪声。
    """
    fn = os.path.basename(path)
    ole = olefile.OleFileIO(path)
    data = ole.openstream("PowerPoint Document").read()
    ole.close()
    out = []
    page_no = 0
    for _ver, typ, body, endb in _top_records(data, 0, len(data)):
        if typ != 0x03EE:  # RT_Slide
            continue
        page_no += 1
        parts = []
        _walk_records(data, body, endb, parts)
        page_text = "\n".join(parts).strip()
        if page_text:
            out.append((page_text, f"{fn}#p{page_no}", page_no))
    return out


def extract_docx_exercises(path):
    """从教案 docx 的分课时表抽课堂互动题与作业思考题，按题号切条。
    合并单元格会导致同行多列文本重复，故每张表只取每行第 2 列(cells[1])。
    """
    doc = Document(path)
    fn = os.path.basename(path)
    out = []
    for tbl in doc.tables:
        rows = [[c.text.strip() for c in r.cells] for r in tbl.rows]
        if not rows or "知识单元名称" not in rows[0][0]:
            continue  # 跳过前 5 张总体信息表
        lecture = rows[0][3] if len(rows[0]) > 3 else ""
        for r in rows:
            label = r[0].replace("\n", "")
            val = r[1] if len(r) > 1 else ""
            if "互动题" not in label and "作业" not in label and "思考题" not in label:
                continue
            kind = "互动" if "互动" in label else "作业"
            label_only = ("教学方法", "师生互动", "讨论", "课堂思考", "课下思考",
                          "思考：", "思考:", "参考答案", "作业与思考题设置", "教学过程设计")
            body_lines = [ln.strip() for ln in val.splitlines()
                          if ln.strip() and not ln.strip().startswith(label_only)]
            # 按题号行切段，选项/续行并入上一段；兼容 '1．' '2. ' '1 ' 三种写法
            starts = [i for i, ln in enumerate(body_lines)
                      if re.match(r"^\d+\s*[.、．]?\s*[\u4e00-\u9fffA-Za-z(（]", ln)]
            items = []
            if starts:
                for k, st in enumerate(starts):
                    en = starts[k + 1] if k + 1 < len(starts) else len(body_lines)
                    items.append(" ".join(body_lines[st:en]))
            elif kind == "作业" and body_lines:
                # 无题号的作业/思考题：整段作一条（多为一道开放题）
                items.append(" ".join(body_lines))
            for idx, item in enumerate(items, 1):
                item = re.sub(r"\s+", " ", item).strip()
                if len(item) >= CFG["dedup"]["min_len"]:
                    out.append((item, f"{fn}#{lecture}-{kind}{idx}", None))
    return out


def extract_xuexitong(path):
    """从学习通作业文本按题号抽题，返回 [(题文本, '文件名#第N题', None), ...]。

    保留原始题号行及其续行，交给 clean_text 按噪声表过滤截止时间/布置时间等元信息。
    """
    fn = os.path.basename(path)
    with open(path, encoding="utf-8") as f:
        lines = [ln.strip() for ln in f]
    starts = [i for i, ln in enumerate(lines)
              if re.match(r"^\d+\s*[.、．]\s*[\u4e00-\u9fffA-Za-z(（]", ln)]
    out = []
    for k, st in enumerate(starts):
        en = starts[k + 1] if k + 1 < len(starts) else len(lines)
        out.append(("\n".join(lines[st:en]), f"{fn}#第{k+1}题", None))
    return out


# ---------------- 2. 清洗：去噪 + 规范化 ----------------

def clean_text(s, min_len=None):
    """单条文本去噪与规范化，过短则返回空串。

    短题干（如学习通简答题）可传更小的 min_len，避免被课件页的长度阈值误删。
    """
    if min_len is None:
        min_len = CFG["dedup"]["min_len"]
    noise = CFG["noise_patterns"]
    kept = []
    for line in s.splitlines():
        line = line.strip()
        if not line:
            continue
        if any(re.search(p, line) for p in noise):
            continue
        kept.append(line)
    text = " ".join(kept)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\s*([，。；：、])\s*\1+", r"\1", text)
    return text if len(text) >= min_len else ""


# ---------------- 3. 去重 ----------------

def _norm(s):
    """归一化：去所有空白与中英文标点，用于去重比较。"""
    return re.sub(r"[\s\W_]+", "", s).lower()


def dedup(records):
    """归一化后精确去重，保留首次出现（带来源）的一条，并打印去掉条数。"""
    seen = set()
    kept = []
    for r in records:
        key = _norm(r["text"])
        if key in seen:
            continue
        seen.add(key)
        kept.append(r)
    print(f"去重：{len(records)} -> {len(kept)}，去掉 {len(records) - len(kept)} 条")
    return kept


# ---------------- 4. 章节归类 ----------------

def tag_chapter(text, source):
    """返回 {'module': ..., 'unit': ...} 两级标签（章节适配 + 术语关键词）。"""
    fn = source.split("#")[0]
    # unit：取文件名开头的节号，如 '2.4'、'3.5-3.8'、'1'
    m = re.match(r"^(\d+(?:\.\d+)*(?:-\d+(?:\.\d+)*)?)", fn)
    if fn.startswith("学习通作业"):
        unit = "学习通作业"
    else:
        unit = m.group(1) if m else "教案题目"

    # module：先按文件名节号首段映射，再用正文关键词打分校正
    sec = unit.split("-")[0].split(".")[0]
    module = CFG["module_by_section"].get(sec)
    if module is None or "教案" in fn:
        scores = {}
        for mod, kws in CFG["keyword_to_module"].items():
            scores[mod] = sum(text.count(k) for k in kws)
        best = max(scores, key=scores.get)
        module = best if scores[best] > 0 else "未分类"
    return {"module": module, "unit": unit}


# ---------------- 5. 主流程 ----------------

def main():
    ap = argparse.ArgumentParser(description="清洗课件与教案，输出统一字段的 corpus_clean.jsonl")
    ap.add_argument("--raw-dir", default=os.path.join(ROOT, CFG["paths"]["raw_dir"]),
                    help="原始资料目录，默认 data/raw")
    ap.add_argument("--out", default=os.path.join(ROOT, CFG["paths"]["output"]),
                    help="输出 JSONL 路径，默认 data/processed/corpus_clean.jsonl")
    args = ap.parse_args()

    # 步骤 1：按文件后缀分路抽取，统一成 (文本, 来源, 页码)
    records = []
    for fn in sorted(os.listdir(args.raw_dir)):
        path = os.path.join(args.raw_dir, fn)
        low = fn.lower()
        if low.endswith(".pptx"):
            records += extract_pptx(path)
        elif low.endswith(".ppt"):
            records += extract_ppt(path)
        elif fn == "教案.docx":
            records += extract_docx_exercises(path)
        elif fn == "学习通作业.txt":
            records += extract_xuexitong(path)
        # 教学大纲/日历及 data/raw/quiz/ 下的题库仅作参考，不进正文语料

    # 步骤 2：去噪、过滤过短碎片；学习通短题单独放宽长度阈值
    cleaned = []
    for text, loc, page in records:
        min_len = 8 if loc.startswith("学习通作业.txt#") else None
        t = clean_text(text, min_len=min_len)
        if t:
            cleaned.append({"text": t, "source": loc, "page": page})

    # 步骤 3：归一化精确去重
    cleaned = dedup(cleaned)

    # 步骤 4：确定 doc_type、编号与两级章节标签，统一字段后写 JSONL
    out_records = []
    for i, r in enumerate(cleaned, 1):
        dtype = "exercise" if ("教案" in r["source"] or "学习通作业" in r["source"]) else "slide"
        out_records.append({
            "id": f"{dtype}-{i:04d}",
            "text": r["text"],
            "chapter": tag_chapter(r["text"], r["source"]),
            "source": r["source"],
            "doc_type": dtype,
            "page": r["page"],
        })

    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        for r in out_records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    print(f"输出 {len(out_records)} 条 -> {args.out}")


if __name__ == "__main__":
    main()
