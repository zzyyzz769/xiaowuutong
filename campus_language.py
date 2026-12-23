"""Shared, conservative parsing for campus requests. Original text is never rewritten in storage."""
import re
import unicodedata
from decimal import Decimal

_DIGITS = "零一二三四五六七八九"
_C = _DIGITS + "〇两十百千万亿"
_NUMBER = rf"(?:[\d{_C}]+(?:[点.][\d{_DIGITS}]+)?)"


def number(raw):
    raw = raw.replace("〇","零").replace("两","二").replace("点",".")
    for i, ch in enumerate(_DIGITS):
        raw = raw.replace(ch,str(i))
    for unit,scale in (("亿",10**8),("万",10000),("千",1000),("百",100),("十",10)):
        if unit in raw:
            a,b=raw.split(unit,1)
            if unit in b or not a and unit!="十":
                raise ValueError("请写明数值")
            return number(a or "1")*scale + number(b or "0")
    return Decimal(raw)


def plain(text):
    return unicodedata.normalize("NFKC",text).strip()


def normalize_clause(sentence):
    """Normalize conditions separately from evidence and material names."""
    if re.match(r"^(?:须提供|需提供|申请材料[：:]|提交材料[：:]|材料[：:]|需提交|须提交|流程|审批流程|办理流程)",sentence):
        return re.sub(r"^(?:须提供|需提供|申请材料[：:])","需提交",sentence)
    t=plain(sentence)
    t=re.sub(r"(?i)(?:平均学分绩点|学分绩点|平均绩点|GPA)","绩点",t)
    t=re.sub(r"(?:专业成绩排名|专业名次|成绩排名)","专业排名",t)
    t=re.sub(r"(?:无不及格课程|没有不及格课程|无挂科科目)","无挂科",t)
    t=re.sub(r"(?:不得少于|不少于|大于等于|≥|>=)","不低于",t)
    t=re.sub(r"(?:不高于|小于等于|≤|<=)","不超过",t)
    t=re.sub(r"百分之("+_NUMBER+r")",r"\1%",t)
    t=re.sub(r"(前|低于|高于|超过|至少|达到|至多|大于|小于|等于|为)\s*("+_NUMBER+")",
             lambda m:m[1]+_read(m[2]),t)
    for field,unit in (("绩点","分"),("学分","学分"),("月收入","元"),("挂科","门")):
        t=re.sub("("+field+r"[^\d,且]{1,6}\d+(?:\.\d+)?)"+unit+r"(?=,|$|且)",r"\1",t)
    return t


def facts(text):
    t=plain(text)
    t=re.sub(r"专业(?!排名)(?:在)?前","专业排名前",t)
    t=re.sub(r"百分之("+_NUMBER+r")",r"\1%",t)
    t=re.sub(r"(绩点|GPA|(?:专业|德育)?排名|家庭月收入|学分|挂科|挂了|年级|提前)"
             r"(\s*(?:为|是|在|改为|改成|:)?\s*[前第]?)("+_NUMBER+")",
             lambda m:m[1]+m[2]+_read(m[3]),t,flags=re.I)
    t=re.sub(r"(绩点|GPA|(?:专业|德育)?排名|学分|家庭月收入)\s*不是\s*(?:前)?"+_NUMBER+
             r"%?\s*,?\s*(?:而?是|应为|实际为)\s*([前第]?"+_NUMBER+r"%?)",
             lambda m:m[1]+m[2],t,flags=re.I)
    t=re.sub(r"(绩点|GPA|(?:专业|德育)?排名|学分|家庭月收入)\s*不是",r"\1未知,",t,flags=re.I)
    return re.sub(r"(绩点|GPA|排名|学分|家庭月收入)([前第]?)("+_NUMBER+")",
                  lambda m:m[1]+m[2]+_read(m[3]),t,flags=re.I)


def _read(raw):
    try:
        return format(number(raw),"f")
    except ArithmeticError:
        return "未知"
    except ValueError:
        return "未知"


_NO=r"(?:不想|不要|不需要|不打算|不用|不必|无需|不去|不考虑|不愿|不参加|拒绝|暂不|别|不)(?:再|去|用|参加|去找|找|给我|帮我|去上|上|学|和别人|和其他人|任何)*"
_GROUP=r"(?:组队|组团|团队|队友|组员|搭档|项目|参赛|合作|找人|一起做)"
_COURSE=r"(?:约课|培训|课程|报班|开班|工作坊|上课|上培训班|报名课程)"
_ROOM=r"(?:电脑机房|机房|电脑|PC)"


def constraints(raw):
    t=plain(raw)
    solo=bool(re.search(_NO+_GROUP+r"|独自|独立完成|一个人(?:完成|做)|自己做",t))
    own=bool(re.search(_NO+_ROOM+r"|(?:我有|自带|自备|已有|自己有|带了)(?:一台)?(?:电脑|笔记本)",t,re.I))
    no_course=bool(re.search(_NO+_COURSE,t))
    no_apply=bool(re.search(_NO+r"(?:申请|申报|办理|提交)",t))
    # Preserve access needs such as “没有电脑”, “不会剪辑” and “没有挂科”.
    positive=re.sub(_NO+"(?:"+_GROUP+"|"+_COURSE+"|"+_ROOM+r"|申请|申报|办理|提交|互助|互练|交换技能|招募|报名活动|报名|活动|提醒我|学习|剪辑|拍摄)"," ",t,flags=re.I)
    return dict(positive=positive,solo=solo,own=own,no_course=no_course,no_apply=no_apply)


_MONEY=r"([\d零〇一二两三四五六七八九十百千万亿.点]+)(?![\d,，.点])"


def amounts(raw):
    text=plain(raw)
    text=re.sub(r"(?<![\d,])\d{1,3}(?:,\d{3})+(?!\d|,\d)",lambda m:m[0].replace(",",""),text)
    text=re.sub(r",(?=[^\d])"," ",text)
    result={}
    for field,pattern in [
        ("delta",r"(?:预算|经费|资金)?(?:再)?(减少|缩减|削减|下调|压缩|砍掉|降低|减去|增加|追加|提高|上调|减|加)(?!到|至)(?:预算|经费|资金)?"),
        ("budget",r"(?:预算|总额|资金|投入|一共|经费)(?:上限|共计|减少至|增加至|减到|降至|改为|调整为|是|有|为|约|共|:)?"),
        ("unit",r"(?:每人|每名学生|单人|一个人|每个学生)(?:发放|补助|资助|发|给|为|:)?")]:
        matches=list(re.finditer(pattern+r"\s*"+_MONEY,text))
        values=set()
        for m in matches:
            try:
                v=number(m.groups()[-1])
                if v!=int(v) or not 0<=v<=100000000:
                    raise ValueError
                if field=="delta" and m[1] not in ("增加","追加","提高","上调","加"):
                    v=-v
                values.add(int(v))
            except (ArithmeticError,ValueError):
                values.add(None)
        if matches:
            if len(values)!=1 or None in values:
                result["unclear"]=True
            else:
                result[field]=values.pop()
    return result
