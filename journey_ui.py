"""The main workbench: choose a goal, then follow related tasks across pages."""
from datetime import date, datetime, timedelta
import streamlit as st
from campus_hub import Hub
from campus_plans import busy
from campus_route import ACTIONS, EXAMPLES, COPY, build, cards, pinned, pin, snapshot, project_match, practice_slots

_BOARD = st.components.v2.component(
    "campus_journey",
    html="""
    <article>
      <div class="scene">
        <div class="art"></div>
        <div class="content">
          <div class="badge"><i></i><span></span></div>
          <h1></h1>
          <form><input aria-label="一句话说出你的目标" maxlength="500" required autocomplete="off">
            <button class="send" type="submit">帮我规划 <span>↗</span></button></form>
          <div class="ideas"></div>
        </div>
      </div>
      <div class="path">
        <div class="caption"><b></b><button class="pin"></button></div>
        <div class="steps"></div>
        <div class="note"></div>
      </div>
    </article>""",
    css="""
    *{box-sizing:border-box}
    article{font-family:'Microsoft YaHei UI','PingFang SC',sans-serif;overflow:hidden;border-radius:21px;background:#fffefa;border:1px solid #dee3d9;color:#153e34;box-shadow:0 5px 17px #2b483709}
    .scene{position:relative;background:#123f36;color:white;isolation:isolate}
    .art{position:absolute;inset:0 0 0 auto;width:55%;z-index:-1;background-size:cover;background-position:center 54%;mask-image:linear-gradient(90deg,transparent,#000 42%)}
    .content{padding:26px 30px 25px;width:65%;max-width:800px;background:linear-gradient(90deg,#123f36 63%,#123f3699 84%,transparent)}
    .badge{display:flex;align-items:center;gap:9px;color:#ffe4ad;font-size:12px;letter-spacing:1px;font-weight:600}
    i{width:9px;height:9px;background:#ffc97c;border-radius:50%;box-shadow:0 0 0 5px #ffd88520}
    h1{font-size:clamp(22px,2.25vw,30px);letter-spacing:.8px;line-height:1.36;margin:13px 0 18px;font-weight:650}
    form{display:flex;align-items:center;padding:5px 5px 5px 15px;background:#fffefa;border:1px solid #ffffff3b;border-radius:15px;box-shadow:0 5px 18px #051d1940}
    form:focus-within{outline:3px solid #f8ce91}
    input,button{font-family:inherit;font-size:14px;border:none;outline:none}
    input{min-width:0;flex:1;background:none;color:#1b3e33;padding:0;height:40px}
    input::placeholder{color:#647773}
    button{cursor:pointer;border-radius:10px;padding:0;background:transparent;color:inherit;transition:transform .16s,box-shadow .16s}
    button:hover{transform:translateY(-2px)}button:focus-visible{outline:3px solid #e29238;outline-offset:2px}
    .send{flex:none;background:#f4c77b;color:#243a2f;padding:11px 17px;font-weight:bold}
    .send span{margin-left:4px}.ideas{display:flex;flex-wrap:wrap;gap:7px;margin-top:13px}
    .ideas button{font-size:12px;border-radius:20px;padding:6px 12px;border:1px solid #ffffff38;background:#154d42d9}
    .ideas .picked,.ideas button:hover{color:#143c32;background:#f7eed8}
    .path{padding:20px 26px 16px}
    .caption,.steps{display:flex;align-items:center;gap:12px}.caption{justify-content:space-between;margin-bottom:15px}
    b{font-size:17px;line-height:1.5;overflow-wrap:anywhere}.pin{font-size:12px;color:#1a6454;background:#e7f1e5;padding:7px 13px;flex:none}
    .steps{display:grid;grid-template-columns:repeat(var(--n),minmax(0,1fr));gap:18px;align-items:stretch}
    .step{--t:#22594c;--s:#e3f1e9;display:flex;position:relative;align-items:flex-start;text-align:left;flex-direction:column;background:var(--s);color:var(--t);padding:14px 16px 16px;border-radius:15px;min-width:0;animation:reveal .32s ease both;animation-delay:var(--delay)}
    .step:nth-child(4n+2){--t:#72472c;--s:#fcf0d9}.step:nth-child(4n+3){--t:#504776;--s:#eceafa}.step:nth-child(4n+4){--t:#974e3a;--s:#fae8e1}
    .step:hover{box-shadow:inset 0 0 0 1px var(--t),0 5px 14px #19312a12}
    .step:not(:last-child):after{content:"›";font-size:22px;font-weight:400;color:#84958c;position:absolute;right:-13px;top:40%}
    .step span{width:100%;display:flex;gap:8px;align-items:center;justify-content:space-between;font-size:12px;font-weight:bold;line-height:1.5}
    .step em{font-style:normal;background:#ffffffbf;padding:3px 8px;border-radius:7px;line-height:1.5;white-space:nowrap}
    .step strong{font-size:16px;margin:12px 0 6px}.step small{font-size:12px;line-height:1.6;overflow-wrap:anywhere}
    .step svg{width:25px;height:25px;fill:none;stroke:currentColor;stroke-width:1.7;stroke-linecap:round;stroke-linejoin:round}
    .note{margin-top:12px;color:#5e7169;font-size:12px;line-height:1.65}
    @keyframes reveal{from{opacity:.3;transform:translateY(5px)}to{opacity:1}}
    @container (max-width:820px){.content{width:81%}}
    article{container-type:inline-size}
    @container (max-width:700px){
      .path{padding:16px}.content{width:100%;padding:21px 17px;background:linear-gradient(90deg,#123f36 34%,#123f3655)}
      .art{width:70%}.ideas button{padding:5px 9px}.send{padding:10px 12px}
      .steps{grid-template-columns:1fr 1fr;gap:9px}.step{padding:12px}.step:after{display:none}.step strong{font-size:14px}
      .step span{flex-wrap:wrap;gap:5px}.step:only-child{grid-column:1/-1}.caption b{font-size:15px}h1{font-size:21px}
    }
    @media(prefers-reduced-motion:reduce){*{transition:none!important;animation:none!important}}
    article.quiet *{transition:none;animation:none}
    """,
    js="""
    export default function({parentElement:root,data:d,setTriggerValue:send}){
      const $=s=>root.querySelector(s),el=(s,t)=>{let e=document.createElement(s);e.textContent=t;return e};
      const input=$('input'),ideas=$('.ideas'),steps=$('.steps');
      $('article').classList.toggle('quiet',d.quiet);
      $('.art').style.backgroundImage='url(data:image/webp;base64,'+d.art+')';
      $('.badge span').textContent=d.badge;
      $('h1').textContent=d.heading;
      input.placeholder=d.placeholder;
      if(input.dataset.prev!==d.text){input.value=d.text;input.dataset.prev=d.text}
      $('form').onsubmit=e=>{
         e.preventDefault();
         if(input.value.trim())send('choice',{action:'plan',text:input.value.trim()});else input.focus()
      };
      ideas.replaceChildren();steps.replaceChildren();
      d.ideas.forEach(([name,text],i)=>{
        const b=el('button',name);
        b.classList.toggle('picked',text===d.text);
        b.onclick=()=>{input.value=text;send('choice',{action:'example',i})};ideas.append(b)
      });
      $('.caption b').textContent=d.title;
      $('.pin').textContent=d.saved?'取消固定':d.hasPin?'替换已固定路线':'固定到首页';
      $('.pin').onclick=()=>send('choice',{action:'pin'});
      $('.note').textContent=d.note;
      const icons=[
       'M3 4h18v12H3zM8 20h8M12 16v4M7 12l4-4 3 3 3-3',
       'M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8M2 21v-2a6 6 0 0 1 6-5h2a6 6 0 0 1 6 5v2M16 4a4 4 0 0 1 0 7M18 15q4 1 4 6',
       'M5 3h14v18l-7-4-7 4zM9 10l2 2 4-5',
       'M4 5h16v15H4zM8 3v4M16 3v4M4 10h16M9 15l2 2 4-4'
      ];
      steps.style.setProperty('--n',d.steps.length<5?d.steps.length:Math.ceil(d.steps.length/2));
      d.steps.forEach((s,i)=>{
        const b=el('button',''),top=el('span',''),svg=document.createElementNS('http://www.w3.org/2000/svg','svg');
        const path=document.createElementNS(svg.namespaceURI,'path');
        svg.setAttribute('viewBox','0 0 24 24');path.setAttribute('d',icons[i%4]);svg.append(path);top.append(svg);
        top.append(el('em',s.tag||'前往 ↗'));b.className='step';b.style.setProperty('--delay',i*.05+'s');
        b.append(top,el('strong',String(i+1).padStart(2,'0')+'　'+s.title),el('small',s.desc));
        b.onclick=()=>send('choice',{action:'step',i});steps.append(b);
      });
    }""",
)


