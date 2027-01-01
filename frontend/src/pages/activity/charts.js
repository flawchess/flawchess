(() => {
const NS="http://www.w3.org/2000/svg";
const $=s=>document.querySelector(s);
// Resolve #tip at call time, never at module-evaluation time. Under the React
// host (frontend/src/pages/activity/ActivityPage.tsx) this script is evaluated before
// the page markup is mounted, so an eager `const tip=$("#tip")` binds null for
// the lifetime of the module and every hover throws on `tip.innerHTML`. The
// standalone page loads this after the markup, which is why the eager form
// worked there and would have failed only once hosted.
const tipEl=()=>$("#tip");
const MON=["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"];
// Degrade to the em-dash placeholder instead of throwing when a date is
// missing. A long-running server process serves the payload it was started
// with, so a newly added key (promoted_since) reads as undefined here until
// the operator restarts — and an unguarded d.split() turned that cosmetic gap
// into a whole-page render failure that fell back to the last snapshot.
const DASH="\u2014";
const short=d=>{if(!d)return DASH;const [y,m,dd]=d.split("-");return (+dd)+" "+MON[+m-1];};
const long=d=>{if(!d)return DASH;const [y,m,dd]=d.split("-");return (+dd)+" "+MON[+m-1]+" "+y;};
const num=n=>n>=10000?(n/1000).toFixed(n>=100000?0:1).replace(/\.0$/,"")+"k":n.toLocaleString("en-US");
const pct=x=>Math.round(x*100)+"%";
// Axis ticks need a formatter distinct from num(): num()'s thousands-comma
// form ("1,000") is wider than the narrow y-axis gutter can hold, and any
// chart whose max reaches four digits (the imports axis on an ordinary day)
// clipped past x=0. Axis ticks always
// compress to a k/M suffix instead; tooltips (which use num() via each
// chart's `fmt` prop) keep full precision.
const axisNum=n=>n>=1e6?(n/1e6).toFixed(n>=1e7?0:1).replace(/\.0$/,"")+"M"
  :n>=1000?(n/1000).toFixed(n>=10000?0:1).replace(/\.0$/,"")+"k":String(Math.round(n));

/* ---- layout constants (scripts/check-activity-layout.mjs asserts against these) ----
   Every threshold, gutter and character-width ratio a chart function needs is
   named here rather than inlined at the call site. Widths marked "narrow"
   apply once frame() reports the container is below NARROW_CHART_WIDTH; that
   threshold is measured in CHART pixels and is deliberately independent of
   the page's CSS breakpoints — CSS buys width, this adapts to whatever
   width it is actually handed. */
const MIN_CHART_WIDTH=200;        // degenerate-container guard; never binds on a real phone
const NARROW_CHART_WIDTH=420;
const AXIS_LEFT=52, AXIS_LEFT_NARROW=44;
const AXIS_RIGHT=14, AXIS_RIGHT_NARROW=10;
const HBAR_LEFT=94, HBAR_RIGHT=58; // wide layout only
const HBAR_ROW_H=46, HBAR_ROW_H_NARROW=64;
const FUNNEL_PAD=2;
const STACK_ROW_H=58, STACK_DIM_OPACITY=.45;
const FUNNEL_INDEX_W=26, FUNNEL_INDEX_W_NARROW=20;
const FUNNEL_LABEL_PX=14.5, FUNNEL_LABEL_PX_NARROW=13.5;
// Advance / font-size per kind of character: an upper estimate over the fonts of all six themes
// (measured at weight 600; Frozen Lake's Jost is the widest).
const DIGIT_RATIO=0.65, PERCENT_RATIO=0.95, CAPITAL_RATIO=0.8, OTHER_CHAR_RATIO=0.5;
const MIN_TICK_GAP_PX=8; // whitespace required between two tick labels
// Tooltip placement: the touch offsets are larger so the finger does not cover it.
const TIP_EDGE_PX=10, TIP_ABOVE_PX=14, TIP_BELOW_PX=18, TIP_ABOVE_TOUCH_PX=24, TIP_BELOW_TOUCH_PX=40;
const TAP_SLOP_PX=8; // finger travel beyond this is a drag or a scroll, not a tap
const GBAR_LABEL_PX=13, GBAR_LABEL_PX_NARROW=12; // consistent with the 12/12.5px already used elsewhere in this file
// flowChart counts people, so its gridlines must sit on whole numbers: the
// axis never tops out below FLOW_MIN_TOP, and the tick count is whichever of
// FLOW_TICK_CHOICES divides the top into a round step (15 -> 3 steps of 5,
// where yAxis()'s fixed 4 would label 3.75 as "4" and 11.25 as "11").
const FLOW_MIN_TOP=4, FLOW_TICK_CHOICES=[4,5,3], FLOW_ROUND_MANTISSAS=[1,2,2.5,5];
const FLOW_BAR_MAX_W=46, FLOW_BAR_BAND_SHARE=.6; // weekly bars: few and wide, unlike the daily barChart
const GBAR_LABEL_LINE_H=15, GBAR_LABEL_MAX_LINES=3, GBAR_LABEL_BASE=10;
// Estimated text-box width. Not a real measurement — but it's the SAME
// estimate every layout decision below is made with, so the harness in
// check-activity-layout.mjs and this renderer agree by construction.
const charRatio=ch=>/[0-9]/.test(ch)?DIGIT_RATIO:ch==="%"?PERCENT_RATIO:/[A-Z]/.test(ch)?CAPITAL_RATIO:OTHER_CHAR_RATIO;
function textPx(text,fontPx){ return [...String(text)].reduce((sum,ch)=>sum+charRatio(ch),0)*fontPx; }

// ACTIVITY_CHART_COLORS from lib/theme.ts, handed over by render.js's mount(). The values are CSS
// `var(--…)` strings, so a theme switch repaints every chart without a redraw.
let palette={};
const setPalette=colors=>{ palette=colors; };
const C=()=>palette;
const el=(t,a={})=>{const n=document.createElementNS(NS,t);for(const k in a)n.setAttribute(k,a[k]);return n;};
// The single place chart width is decided. resolveFrame() is split out so a
// chart that needs to know narrow-ness before it knows its own height (hbar)
// can ask without frame() creating an svg twice.
function resolveFrame(host){
  const w=Math.max(MIN_CHART_WIDTH,host.clientWidth||host.parentElement.clientWidth);
  return {w,narrow:w<NARROW_CHART_WIDTH};
}
function frame(host,h){
  // A redraw replaces the svg a pinned tooltip points at, so drop the tooltip too.
  if(activeHover&&host.contains(activeHover.svg)) activeHover.hide();
  host.innerHTML="";
  const {w,narrow}=resolveFrame(host);
  let name="Chart";
  try{ const t=host.closest("[data-chart-card]").querySelector("h3").textContent; if(t) name=t; }catch(e){}
  const svg=el("svg",{width:w,height:h,viewBox:`0 0 ${w} ${h}`,role:"img","aria-label":name});
  host.appendChild(svg); return {svg,w,h,narrow};
}
function niceMax(v){ if(v<=0)return 1; const p=Math.pow(10,Math.floor(Math.log10(v))); const n=v/p;
  return (n<=1?1:n<=1.5?1.5:n<=2?2:n<=3?3:n<=4?4:n<=5?5:n<=8?8:10)*p; }
function yAxis(svg,x0,x1,yTop,yBot,max,fmt,c,ticks=4){
  for(let i=0;i<=ticks;i++){
    const v=max*i/ticks, y=yBot-(yBot-yTop)*(i/ticks);
    svg.appendChild(el("line",{x1:x0,x2:x1,y1:y,y2:y,stroke:i?c.grid:c.rule,"stroke-width":1}));
    const t=el("text",{x:x0-8,y:y+4,"text-anchor":"end",fill:c.ink3,"font-size":12});
    t.textContent=fmt(v); svg.appendChild(t);
  }
}
// The widest formatted label, at the axis tick font size (12px).
function widestLabelPx(labels,fmt){
  const f=fmt||short;
  return Math.max(...labels.map((lb,i)=>textPx(f(lb,i),12)));
}
// `every` is a LOWER bound, not the answer — this adapts it upward so
// intermediate ticks never collide at the width they're actually given.
// Works for both the linear X of lineChart and the band X of
// barChart/gbar alike, since it only reads the pixel span of one index.
function tickStep(labels,x,every,fmt){
  const widest=widestLabelPx(labels,fmt);
  const span=x(1)-x(0);
  return Math.max(every,Math.ceil((widest+MIN_TICK_GAP_PX)/span),1);
}
function xAxis(svg,labels,x,yBot,c,every,xfmt){
  const f=xfmt||short, last=labels.length-1, endX=x(last);
  const step=tickStep(labels,x,every,xfmt);
  // The last label is end-anchored while the others are middle-anchored, so
  // its required clearance from its neighbor is ~1.5x a label's width, not
  // a fixed constant.
  const guard=1.5*widestLabelPx(labels,xfmt)+MIN_TICK_GAP_PX;
  labels.forEach((lb,i)=>{
    if(i%step && i!==last) return;
    if(i!==last && endX-x(i)<guard) return;   // keep the final tick from colliding
    const t=el("text",{x:x(i),y:yBot+20,"text-anchor":i===last?"end":"middle",
      fill:c.ink3,"font-size":12});
    t.textContent=f(lb,i); svg.appendChild(t); });
}
function hover(svg,x0,x1,yTop,yBot,n,xAt,onIdx,c){
  // Bug fix (FLAWCHESS-BG): with zero data points the nearest-index search
  // below still yields i=0, so a pointermove formatted `values[0]` (undefined)
  // and crashed the page with "Cannot read properties of undefined (reading
  // 'toLocaleString')". A chart with no x positions has nothing to hover.
  if(n<=0) return;
  const cross=el("line",{y1:yTop,y2:yBot,stroke:c.ink3,"stroke-width":1,opacity:0});
  const dots=el("g",{opacity:0}); svg.appendChild(cross); svg.appendChild(dots);
  const rect=el("rect",{x:x0,y:yTop,width:Math.max(1,x1-x0),height:yBot-yTop,fill:"transparent"});
  svg.appendChild(rect);
  const show=ev=>{
    if(activeHover&&activeHover.svg!==svg) activeHover.hide();
    const b=svg.getBoundingClientRect(), mx=ev.clientX-b.left;
    let i=0,best=Infinity;
    for(let k=0;k<n;k++){const d=Math.abs(xAt(k)-mx); if(d<best){best=d;i=k;}}
    const px=xAt(i);
    cross.setAttribute("x1",px); cross.setAttribute("x2",px); cross.setAttribute("opacity",".45");
    dots.innerHTML=""; dots.setAttribute("opacity",1);
    placeTip(onIdx(i,dots,px),ev);
    activeHover={svg,hide};
  };
  // Touch pins the tooltip (see bindTouch); these listeners live only while it
  // is pinned, so nothing outlives the chart.
  let unpin=null;
  const hide=()=>{
    cross.setAttribute("opacity",0); dots.setAttribute("opacity",0);
    if(unpin){ unpin(); unpin=null; }
    // Another chart may own the shared #tip by now; only its owner clears it.
    if(!activeHover||activeHover.svg!==svg) return;
    activeHover=null;
    const tip=tipEl(); if(!tip) return;
    // Parked at the origin so a hidden tip never extends the page's scroll area.
    tip.style.opacity=0; tip.style.left="0px"; tip.style.top="0px";
  };
  rect.addEventListener("pointermove",ev=>{ if(!isTouch(ev)) show(ev); });
  rect.addEventListener("pointerleave",ev=>{ if(!isTouch(ev)) hide(); });
  bindTouch(svg,rect,ev=>{ show(ev); if(!unpin) unpin=onTapOutside(svg,hide); });
}
// The chart currently owning the one shared #tip, as {svg, hide}, or null.
let activeHover=null;
const isTouch=ev=>ev.pointerType==="touch";
const movedPx=(a,b)=>Math.hypot(a.clientX-b.clientX,a.clientY-b.clientY);
// Touch works like the app's Recharts tooltips: a tap shows the tooltip and it
// stays after the finger lifts, a horizontal drag scrubs along the chart, and a
// vertical swipe scrolls the page. Before this, touch shared the mouse path,
// where lifting the finger fires pointerleave and dropped the tooltip at once.
function bindTouch(svg,rect,show){
  // Leaves vertical panning and pinch zoom to the browser (it then sends
  // pointercancel); horizontal drags stay ours. Set on the svg because Chrome
  // ignores touch-action on an inner SVG shape and cancels the drag.
  svg.style.touchAction="pan-y pinch-zoom";
  let start=null, scrubbing=false;
  rect.addEventListener("pointerdown",ev=>{
    if(!isTouch(ev)||!ev.isPrimary) return;
    start={clientX:ev.clientX,clientY:ev.clientY}; scrubbing=false;
  });
  rect.addEventListener("pointermove",ev=>{
    if(!isTouch(ev)||!ev.isPrimary||!start) return;
    const dx=Math.abs(ev.clientX-start.clientX), dy=Math.abs(ev.clientY-start.clientY);
    if(!scrubbing) scrubbing=dx>TAP_SLOP_PX&&dx>dy;
    if(scrubbing) show(ev);
  });
  rect.addEventListener("pointerup",ev=>{
    if(!isTouch(ev)||!ev.isPrimary||!start) return;
    if(!scrubbing&&movedPx(ev,start)<=TAP_SLOP_PX) show(ev);
    start=null;
  });
  rect.addEventListener("pointercancel",()=>{ start=null; });
}
// Calls `hide` on a tap outside `svg`. Taps only: a swipe that scrolls the page
// keeps the tooltip. Pointer events rather than `click`, which iOS Safari does
// not deliver to the document for non-interactive targets. Returns the unbind.
function onTapOutside(svg,hide){
  let start=null;
  const down=ev=>{ start=svg.contains(ev.target)?null:{clientX:ev.clientX,clientY:ev.clientY}; };
  const up=ev=>{ if(start&&movedPx(ev,start)<=TAP_SLOP_PX) hide(); start=null; };
  const cancel=()=>{ start=null; };
  const events=[["pointerdown",down],["pointerup",up],["pointercancel",cancel]];
  events.forEach(([t,h])=>document.addEventListener(t,h));
  return ()=>events.forEach(([t,h])=>document.removeEventListener(t,h));
}
// Positioned in page flow (absolute inside the page root), not fixed to the
// viewport, so a pinned tooltip scrolls along with its chart.
function placeTip(html,ev){
  const tip=tipEl(); if(!tip) return;
  tip.innerHTML=html; tip.style.opacity=1;
  const host=tip.offsetParent||document.documentElement, o=host.getBoundingClientRect();
  const tw=tip.offsetWidth, th=tip.offsetHeight, touch=isTouch(ev);
  const above=ev.clientY-th-(touch?TIP_ABOVE_TOUCH_PX:TIP_ABOVE_PX);
  const top=above<TIP_EDGE_PX?ev.clientY+(touch?TIP_BELOW_TOUCH_PX:TIP_BELOW_PX):above;
  const left=Math.min(window.innerWidth-tw-TIP_EDGE_PX,Math.max(TIP_EDGE_PX,ev.clientX-tw/2));
  tip.style.left=(left-o.left)+"px"; tip.style.top=(top-o.top)+"px";
}
const swatch=(color,line)=>`<span class="shrink-0 rounded-[2px] ${line?"h-0.5 w-4":"size-2"}" style="background:${color}"></span>`;
const tipRows=(title,rows)=>`<div class="font-medium">${title}</div>`+rows.map(r=>
  `<div class="flex items-center justify-between gap-3"><span class="flex items-center gap-1.5">${r.c?swatch(r.c):""}${r.k}</span><span class="font-medium tabular-nums">${r.v}</span></div>`).join("");

/* ---------- line chart ---------- */
// Optional: `series[].band` is a [low, high] pair (or null) per label, shaded behind the line.
// `marks` are x positions in label units (fractions allowed), each a dashed vertical line.
// `title(label, i)` and `extra(i)` set the tooltip's heading and add rows to it.
function lineChart(host,{labels,series,h=280,fmt=num,every=7,yMax=null,pctAxis=false,xfmt=null,xcap=null,
    marks=[],title=null,extra=null}){
  const c=C(), {svg,w,narrow}=frame(host,h);
  const x0=narrow?AXIS_LEFT_NARROW:AXIS_LEFT, x1=w-(narrow?AXIS_RIGHT_NARROW:AXIS_RIGHT), yTop=18,yBot=h-30;
  // Only finite values feed the auto max — a series shorter than the label
  // axis (e.g. the entry-windowed retention tail) contributes nothing past
  // its own last point rather than poisoning the scale with NaN/undefined.
  const finiteValues=series.flatMap(s=>s.values.filter(Number.isFinite));
  const max=yMax!=null?yMax:niceMax(Math.max(1,...finiteValues));
  const X=i=>x0+(labels.length>1?(x1-x0)*i/(labels.length-1):0);
  const Y=v=>yBot-(yBot-yTop)*(v/max);
  yAxis(svg,x0,x1,yTop,yBot,max,pctAxis?(v=>Math.round(v*100)+"%"):axisNum,c);
  xAxis(svg,labels,X,yBot,c,every,xfmt);
  if(xcap){const t=el('text',{x:x1,y:14,'text-anchor':'end',fill:c.ink3,'font-size':12.5});t.textContent=xcap;svg.appendChild(t);}
  marks.forEach(at=>svg.appendChild(el("line",{x1:X(at),x2:X(at),y1:yTop,y2:yBot,stroke:c.ink3,
    "stroke-width":1,"stroke-dasharray":"3 4",opacity:.7})));
  series.forEach(s=>{
    // Build the path/area/end-dot from only this series' finite points, so a
    // series shorter than the label axis simply ends early instead of
    // emitting a NaN path segment out to the axis's end.
    const pts=s.values.map((v,i)=>[i,v]).filter(([,v])=>Number.isFinite(v));
    if(!pts.length) return;
    if(s.band){
      const edge=side=>pts.map(([i])=>X(i)+","+Y(s.band[i][side]));
      svg.appendChild(el("path",{d:"M"+[...edge(1),...edge(0).reverse()].join(" L")+"Z",fill:s.color,opacity:.14}));
    }
    if(s.area){
      const d="M"+X(pts[0][0])+","+yBot+" "+pts.map(([i,v])=>"L"+X(i)+","+Y(v)).join(" ")+" L"+X(pts[pts.length-1][0])+","+yBot+"Z";
      svg.appendChild(el("path",{d,fill:s.color,opacity:.12}));
    }
    svg.appendChild(el("path",{d:"M"+pts.map(([i,v])=>X(i)+","+Y(v)).join(" L"),fill:"none",stroke:s.color,
      "stroke-width":2,"stroke-linejoin":"round","stroke-linecap":"round"}));
    const [li,lv]=pts[pts.length-1];
    svg.appendChild(el("circle",{cx:X(li),cy:Y(lv),r:4,fill:s.color,stroke:c.surface,"stroke-width":2}));
  });
  hover(svg,x0,x1,yTop,yBot,labels.length,X,(i,dots,px)=>{
    // A series with no value at the hovered index (past its own end) skips
    // its dot and reports the em-dash placeholder instead of undefined/NaN.
    series.forEach(s=>{
      if(Number.isFinite(s.values[i])) dots.appendChild(el("circle",{cx:px,cy:Y(s.values[i]),r:4.5,fill:s.color,stroke:c.surface,"stroke-width":2}));
    });
    const rows=series.map(s=>({c:s.color,k:s.name,v:Number.isFinite(s.values[i])?fmt(s.values[i]):DASH}));
    if(extra) rows.push(...extra(i));
    return tipRows(title?title(labels[i],i):xfmt?xfmt(labels[i],i):long(labels[i]),rows);
  },c);
}
/* ---------- stacked / plain bars ---------- */
function barChart(host,{labels,series,h=240,fmt=num,every=7,extra=null}){
  const c=C(), {svg,w,narrow}=frame(host,h);
  const x0=narrow?AXIS_LEFT_NARROW:AXIS_LEFT, x1=w-(narrow?AXIS_RIGHT_NARROW:AXIS_RIGHT), yTop=18,yBot=h-30;
  const totals=labels.map((_,i)=>series.reduce((a,s)=>a+s.values[i],0));
  const max=niceMax(Math.max(1,...totals));
  const band=(x1-x0)/labels.length, bw=Math.max(2,Math.min(22,band-3));
  const X=i=>x0+band*i+band/2;
  const Y=v=>yBot-(yBot-yTop)*(v/max);
  yAxis(svg,x0,x1,yTop,yBot,max,axisNum,c);
  xAxis(svg,labels,X,yBot,c,every);
  labels.forEach((_,i)=>{
    let acc=0;
    series.forEach(s=>{
      const v=s.values[i]; if(!v) return;
      const yA=Y(acc+v), yB=Y(acc), hgt=Math.max(1,yB-yA-(acc?2:0));
      svg.appendChild(el("rect",{x:X(i)-bw/2,y:yA,width:bw,height:hgt,fill:s.color,rx:Math.min(4,bw/2)}));
      acc+=v;
    });
  });
  hover(svg,x0,x1,yTop,yBot,labels.length,X,(i,dots,px)=>{
    dots.appendChild(el("rect",{x:X(i)-bw/2-3,y:yTop,width:bw+6,height:yBot-yTop,fill:c.ink3,opacity:.09,rx:4}));
    const rows=series.map(s=>({c:s.color,k:s.name,v:fmt(s.values[i])}));
    if(series.length>1) rows.push({k:"Total",v:fmt(totals[i])});
    if(extra) rows.push(...extra(i));
    return tipRows(long(labels[i]),rows);
  },c);
}
/* ---------- diverging stacked bars: `up` series above zero, `down` below ---------- */
// One step size for both directions, so a bar above and a bar below the zero
// line compare by length. The space below zero is only as tall as the data needs.
function flowTicks(top){
  const round=t=>{ const step=top/t, m=step/Math.pow(10,Math.floor(Math.log10(step)));
    return Number.isInteger(step)&&FLOW_ROUND_MANTISSAS.some(n=>Math.abs(m-n)<1e-9); };
  return FLOW_TICK_CHOICES.find(round)||FLOW_TICK_CHOICES[0];
}
function flowChart(host,{labels,up,down,h=280,fmt=num,every=1,title=long,extra=null}){
  const c=C(), {svg,w,narrow}=frame(host,h);
  const x0=narrow?AXIS_LEFT_NARROW:AXIS_LEFT, x1=w-(narrow?AXIS_RIGHT_NARROW:AXIS_RIGHT), yTop=18,yBot=h-30;
  const stack=(ss,i)=>ss.reduce((a,s)=>a+s.values[i],0);
  const upMax=niceMax(Math.max(FLOW_MIN_TOP,...labels.map((_,i)=>stack(up,i))));
  const upTicks=flowTicks(upMax), step=upMax/upTicks;
  const downTicks=Math.ceil(Math.max(0,...labels.map((_,i)=>stack(down,i)))/step);
  const span=upMax+downTicks*step;
  const band=(x1-x0)/Math.max(1,labels.length), bw=Math.max(2,Math.min(FLOW_BAR_MAX_W,band*FLOW_BAR_BAND_SHARE));
  const X=i=>x0+band*i+band/2;
  const Y=v=>yTop+(yBot-yTop)*(upMax-v)/span;
  for(let t=-downTicks;t<=upTicks;t++){
    const v=t*step, y=Y(v);
    svg.appendChild(el("line",{x1:x0,x2:x1,y1:y,y2:y,stroke:t?c.grid:c.rule,"stroke-width":1}));
    const lb=el("text",{x:x0-8,y:y+4,"text-anchor":"end",fill:c.ink3,"font-size":12});
    // Magnitudes on both sides: the below-zero bars are counts too, and a
    // minus sign pushes a "2.5k" tick out of the narrow-phone gutter.
    lb.textContent=axisNum(Math.abs(v)); svg.appendChild(lb);
  }
  xAxis(svg,labels,X,yBot,c,every);
  const draw=(ss,i,sign)=>{
    let acc=0;
    ss.forEach(s=>{
      const v=s.values[i]; if(!v) return;
      const yA=Y(sign*acc), yB=Y(sign*(acc+v)), top=Math.min(yA,yB);
      const hgt=Math.max(1,Math.abs(yB-yA)-(acc?2:0));
      // The 2px gap between stacked segments sits on the side facing zero.
      svg.appendChild(el("rect",{x:X(i)-bw/2,y:sign>0?top:top+(acc?2:0),width:bw,height:hgt,fill:s.color,rx:Math.min(4,bw/2)}));
      acc+=v;
    });
  };
  labels.forEach((_,i)=>{ draw(up,i,1); draw(down,i,-1); });
  hover(svg,x0,x1,yTop,yBot,labels.length,X,(i,dots)=>{
    dots.appendChild(el("rect",{x:X(i)-bw/2-3,y:yTop,width:bw+6,height:yBot-yTop,fill:c.ink3,opacity:.09,rx:4}));
    const rows=[...up,...down].map(s=>({c:s.color,k:s.name,v:fmt(s.values[i])}));
    if(extra) rows.push(...extra(i));
    return tipRows(title(labels[i]),rows);
  },c);
}
/* ---------- horizontal bars ---------- */
// Wide: label | bar | value on one line, sub-line below. Below
// NARROW_CHART_WIDTH the sub-line (e.g. "12 players · 48% human score") runs
// off a phone-width chart at the wide x0=94 origin, so narrow switches to a
// stacked row: label/value share the top baseline, the bar spans the full
// width, and the sub-line is left-anchored at x=0 where it has room.
/* The bar of a row: one piece, or `segments` [{value,color}] stacked left to right that add up to
   the row's value, with the 2px gap of the stacked columns between them. */
function drawHbarBar(svg,r,x0,y,bw,h){
  const parts=(r.segments||[{value:r.value,color:r.color}]).filter(s=>s.value);
  if(!parts.length) parts.push({value:1,color:r.color});
  const total=parts.reduce((a,s)=>a+s.value,0), width=Math.max(2,bw);
  let x=x0;
  parts.forEach((s,i)=>{
    const sw=width*s.value/total, gap=i<parts.length-1?2:0;
    svg.appendChild(el("rect",{x,y,width:Math.max(1,sw-gap),height:h,rx:Math.min(5,sw/2),fill:s.color}));
    x+=sw;
  });
}
function drawHbarRowWide(svg,r,y,w,max,fmt,c){
  const x0=HBAR_LEFT,x1=w-HBAR_RIGHT, bw=(x1-x0)*r.value/max;
  const lb=el("text",{x:x0-12,y:y+16,"text-anchor":"end",fill:c.ink,"font-size":14,"font-weight":600}); lb.textContent=r.label;
  svg.appendChild(lb);
  drawHbarBar(svg,r,x0,y,bw,20);
  const vt=el("text",{x:x0+bw+9,y:y+16,fill:c.ink3,"font-size":13.5});
  vt.textContent=fmt(r.value); svg.appendChild(vt);
  const sub=el("text",{x:x0,y:y+36,fill:c.ink3,"font-size":13}); sub.textContent=r.sub; svg.appendChild(sub);
}
function drawHbarRowNarrow(svg,r,y,w,max,fmt,c){
  const lb=el("text",{x:0,y:y+14,fill:c.ink,"font-size":14,"font-weight":600}); lb.textContent=r.label;
  svg.appendChild(lb);
  const vt=el("text",{x:w,y:y+14,"text-anchor":"end",fill:c.ink3,"font-size":13.5});
  vt.textContent=fmt(r.value); svg.appendChild(vt);
  drawHbarBar(svg,r,0,y+22,w*r.value/max,18);
  const sub=el("text",{x:0,y:y+58,fill:c.ink3,"font-size":13}); sub.textContent=r.sub; svg.appendChild(sub);
}
function hbar(host,{rows,h=null,fmt=num}){
  const c=C(), {narrow}=resolveFrame(host);
  const rowH=narrow?HBAR_ROW_H_NARROW:HBAR_ROW_H, H=h||rows.length*rowH+16;
  const {svg,w}=frame(host,H);
  const max=niceMax(Math.max(...rows.map(r=>r.value)));
  rows.forEach((r,i)=>{
    const y=14+i*rowH;
    if(narrow) drawHbarRowNarrow(svg,r,y,w,max,fmt,c);
    else drawHbarRowWide(svg,r,y,w,max,fmt,c);
  });
}
// 100% stacked rows: each row's segments share one full-width track, so the
// first segment of every row starts at the same left edge and compares by
// length. Funnel-style three-line row (label / bar / sub) so it needs no
// separate narrow layout. A `dim` row (small sample) is drawn faded; a row
// with no segment total keeps its empty track.
function stackRows(host,{rows}){
  const c=C(), H=rows.length*STACK_ROW_H+8, {svg,w}=frame(host,H);
  const x0=FUNNEL_PAD, x1=w-FUNNEL_PAD;
  rows.forEach((r,i)=>{
    const y=i*STACK_ROW_H+6, total=r.segments.reduce((a,s)=>a+s.value,0);
    const g=el("g",r.dim?{opacity:STACK_DIM_OPACITY}:{}); svg.appendChild(g);
    const lb=el("text",{x:x0,y:y+13,fill:c.ink,"font-size":FUNNEL_LABEL_PX_NARROW,"font-weight":600});
    lb.textContent=r.label; g.appendChild(lb);
    const vt=el("text",{x:x1,y:y+13,"text-anchor":"end",fill:c.ink,"font-size":FUNNEL_LABEL_PX_NARROW,
      "font-weight":600}); vt.textContent=r.value; g.appendChild(vt);
    g.appendChild(el("rect",{x:x0,y:y+22,width:x1-x0,height:14,rx:4,fill:c.ink3,opacity:.13}));
    let x=x0;
    r.segments.forEach(s=>{
      if(!total||!s.value) return;
      const sw=(x1-x0)*s.value/total;
      g.appendChild(el("rect",{x,y:y+22,width:sw,height:14,fill:s.color}));
      x+=sw;
    });
    const meta=el("text",{x:x0,y:y+51,fill:c.ink3,"font-size":13}); meta.textContent=r.sub; g.appendChild(meta);
  });
}
function funnel(host,{rows,color,unit}){
  const c=C(), H=rows.length*58+8, {svg,w,narrow}=frame(host,H);
  const top=rows[0].value, x0=FUNNEL_PAD, x1=w-FUNNEL_PAD;
  const indexW=narrow?FUNNEL_INDEX_W_NARROW:FUNNEL_INDEX_W;
  const labelPx=narrow?FUNNEL_LABEL_PX_NARROW:FUNNEL_LABEL_PX;
  rows.forEach((r,i)=>{
    // Guarded: a funnel whose first stage is 0 (empty window) renders 0%
    // bars instead of NaN geometry and "NaN%" text.
    const y=i*58+6, share=top?r.value/top:0;
    const n=el("text",{x:x0,y:y+13,fill:c.ink3,"font-size":12.5});
    n.textContent=String(i+1).padStart(2,"0"); svg.appendChild(n);
    const lb=el("text",{x:x0+indexW,y:y+13,fill:c.ink,"font-size":labelPx,"font-weight":600}); lb.textContent=r.label;
    svg.appendChild(lb);
    const vt=el("text",{x:x1,y:y+13,"text-anchor":"end",fill:c.ink,"font-size":labelPx,"font-weight":600}); vt.textContent=r.value; svg.appendChild(vt);
    svg.appendChild(el("rect",{x:x0,y:y+22,width:x1-x0,height:14,rx:4,fill:c.ink3,opacity:.13}));
    svg.appendChild(el("rect",{x:x0,y:y+22,width:Math.max(3,(x1-x0)*share),height:14,rx:4,fill:color}));
    const meta=el("text",{x:x0,y:y+51,fill:c.ink3,"font-size":13});
    // narrow drops the `unit` suffix (redundant with the .eyebrow above each
    // funnel) — that suffix is what overruns the box on a phone.
    const lost=i?rows[i-1].value-r.value:0;
    const tail=i&&lost?"  ·  "+lost+" lost at this step":i?"  ·  no drop-off":"";
    meta.textContent=narrow?Math.round(share*100)+"%"+tail:Math.round(share*100)+"% "+unit+tail;
    svg.appendChild(meta);
  });
}
// Greedy word-wrap against the real available band width, instead of the
// old fixed word-count split (first two words / rest) that had no idea how
// narrow the band actually was. A single word wider than maxPx still gets
// its own line rather than being character-split.
function wrapLabel(text,maxPx,fontPx){
  const words=String(text).split(" ");
  const lines=[]; let line="";
  for(const word of words){
    const candidate=line?line+" "+word:word;
    if(!line || textPx(candidate,fontPx)<=maxPx) line=candidate;
    else { lines.push(line); line=word; }
  }
  if(line) lines.push(line);
  return lines.slice(0,GBAR_LABEL_MAX_LINES);
}
function gbar(host,{labels,series,h=230,fmt=num,yFmt=null,max=null}){
  const c=C(), {svg,w,narrow}=frame(host,h);
  const x0=narrow?AXIS_LEFT_NARROW:AXIS_LEFT, x1=w-(narrow?AXIS_RIGHT_NARROW:AXIS_RIGHT), yTop=16;
  const band=(x1-x0)/labels.length;
  const labelPx=narrow?GBAR_LABEL_PX_NARROW:GBAR_LABEL_PX;
  const wrapped=labels.map(lb=>wrapLabel(lb,band,labelPx));
  const lines=Math.max(1,...wrapped.map(w=>w.length));
  // The plot area yields exactly the vertical space the wrapped labels need.
  const yBot=h-GBAR_LABEL_BASE-lines*GBAR_LABEL_LINE_H;
  const lineGap=(GBAR_LABEL_LINE_H-labelPx)/2;
  const M=max!=null?max:niceMax(Math.max(...series.flatMap(s=>s.values)));
  yAxis(svg,x0,x1,yTop,yBot,M,yFmt||axisNum,c);
  const bw=Math.max(2,Math.min(30,(band-14)/series.length));
  const X=i=>x0+band*i+band/2;
  const Y=v=>yBot-(yBot-yTop)*(v/M);
  labels.forEach((lb,i)=>{
    series.forEach((s,k)=>{
      const bx=X(i)-(series.length*bw+2*(series.length-1))/2+k*(bw+2), v=s.values[i];
      svg.appendChild(el("rect",{x:bx,y:Y(v),width:bw,height:Math.max(1,yBot-Y(v)),rx:4,fill:s.color}));
    });
    wrapped[i].forEach((line,li)=>{
      const t=el("text",{x:X(i),y:yBot+(li+1)*GBAR_LABEL_LINE_H-lineGap,"text-anchor":"middle",fill:c.ink3,"font-size":labelPx});
      t.textContent=line; svg.appendChild(t);
    });
  });
  hover(svg,x0,x1,yTop,yBot,labels.length,X,(i,dots)=>{
    dots.appendChild(el("rect",{x:X(i)-band/2+3,y:yTop,width:band-6,height:yBot-yTop,fill:c.ink3,opacity:.09,rx:4}));
    return tipRows(labels[i],series.map(s=>({c:s.color,k:s.name,v:fmt(s.values[i])})));
  },c);
}
function sparkline(host,values,color,h=34){
  const c=C(); host.innerHTML="";
  const w=Math.max(80,host.clientWidth||160);
  const svg=el("svg",{width:w,height:h,viewBox:`0 0 ${w} ${h}`,"aria-hidden":"true"});
  const max=Math.max(1,...values), X=i=>values.length>1?w*i/(values.length-1):0, Y=v=>h-2-(h-6)*(v/max);
  svg.appendChild(el("path",{d:"M0,"+h+" "+values.map((v,i)=>"L"+X(i)+","+Y(v)).join(" ")+" L"+w+","+h+"Z",fill:color,opacity:.14}));
  svg.appendChild(el("path",{d:"M"+values.map((v,i)=>X(i)+","+Y(v)).join(" L"),fill:"none",stroke:color,"stroke-width":2,"stroke-linejoin":"round"}));
  svg.appendChild(el("circle",{cx:X(values.length-1),cy:Y(values[values.length-1]),r:3,fill:color}));
  host.appendChild(svg);
}
const legend=(host,items)=>{ $(host).innerHTML=items.map(i=>
  `<span class="flex items-center gap-1.5">${swatch(i.color,i.line)}${i.name}</span>`).join(""); };
const CELL="border-b border-border py-1.5 pr-4 text-right whitespace-nowrap first:text-left";
function table(host,head,rows){
  $(host).innerHTML='<table class="w-full border-collapse text-sm"><thead><tr class="text-muted-foreground">'+
    head.map(h=>`<th class="${CELL} font-medium">${h}</th>`).join("")+
    '</tr></thead><tbody class="tabular-nums">'+
    rows.map(r=>'<tr>'+r.map(v=>`<td class="${CELL}">${v}</td>`).join("")+'</tr>').join("")+'</tbody></table>';
}
window.__fc={lineChart,barChart,flowChart,hbar,stackRows,funnel,gbar,sparkline,legend,table,setPalette,C,num,pct,short,long,niceMax,textPx};
})();
