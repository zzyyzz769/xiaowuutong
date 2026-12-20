"""协作和推演共用的图例与控件。"""
import streamlit as st
from html import escape
from campus_hub import SLOTS

COLORS=["#14705d","#d78248","#7464ae","#5898aa","#b64e54","#baa04b"]


def chart(series,height=260,alt="统计图",**opts):
    config={"color":COLORS,"tooltip":{"renderMode":"richText"},"animationDuration":500,
            "animation":not st.session_state.get("quiet_motion"),"series":series}
    st.echarts_chart({**config,**opts},height=height,alt=alt)


def bars(labels,values,alt,height=226):
    chart([dict(type="bar",name=name,data=data,barMaxWidth=28,itemStyle={"borderRadius":[6,6,0,0]})
           for name,data in values],height,alt,legend={"bottom":0},grid={"top":18,"left":38,"bottom":58,"right":16},
          xAxis={"type":"category","data":labels},yAxis={"type":"value","minInterval":1},
          tooltip={"trigger":"axis","renderMode":"richText"})


def ribbon(label,headline,small,tone=0):
    a,b=[("#164b40","#276b59"),("#7b402e","#ae6039"),("#413961","#63518b")][tone]
    st.html(f"""<div style="position:relative;isolation:isolate;overflow:hidden;border-radius:17px;padding:19px 22px;
        background:radial-gradient(ellipse 110px 40px at 96% 106%,#eda06487 99%,transparent 100%),
        radial-gradient(ellipse 110px 46px at 103% 90%,#74c3a86b 99%,transparent 100%),
        radial-gradient(circle 22px at 94% 42%,#ffcf836e 98%,transparent 100%),linear-gradient(116deg,{a},{b});color:#fffaf0">
        <div style="font-size:12px;color:#ffe2ac;letter-spacing:.12em">{escape(label)}</div>
        <div style="font-size:20px;font-weight:650;line-height:1.5;margin:5px 0">{escape(headline)}</div>
        <div style="font-size:13px;line-height:1.7;max-width:85%">{escape(small)}</div></div>""")


def action(fn,*args,msg="已保存"):
    try:
        fn(*args)
    except (ValueError,PermissionError) as exc:
        st.warning(str(exc))
        return
    st.session_state.hub_notice=msg
    st.rerun()


def mask_input(label,key,default=0):
    chosen=st.multiselect(label,SLOTS,default=[s for i,s in enumerate(SLOTS) if default & (1<<i)],key=key)
    return sum(1<<SLOTS.index(s) for s in chosen)


def row(title, value):
    st.text(f"{title}　{value}")


def flow(steps,done=0):
    parts=[]
    for i,s in enumerate(steps):
        color,bg=(("#fff9ef","#166855") if i<done else ("#834021","#ffebcf") if i==done else ("#52615e","#eef1ed"))
        parts.append(f'<span style="border-radius:9px;flex:1;min-width:76px;padding:10px 13px;color:{color};background:{bg}">{i+1:02d}　{escape(s)}</span>')
    st.html('<div style="display:flex;flex-wrap:wrap;gap:6px;font-size:13px;line-height:1.6">'+"".join(parts)+'</div>')

