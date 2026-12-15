"""Offline student-facing summaries. Facts are emitted only for matched evidence."""
import re


def compact(text):
    return re.sub(r"\s+", "", text)


def honor_topic(question):
    if "奖学金" in question:
        return ""
    return next((term for term in ("优秀学生干部", "优秀学生", "先进班集体") if term in question), "")


def honor_weight(question, content):
    topic = honor_topic(question)
    if not topic:
        return 0
    text = compact(content)
    mentions = re.search(re.escape(topic) + (r"(?!干部|奖学金)" if topic == "优秀学生" else ""), text)
    if not mentions:
        return -0.12
    if re.search(r"\.{4,}|…{2,}", text) or ("目录" in text and "第" not in text):
        return -0.11
    score = 0.0
    if topic + "评选条件" in text:
        score += 0.13 if "条件" in question else 0.08
    if "评选程序" in text and "学生申报" in text and "奖学金" not in text:
        score += 0.15 if "条件" not in question else 0.07
    if "奖学金" in text and not score:
        score -= 0.08
    return score


def focus_evidence(question, text, continued=""):
    """Keep the next award's criteria out of a split article's context."""
    if continued:
        return re.sub(r"^.*?(?=（[一二三四五六七八九十]+）)", "", continued)
    topic = honor_topic(question)
    text = compact(text)
    if topic and topic + "评选条件" in text:
        intro, criteria = text.split(topic + "评选条件", 1)
        criteria = re.split(r"第[一二三四五六七八九十百\d]+条", criteria, maxsplit=1)[0]
        common = re.findall(r"[^。；]{0,30}(?:适用于|每学年组织评选)[^。；]*。", intro)
        return "".join(common) + topic + "评选条件" + criteria
    if topic and "学生申报" in text and "评选程序" in text:
        quota = re.search(re.escape(topic) + r"按参评学生人数的[\d.]+[%％‰]评选", text)
        return (quota[0] + "。" if quota else "") + text[text.index("评选程序"):]
    return text


def valid_summary(answer, sources, question=""):
    refs = {int(i) for i in re.findall(r"\[资料(\d+)\]", answer)}
    if not refs or not refs.issubset({s["id"] for s in sources}):
        return False
    body = compact(re.sub(r"\[资料\d+\]|\*+", "", answer))
    if len(body) < 8 or len(body) > 420 or re.search(r"无法回答|不能回答|不足以回答|无法提供任何|请提供具体事项", body):
        return False
    # Detect verbatim passages even when the model adds a label or citation.
    evidence = "\n".join(compact(s["content"]) for s in sources if s["id"] in refs)
    if any(body[i:i+20] in evidence for i in range(len(body)-19)):
        return False
    figures = r"\d+(?:\.\d+)?(?:[%％‰]|个工作日|天|学分|元|月|日|年|周|分)"
    if not set(re.findall(figures, body)) <= set(re.findall(figures, evidence)):
        return False
    for item in ("申请表", "登记表", "申报表", "材料清单", "推荐信", "事迹报告", "事迹材料", "身份证",
                 "证明材料", "成绩单", "诊断书", "诊断证明", "教务办公室", "教务系统", "学生证", "开学时"):
        if item in body and item not in evidence:
            return False
    if honor_topic(question) == "优秀学生" and ("优秀学生干部" in body or "奖学金" in body):
        return False
    return True


def practical_advice(question):
    subject = question.split("；追问：")[-1]
    if any(word in subject for word in ("绩点", "排名", "够不够", "能不能", "资格", "符合")):
        return "判断自己能否参评，可以把个人情况和通知中的指标一项项对应。留意排名采用班级还是专业口径、考查哪个学年，以及是否另有单科或德育要求；只知道一项成绩还不能确定资格。"
    if any(word in subject for word in ("材料", "证明", "附件")):
        return "先找本轮通知附带的材料清单和表格，逐项核对格式、签字要求以及提交方式。可以直接问受理老师：“我需要交哪些附件？交电子版还是纸质版？”"
    if any(word in subject for word in ("几号", "时间", "截止", "何时")):
        return "先核对本学期通知落款和截止日期，尤其留意学院收件和学校终审是否分开。临近截止时，向发布通知的老师确认还能否提交。"
    if any(word in question for word in ("优秀学生", "奖学金", "助学金")):
        return "可以先向辅导员索取本学年的评选通知，确认你参加的是哪一类评选，再核对参评范围、材料和学院收件时间。"
    if "缓考" in question or "请假" in question:
        return "如果考试或上课时间将至，可以先联系任课老师和学院教务办，说明哪门课、哪个时段受影响，询问能否提前登记以及需要什么证明。保留提交记录，等收到审批结果再确认后续安排。"
    if "转专业" in question:
        return "先确定想转入的专业，再找它本学年的接收通知。重点核对接收年级、已修课程、考核方式和申请窗口；如果培养方案不同，也可以先问哪些学分能够认定。"
    if any(word in question for word in ("怎么", "申请", "办理", "流程", "条件")):
        return "先在学院或教务办的最新通知中找到这项业务的受理入口，核对适用对象、材料和截止日期。联系老师时说清自己的年级、要办的事项和希望办结的时间。"
    return "先确认你关心的是适用条件、办理步骤，还是具体时间。可以把对应通知的标题或相关段落发来，我可以帮你判断它适用于哪种情况，并整理成可以执行的步骤。"