def launch(plan,key):
    ss=st.session_state
    text=plan["text"]
    target=ACTIONS[key]
    if key=="learn":
        # Never carry a combined sentence with grades/financial details to a group activity.
        text=("想学"+plan["topic"]+"，"+plan["room"]) if plan["topic"] else ""
    if key in ("class","team"):text=plan["topic"]
    if key=="seats":text="排班试验"
    if key=="review":text="核对开班"
    if key=="issue":
        ss.open_issue=True
        if "match" in plan["steps"]:text=""
    if key=="team":
        ss.project_section="项目列表"
        ss.action_project=ss.get("suggested_project")
    if key=="match":ss.help_query=text
    if key=="budget":
        ss.budget_requested=True
        if text:
            ss.budget_text=text
            ss.budget_autoread=True
    if key=="access":
        ss.visit_requested=True
        ss.pilot_from_desk=True
        ss.pilot_pressure=any(w in text for w in ("压力测试","排队变长","提前关窗","下雨","延误"))
    if key=="ask" and text:ss.home_question=text
    if key in ("time","audit") and len(plan["steps"])>1:text=""
    ss.hub_input=(target,text)
    ss.path_cursor=key
    ss.pending_navigation=(target,"")


def title(plan,student):
    steps=plan["steps"]
    if len(steps)==1:return COPY[steps[0]][0]
    if "budget" in steps:return "从资助预算到申请审批"
    if "access" in steps:return "先试办，再发布"
    if "match" in steps:return "找到适合我的资助，跟进办理结果"
    if "class" in steps:return ("从约课意向到项目验收" if "issue" in steps else "让同学们约的课开起来")
    if "learn" in steps and "team" in steps:return "从学会一项技能到交出第一件作品"
    if "peer" in steps:return "找个搭档，约一次练习"
    if "deliver" in steps:return "从组队到交付"
    return "我的行动路线" if student else "本次工作安排"


