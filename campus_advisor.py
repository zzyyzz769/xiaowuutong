"""Offline answers from a single, explicitly published service version."""
from datetime import date
import re

from growth import extract_fields, nearest_targets
from rulelens_engine import FIELDS, OPS, evaluate


def short_title(title):
    # Presentation tags belong in citations, not in the user's search terms.
    title = re.sub(r"\s*[（(]演示[）)]\s*$", "", title)
    return re.sub(r"(?:申请|申报|评选|实施|办理|管理|暂行|办法|细则|规定|制度|通知|指南)+$", "", title.strip())


def matching_services(text, catalog):
    """Prefer a full name. A generic category may have several different policies."""
    text = re.sub(r"\s+", "", text)
    categories = ("奖学金", "助学金", "项目资助", "缓考", "转专业", "请假", "优秀学生")
    exact = []
    for item in catalog:
        name = short_title(item["title"]) or item["title"]
        if len(name) >= 2 and name in text:
            if name.endswith("优秀学生") and "优秀学生干部" in text:
                continue
            if name in ("奖学金","助学金","项目资助") and not generic_request(text, name):
                continue
            exact.append(item)
    specific = [e for e in exact if short_title(e["title"]) not in categories]
    if specific:
        return specific
    for category in categories:
        if category == "优秀学生" and "优秀学生干部" in text:
            continue
        if category in ("奖学金","助学金","项目资助") and not generic_request(text, category):
            continue
        if category in text:
            if category == "优秀学生":
                return [item for item in catalog if short_title(item["title"]).endswith(category)]
            return [item for item in catalog if category in item["title"]]
    return exact


def generic_request(text, category):
    return re.search(r"(?:^|申请|办理|咨询|问|一下|申报|拿|[，,。！!?？])" + re.escape(category), text)


def question_values(question):
    """An unrecognized change must not silently inherit the previous passing value."""
    from campus_language import facts
    text = re.sub("改为|改成|变为|变成|换成", "为", facts(question))
    text = re.sub(r"(?:挂了?|挂科了?)([一二三四五六七八九\d]+)门", lambda m:
                  "挂科" + str("零一二三四五六七八九".index(m[1]) if len(m[1]) == 1 and not m[1].isdigit() else m[1]), text)
    invalid=set()
    found = extract_fields(text,invalid)
    values = {k:next(iter(v)) if len(v)==1 else None for k,v in found.items()}
    values.update({k:None for k in invalid})
    for field, name in [("rank",r"(?<!德育)排名"),("moral","德育排名"),("gpa","绩点|GPA"),("failed","挂科"),
                        ("grade","年级"),("credits","学分"),("income","家庭月收入"),("days","提前申请天数")]:
        if re.search(rf"(?:{name})\s*(?:为|是|在|[:：])?\s*(?:[第前+-]?\d|未知|不清楚|不确定)", text, re.I):
            values.setdefault(field,None)
    return values


def display_value(field, value):
    return f"{value:g}" + ("%" if field in ("rank", "moral") else "")


def condition(rule):
    field, op, value = rule["field"], rule["op"], float(rule["value"])
    if field in ("rank", "moral") and op == "<=":
        return FIELDS[field].replace("百分比", "") + f"前 {value:g}%"
    if field == "failed" and value == 0 and op in ("==", "<="):
        return "没有挂科"
    return FIELDS[field] + OPS[op] + " " + display_value(field, value)


def gap_lines(policy, profile):
    lines = []
    for field, target in nearest_targets(policy, profile).items():
        if target is None:
            lines.append(FIELDS[field] + "的要求需要向发布人核实")
            continue
        actual = profile[field]
        label = FIELDS[field].replace("百分比", "")
        if field in ("rank", "moral"):
            lines.append(f"{label}前 {actual:g}%，与前 {target:g}% 相差 {abs(actual-target):g} 个百分点")
        elif field == "failed" and not target:
            lines.append(f"有 {actual:g} 门挂科，该事项要求无挂科记录")
        else:
            lines.append(f"{label}为 {actual:g}，与合格值 {target:g} 相差 {abs(actual-target):g}")
    return lines


