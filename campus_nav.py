"""One role-scoped map for the dock, search, shortcuts and old notification links."""

GROWTH = {"我的成长档案", "机会雷达", "协同申办", "制度图谱", "智能体评测"}
RULES = {"制度编译", "版本沙盘", "业务目录", "申请进度", "制度审计"}
SERVICES = ("我的课表", "活动报名", "学业规划")
COMMUNITY = ("校园论坛", "失物招领", "二手交易", "心情树洞", "站内私信")
LABELS = {
    "校园服务":"我的课表", "消息中心":"我的消息",
    "工作台":"行动台", "教务问答":"校务问答", "办事向导":"办理清单",
    "机会雷达":"查申请条件", "协同申办":"填写申请", "业务目录":"手动填报",
    "制度编译":"编辑与发布", "版本沙盘":"模拟政策影响", "制度审计":"制度操作记录",
    "我的知识库":"查制度文件", "知识治理":"摘要与变更", "制度图谱":"办事关系图",
    "文档管理":"上传与管理文件", "评测中心":"检索测试", "智能体评测":"申办测试",
    "版本对比":"回答对比", "数据看板":"使用统计", "系统维护":"账号与备份",
    "自动诊断":"系统检查", "审计日志":"操作日志", "我的成长档案":"我的成绩与目标",
}
# Secondary actions share the selected tab of their parent.
PARENT = {"业务目录":"协同申办", "制度审计":"制度编译", "文档管理":"我的知识库"}
ALIASES = {
    "工作台":"首页 我的行动 工作台", "校园社区":"校园生活 交流",
    "我想学":"开课 排班 需求 意向 讲师 机房", "校园出题":"组队 竞赛 体验 交付 验收 项目 队友",
    "技能互助":"技能 时间银行 互换", "项目传承":"接手 交接", "我的作品":"能力护照 成果 作品集",
    "日程安排":"截图 通知 OCR 日历 改约 冲突", "学期推演":"人生模拟器 转专业 科研 实习 时间",
    "通知体检":"制度漏洞 时间线 办理冲突", "校园资源":"校车 教室 资源模拟 预算",
    "教务问答":"咨询 提问 校规 AI 问问题", "协同申办":"材料 上传证明 预审 自动填表 智行办事",
    "申请进度":"审批 待办 审核 进度 结果 退回 政策更新", "机会雷达":"奖学金 资格 试算",
    "我的课表":"课程 空教室", "学业规划":"学习计划", "我的成长档案":"绩点 个人档案",
    "版本沙盘":"政策实验室 沙盘 预算 资助方案 3D 公平性 新旧对比 试办 无障碍 接驳 赶不上", "消息中心":"消息 通知",
    "文档管理":"上传 导入 入库 索引", "制度编译":"智行办事 发布制度 测试与修订 审核发布",
    "制度图谱":"知识图谱 流程", "办事向导":"准备材料 办理步骤", "系统维护":"演示数据 备份与恢复 用户管理 用户账号 学号 工号 新增学生",
}


def label(page, role):
    if page=="我想学" and role!="student":
        return "开课排班"
    if page=="校园出题":
        return "项目与组队" if role=="student" else "委托与验收"
    if page == "我的知识库" and role == "admin":
        return "文件与上传"
    if page == "业务目录" and role != "student":
        return "预览手动填报"
    if page == "申请进度":
        return "查申请进度" if role == "student" else "审批申请"
    if page == "协同申办" and role != "student":
        return "预览申请表"
    return LABELS.get(page, page)


MAIN_COUNT = 4


def sections(role):
    student, admin = role == "student", role == "admin"
    tasks = ["机会雷达","协同申办","申请进度","办事向导"]
    if not student:
        tasks = ["申请进度","机会雷达","协同申办","办事向导"]
    study = ["日程安排","我的课表","学期推演","学业规划"]
    if student:
        study += ["我的作品","我的成长档案"]
    return {
        "行动台":["工作台"],
        ("问答与申请" if student else "审批与问答"): (["教务问答",*tasks] if student else
                                       ["申请进度","教务问答",*tasks[1:]]),
        ("约课与组队" if student else "开班与项目"):["我想学","校园出题",*(["技能互助"] if student else []),"项目传承","活动报名"],
        **({"制度与资源":["制度编译","通知体检","版本沙盘","校园资源"]} if admin else
           {"学习与日程" if student else "日程与通知":study+([] if student else ["通知体检"])}),
        "我的消息":["消息中心"],
        "校园交流":["校园社区"],
        **({"学习与日程":study} if admin else {}),
        "制度资料":["我的知识库","知识治理","制度图谱"],
        "统计与评测":["数据看板","评测中心","版本对比"] + (["智能体评测"] if admin else []),
        **({"系统管理":["自动诊断","审计日志","系统维护"]} if admin else {}),
    }


def routes(groups, role):
    index = {p:g for g, pages in groups.items() for p in pages}
    for child, parent in PARENT.items():
        if parent in index and (child == "业务目录" or role == "admin"):
            index[child] = index[parent]
    return index


def resolve(page, sub, role):
    """Normalize existing bookmarks without trusting a role provided by the browser."""
    if page == "校园服务":
        page = sub if sub in SERVICES else "我的课表"
    if page == "智行办事":
        page = sub or ("制度编译" if role=="admin" else "业务目录")
    return {"政策实验室":"版本沙盘", "测试与修订":"制度编译",
            "审核发布":"制度编译", "政策更新":"申请进度"}.get(page,page)


def search_rows(groups, role):
    rows = []
    for page, group in routes(groups,role).items():
        title = label(page,role)
        aliases = ALIASES.get(page,"")
        if page in SERVICES:
            aliases += " 校园服务"
        if page == "申请进度" and role != "student":
            aliases += " 智行办事"
        rows.append((title,group,page+" "+aliases))
        if page == "校园社区":
            for name in COMMUNITY + (("内容审核",) if role=="admin" else ()):
                rows.append((name,group,"校园社区 私信" if name=="站内私信" else "校园社区"))
    return rows

