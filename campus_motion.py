"""Shared wayfinding and process feedback. No timers for task completion."""
from html import escape
import streamlit as st
from campus_nav import COMMUNITY, MAIN_COUNT, label, routes, search_rows


def track_html(labels, completed, *, stopped=False, busy=False, title=""):
    """completed is the count of finished steps, never the active step index."""
    labels = list(labels)
    total = len(labels)
    if not total:
        return ""
    done = max(0, min(int(completed), total))
    amount = 100 * done / total
    nodes = []
    for i, label in enumerate(labels):
        state = "done" if i < done else "next"
        if i == done:
            state = "returned" if stopped else "active"
        icon = {"done":"✓", "returned":"!"}.get(state, str(i+1))
        status = {"done":"已完成","active":"当前","next":"未开始","returned":"退回"}[state]
        nodes.append(f'<li class="{state}"><b aria-hidden="true">{icon}</b>'
                     f'<span><small>{status}</small>{escape(str(label))}</span></li>')
    mode = " running" if busy and done < total and not stopped else ""
    return (f'<section class="campus-track{mode}" role="status" aria-live="polite">'
            f'<div class="track-title"><strong>{escape(title)}</strong><span>已完成 {done} / {total}</span></div>'
            f'<div class="rail" role="progressbar" aria-label="已完成步骤" aria-valuemin="0" '
            f'aria-valuemax="{total}" aria-valuenow="{done}"><i style="width:{amount:.3f}%"></i></div>'
            f'<ol>{"".join(nodes)}</ol></section>')


def track(labels, completed, *, slot=None, **kwargs):
    target = st if slot is None else slot
    target.markdown(track_html(labels, completed, **kwargs), unsafe_allow_html=True)


def approval_track(row, steps):
    status = row["status"]
    stage = row["stage"]
    # A declined step also advances the stored cursor by one.
    done = 1 + stage - int(status == "rejected")
    text = "已通过全部审核" if status == "approved" else (
        "已退回，请核对申请" if status == "rejected" else "等待审批")
    track(["提交申请", *steps], done, stopped=status=="rejected", title=text)


