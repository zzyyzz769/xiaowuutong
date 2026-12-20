"""只将合成样本的无名编号送到交互座位图。"""
import streamlit as st

_scene=st.components.v2.component(
    "workshop_seats",
    html="""<section><div class="top"><strong>同一群人，换个排法</strong>
    <div class="switch"><button data-mode="0">按票数</button><button data-mode="1">按覆盖</button></div></div>
    <div class="rooms"></div><div class="note" aria-live="polite"></div></section>""",
    css="""
    *{box-sizing:border-box}section{background:#fffdf6;border:1px solid #d7e0d3;border-radius:18px;
    padding:18px;color:#214338;font:14px system-ui}
    .top,.switch,.rooms,.seats{display:flex;align-items:center;gap:6px;flex-wrap:wrap}
    .top{justify-content:space-between;margin-bottom:14px}.switch{background:#e9ede3;padding:3px;border-radius:12px}
    button{cursor:pointer;border:0;font:inherit;color:inherit;background:none;border-radius:10px;padding:7px 14px}
    button[aria-pressed=true]{background:#175d4b;color:white}button:focus-visible{outline:2px solid #c37037}
    .rooms{align-items:stretch;gap:10px}.room{flex:1;min-width:150px;padding:13px;border-radius:13px;
    background:linear-gradient(150deg,#e8f3eb,#f5f7ef);border-bottom:4px solid #cbdccf}
    .room:last-child{background:#fff1dd;border-color:#f3d9bb}
    .room>div:first-child{font-weight:600;display:flex;justify-content:space-between}
    .seats{gap:7px;align-content:flex-start;min-height:66px;padding:15px 0 6px;perspective:320px}
    .desk{display:block;position:relative;padding:0;width:23px;height:21px;background:#4a9679;
    border-radius:6px;box-shadow:0 4px #24654f;transform:rotateX(15deg);transition:transform .18s,box-shadow .18s}
    .desk:after{content:'';display:block;margin:auto;width:9px;height:9px;background:#ffefd8;border-radius:50%;
    box-shadow:inset -1px -2px #ecbd80,0 2px 2px #14372729}
    .room:last-child .desk{background:#da8952;box-shadow:0 4px #a3522e}
    .desk:hover,.desk[aria-pressed=true]{transform:translateY(-4px);outline:2px solid #493071;outline-offset:2px}
    .note{font-size:13px;line-height:1.55;padding-top:13px}
    @media(max-width:520px){section{padding:12px}.room{min-width:100%}.seats{min-height:0}.desk{width:21px}}
    """,
    js="""export default function({parentElement:root,data}){
      const area=root.querySelector('.rooms'),note=root.querySelector('.note'),bar=root.querySelector('.switch');
      const titles=['周三晚','周五下午','周六上午','暂未覆盖'];
      const draw=mode=>{
        const prev=new Map(Array.from(area.querySelectorAll('button')).map(el=>[el.dataset.n,el.getBoundingClientRect()]));
        area.replaceChildren();bar._mode=mode;
        for(const el of bar.children) el.setAttribute('aria-pressed',+el.dataset.mode===mode);
        const assignment=data.plans[mode];
        const details=i=>'模拟同学 '+(i+1)+' · 可来 '+titles.slice(0,3).filter((t,s)=>data.masks[i]&(1<<s)).join('、')+
          '。按票数分配到「'+titles[data.plans[0][i]]+'」，按覆盖人数分配到「'+titles[data.plans[1][i]]+'」。';
        for(let j=0;j<4;j++){
          let ids=assignment.map((val,i)=>val===j?i:-1).filter(i=>i>=0);
          if(!ids.length && j!==3)continue;
          let block=document.createElement('div');block.className='room';
          let head=document.createElement('div');head.textContent=titles[j];
          let count=document.createElement('span');count.textContent=ids.length+' 人';head.append(count);block.append(head);
          let tray=document.createElement('div');tray.className='seats';block.append(tray);area.append(block);
          for(const i of ids){
            let dot=document.createElement('button');dot.className='desk';dot.dataset.n=i;
            dot.setAttribute('aria-pressed',bar._idx===i);dot.title=details(i);dot.setAttribute('aria-label',details(i));
            dot.onclick=()=>{bar._idx=i;note.textContent=details(i);
              area.querySelectorAll('button').forEach(b=>b.setAttribute('aria-pressed',b===dot))};
            tray.append(dot)
          }
          if(!ids.length)tray.textContent='人人都有可选场次';
        }
        if(!data.quiet&&!matchMedia('(prefers-reduced-motion: reduce)').matches){
          for(const el of area.querySelectorAll('button')){
            const before=prev.get(el.dataset.n),after=el.getBoundingClientRect();
            if(before)el.animate([{transform:'translate('+(before.x-after.x)+'px,'+(before.y-after.y)+'px)'},{transform:'translate(0,0)'}],
               {duration:420,easing:'cubic-bezier(.22,.75,.26,1)'})
          }
        }
        note.textContent=bar._idx===undefined?'每张座位代表一名虚构同学。点选座位查看可来时段，再切换排法追踪同一个人。':details(bar._idx);
      };
      for(const el of bar.children)el.onclick=()=>draw(+el.dataset.mode);
      draw(bar._mode??0)
    }""",
)


def seats(masks,base,best):
    def assignment(plan):
        values=[3]*len(masks)
        for slot,group in plan:
            for i in group:
                values[i]=slot
        return values
    _scene(data={"masks":masks,"plans":[assignment(base),assignment(best)],
                 "quiet":bool(st.session_state.get("quiet_motion"))},key="seat_experiment")