def published_reply(question, catalog, previous=None, today=None):
    """Do not guess the subject, treat missing information as unknown, or infer a quota."""
    if not catalog or re.search(
        r"手册|原文|校规|对比|区别|名额|金额|多少钱|多少人|发放|公示|何时到账|多久|"
        r"为什么|例外|破格|撤销|取消|评委|学年|往年|去年|进度|在哪|哪里|链接|网站|电话|"
        r"奖学金等级|几等|几次|同时|兼得|补考|重修|申诉|住宿|贷款", question):
        return None
    from campus_language import facts
    question=facts(question)
    matches = matching_services(question, catalog)
    carried = {}
    if not matches and previous and previous.get("retrieval_mode") == "policy" and previous.get("sources"):
        # A short follow-up may refine this exact version, never a replacement.
        source = previous["sources"][0]
        stripped = re.sub(r"那|这个|如果|改成|改为|变成|现在|我|想问|请问|是不是|还有|需要|要交|交什么|"
                          r"准备|哪些|什么|材料|附件|证明|截止|申请|最晚|哪天|几号|日期|时候|流程|谁|审批|审核|"
                          r"资格|条件|符合|可以|能否|能|吗|呢|了|绩点|GPA|专业|德育|排名|学分|挂科|年级|"
                          r"没有|无|没|在|前|是|为|挂|第|名|门|一|二|三|[+-]|[\s\d.,，。？?%％：:]", "", question, flags=re.I)
        if stripped or not re.search(r"交|材料|附件|截止|几号|哪天|流程|审|资格|条件|绩点|GPA|排名|挂|学分|年级", question, re.I):
            return None
        matches = [r for r in catalog if r["id"] == source.get("policy_id")]
        carried = dict(source.get("inputs", {}))
    if len(matches) > 1 and re.search("申请|资格|条件|要求|办理|材料|流程|截止|申报", question):
        titles = [f"《{r['title']}》#{r['id']}" for r in matches]
        names = "、".join(titles[:3]) + ("等" if len(titles)>3 else "")
        return {"answer": f"有 {len(matches)} 个相关事项，分别是{names}。各项要求可能不同，请先在下方选择要核验的事项。",
                "status":"choose", "source":{"id":1, "group":"student", "group_name":"已发布事项",
                    "source":"待选择事项", "candidates":[r["id"] for r in matches],
                    "content":"、".join(titles), "inputs":question_values(question)}}
    if len(matches) != 1:
        return None
    entry = matches[0]
    title = entry["title"]
    name = short_title(title) or title
    policy = entry["policy"]
    keys = list(dict.fromkeys(row["field"] for row in policy["rules"]))
    inputs = carried.copy()
    for field, value in question_values(question).items():
        if field in keys:
            inputs[field] = value
    materials = "、".join(policy["materials"])
    route = " → ".join(policy["steps"])
    due = entry.get("due")
    expired = bool(due and due < (today or date.today()).isoformat())
    check = evaluate(policy, inputs)
    missing = [FIELDS[f] for f in keys if inputs.get(f) is None]
    summary = "、".join(map(condition, policy["rules"]))
    deadline = f"申请截止日为 {due}。" if due else "发布时未填写截止日，请向受理老师确认。"
    proof = f"请准备{materials}。" if materials else "发布清单没有列出材料，请先向受理老师确认。"
    process = f"提交后，按「{route}」的顺序审核。"
    if entry.get("fund"):
        f=entry["fund"]
        process+=f'本期每人 {f["unit"]} 元，还剩 {f["budget"]//f["unit"]-f["used"]} 个名额，最终以终审为准。'
        if f["group"]:process+=f'同组「{f["group"]}」资助不能兼得。'
    gaps = gap_lines(policy, inputs)
    detail = ""
    if inputs:
        if gaps:
            detail = "按你提供的信息，暂时不符合条件。" + "；".join(gaps) + "。"
        elif check["status"] == "pass":
            detail = f"你提供的 {len(keys)} 项信息都符合申请条件，可以准备提交。最终结果以审批为准。"
        if missing:
            detail += "还需要确认" + "、".join(missing) + "，才能完整核验。"
    if policy.get("routes"):
        from policy_paths import explain,options
        detail=explain(check) if inputs else "任选一条完整路径。"+"。".join(options(policy))+"。"
    if re.search("截止|最晚|几号|哪天|什么时候|何时", question):
        answer = deadline
        if re.search("材料|附件|要交|交什么", question):
            answer += proof
    elif re.search("材料|附件|要交|交什么", question):
        answer = proof + process + deadline
    elif re.search("谁审|谁来审|流程|审批", question):
        answer = process + proof + deadline
    elif inputs or re.search("申请|条件|要求|资格|怎么|如何|办理|申报|能办|可以|符合|能评", question) or question.strip() == name:
        answer = (detail or f"先核对这几项要求：{summary}。") + "\n" + proof + process + deadline
    else:
        return None
    if detail and detail not in answer and re.search("资格|符合|能申请|可以申请",question):
        answer = detail + "\n" + answer
    fund=entry.get("fund")
    if fund and fund["used"]>=fund["budget"]//fund["unit"]:
        answer="本期资助名额已用完，暂时不能提交。"+answer.replace("，可以准备提交","")
    if expired:
        answer = "本次申请已截止，不能再提交。" + answer.replace("，可以准备提交", "")
    evidence = "\n".join(dict.fromkeys(r["evidence"] for r in policy["rules"]))
    source = {"id": 1, "group": "student", "group_name": "已发布事项", "policy_id": entry["id"],
              "source": title, "inputs": inputs, "content": evidence,
              "evidence": f"{evidence}\n材料清单 · {materials or '未列出'}\n审核顺序 · {route}\n截止日 · {due or '未设置'}"}
    return {"answer": f"《{title}》\n{answer}", "source": source, "status": check["status"]}