# Data contains only the page names allowed for this role, never records or search text.
_DOCK = st.components.v2.component(
    "campus_wayfinder",
    html="""
<nav aria-label="校务快捷导航">
  <div class="links"><span class="glider"></span></div>
  <button class="find" aria-haspopup="dialog" aria-label="搜索全部功能">
    <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="10" cy="10" r="6.8"/><path d="m15 15 6 6"/></svg>
    <span>找功能</span><kbd>Ctrl K</kbd>
  </button>
</nav>
<dialog aria-label="快速前往">
  <header><input type="search" aria-label="搜索功能" placeholder="搜索功能，例如奖学金、审批、课表…" autocomplete="off">
    <button class="close" aria-label="关闭">Esc</button></header>
  <div class="results"></div>
  <footer>↑ ↓ 选择　　Enter 前往　　Esc 关闭</footer>
</dialog>
""",
    css="""
*{box-sizing:border-box}
nav,button,header,footer,.links{display:flex;align-items:center}
nav{background:#fffefad9;border:1px solid #d8dfd5;border-radius:17px;padding:5px;gap:6px;box-shadow:0 3px 10px #23463608}
button,input{color:#30493f;border:0;background:none;font:inherit;min-width:0}
button{position:relative;justify-content:center;gap:7px;white-space:nowrap;cursor:pointer;
 border-radius:12px;padding:10px 14px;font-size:14px;font-weight:550;transition:color .2s,background .2s,transform .2s}
button:focus-visible,input:focus-visible{outline:2px solid #b66a30;outline-offset:-2px}
button:active{transform:scale(.96)}
.links{flex:1;position:relative;gap:2px;overflow:auto;scrollbar-width:none}
.links button{flex:none}
.links button:hover:not([aria-current]){background:#e7eee6}
.links button:hover svg,.find:hover svg{transform:translateY(-2px) rotate(-6deg)}
.links button[aria-current]{color:#fff}
svg{width:17px;height:17px;fill:none;stroke:currentColor;stroke-width:1.75;stroke-linecap:round;stroke-linejoin:round;transition:transform .22s}
.glider{position:absolute;inset:0 auto 0 0;pointer-events:none;border-radius:12px;background:linear-gradient(130deg,#225444,#20735c);
 transition:transform .31s cubic-bezier(.22,.75,.26,1),width .3s,opacity .2s}
.find{background:#f3f2eb;padding:9px 12px;flex:none}
kbd,.close{font:12px system-ui;background:#fffdfa;border:1px solid #d3d9cf;color:#5c695e;padding:2px 6px;border-radius:6px}
dialog{padding:0;border:1px solid #fff9;background:#fffef9;color:#263d34;max-width:min(92vw,580px);
 width:100%;border-radius:20px;box-shadow:0 26px 95px #13252444;margin:12vh auto auto}
dialog[open]{animation:pop .19s ease-out}
@keyframes pop{from{opacity:0;transform:translateY(-9px) scale(.98)}}
dialog::backdrop{background:#10271f65;backdrop-filter:blur(5px)}
header,footer{padding:13px 18px;gap:10px}input{flex:1;font-size:16px;padding:9px}
footer{font-size:12px;color:#53675c;border-top:1px solid #dae1d9}
.results{padding:8px;max-height:52vh;overflow-y:auto;border-top:1px solid #dae1d9;overscroll-behavior:contain}
.results button{width:100%;justify-content:space-between;padding:13px 16px}
.results button span{font-size:12px;color:#52695d}
.results .hot,.results button:hover{background:#e9f1e6}
@media(max-width:760px){.find kbd{display:none}.links button{padding:10px 11px;font-size:13px}}
@media(max-width:510px){.find span{display:none}.links button{flex-direction:column;font-size:12px;gap:4px;padding:7px 9px}}
@media(prefers-reduced-motion:reduce){*{transition:none!important;animation:none!important}}
.quiet *,.quiet,dialog.quiet[open]{transition:none!important;animation:none!important}
""",
    js=r"""
export default function({parentElement:root,data,setTriggerValue}){
 const $=s=>root.querySelector(s), bar=$('.links'), dialog=$('dialog'), input=$('input'), result=$('.results');
 if(!bar || !dialog) return;
 const icons=[
 'M3 10 12 3l9 7v11h-6v-7H9v7H3Z',
 'M5 18l-2 3V6q0-3 3-3h12q3 0 3 3v9q0 3-3 3ZM8 9h8M8 13h5',
  'M12 2a10 10 0 1 0 .01 0M8 16l2-6 6-2-2 6Z',
 'M4 5h16v16H4ZM4 10h16M8 3v4M16 3v4M8 15h3',
 'M12 6Q7 3 2 5v14q5-2 10 1 5-3 10-1V5q-5-2-10 1v14',
 'M4 21v-8h3v8ZM11 21V3h3v18ZM18 21V9h3v12Z'
 ];
 const reduced=()=>data.quiet||matchMedia('(prefers-reduced-motion: reduce)').matches;
 for(const el of [$('nav'),dialog]) el.classList.toggle('quiet',data.quiet);
 const mark=button=>{
   const g=$('.glider');
   g.style.opacity=button?'1':'0';
   if(!button)return;
   g.style.width=button.offsetWidth+'px';g.style.transform='translateX('+button.offsetLeft+'px)';
   if(button.offsetLeft<bar.scrollLeft || button.offsetLeft+button.offsetWidth>bar.scrollLeft+bar.clientWidth)
     bar.scrollTo({left:button.offsetLeft-(bar.clientWidth-button.offsetWidth)/2,behavior:reduced()?'instant':'smooth'});
 };
 function go(name){
   if(dialog.open) dialog.close();
   if(name===data.page && !data.nested)return;
   let selected;
   for(const b of bar.querySelectorAll('button')){
     b.removeAttribute('aria-current');
     if(b.textContent===name){b.setAttribute('aria-current','page');selected=b}
   }
   mark(selected);
   setTriggerValue('navigate',name);
 }
 bar.querySelectorAll('button').forEach(b=>b.remove());
 data.links.forEach((name,i)=>{
   const b=document.createElement('button');
   const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');
   const path=document.createElementNS(svg.namespaceURI,'path');
   svg.setAttribute('viewBox','0 0 24 24');svg.setAttribute('aria-hidden','true');
   path.setAttribute('d',icons[i]);svg.append(path);b.append(svg,name);
   if(name===data.page)b.setAttribute('aria-current','page');
   b.onclick=()=>go(name);bar.append(b);
 });
 const align=()=>mark(bar.querySelector('[aria-current]'));
 const previous=bar._campus;
 if(previous)previous();
 const observer=new ResizeObserver(align);observer.observe(bar);
 const changed=bar._route!==data.route;
 bar._route=data.route;
 const frame=requestAnimationFrame(()=>{
   align();
   const nav=$('nav');
   if(changed && nav.getBoundingClientRect().top<0){
     nav.style.scrollMarginTop='58px';
     nav.scrollIntoView({block:'start',behavior:'instant'});
   }
 });
 let cursor=0, matches=[];
 function focusRow(){
   [...result.children].forEach((b,i)=>b.classList.toggle('hot',cursor===i));
   result.children[cursor]?.scrollIntoView({block:'nearest'});
 }
 function filter(){
   const q=input.value.trim().toLowerCase();
   matches=data.pages.filter(r=>r.join(' ').toLowerCase().includes(q));
   if(q){
     const score=r=>r[0]===q?0:r[0].includes(q)?1:r[2].includes(q)?2:3;
     matches.sort((a,b)=>score(a)-score(b));
   }else matches=data.suggested;
   cursor=0;result.replaceChildren();
   for(const [name,group] of matches){
     const b=document.createElement('button'),s=document.createElement('span');
     s.textContent=group+'  ↗';b.append(name,s);b.onclick=()=>go(name);result.append(b);
   }
   if(!matches.length)result.textContent='没有匹配的功能，试试“课表”或“材料”。';
   focusRow();
 }
 function show(){
   if(!dialog.open)dialog.showModal();
   input.value='';input.focus();filter();
 }
 $('.find').onclick=show;$('.close').onclick=()=>dialog.close();
 dialog.onclick=e=>{if(e.target===dialog && !dialog.matches(':hover'))dialog.close()};
 input.oninput=filter;
 input.onkeydown=e=>{
   if(e.isComposing||!matches.length)return;
   if(e.key==='Enter'){e.preventDefault();go(matches[cursor][0])}
   if(['ArrowUp','ArrowDown'].includes(e.key)){
     e.preventDefault();cursor=(cursor+(e.key==='ArrowDown'?1:-1)+matches.length)%matches.length;focusRow();
   }
 };
 const key=e=>{
   if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='k'&&!e.altKey&&!e.shiftKey&&!e.isComposing&&bar.isConnected){
     e.preventDefault();e.stopPropagation();show();
   }
 };
 window.addEventListener('keydown',key,true);
 return bar._campus=()=>{cancelAnimationFrame(frame);observer.disconnect();window.removeEventListener('keydown',key,true)};
}
""",
)


def dock(groups, page, role, quiet):
    index = routes(groups, role)
    links = list(groups)[:MAIN_COUNT]
    targets = {label(p,role):(p,"") for p in index}
    if "校园社区" in index:
        for sub in COMMUNITY + (("内容审核",) if role=="admin" else ()):
            targets[sub] = ("校园社区",sub)
    targets.update({group:(groups[group][0],"") for group in links})
    active = index.get(page)
    pages = search_rows(groups,role)
    shortcuts = ["我想学","校园出题","日程安排","申请进度", "我的课表", "消息中心", "我的知识库",
                 "我的成长档案" if role=="student" else "制度图谱", "版本沙盘","文档管理"]
    suggested = [(label(p,role),index[p]) for p in shortcuts if p in index]
    payload = {"page":active,"route":page,"nested":active is not None and page!=groups[active][0],
               "links":links, "pages":pages, "suggested":suggested or pages, "quiet":quiet}
    def navigate():
        target = st.session_state.campus_dock.navigate
        if isinstance(target, str) and target in targets:
            st.session_state.pending_navigation = targets[target]
    _DOCK(data=payload, key="campus_dock", on_navigate_change=navigate)
