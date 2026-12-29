import os
from dotenv import load_dotenv
from openai import OpenAI
load_dotenv()
client = OpenAI(api_key=os.getenv("DEEPSEEK_API_KEY"), base_url="https://api.deepseek.com")
import streamlit as st
from rag_core import answer, init_rag, retrieve

st.set_page_config(page_title="操作系统课程答疑助手", page_icon="📘")
st.title("📘 操作系统课程答疑助手（RAG）")
st.caption("基于课程 PPT、教案与期末复习题库的检索增强问答")

if "initialized" not in st.session_state:
    with st.spinner("首次加载向量库，请稍候..."):
        init_rag()
    st.session_state["initialized"] = True

tab1, tab2 = st.tabs(["💬 智能答疑", "📝 随堂练习"])

# ---------------- 标签页1：智能答疑 ----------------
with tab1:
    question = st.text_input("请输入你的问题：", placeholder="例如：进程和线程的区别是什么？", key="qa_input")
    if st.button("提问", key="qa_btn") and question:
        with st.spinner("正在检索课程资料并生成回答..."):
            ans, hits= answer(question)

        st.subheader("回答")
        st.markdown(ans)

        with st.expander("查看检索到的参考片段"):
            for s, d in hits[:12]:
                if d.get("doc_type") != "slide":
                    continue
                st.write(f"**相似度 {s:.3f} | {d.get('source')}**")
                st.write(d.get("text", ""))
                st.divider()

# ---------------- 标签页2：随堂练习 ----------------
with tab2:
    st.markdown("输入一个知识点，系统从复习题库中抽题，逐题作答。")

    topic = st.text_input("输入知识点：", placeholder="例如：死锁、进程调度、临界区", key="quiz_topic")

    if st.button("开始练习", key="quiz_start") and topic:
        hits = retrieve(topic, top_k=30)
        quiz_list = [d for _, d in hits if d.get("doc_type") == "quiz" and d.get("options")]
        # 去重，按 id 或题干
        seen = set()
        unique_quiz = []
        for q in quiz_list:
            key = q.get("id") or q.get("question")
            if key not in seen:
                seen.add(key)
                unique_quiz.append(q)

        st.session_state["quiz_list"] = unique_quiz[:10]
        st.session_state["quiz_idx"] = 0
        st.session_state["quiz_score"] = 0
        st.session_state["quiz_answered"] = False
        st.session_state["quiz_selected"] = None

    if "quiz_list" in st.session_state and st.session_state["quiz_list"]:
        quiz_list = st.session_state["quiz_list"]
        idx = st.session_state["quiz_idx"]

        if idx < len(quiz_list):
            q = quiz_list[idx]
            st.progress((idx) / len(quiz_list))
            st.markdown(f"### 第 {idx + 1} / {len(quiz_list)} 题")
            st.markdown(f"**{q.get('question', '')}**")

            options = q.get("options", {})
            keys = list(options.keys())
            labels = [f"{k}. {options[k]}" for k in keys]

            selected = st.radio("请选择：", labels, key=f"radio_{idx}_{q.get('id','')}")

            if not st.session_state["quiz_answered"]:
                if st.button("提交答案", key=f"submit_{idx}"):
                    selected_key = selected.split(".")[0].strip()
                    correct = str(q.get("answer", "")).strip()
                    st.session_state["quiz_selected"] = selected_key
                    st.session_state["quiz_answered"] = True
                    if selected_key == correct:
                        st.session_state["quiz_score"] += 1

            if st.session_state["quiz_answered"]:
                selected_key = st.session_state["quiz_selected"]
                correct = str(q.get("answer", "")).strip()
                if selected_key == correct:
                    st.success(f"回答正确！答案：{correct}")
                else:
                    st.error(f"回答错误。你选了 {selected_key}，正确答案是 {correct}。")

                    cache_key = q.get("id") or q.get("question")
                    if cache_key not in st.session_state.setdefault("explain_cache", {}):
                        with st.spinner("正在生成解析..."):
                            explain_prompt = f"""请为下面这道操作系统选择题生成简短解析，说明为什么正确答案是 {correct}，并简要指出其他选项错在哪里：
                题目：{q.get('question', '')}
                选项：{q.get('options', '')}
                正确答案：{correct}
                只输出解析正文，不超过 120 字。"""
                            resp = client.chat.completions.create(
                                model="deepseek-chat",
                                messages=[{"role": "user", "content": explain_prompt}],
                                temperature=0.2,
                            )
                            st.session_state["explain_cache"][cache_key] = resp.choices[0].message.content

                    st.info("解析：" + st.session_state["explain_cache"][cache_key])

                with st.expander("查看本题参考片段"):
                    st.write(q.get("text", ""))

                if st.button("下一题", key=f"next_{idx}"):
                    st.session_state["quiz_idx"] += 1
                    st.session_state["quiz_answered"] = False
                    st.session_state["quiz_selected"] = None
                    st.rerun()
        else:
            st.success(f"练习完成！得分：{st.session_state['quiz_score']} / {len(quiz_list)}")
            if st.button("重新开始", key="quiz_reset"):
                st.session_state["quiz_list"] = []
                st.session_state["quiz_idx"] = 0
                st.session_state["quiz_score"] = 0
                st.session_state["quiz_answered"] = False
                st.session_state["quiz_selected"] = None
                st.rerun()