def board(h,data,art,quiet):
    ss=st.session_state
    student=h.role=="student"
    ideas=EXAMPLES[h.role]
    saved=pinned(h)
    if "journey" not in ss:
        ss.journey=saved or build(ideas[0][1],h.role)
    plan=ss.journey
    recommended=project_match(plan,data,h.name) if "team" in plan["steps"] else None
    ss.suggested_project=recommended["project"]["id"] if recommended else None
    same=bool(saved and all(plan[k]==saved[k] for k in ("steps","topic","room")))
    draft=not saved and "path_custom" not in ss
    def choose():
        event=ss.journey_board.choice
        if not isinstance(event,dict):return
        kind=event.get("action")
        i=event.get("i")
        if kind=="pin":
            pin(h,None if same else plan)
            ss.path_custom=True
        if kind=="step" and type(i)==int and 0<=i<len(plan["steps"]):
            step=plan["steps"][i]
            from campus_language import constraints
            if step=="learn" and plan["room"]=="普通教室" and not constraints(plan["text"])["own"]:
                room=next((w["room"] for w in data["wishes"] if w["topic"]==plan["topic"]),None)
                if room:
                    launch(dict(plan,room=room),step)
                    return
            launch(plan,step)
        if kind in ("plan","example"):
            raw=event.get("text","") if kind=="plan" else ideas[i][1] if type(i)==int and 0<=i<len(ideas) else ""
            if not isinstance(raw,str) or not raw.strip():return
            fresh=build(raw,h.role)
            ss.journey=fresh
            ss.path_custom=True
            ss.pop("path_cursor",None)
            from campus_action import month_request
            if len(fresh["steps"])==1 and not month_request(fresh):launch(fresh,fresh["steps"][0])
    subtitle="点击步骤即可开始。固定只保存路线、技能类别和设备类型，不保存原话。"
    if same:subtitle="已固定到当前账号。办理状态来自实际记录，每次回到这里都会更新。"
    if draft:subtitle="这是一条示例路线，状态来自当前账号。输入自己的目标，或点上方话题换一条。"
    scene=("handbook.webp" if set(plan["steps"])&{"match","apply","budget","policy","ask"} else
           "studio.webp" if set(plan["steps"])&{"peer","term","plan"} else "campus.webp")
    _BOARD(key="journey_board",data=dict(
        heading="今天，你想做成什么事？" if student else "今天，想帮同学解决什么？",
        badge="校务通 · 智行　 /　 "+{"student":"学生","admin":"管理员","counselor":"辅导员"}[h.role]+"行动台",
        placeholder="想学什么、找谁一起做，或者要办什么手续…" if student else "说说想开设的课程、要安排的资源或待办事项…",
        text="" if draft else plan["text"],ideas=ideas,quiet=quiet,art=art(scene),
        title=("示例　" if draft else "")+title(plan,student),saved=same,hasPin=bool(saved),
        steps=cards(plan,data,h.name,h.role),note=subtitle),on_choice_change=choose)
    if saved and not same and st.button("回到已固定的路线"):
        ss.journey=saved
        ss.pop("path_cursor",None)
        st.rerun()