def advisor_probe():
    """500 unique synthetic questions. The reference labels do not use the rule engine."""
    from itertools import product
    from time import perf_counter_ns
    from rulelens_engine import compile_local
    source = ("绩点不低于3.5。专业排名在前20%。德育排名在前40%。无挂科记录。"
              "需提交成绩单和申请表。审批流程：辅导员→学院。")
    title = "综合奖学金"
    catalog = [{"id":1, "title":title, "policy":compile_local(source, title), "due":None}]
    rows = []
    cases = product([None,3.0,3.49,3.5,3.51], [None,12,19.99,20,20.01],
                    [None,15,39.99,40,40.01], [None,0,1,2])
    for gpa, rank, moral, failed in cases:
        known = {k:v for k,v in zip(("gpa","rank","moral","failed"), (gpa,rank,moral,failed))
                 if v is not None}
        invalid = ((gpa is not None and gpa < 3.5) or (rank is not None and rank > 20) or
                   (moral is not None and moral > 40) or (failed is not None and failed != 0))
        expect = "fail" if invalid else "unknown" if len(known) < 4 else "pass"
        inputs = [f"绩点{gpa}" if gpa is not None else "", f"专业排名前{rank}%" if rank is not None else "",
                  f"德育排名前{moral}%" if moral is not None else "",
                  "" if failed is None else "无挂科" if not failed else f"挂科{failed}门"]
        q = "，".join([v for v in inputs if v] + ["能申请综合奖学金吗？"])
        start = perf_counter_ns()
        reply = published_reply(q, catalog)
        elapsed = (perf_counter_ns()-start)/1e6
        status = reply["status"] if reply else "未匹配"
        same = status == expect and reply["source"]["inputs"] == known
        rows.append({"问题":q,"预期":expect,"实际":status,"结果":"一致" if same else "复查",
                     "耗时 ms":round(elapsed,4)})
    return {"模拟制度":source, "样本":rows, "P95 ms":sorted(x["耗时 ms"] for x in rows)[474]}
