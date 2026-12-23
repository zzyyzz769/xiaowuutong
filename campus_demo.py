"""仅在新建的临时目录运行，关闭后不写回。"""
from pathlib import Path
from tempfile import TemporaryDirectory, gettempdir
import argparse
import os
import secrets
import shutil
import subprocess
import sys


def seed(folder,include_funds=True):
    from campus_hub import Hub, week
    from datetime import timedelta
    from rag_core import CampusRAG
    folder=Path(folder).resolve()
    temporary = folder.parent == Path(gettempdir()).resolve() and folder.name.startswith("CampusDemo_")
    if not (temporary or folder.is_relative_to(Path.cwd().resolve())) or any((folder/f).exists() for f in ("campus_system.db","rulelens.db")):
        raise ValueError("请在全新的演示目录创建样本。")
    rag=CampusRAG(str(folder/"data"),str(folder/"chroma_db"),str(folder/"campus_system.db"), isolated_demo=True)
    def hub(name,role="student"):
        return Hub(rag,{"username":name,"role":role})
    admin=hub("admin","admin")
    monday=week()+timedelta(weeks=1)
    with rag._connect() as c:
        salt,digest,n=rag._hash_password(secrets.token_hex(40))
        for i in range(1,28):
            name=f"demo{i:02d}"
            c.execute("INSERT INTO users(username,role,salt,password_hash,iterations,created_at) VALUES(?,'student',?,?,?,?)",
                      (name,salt,digest,n,rag._now()))
    for i,mask in enumerate([4]+[3]*9+[5]*9+[2]*5+[4]*4):
        hub(f"demo{i:02d}" if i else "student").wish("视频剪辑","电脑机房",monday,mask,True)
    for account in ("lin","zhou"):
        admin.add_student(account,"Workshop@123")
    with rag._connect() as c:
        c.execute("UPDATE users SET must_change_password=0 WHERE username IN ('lin','zhou')")
    hub("student").profile(["字幕","剪辑"],4,"剪辑","口语",True)
    hub("lin").profile(["设计","策划"],6,"设计","剪辑",True)
    hub("zhou").profile(["口语","拍摄"],5,"口语","设计",True)
    hub("counselor","counselor").create_project("新生借书指南 · 虚构委托",
        "虚构的图书馆希望新生能看懂借书步骤。请用自制或已获授权的素材完成一条 45 秒短片。也可先提交文字分镜。",
        ["策划","剪辑","字幕","拍摄"],7,(monday+timedelta(weeks=2)).isoformat(),4,
        ["说明借书步骤","给关键镜头配字幕","注明素材来源与授权"],"为开头 15 秒写出分镜和两条字幕。","演示图书馆 · 站内联系 counselor")
    import rulelens_service as svc
    from campus_access import fingerprint,DEFAULT
    with svc.using_database(folder/"rulelens.db"):
        svc.init()
        policy=svc.dispatch("compile",dict(title="校级奖学金（演示）",source=svc.DEMO),"admin","admin")["policy"]
        svc.dispatch("publish",dict(policy=policy,confirm=True,visit=DEFAULT,confirm_visit=True,
            visit_source=fingerprint(policy),deadline=(monday+timedelta(days=3)).isoformat()),"admin","admin")
        if include_funds:
            from campus_funding import plan_body,GOALS
            for title,x,y,unit in [("明德助学金（演示）",20,50,3000),("励学补助（演示）",30,45,1800)]:
                p=svc.dispatch("compile",dict(title=title,source=plan_body(x,y,True)),"admin","admin")["policy"]
                svc.dispatch("publish",dict(policy=p,confirm=True,confirm_fund=True,fund_source=fingerprint(p),
                    fund=dict(unit=unit,budget=unit*30,group="本学年学业资助",priority=GOALS[2]),
                    deadline=(monday+timedelta(days=5)).isoformat()),"admin","admin")
    return rag


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--port",type=int,default=8518)
    parser.add_argument("--preview",action="store_true",help=argparse.SUPPRESS)  # 兼容旧的快捷方式
    args=parser.parse_args()
    origin=Path(__file__).resolve().parent
    with TemporaryDirectory(prefix="CampusDemo_",ignore_cleanup_errors=True) as td:
        p=Path(td)
        for name in ("app.py","campus_route.py","journey_ui.py","policy_paths.py","campus_funding.py","campus_study.py","funding_ui.py","campus_access.py","access_ui.py","assets/visit.html",
                     "campus_resilience.py","pressure_ui.py","campus_language.py","campus_advisor.py","campus_answers.py","campus_cards.py","campus_hub.py",
                     "campus_action.py","action_ui.py","policy_audit.py",
                     "campus_motion.py","campus_nav.py","campus_plans.py","growth.py","growth_ui.py",
                     "hub_ui.py","planner_ui.py","policy_lab.py","rag_core.py","rulelens_engine.py","seat_map.py",
                     "rulelens_service.py","rulelens_ui.py","workshop.py","competition_replay.py","workshop_sample.csv",
                     "tests/competition_cases.json",".streamlit/config.toml","assets/campus.css","assets/motion.css",
                     "assets/cohort.html","assets/campus.webp","assets/studio.webp","assets/handbook.webp"):
            (p/name).parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(origin/name,p/name)
        old=Path.cwd()
        try:
            os.chdir(p)
            print("正在准备独立演示，所有人物与意向为虚构。请勿录入真实个人信息。",flush=True)
            seed(p)
            print(f"打开 http://127.0.0.1:{args.port} 。按 Ctrl+C 退出，演示改动不写回原目录。",flush=True)
            subprocess.run([sys.executable,"-X","utf8","-m","streamlit","run","app.py",
                            "--server.address=127.0.0.1",f"--server.port={args.port}","--server.headless=false"],
                           cwd=p,env={**os.environ,"CAMPUS_ISOLATED_DEMO":"1"},check=True)
        finally:
            os.chdir(old)


if __name__=="__main__":
    main()