def breadcrumb(page,go):
    ss=st.session_state
    plan=ss.get("journey")
    key=ss.get("path_cursor")
    if not plan or key not in plan["steps"] or ACTIONS[key]!=page:return
    steps=plan["steps"]
    index=steps.index(key)
    if len(steps)<2:return
    with st.container(key="path_trail"):
        a,b,c=st.columns([1.1,2.9,1.7],vertical_alignment="center")
        if a.button("回行动台",icon=":material/arrow_back:",width="stretch"):
            go("工作台")
        b.caption(f"第 {index+1} / {len(steps)} 步　·　"+title(plan,ss.user["role"]=="student"))
        if index+1<len(steps):
            target=steps[index+1]
            if c.button("接着办 · "+COPY[target][0],width="stretch",key="way_next"):
                launch(plan,target)
                st.rerun()
        else:c.caption("最后一步 · 结果以实际记录为准")


def recommend(h,data,go):
    from campus_hub import cycles,slots
    plan=st.session_state.journey
    keys=plan["steps"]
    def enter(key):
        launch(plan,key)
        st.rerun()
    if h.role!="student" and "class" in keys and data["wishes"]:
        from workshop import solve,count
        w=next((w for w in data["wishes"] if w["topic"]==plan["topic"]),data["wishes"][0])
        masks=h.sample(dict(monday=w["monday"],room=w["room"],topics=[w["topic"]]))
        normal,better=solve(masks,16,True,10 if len(masks)>=10 else 1,7,0)
        st.markdown("#### 哪种安排能让更多人参加？")
        st.text(f'{w["topic"]} · {w["monday"]} 那周 · {w["room"]}')
        st.progress(count(better)/max(len(masks),1),text=f'按人数排可安排 {count(better)} 人，按票数排可安排 {count(normal)} 人')
        st.caption("每场 16 个位子，最多两场。点击后可修改容量，核对时间和场地。")
        if st.button("调整开班方案",type="primary"):enter("class")
        return
    if h.role=="student" and "team" in keys:
        picked=project_match(plan,data,h.name)
        if picked:
            project=picked["project"]
            st.markdown("#### 可以先试试这个项目")
            st.text(project["title"])
            if picked["skills"]:
                st.caption("你会的"+"、".join(picked["skills"])+"正好用得上。可选时段为"+slots(picked["mask"])+"。")
            else:st.caption("看看项目分工，先试做一项小任务。")
            a,b=st.columns(2)
            if a.button("看项目与分工",type="primary",width="stretch"):enter("team")
            times=practice_slots(h,picked)
            marker=f'项目练习 #{project["id"]}'
            existing=next((r for r in h.calendar() if r["note"]==marker and datetime.fromisoformat(r["finish"])>datetime.now()),None)
            if existing:
                b.caption("已预留 "+existing["start"][:16].replace("T"," "))
            elif times:
                with b.popover("留 30 分钟试做",width="stretch"):
                    st.caption("已避开课表、报名和日程，前后各留 10 分钟。只加入本人日历，不会报名或邀请队友。")
                    start,end=st.radio("选择时间",times,format_func=lambda x:x[0].strftime("%m月%d日 %H:%M")+" – "+x[1].strftime("%H:%M"))
                    if st.button("确认加入我的日程",type="primary"):
                        fresh=project_match(plan,snapshot(h),h.name)
                        if (not fresh or fresh["project"]["id"]!=project["id"]
                                or (start,end) not in practice_slots(h,fresh)):
                            st.warning("项目或时间已经变化，请刷新后重新选择。")
                        else:
                            try:
                                h.book("试做 · "+project["title"],start,end,"自行安排",marker)
                                st.rerun()
                            except ValueError as exc:st.warning(str(exc))
            else:b.caption("暂未找到合适的练习时间")
            return
    if "peer" in keys:
        options=cycles({k:v for k,v in data["peers"].items() if v["visible"]},h.name)
        st.markdown("#### 找到能互相教的同学")
        if options:
            users,mask=options[0]
            st.text(" → ".join(data["peers"][u]["teach"] for u in users))
            st.caption(f"{len(users)} 人技能互补，共同时段为{slots(mask)}。所有人确认后才会加入日程。")
        else:st.caption("先填写愿意教的技能、想学的技能和时间，自行决定是否公开。")
        if st.button("查看互助搭配",type="primary"):enter("peer")
        return
    if "budget" in keys:
        st.markdown("#### 先比较，再决定")
        st.text("用同一批学生比较覆盖人数、困难学生人数和预算缺口。")
        if st.button("进入资助模拟",type="primary"):enter("budget")
        return
    if "access" in keys:
        st.markdown("#### 谁可能赶不上？")
        st.text("把同一个人放到两条路线里，找出赶不上办理的原因。")
        if st.button("比较办理路线",type="primary"):enter("access")
        return
    if "match" in keys:
        funds=[e for e in data["catalog"] if e.get("fund") and (not e.get("due") or e["due"]>=date.today().isoformat())]
        st.markdown("#### 先看哪些资助能申请")
        st.text(f"有 {len(funds)} 项带预算的资助开放。还需核对资格、名额和互斥条件。")
        if st.button("逐项核对条件",type="primary"):enter("match")
        return
    st.markdown("#### 从这一步开始")
    st.text(COPY[keys[0]][1])
    if st.button(COPY[keys[0]][0],type="primary"):enter(keys[0])


