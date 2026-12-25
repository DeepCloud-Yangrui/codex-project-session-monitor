const canvas=el("canvas"),stage=el("stage"),focusBox=el("focus"),kindBox=el("kind"),detailBox=el("detail");
const colors={"依赖":"blue","冲突":"red","重复":"amber","文件":"brand","相关":"neutral"};
const stateColors={"已完成":"brand","进行中":"blue","受阻":"red","等待用户":"amber","等待验证":"amber","已中断":"red"};
const position=[];
let activeEdge=null,scale=1,dx=0,dy=0,drag=null,skipClick=false,fitScale=1;
const focusIndex=()=>focusBox.value===""?-1:Number(focusBox.value);
const visibleEdges=()=>links.filter(e=>!kindBox.value||e.kind===kindBox.value);
function svg(root,tag,attr,text){
  const node=document.createElementNS("http://www.w3.org/2000/svg",tag);
  for(const [k,v] of Object.entries(attr))node.setAttribute(k,String(v));
  if(text!==undefined)node.textContent=text;
  root.append(node);return node;
}
function action(node,label,fn){
  node.setAttribute("role","button");node.setAttribute("tabindex","0");node.setAttribute("aria-label",label);
  node.onclick=e=>{e.stopPropagation();if(!skipClick)fn()};
  node.onkeydown=e=>{if(e.key==="Enter"||e.key===" "){e.preventDefault();fn()}};
}
let layoutCols=0;
function layout(cols){
  scale=1;dx=dy=0;position.length=0;
  layoutCols=cols;
  const count=sessions.length;
  const rows=Math.ceil(count/cols);
  for(let i=0;i<count;i++){
    const y=Math.floor(i/cols),n=Math.min(cols,count-y*cols);
    position.push({x:cols===1?0:(i%cols-(n-1)/2)*306+(y%2?12:-12),y:(y-(rows-1)/2)*(cols===1?138:180)});
  }
}
function fit(){
  layoutCols=0;
  paint();
}
function focusOn(i){
  focusBox.value=String(i);
  activeEdge=null;paint();
}
function chooseEdge(e){activeEdge=e;focusBox.value="";paint()}
function graphDetail(){
  const i=focusIndex();
  detailBox.replaceChildren();
  if(activeEdge){relation(detailBox,activeEdge);return}
  if(i<0){
    note(detailBox,"选择会话查看议题和相邻会话，选择连线查看两端依据。拖动节点可调整布局。");
    return;
  }
  const s=sessions[i],row=div(detailBox,"row");
  add(row,"strong",s.task+" · "+s.short);pill(row,s.status,byStatus[s.status]);
  btn(row,"展开完整要点树 →",()=>openSession(i));
  for(const [module,list] of Object.entries(data.modules)){
    for(const item of list.filter(t=>t.session===i)){
      const r=div(detailBox,"row");note(r,module+" / "+item.topic);pill(r,item.status,byStatus[item.status]);
    }
  }
}
function paint(){
  if(el("graph").hidden||!canvas.clientWidth)return;
  const width=canvas.clientWidth,height=canvas.clientHeight;
  canvas.replaceChildren();
  const cols=Math.max(1,Math.min(Math.ceil(Math.sqrt(sessions.length*1.3)),sessions.length,
    width<455?1:width<700?2:Infinity));
  if(layoutCols!==cols)layout(cols);
  const rows=Math.ceil(sessions.length/cols);
  fitScale=Math.min(1.22,(width-20)/(cols===1&&rows>2?310:cols*306-57),
    (height-28)/(Math.max(0,rows-1)*(cols===1?138:180)+122));
  const ratio=fitScale*scale;
  const layer=svg(canvas,"g",{transform:"translate("+(width/2+dx)+" "+(height/2+dy)+") scale("+ratio+")"});
  const edges=visibleEdges(),chosen=focusIndex();
  const neighbors=new Set([chosen]);
  if(activeEdge){neighbors.add(activeEdge.left);neighbors.add(activeEdge.right)}
  const pairKey=e=>[e.left,e.right].sort((a,b)=>a-b).join("-");
  const groups=new Map();
  for(const e of edges){
    if(e.left===chosen)neighbors.add(e.right);
    if(e.right===chosen)neighbors.add(e.left);
    const k=pairKey(e);if(!groups.has(k))groups.set(k,[]);groups.get(k).push(e);
  }
  for(const e of edges){
    const a=position[e.left],b=position[e.right],sx=b.x-a.x,sy=b.y-a.y,len=Math.max(1,Math.hypot(sx,sy));
    const group=groups.get(pairKey(e));
    const offset=cols===1&&len>210?(Math.min(e.left,e.right)%2?248:-248):len>450?110:0;
    const bend=((group.indexOf(e)-(group.length-1)/2)*86+offset)*(e.left<e.right?1:-1);
    const mx=(a.x+b.x)/2-sy/len*bend,my=(a.y+b.y)/2+sx/len*bend;
    function bound(n){
      const x=mx-n.x,y=my-n.y,d=Math.max(Math.abs(x)/108,Math.abs(y)/38,1);
      return {x:n.x+x/d,y:n.y+y/d};
    }
    const start=bound(a),end=bound(b);
    const muted=activeEdge?activeEdge!==e:chosen>=0&&e.left!==chosen&&e.right!==chosen;
    const path="M"+start.x+" "+start.y+" Q"+mx+" "+my+" "+end.x+" "+end.y;
    const c="var(--"+colors[e.kind]+")";
    const g=svg(layer,"g",{class:muted?"dim":""});
    svg(g,"path",{d:path,fill:"none",stroke:"transparent","stroke-width":18});
    svg(g,"path",{d:path,fill:"none",stroke:c,"stroke-width":activeEdge===e?3.5:2.2,
      "stroke-dasharray":e.kind==="相关"||(e.kind==="依赖"&&e.confirmed&&!e.stale)?"none":"7 5"});
    if(e.kind==="依赖"){
      const angle=Math.atan2(end.y-my,end.x-mx)*180/Math.PI;
      svg(g,"path",{d:"M0 0 L-13 -6 L-13 6 Z",fill:c,transform:"translate("+end.x+" "+end.y+") rotate("+angle+")"});
    }
    const tx=(start.x+2*mx+end.x)/4,ty=(start.y+2*my+end.y)/4;
    svg(g,"rect",{x:tx-22,y:ty-12,width:44,height:24,rx:7,fill:"var(--paper)",stroke:c});
    svg(g,"text",{x:tx,y:ty+4,"text-anchor":"middle",class:"caption"},e.kind);
    action(g,e.title+"，"+e.labels.join("，"),()=>chooseEdge(e));
  }
  sessions.forEach((s,i)=>{
    const pos=position[i],x=pos.x,y=pos.y;
    const muted=(chosen>=0||activeEdge)&&!neighbors.has(i);
    const g=svg(layer,"g",{class:muted?"dim":"","data-idx":i,transform:"translate("+x+" "+y+")"});
    const color="var(--"+(stateColors[s.status]||"neutral")+")";
    svg(g,"rect",{x:-106,y:-36,width:212,height:72,rx:13,fill:"var(--paper)",stroke:chosen===i?"var(--brand)":color,"stroke-width":chosen===i?3:1.5});
    svg(g,"circle",{cx:-89,cy:-12,r:4.5,fill:color});
    const characters=Array.from(s.task);
    svg(g,"text",{x:-78,y:-7,"font-weight":"600"},characters.slice(0,11).join("")+(characters.length>11?"…":""));
    svg(g,"text",{x:-89,y:18,class:"caption"},s.short+"   ·   "+s.status);
    svg(g,"title",{},s.task);
    action(g,s.task,()=>focusOn(i));
  });
  if(drag)return;
  graphDetail();
  const list=el("edges");list.replaceChildren();list.style.marginTop="14px";
  const items=edges.filter(e=>chosen<0||[e.left,e.right].includes(chosen));
  heading(list,"关系明细 · "+items.length);
  if(!items.length)empty(list,"当前范围没有活动关系");
  for(const e of items){
    const d=details(list,e.kind+" · "+e.title+" · "+e.labels.join(e.kind==="依赖"?" → ":" / "),e===activeEdge);
    relation(d,e);
    if(e.risk)btn(d,"查看 "+e.risk+" →",()=>showRisk(e.risk));
  }
}
sessions.forEach((s,i)=>{add(focusBox,"option",s.task+" · "+s.short).value=String(i)});
focusBox.onchange=kindBox.onchange=()=>{activeEdge=null;paint()};
canvas.onpointerdown=e=>{
  if(e.button!==0)return;
  skipClick=false;
  const node=e.target.closest("[data-idx]");
  const target=node?position[Number(node.dataset.idx)]:null;
  drag={target,x:e.clientX,y:e.clientY,a:target?target.x:dx,b:target?target.y:dy};
};
canvas.onpointermove=e=>{
  if(!drag)return;
  const x=e.clientX-drag.x,y=e.clientY-drag.y;
  if(!skipClick&&Math.hypot(x,y)<5)return;
  if(!skipClick)canvas.setPointerCapture(e.pointerId);
  skipClick=true;
  if(drag.target){drag.target.x=drag.a+x/(fitScale*scale);drag.target.y=drag.b+y/(fitScale*scale)}
  else{dx=drag.a+x;dy=drag.b+y}
  paint();
};
window.addEventListener("pointerup",()=>{drag=null});
canvas.onpointercancel=()=>{drag=null};
el("plus").onclick=()=>{scale=Math.min(scale*1.3,16);paint()};
el("minus").onclick=()=>{scale=Math.max(scale/1.3,.35);paint()};
el("fit").onclick=()=>{kindBox.value=focusBox.value="";activeEdge=null;fit()};
el("full").onclick=async()=>{
  if(document.fullscreenElement){await document.exitFullscreen();return}
  if(stage.classList.contains("maximized"))stage.classList.remove("maximized");
  else try{await stage.requestFullscreen()}catch{stage.classList.add("maximized")}
  el("full").textContent=stage.classList.contains("maximized")?"退出全屏":"全屏";
  requestAnimationFrame(paint);
};
document.onfullscreenchange=()=>{el("full").textContent=document.fullscreenElement?"退出全屏":"全屏";requestAnimationFrame(paint)};
window.addEventListener("resize",paint);
fit();page("home");
