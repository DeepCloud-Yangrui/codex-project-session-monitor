"use strict";
const el=id=>document.getElementById(id);
const data=JSON.parse(el("payload").textContent);
const sessions=data.sessions, links=data.links, risks=data.risks;
const active=risks.filter(r=>r.active);
const byStatus={"已完成":"good","进行中":"info","等待用户":"mid","等待验证":"mid","受阻":"high","已中断":"high"};
const date=t=>t.slice(0,16).replace("T"," ");
const short=i=>sessions[i].short;
const pending=sessions.filter(s=>s.pending).length;
function add(root,tag,text,cls){
  const n=document.createElement(tag);
  if(cls)n.className=cls;
  if(text!==null)n.textContent=text;
  root.append(n);return n;
}
const div=(root,cls)=>add(root,"div",null,cls);
const btn=(root,t,fn,cls="textbtn")=>{const b=add(root,"button",t,cls);b.onclick=fn;return b};
const pill=(root,t,cls="")=>add(root,"span",t,"chip "+cls);
const note=(root,t)=>add(root,"div",t,"sub");
const empty=(root,t)=>add(root,"div",t,"empty");
function heading(root,text,action,fn){
  const h=div(root,"row between head"); add(h,"h2",text);
  if(action)btn(h,action,fn);
}
function details(root,label,open=false){
  const box=add(root,"details",null);add(box,"summary",label);box.open=open;return box;
}
const frame=el("treeFrame");
let desired=null;
function selectTree(){
  if(desired!==null)frame.contentWindow.postMessage({selectSession:desired},"*");
}
frame.onload=selectTree;
function page(name){
  for(const tab of document.querySelectorAll("nav button")){
    const show=tab.dataset.page===name;
    tab.setAttribute("aria-pressed",String(show));el(tab.dataset.page).hidden=!show;
  }
  if(name==="topics"&&!frame.srcdoc)frame.srcdoc=data.tree;
  if(name==="graph")requestAnimationFrame(paint);
}
function openSession(i){
  desired=i;
  if(document.fullscreenElement)document.exitFullscreen().catch(()=>{});
  el("stage").classList.remove("maximized");
  page("topics");selectTree();frame.scrollIntoView({block:"start"});
}
for(const b of document.querySelectorAll("nav button"))b.onclick=()=>page(b.dataset.page);
el("project").textContent=data.project;document.title=data.project+" · 项目总览";
el("asof").textContent="会话归档于 "+date(data.until);
const warnings=[];
if(pending)warnings.push(pending+" 个会话待补录");
if(data.pending)warnings.push(data.pending+" 个议题待检查");
if(data.stale)warnings.push(data.stale+" 条关系需复核");
if(Object.keys(data.warnings).length)warnings.push("部分记录缺少主会话");
if(warnings.length){el("warning").hidden=false;el("warning").textContent=warnings.join(" · ")+"。当前结论可能不完整。"}
function priority(root,r){
  const line=div(root,"chips");
  if(r.active)pill(line,r.priority,r.priority==="P0"?"high":r.priority==="P1"?"mid":"");
  add(line,"code",r.id);pill(line,r.kind+" · "+r.category);
  pill(line,r.status,r.active?"mid":"good");
  if(r.stale)pill(line,"待复核","mid");
  if(r.cycle)pill(line,"循环等待","high");
}
function showRisk(id){
  el("scope").value="all";page("risks");drawRisks();
  const target=el("card-"+id);
  if(target){target.scrollIntoView({block:"start"});target.querySelector("details").open=true}
}
function relation(root,edge,withHeading=true){
  if(withHeading){
    const h=div(root,"row");
    pill(h,edge.kind+" · "+edge.category);
    pill(h,edge.stale?"待复核":edge.confirmed?"已核对":"待核实",edge.confirmed&&!edge.stale?"good":"mid");
    add(h,"strong",edge.title);
  }
  if(edge.blocking&&edge.confirmed&&!edge.stale&&edge.active!==false)note(root,"上游尚未交付，下游正在等待。");
  for(const [i,label] of edge.labels.entries()){
    const p=div(root,"quote");
    const prefix=edge.kind==="依赖"?(i===0?"上游 · ":"下游 · "):"";
    btn(p,prefix+label,()=>openSession(i===0?edge.left:edge.right));
    add(p,"p",edge.evidence[i]);
    if(edge.sources[i])note(p,edge.sources[i]);
  }
  add(root,"p",edge.advice,"advice");
}
function drawHome(){
  const home=el("home"),counts=div(home,"counts");
  const total=Object.values(data.modules).reduce((n,l)=>n+l.length,0);
  for(const [text,value] of [["主会话",sessions.length],["已整理议题",total],["待处理风险",active.length],["阻塞依赖",active.filter(r=>r.blocking&&r.confirmed&&!r.stale).length]]){
    const metric=div(counts,"metric");note(metric,text);add(metric,"strong",value);
  }
  for(const cycle of data.cycles)add(home,"div","循环等待 · "+cycle.join(" / "),"notice high");
  const grid=div(home,"grid"),left=div(grid,"box"),right=div(grid,"box");
  heading(left,"优先处理","查看风险清单 →",()=>{el("scope").value="open";drawRisks();page("risks")});
  if(!active.length)empty(left,"暂无已记录的待处理风险");
  for(const r of active.slice(0,4)){
    const card=div(left,"item");priority(card,r);add(card,"h3",r.title);
    if(r.affected.length)note(card,"影响 "+r.affected.length+" 个下游会话 · "+r.affected.map(short).join("、"));
    add(card,"p",r.stale?"请先复核两端的新进展。":r.advice);
    btn(card,"依据与协调提示词 →",()=>showRisk(r.id));
  }
  heading(right,"最近变化","全部记录 →",()=>page("history"));
  for(const h of data.history.slice(0,5)){
    const item=div(right,"item"),r=div(item,"row");
    pill(r,h.action,h.action.includes("已解决")?"good":"");
    add(r,"time",date(h.at).slice(5));
    add(item,"p",(h.id?h.id+" · ":"")+h.title);note(item,h.note);
  }
  if(!data.history.length)empty(right,"尚无变化记录");
  const list=div(home,"box");heading(list,"会话进度","查看关系图 →",()=>page("graph"));
  const table=add(list,"table",null),head=add(add(table,"thead",null),"tr",null),body=add(table,"tbody",null);
  for(const name of ["会话","状态","最近进展","下一步","最近活动"])add(head,"th",name);
  sessions.forEach((s,i)=>{
    const tr=add(body,"tr",null),name=add(tr,"td",null);
    btn(name,s.task,()=>openSession(i));add(name,"code",s.short);
    pill(add(tr,"td",null),s.status,byStatus[s.status]);
    for(const [label,text] of [["最近进展",s.progress],["下一步",s.next],["最近活动",date(s.last).slice(5)]]){
      add(tr,"td",text).dataset.label=label;
    }
  });
  if(!sessions.length)empty(list,"尚无可展示的会话");
}
function drawModules(){
  const box=el("modules");
  const list=details(box,"按功能模块查看 · "+Object.keys(data.modules).length+" 组");
  for(const [name,items] of Object.entries(data.modules)){
    const branch=details(list,name+" · "+items.length,true);
    for(const t of items){
      const r=div(branch,"row");
      btn(r,sessions[t.session].task+" / "+t.topic+" · "+short(t.session),()=>openSession(t.session));
      pill(r,t.status,byStatus[t.status]);
    }
  }
}
let timeout;
async function copy(text,node){
  const toast=el("toast");clearTimeout(timeout);
  try{
    await navigator.clipboard.writeText(text);
    toast.textContent="已复制，尚未发送";
  }catch{
    const sel=window.getSelection(),range=document.createRange();range.selectNodeContents(node);
    sel.removeAllRanges();sel.addRange(range);toast.textContent="已选中文本，请手动复制";
  }
  toast.hidden=false;timeout=setTimeout(()=>{toast.hidden=true},2400);
}
function drawRisks(){
  const root=el("cards");root.replaceChildren();
  const mode=el("scope").value;
  const shown=risks.filter(r=>mode==="all"||r.active===(mode==="open"));
  el("riskCount").textContent="共 "+shown.length+" 项";
  if(!shown.length)empty(root,"当前范围没有风险记录");
  for(const r of shown){
    const card=div(root,"box");card.id="card-"+r.id;
    priority(card,r);add(card,"h2",r.title);
    note(card,r.labels.join(r.kind==="依赖"?" → ":" / "));
    if(r.note)add(card,"p","处理记录 · "+r.note);
    if(r.affected.length)note(card,"影响下游 · "+r.affected.map(short).join("、"));
    const detail=details(card,"查看依据和建议",shown.length===1);
    relation(detail,r,false);
    const promptBox=details(card,"分会话协调提示词",shown.length===1);
    r.prompts.forEach((text,i)=>{
      const block=div(promptBox,"quote"),row=div(block,"row between");
      add(row,"strong",r.labels[i]);
      const p=add(block,"p",text);
      btn(row,"复制提示词",()=>copy(text,p),"prompt");
    });
    const history=details(card,"处理历史");
    data.history.filter(h=>h.id===r.id).forEach(h=>timeline(history,h));
  }
}
function timeline(root,h){
  const line=div(root,"timeline");
  add(line,"time",date(h.at));pill(line,h.action);
  const item=div(line,"");
  add(item,"strong",(h.id?h.id+" · ":"")+h.title);note(item,h.note);
}
el("scope").onchange=drawRisks;
heading(el("log"),"历史变化");
for(const h of data.history)timeline(el("log"),h);
if(!data.history.length)empty(el("log"),"暂无历史记录");
drawHome();drawModules();drawRisks();