def followups(h,data,go):
    """Small actionable inbox. Use actual membership, feedback and authorizations."""
    student=h.role=="student"
    todo=[]
    for p in data["projects"]:
        name=h.name
        if student and name in p["invites"]:
            todo.append(("校园出题","查看邀请 · "+p["title"]))
        if student and name in p["team"]:
            work=p["work"].get(name,[])
            if not work or work[-1]["status"]=="请修改":
                todo.append(("校园出题","继续交付 · "+p["title"]))
        if p["owner"]==name and (p["applications"] or any(v and v[-1]["status"]=="待验收" for v in p["work"].values())):
            todo.append(("校园出题","待处理 · "+p["title"]))
    if student and any(h.name not in x["agreed"] and x["status"]=="待确认" for x in data["exchange"]):
        todo.append(("技能互助","确认互助邀请"))
    if not student and data["wishes"]:
        todo.append(("我想学",f'有 {len(data["wishes"])} 组开课意向'))
    if student and any(not e["enrolled"] and e["enrolled_count"]<e["capacity"] for e in data["events"]):
        todo.append(("我想学","工作坊已开放，查看场次与名额"))
    events=sorted(e for e in busy(h,date.today(),date.today()+timedelta(days=2)) if e[1]>datetime.now())
    if events:
        a,b,t,place=events[0]
        todo.insert(0,("日程安排",a.strftime("%m月%d日 %H:%M")+" · "+t))
    if todo:
        for i,(target,caption) in enumerate(todo):
            if st.button(caption,key=f"todo_{i}",icon=":material/arrow_forward:"):
                go(target)
    else:
        st.caption("未来三天没有待确认的邀请或已排日程。")
    if student and data["wishes"]:
        w=data["wishes"][0]
        st.caption(f'已登记 · {w["topic"]}　{w["monday"]} 那周')
    if st.button("查看日程安排",icon=":material/calendar_month:"):
        go("日程安排")

