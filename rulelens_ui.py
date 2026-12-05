"""RuleLens pages rendered using the campus application's Streamlit theme."""

import base64
import json

import streamlit as st

from rulelens_engine import FIELDS
from rulelens_service import DEMO, dispatch, init


STATUS = {"pass": "符合条件", "fail": "不符合条件", "unknown": "资料不足",
          "pending": "待审批", "approved": "已通过", "rejected": "已退回"}


def show_table(rows):
    if rows:
        st.dataframe(rows, hide_index=True, use_container_width=True)
    else:
        st.info("暂无记录。")


def show_rulelens(user):
    role = {"counselor": "teacher"}.get(user["role"], user["role"])
    owner = user["username"]
    if st.session_state.get("rules_account") != (owner, role):
        for key in list(st.session_state.keys()):
            if key.startswith("rules_"):
                del st.session_state[key]
        st.session_state.rules_account = (owner, role)
    init()

    def run(action, **data):
        return dispatch(action, data, role, owner)

    pages = ["业务目录", "申请进度"]
    if role == "admin":
        pages = ["制度编译", "测试与修订", "版本沙盘", "审核发布", *pages, "制度审计"]
    page = st.radio("规镜功能", pages, horizontal=True, key="rules_tab")
    current = st.session_state.get("rules_current")
    baseline = st.session_state.get("rules_baseline")
    try:
        if page == "制度编译":
            st.session_state.setdefault("rules_source", st.session_state.get("rules_draft_source", ""))
            st.session_state.setdefault("rules_title", st.session_state.get("rules_draft_title", "奖学金申请"))
            left, right = st.columns(2)
            if left.button("载入奖学金示例"):
                st.session_state.rules_source = DEMO
            if right.button("载入冲突示例"):
                st.session_state.rules_source = DEMO + "绩点低于3.0。"
            document = st.file_uploader("导入制度文件", type=["txt", "docx", "pdf"])
            if document and st.button("读取文件正文"):
                st.session_state.rules_source = run(
                    "extract", filename=document.name,
                    data=base64.b64encode(document.getvalue()).decode("ascii"),
                )["source"]
            title = st.text_input("制度名称", key="rules_title")
            source = st.text_area("制度正文", height=220, key="rules_source")
            st.session_state.rules_draft_title = title
            st.session_state.rules_draft_source = source
            ai = st.checkbox("使用已配置的大模型编译")
            if st.button("编译并检测", type="primary"):
                result = run("compile", source=source, title=title, ai=ai)
                current = result["policy"]
                st.session_state.rules_current = current
            if current:
                st.subheader(current["title"])
                st.caption("大模型编译" if current["mode"] == "ai" else "本地编译")
                show_table([{"条件": FIELDS[r["field"]], "比较": r["op"],
                             "阈值": r["value"], "原文依据": r["evidence"]}
                            for r in current["rules"]])
                st.write("材料清单", "、".join(current["materials"]) or "无")
                st.write("审批流程", " → ".join(current["steps"]) or "无")
                for issue in run("inspect", policy=current):
                    st.warning(f"{issue['type']} · {issue['detail']}")
                    st.write("原文依据", issue["evidence"])
                if st.button("将本次编译设为对照版本"):
                    st.session_state.rules_baseline = current
                    st.success("已保存对照版本。可以修改正文并重新编译。")
        elif page in ("测试与修订", "版本沙盘", "审核发布"):
            if not current:
                st.info("请先在「制度编译」中编译一份制度。")
                return
            st.subheader(current["title"])
            if page == "测试与修订":
                st.markdown("#### 边界与缺项用例")
                show_table(run("test", policy=current))
                st.markdown("#### 修订建议")
                for item in run("repair", policy=current):
                    st.warning(item["detail"])
                    st.write(item["suggestion"])
                    st.write("原文依据", item["evidence"])
            elif page == "版本沙盘":
                if not baseline:
                    st.info("请先在「制度编译」中保存对照版本。")
                    return
                pair = {"old": baseline, "new": current}
                st.markdown("#### 条款差异")
                changes = run("diff", **pair)
                show_table([{"变化": label, "条件": FIELDS[field], "比较": op, "阈值": value}
                            for key, label in (("removed", "移除"), ("added", "新增"))
                            for field, op, value in changes[key]])
                st.write("材料清单", "有变化" if changes["materials_changed"] else "无变化")
                st.write("审批流程", "有变化" if changes["steps_changed"] else "无变化")
                st.markdown("#### 回归测试")
                show_table(run("regression", **pair))
                n = st.slider("合成学生样本数", 100, 5000, 1000, 100)
                if st.button("模拟资格变化"):
                    result = run("simulate", **pair, n=n)
                    for col, (key, label) in zip(st.columns(4), (
                        ("old", "旧版符合"), ("new", "新版符合"),
                        ("gained", "新增符合"), ("lost", "失去资格"),
                    )):
                        col.metric(label, result[key])
                    st.caption(f"合成样本 {result['n']} 人，其中 {result['unknown']} 人的结果无法判定。")
                    show_table([{"年级": year, "样本": group["n"], "旧版符合": group["old"],
                                 "新版符合": group["new"]} for year, group in result["groups"].items()])
            else:
                issues = run("inspect", policy=current)
                if issues:
                    st.warning(f"还有 {len(issues)} 项疑点，请修改制度正文后重新编译。")
                with st.form("rules_publish"):
                    confirm = st.checkbox("我已核对规则、材料、审批流程和原文依据")
                    if st.form_submit_button("发布制度", disabled=bool(issues), type="primary"):
                        result = run("publish", policy=current, confirm=confirm)
                        st.success(f"制度已发布，编号 {result['id']}。")
        elif page == "业务目录":
            catalog = run("catalog")
            if not catalog:
                st.info("暂无已发布制度。")
                return
            query = st.text_input("搜索业务名称")
            choices = {row["id"]: row for row in catalog if query.strip() in row["title"]}
            if not choices:
                st.info("没有找到相关业务。")
                return
            selected = st.selectbox("选择业务", list(choices),
                                    format_func=lambda i: f"{choices[i]['title']}（{i}）")
            policy = choices[selected]["policy"]
            with st.expander("查看制度原文和审批流程"):
                st.write(policy["source"])
                st.write(" → ".join(policy["steps"]))
            st.subheader("资格预审")
            st.caption("输入用于演示的数据。未知字段可以留空。")
            with st.form(f"rules_application_{selected}"):
                fields = dict.fromkeys(rule["field"] for rule in policy["rules"])
                profile = {field: st.number_input(FIELDS[field], value=None) for field in fields}
                materials = [m for m in policy["materials"] if st.checkbox(m)]
                preview = st.form_submit_button("预审")
                submit = role == "student" and st.form_submit_button("提交模拟申请", type="primary")
            if preview or submit:
                result = run("evaluate", id=selected, profile=profile)
                st.info(STATUS.get(result["status"], result["status"]))
                show_table([{"条件": FIELDS[row["field"]], "输入值": row["actual"],
                             "判定": STATUS[row["status"]], "原文依据": row["evidence"]}
                            for row in result["rows"]])
            if submit:
                result = run("submit", id=selected, profile=profile, materials=materials)
                st.success(f"申请已提交，编号 {result['id']}。请到「申请进度」查看。")
        elif page == "申请进度":
            rows = run("applications")
            if not rows:
                st.info("暂无申请。")
            for row in rows:
                status = row["status"]
                steps = json.loads(row["body"])["steps"]
                step = steps[row["stage"]] if status == "pending" and row["stage"] < len(steps) else ""
                with st.expander(f"#{row['id']} · {row['title']} · {STATUS[status]}"):
                    st.write("申请人", row["owner"])
                    st.write("提交时间", row["created"])
                    if step:
                        st.write("当前审批节点", step)
                    st.write("材料清单", "、".join(json.loads(row["materials"])) or "无")
                    expected = "teacher" if "辅导员" in step or "教师" in step else "admin"
                    if step and role == expected:
                        st.write({FIELDS.get(field, field): value
                                  for field, value in json.loads(row["profile"]).items()})
                        left, right = st.columns(2)
                        accept = left.button("通过", key=f"rules_accept_{row['id']}")
                        reject = right.button("退回", key=f"rules_reject_{row['id']}")
                        if accept or reject:
                            run("approve", id=row["id"], accept=accept)
                            st.rerun()
        else:
            show_table(run("audit"))
    except (ValueError, PermissionError, RuntimeError, OSError) as exc:
        st.error(str(exc))