def summarize(question, sources):
    topic = honor_topic(question)
    groups = {"流程": [], "条件": [], "材料": [], "时间": [], "名额": []}
    seen = set()

    def add(category, fact, source):
        if fact not in seen:
            groups[category].append(f"{fact}[资料{source['id']}]")
            seen.add(fact)

    for source in sources:
        if not source.get("is_current", True):
            continue
        text = compact(source.get("content") or source.get("evidence") or "")
        if not text:
            continue
        continuation = source.get("continued_conditions", "")
        if topic and not continuation and honor_weight(question, text) < 0:
            continue
        if topic and "学生申报" in text and "民主评议" in text and "学院审核" in text:
            flow = "你先提出申请，由学生评议小组评议，再交学院审核。"
            if "公示无异议" in text and "报送学生工作部" in text:
                flow += "学院公示推荐名单，大家没有异议后再上报。"
            if "学校评审" in text and "全校范围内进行公示" in text:
                flow += "学校复审并公示，确认无异议后才定下最终名单。"
            add("流程", flow, source)
        if topic and "适用于全日制在校本科生" in text:
            add("条件", "在校全日制本科生属于这项评选的适用范围。", source)
        if topic and "每学年组织评选一次" in text:
            add("时间", "学校按学年评一次。", source)
        if topic:
            match = re.search(re.escape(topic) + r"按参评学生人数的([\d.]+[%％‰])评选", text)
            if match:
                add("名额", f"按参评人数的 {match[1]} 确定名额，符合基本条件后仍需参加评选。", source)
            scope = focus_evidence(question, text, continuation)
        else:
            scope = text
        ranks = re.search(r"学习成绩[与和]德育成绩均(?:达到|位于)前([\d.]+[%％])", scope)
        if ranks:
            add("条件", f"学习和德育两项排名要分别进入前 {ranks[1]}。", source)
        separate = re.search(r"学习成绩达到前([\d.]+[%％])，德育成绩达到前([\d.]+[%％])", scope)
        if separate:
            add("条件", f"学习排名需进入前 {separate[1]}，德育排名需进入前 {separate[2]}。", source)
        if topic == "优秀学生干部" and "担任学生干部一年以上" in scope:
            add("条件", "还要有至少一年的学生干部任职经历。", source)
        if "当学年必修课、限选课无不及格" in scope:
            add("条件", "本学年的必修课、限选课都要通过。", source)
        if topic and "积极参加体育锻炼" in scope and "学生体" in scope:
            add("条件", "体育锻炼情况也会纳入考察。", source)
        if topic and "积极参加社会实践" in scope:
            add("条件", "评选还会看公益和社会实践参与情况。" if "社会公益" in scope else "评选还会看社会实践参与情况。", source)
        if topic and "无违纪违法行为" in scope:
            add("条件", "还需满足遵纪守法要求。", source)
        if "缓考" in question and "考试前申请缓考" in scope and "事先履行请假手续" in scope:
            add("流程", "因病或有事没法参加考试，先办请假，并在开考前提出缓考申请。", source)
            if "符合准假条件" in scope and "事后必须补办缓考手续" in scope:
                add("流程", "遇到突发情况来不及申请，符合准假条件的，事后也要补办。", source)
            if "批准缓考的随下学期所开课程一起考试" in scope:
                add("时间", "申请获批后，跟下学期相应课程一起考试。", source)
        if "请假" in question and "请假，必须提出书面申请" in scope:
            add("流程", "先交书面申请，获批后请假才生效。", source)
            if "因病须附校医院证明" in scope:
                add("材料", "请病假时，随申请附上校医院出具的证明。", source)
            duration = re.search(r"请假(\d+)天以内由([^；。]+?)批准；(\d+)至(\d+)天由([^；。]+?)批准", scope)
            if duration:
                add("流程", f"{duration[1]} 天以内找{duration[2]}审批，{duration[3]} 到 {duration[4]} 天由{duration[5]}审批。", source)
            if "办理销假手续" in scope:
                add("流程", "返校后记得销假。", source)
        if "转专业" in question and "兴趣和专长" in scope and "可以申请转专业" in scope:
            add("条件", "对目标专业有兴趣和专长，可以按学校要求申请转入。", source)
            if "特殊招生形式" in scope and "不得转专业" in scope:
                add("条件", "特殊招生录取的同学要先核对国家规定和入学前的约定，涉及转专业限制时不能转。", source)
            if "自主选择专业" in scope:
                add("流程", "具体手续按本科生自主选择专业的规定办理。", source)
        if ("奖学金" in question and not re.search("国家|励志|省政府|校长", question)
                and "优秀学生奖学金" in scope and "学生本人提出申请" in scope
                and "初评推荐" in scope and "学校最终评审" in scope):
            add("流程", "校级优秀学生奖学金由本人申报，学院先评选推荐，学校作最终评审。", source)
            levels = re.search(r"德育成绩应分别达到前([\d.]+%)、([\d.]+%)、([\d.]+%)", scope)
            if levels and "一等、二等、三等奖学金" in scope and "按学习成绩由高到低" in scope:
                add("条件", f"一、二、三等奖分别要求德育进前 {levels[1]}、{levels[2]}、{levels[3]}，再按学习成绩排序。", source)
        for sentence in re.split(r"[。；！？\n]", scope):
            if re.search(r"无需|无须|不必|免交|免于|原则上|除非|但|可不|或|视情况|不(?:需要?|用)|未提交|逾期", sentence):
                continue
            gpa = re.search(r"(?:平均)?绩点(?:不低于|须达到|至少为?)(\d+(?:\.\d+)?)", sentence)
            if gpa:
                add("条件", f"绩点至少要达到 {gpa[1]}。", source)
            materials = re.search(r"(?:需提交|应提交|须提交|材料包括)([^，。；：:]{2,50})(?=，|$)", sentence)
            if materials:
                items = re.split(r"[、及和]", materials[1].rstrip("等"))
                if all(1 < len(item) <= 17 for item in items):
                    add("材料", "请备好" + "、".join(items) + "。", source)
            handler = re.search(r"(?:向|报)(学院教务办|教务处|学生工作处|辅导员|所在学院)(?:提出申请|提交申请|申请|审批)", sentence)
            if handler:
                add("流程", f"办理时先联系{handler[1]}提交申请。", source)
            days = re.search(r"(?:须|应|需)(?:在|于)?(\d+个?工作日)内(?:提交|递交)(申请|材料)", sentence)
            if days:
                start = re.search(r"(?:自|从)([^，。；]{2,18}?)(?:之日起|起)", sentence)
                if start:
                    add("时间", f"从{start[1]}算起，留给你递交{days[2]}的时间是 {days[1]}。", source)
            workflow = re.search(r"(?:办理流程|审批流程)[：:]([\u4e00-\u9fff]{2,10}(?:→[\u4e00-\u9fff]{2,10}){1,4})", sentence)
            if workflow:
                add("流程", "依次经过" + "、".join(workflow[1].split("→")) + "。", source)

    latest = question.split("；追问：")[-1]
    intents = {"材料":"材料|附件|交什么|证明", "时间":"时间|截止|几号|何时|什么时候|多久",
               "条件":"条件|要求|排名|资格|能不能|能申请|绩点|成绩", "名额":"名额|多少人|比例"}
    priority = next((k for k, pattern in intents.items() if re.search(pattern, latest)), "流程")
    labels = {"流程":"怎么办","条件":"主要条件","材料":"准备材料","时间":"时间安排","名额":"评选名额"}
    ordered = [priority, *(key for key in groups if key != priority)]
    def paragraph(key):
        items = groups[key][:7]
        refs = dict.fromkeys(re.findall(r"\[资料\d+\]", "".join(items)))
        facts = "".join(re.sub(r"\[资料\d+\]", "", fact) for fact in items)
        return labels[key] + "：" + facts + "".join(refs)

    lines = [paragraph(key) for key in ordered if groups[key]]
    if not lines:
        return "办理参考（当前资料未核实具体校规）\n" + practical_advice(question)
    if "；追问：" in question and groups[priority]:
        lines = lines[:1]
    if priority == "材料" and not groups["材料"]:
        lines = ["手册里查到的条款没有列全申请材料。可以直接问学院老师：“这次申报用哪份表格？要附哪些证明，交电子版还是纸质版？”"]
    elif priority == "时间" and (not groups["时间"] or re.search(r"截止|几号|何时|什么时候", latest) and all("学年评一次" in item for item in groups["时间"])):
        lines = groups["时间"][:1]
        lines.insert(0, "这几条依据没有给出具体日期。请以本轮通知的收件时间为准。")
    elif "申请" in latest and not groups["材料"] and ("评选" in "".join(lines) or "奖学金" in question):
        lines.append("下一步可以向学院索取本轮通知，核对材料清单和收件截止日期。")
    return "\n\n".join(lines)
