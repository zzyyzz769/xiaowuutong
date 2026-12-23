"""Offline demonstration evidence. Python 3.10+, no AI service or application database needed."""
from datetime import datetime
import argparse
import json
import sys

from campus_access import DEFAULT,stress,target
from campus_resilience import experiment,council,SHOCKS
from campus_funding import impact,propose
from campus_advisor import question_values
from campus_action import schedule,windows_for
from campus_route import build
from policy_audit import challenge
from rulelens_engine import compile_local,inspect,simulate
from rulelens_service import DEMO


def require(ok,msg):
    if not ok:raise RuntimeError(msg)


def report():
    original=compile_local(DEMO,"校级奖学金（模拟）")
    new=compile_local(DEMO.replace("3.5","3.7"),"修订稿")
    uncertain=compile_local(DEMO+"另需通过面试。","未完成")
    audit=challenge(new,original)
    require(inspect(uncertain) and any(t["before"]=="pass" and t["after"]=="fail" for t in audit["changes"]),
            "未识别人工条件或修订影响")
    cohort=simulate(original,original,1000,include_students=True)["students"]
    result=stress(cohort,DEFAULT,7)
    minimum=target(result["plans"],result["pairs"],80)
    require(minimum and minimum["cost"]==7 and result["pairs"]==40,"基础样本变化")
    scenarios=[]
    for kind in SHOCKS:
        x=experiment(result,minimum,kind,10,80)
        scenarios.append({"压力":kind,"首个未达标分钟":x["first"],"压力下无障碍办完":x["stress"]["stepfree"],
                          "最低成本":x["fix"]["cost"] if x["fix"] else None,
                          "调整后办完":x["proposed"]["stepfree"],"新增未办完编号":[r["id"] for r in x["rows"] if r["lost"]],
                          "逐项意见":council(x)})
    q=scenarios[0]
    require((q["首个未达标分钟"],q["压力下无障碍办完"],q["最低成本"],q["调整后办完"])==(6,29,9,34),"压力测试复验不一致")
    plan=propose("模拟助学金",800000,3000,1000,30,50,True,"春季")[1]
    cut=impact(plan,1000000)
    require((cut["old"],cut["now"],cut["groups"]["困难"])==(312,266,[150,150]),"资助复验不一致")
    student="我是大二学生，没有电脑，想学剪辑，周末只有周六有空，不想组队，帮我安排接下来一个月的学习计划"
    action=build(student,"student")
    require(action["steps"]==["learn"] and action["room"]=="电脑机房","口语意图不符合预期")
    slots=schedule(action["topic"],action["room"],*windows_for(student),[],datetime(2026,12,20,12))
    require(all(s["block"][0].weekday()==5 for s in slots),"时间约束失效")
    inputs=["我绩点不是3.4，是3.6，专业前17%，无挂科","绩点三点六，专业前百分之十七，没挂科","绩点3.4，绩点3.6"]
    answers=[question_values(t) for t in inputs]
    require(answers[0]==answers[1]==dict(gpa=3.6,rank=17,failed=0) and answers[2]==dict(gpa=None),"更正或歧义复验失败")
    return {"说明":"固定虚构案例，非真实试用。天气等变化用指定的分钟数表示。未接入实际客流。","Python":sys.version.split()[0],
            "输入":dict(zip(inputs,answers)),"计划":slots,"修订反例":audit["changes"],"资金":cut,
            "压力前":{"总数":1000,"资格人数":40,"原安排无障碍办完":result["base"]["stepfree"],
                    "目标比例":80,"最低点数":7,"无障碍办完":minimum["stepfree"]},"压力后":scenarios}


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--json",action="store_true")
    args=parser.parse_args()
    r=report()
    if args.json:
        print(json.dumps(r,ensure_ascii=False,indent=2,default=str))
    else:
        print(r["说明"])
        print("口语更正、歧义保留、四周约束和制度修订反例通过。")
        print("困难优先 · 100 万减至 80 万，总名额 312 → 266，其中困难样本 150 → 150。")
        print("按每条路线至少 80% 且个体无差异，从 7 点方案分别增加 10 分钟压力。")
        for s in r["压力后"]:
            print(s["压力"],"首次未达标分钟",s["首个未达标分钟"],"办完人数",s["压力下无障碍办完"],
                  "达标点数",s["最低成本"],"调整后人数",s["调整后办完"])
        print("运行 python national_check.py --json 可核对逐项依据和合成编号。")
