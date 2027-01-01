
(() => {
// Bound in mount(), not at module-evaluation time. Same trap as charts.js's
// #tip lookup: under the React host this script can evaluate before charts.js
// has published window.__fc, and an eager destructure would freeze every chart
// helper as undefined for the lifetime of the module.
let lineChart,barChart,flowChart,hbar,stackRows,funnel,gbar,sparkline,legend,table,C,num,short,long,niceMax;
const bindCharts=()=>{
  ({lineChart,barChart,flowChart,hbar,stackRows,funnel,gbar,sparkline,legend,table,C,num,short,long,niceMax}=window.__fc);
};
const $=s=>document.querySelector(s);
let AUD="all", GUEST_SOURCE="all";

// Degrade to the em-dash placeholder rather than a NaN/undefined string when
// a share has no denominator (an empty window, or a metric with zero rows).
// Same character charts.js's own DASH uses, for a consistent placeholder.
const DASH="—";
// Fraction fed to a chart (0..1). 0 when the denominator is falsy, so an
// empty-window chart plots a flat zero instead of NaN geometry.
const ratio=(n,d)=>d?n/d:0;
// Percentage TEXT for copy and table cells. Em-dash (not "0%") when the
// denominator is falsy, so an empty cohort reads as "no data" rather than a
// misleadingly precise zero.
const pctText=(n,d)=>d?Math.round(100*n/d)+"%":DASH;

/* Everything below is filled by update(payload) on every refresh — the page
   holds no baked-in numbers, so a reload always reflects the live database.
   ActivityPage.tsx owns the fetching and calls update(). */
let D=null, DAYS=[], NDAYS=0, ACT=[], SIGNUPS=[], BOT=[], TRAIN=[], TRAINFUN={}, SOLVES=[],
    IMPORTS=[], PERSONA=[], ELO=[], FUNNEL=[], CONV=null, PURGED=null,
    BCSESS=[], BCWIN=[], BCDIFF=[], TCSESS=[], TCWIN=[], TCDIFF=[], PZDIFF=[], GROWTH=[], COHORT=[], TENURE=[],
    GUESTREG=[], RETURNING=[],
    SPSESS=[], SPRET={}, SPCHECKS=[], SPSCORES=[], SPSWITCH=[];

function apply(payload){
  D=payload;
  DAYS=payload.days; NDAYS=DAYS.length;
  // Fifth field `e` is the entrant flag: 1 when this user's global first
  // tracked day falls on or after the selected window's start (the entrant cohort).
  // Sixth field `o` (origin): 1 when the user STARTED as a guest, registered since or not.
  ACT=payload.activity.map(([u,d,g,h,e,o=g])=>({u,d,g,h,e,o}));
  SIGNUPS=payload.signups;
  // `||0`: a server started before the Sparring column keeps serving without it.
  BOT=payload.bot.map(r=>[...r.slice(0,6),r[6]||0]); TRAIN=payload.train; SOLVES=payload.solves;
  IMPORTS=payload.imports; PERSONA=payload.persona; ELO=payload.elo;
  TRAINFUN=payload.train_funnel;
  FUNNEL=payload.funnel;
  CONV=payload.conversion; PURGED=payload.purged_excluded;
  BCSESS=payload.blunder_check_sessions; BCWIN=payload.blunder_check_windows;
  BCDIFF=payload.blunder_check_difficulty;
  PZDIFF=payload.puzzle_difficulty;
  // `||[]`: a long-running server process keeps serving the payload shape it
  // was started with, so these keys can be missing until it restarts.
  GROWTH=payload.growth||[]; COHORT=payload.cohort_retention||[]; TENURE=payload.train_tenure||[];
  GUESTREG=payload.guest_registration||[]; RETURNING=payload.returning_users||[];
  TCSESS=payload.threat_check_sessions||[]; TCWIN=payload.threat_check_windows||[];
  TCDIFF=payload.threat_check_difficulty||[];
  SPSESS=payload.sparring_sessions||[]; SPRET=payload.sparring_return||{};
  SPCHECKS=payload.sparring_checks||[]; SPSCORES=payload.sparring_game_scores||[];
  SPSWITCH=payload.sparring_switches||[];
}
const keepGuestFlag=g=>AUD==="all"?true:AUD==="reg"?g===0:g===1;
const keep=a=>keepGuestFlag(a.g);
const audienceLabel=()=>AUD==="all"?"all users":AUD==="reg"?"registered accounts":"guest sessions";

// For the cards that split by how a user started, not by the current account type.
const originLabel=()=>AUD==="all"?"all users":AUD==="reg"?"started with an account":"started as guests";

/* Drop every leading entry of `labels` (plus each parallel array in
   `arrays`) whose label sorts before the selected window's start. ISO dates
   compare correctly as plain strings, so no parsing is needed. This exists
   ONLY to strip the ROLLING_LEAD_IN_DAYS lookback the server ships so the
   30-day MAU and the 7-day WAU are already correct on the
   window's first visible day — the lead-in itself must never be plotted. */
function trimLeadIn(labels,...arrays){
  const cutoff=DAYS[D.window_start_index];
  let i0=labels.findIndex(d=>d>=cutoff);
  if(i0<0) i0=labels.length;
  return [labels.slice(i0),...arrays.map(a=>a.slice(i0))];
}

/* Write a short empty-state note into a chart or table host and skip
   rendering into it. One helper so the pattern is written once. */
function emptyNote(host,message){
  $(host).innerHTML=`<p class="text-sm text-muted-foreground">${message}</p>`;
}

/* fill a sparse [date, ...] list into a dense day range. `width` is passed
   explicitly (not derived from rows[0]) so an empty row set can still return
   the right number of empty columns instead of throwing on rows[0]. */
function expand(rows,width){
  // Drop rows dated outside DAYS. DAYS ends at the last user_activity day
  // (UTC), but drill_sessions.session_date is the user's LOCAL day, so a
  // session composed just after local midnight can sit one day past DAYS.
  // Before this guard that row made indexOf() return -1, the slice below
  // came back empty and the Train chart rendered with no bars or x-axis
  // (the table under it still listed the row).
  rows=rows.filter(r=>DAYS.includes(r[0]));
  if(!rows.length) return {labels:[],cols:Array.from({length:width},()=>[])};
  const first=rows[0][0], last=rows[rows.length-1][0];
  const i0=DAYS.indexOf(first), i1=DAYS.indexOf(last);
  const labels=DAYS.slice(i0,i1+1);
  const cols=Array.from({length:width},()=>new Array(labels.length).fill(0));
  rows.forEach(r=>{const i=DAYS.indexOf(r[0])-i0; for(let k=0;k<width;k++) cols[k][i]=r[k+1];});
  return {labels,cols};
}
function sets(){ const s=Array.from({length:NDAYS},()=>new Set());
  ACT.forEach(a=>{ if(keep(a)) s[a.d].add(a.u); }); return s; }
function rolling(s,win){ return s.map((_,i)=>{const u=new Set();
  for(let j=Math.max(0,i-win+1);j<=i;j++) s[j].forEach(x=>u.add(x)); return u.size;}); }
const hoursPerDay=()=>{ const h=new Array(NDAYS).fill(0); ACT.forEach(a=>{if(keep(a)) h[a.d]+=a.h;}); return h; };

/* return-within-N-days curve, per cohort. Only ENTRANTS (first tracked day
   inside the selected window) are counted, so the cohort follows
   forward to today rather than being windowed on the return-visit date.
   Split by how the user STARTED (`o`), so that a guest who registers stays on
   the guest side: with the current flag, the guests most likely to return left
   the guest curve. */
function retention(origin){
  const byUser=new Map();
  ACT.forEach(a=>{
    if(a.o!==origin||!a.e) return;
    if(!byUser.has(a.u)) byUser.set(a.u,[]);
    byUser.get(a.u).push(a.d);
  });
  const users=[...byUser.values()].map(ds=>({first:Math.min(...ds),days:ds}));
  const out=[];
  for(let n=1;n<=14;n++){
    const elig=users.filter(u=>u.first+n<=NDAYS-1);
    // Eligibility shrinks monotonically as N grows, so once nobody is
    // eligible at N, nobody will be at N+1 either — stop and return the
    // shorter series rather than fabricating a zero point.
    if(!elig.length) break;
    const back=elig.filter(u=>u.days.some(d=>d>u.first&&d<=u.first+n)).length;
    out.push(back/elig.length);
  }
  return out;
}
/* Weekly flow for the selected audience, oldest week first:
   [{end, fresh, retained, back, churned}]. The server sends one row per
   audience per week, so "all users" is the sum of the two. */
function growthWeeks(){
  const by=new Map();
  GROWTH.forEach(([end,g,fresh,retained,back,churned])=>{
    if(!keepGuestFlag(g)) return;
    const w=by.get(end)||{end,fresh:0,retained:0,back:0,churned:0};
    w.fresh+=fresh; w.retained+=retained; w.back+=back; w.churned+=churned;
    by.set(end,w);
  });
  return [...by.values()];
}
const signed=n=>(n>0?"+":n<0?"\u2212":"")+num(Math.abs(n));

// A week-N point is plotted only when at least this many users have had the
// whole week to come back; below it the share is noise.
const MIN_COHORT_USERS=20;
// One line per entry month, newest last; the palette has five series colours.
const MAX_COHORT_LINES=5;
const MONTHS=["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"];
const monthLabel=ym=>{ const [y,m]=ym.split("-"); return MONTHS[+m-1]+" "+y; };

/* Week-N retention per entry month for the selected audience:
   [{cohort, users, values}] with values[n-1] the share active in week n, cut
   off at the first week with too few eligible users. */
function cohortCurves(){
  const by=new Map();
  COHORT.forEach(([cohort,g,n,eligible,active])=>{
    if(!keepGuestFlag(g)) return;
    if(!by.has(cohort)) by.set(cohort,[]);
    const weeks=by.get(cohort), cell=weeks[n-1]||(weeks[n-1]={eligible:0,active:0});
    cell.eligible+=eligible; cell.active+=active;
  });
  return [...by.entries()].sort(([a],[b])=>a<b?-1:1).map(([cohort,weeks])=>{
    const values=[];
    for(const cell of weeks){
      if(!cell||cell.eligible<MIN_COHORT_USERS) break;
      values.push(cell.active/cell.eligible);
    }
    return {cohort,users:weeks[0]?weeks[0].eligible:0,values};
  }).filter(c=>c.values.length).slice(-MAX_COHORT_LINES);
}

/* Per-day ratio of two parallel daily arrays. Daily on purpose, not rolling, so
   a change shows up in the rate the day it ships. A day with nothing to divide
   by is null: lineChart skips it, where a 0 would draw as a real drop. */
function dailyRate(nums,dens){ return nums.map((n,i)=>dens[i]?n/dens[i]:null); }

const totals=()=>({
  users:new Set(ACT.map(a=>a.u)).size,
  botGames:BOT.reduce((s,r)=>s+r[1],0),
  botWins:BOT.reduce((s,r)=>s+r[4],0),
  botDraws:BOT.reduce((s,r)=>s+r[5],0),
  botSparring:BOT.reduce((s,r)=>s+r[6],0),
  sessions:TRAIN.reduce((s,r)=>s+r[1],0),
  done:TRAIN.reduce((s,r)=>s+r[3],0),
  abandoned:TRAIN.reduce((s,r)=>s+r[4],0),
  solves:SOLVES.reduce((s,r)=>s+r[1],0),
  solveOk:SOLVES.reduce((s,r)=>s+r[3],0),
  imported:IMPORTS.reduce((s,r)=>s+r[3],0),
});

/* Net change in weekly active users for the newest complete week. */
function netFlowTile(){
  const weeks=growthWeeks(), w=weeks[weeks.length-1];
  if(!w) return {k:"Net weekly flow",v:DASH,m:"no complete week in the selected range"};
  return {k:"Net flow · week to "+short(w.end),v:signed(w.fresh+w.back-w.churned),
    m:`${w.fresh} new + ${w.back} back \u2212 ${w.churned} churned`};
}

function tiles(dau,wau,mau,days,last){
  const c=C(), T=totals();
  const span=n=>{ const from=days[Math.max(0,last-(n-1))];
    return "distinct users, "+short(from)+"–"+short(days[last]); };
  const t=[
    {k:"DAU · "+short(days[last]),v:dau[last],m:"distinct users that day",spark:dau.slice(-30),color:c.s3},
    {k:"WAU · 7-day",v:wau[last],m:span(7),spark:wau.slice(-30),color:c.s2},
    {k:"MAU · 30-day",v:mau[last],m:span(30),spark:mau.slice(-30),color:c.s1},
    netFlowTile(),
    {k:"Bot games",v:T.botGames,m:`${num(T.botSparring)} of them Sparring · ${pctText(T.botWins+T.botDraws/2,T.botGames-T.botSparring)} human score in regular ones · ${D.bot_players} players`},
    {k:"Puzzle sessions",v:T.sessions,m:`${pctText(T.done,T.done+T.abandoned)} completed, rest abandoned`},
  ];
  // One card per entry, in this order: TILE_IDS in ActivityPage.tsx.
  document.querySelectorAll("#tiles [data-tile]").forEach((card,i)=>{
    const x=t[i]; if(!x) return;
    card.innerHTML=`<span class="text-sm font-medium">${x.k}</span>
      <span class="text-3xl font-bold tabular-nums">${typeof x.v==="number"?num(x.v):x.v}</span>
      <span class="text-sm text-muted-foreground">${x.m}</span>${x.spark?'<div data-spark class="mt-1"></div>':""}`;
    const host=card.querySelector("[data-spark]");
    if(host) sparkline(host,x.spark,x.color);
  });
}

function chrome(){
  const T=totals(), last=DAYS[NDAYS-1];
  const winStart=DAYS[D.window_start_index];
  const visibleDays=NDAYS-D.window_start_index;
  $("#w-range").textContent=short(winStart)+" – "+long(last);
  $("#w-days").textContent=visibleDays+" days in view";
  $("#bot-blurb").textContent=BOT.length
    ? `Games played against the FlawChess bot — ${T.botGames} games from ${D.bot_players} players `+
      `since the feature went live on ${long(BOT[0][0])}.`
    : "Games played against the FlawChess bot — none in the selected range.";
  // Activity tracking's start is a fact about the whole user_activity table,
  // not about the selected window — read it from data_start, not days[0].
  $("#cav-start").textContent=long(D.data_start);
  $("#cav-partial").textContent=long(last);
  $("#cav-funnel").textContent=long(winStart);
  $("#cav-promoted").textContent=long(D.promoted_since);
  $("#cav-facts").textContent=long(D.facts_since);
  const botPhrase=BOT.length?`bot play starts ${long(BOT[0][0])}`:"no bot games in the selected range";
  const trainPhrase=TRAIN.length?`Train sessions ${long(TRAIN[0][0])}`:"no Train sessions in the selected range";
  $("#cav-features").textContent=`${botPhrase}, ${trainPhrase}`;
  $("#cav-purged-reg").textContent=PURGED?num(PURGED.registered):DASH;
  $("#cav-purged-guest").textContent=PURGED?num(PURGED.guest):DASH;
}

function renderActivesCard(){
  const c=C();
  const s=sets(), dau=rolling(s,1), wau=rolling(s,7), mau=rolling(s,30), hrs=hoursPerDay();
  // sets()/rolling() run on the FULL lead-in-inclusive arrays on purpose —
  // trim only for display, after the rolling windows have already looked back.
  const [days,tDau,tWau,tMau,tHrs]=trimLeadIn(DAYS,dau,wau,mau,hrs);
  const last=Math.max(0,D.last_complete_index-D.window_start_index);
  tiles(tDau,tWau,tMau,days,last);

  $("#au-title").textContent = AUD==="all"?"Rolling active users — all users"
    : AUD==="reg"?"Rolling active users — registered accounts":"Rolling active users — guest sessions";
  legend("#au-legend",[{name:"MAU (30-day)",color:c.s1,line:1},{name:"WAU (7-day)",color:c.s2,line:1},{name:"DAU",color:c.s3,line:1}]);
  lineChart($("#c-actives"),{labels:days,h:300,series:[
    {name:"MAU (30-day)",values:tMau,color:c.s1,area:true},
    {name:"WAU (7-day)",values:tWau,color:c.s2},
    {name:"DAU",values:tDau,color:c.s3}]});
  table("#t-actives",["Date","DAU","WAU","MAU","Active hours"],
    days.map((d,i)=>[long(d),tDau[i],tWau[i],tMau[i],tHrs[i]]).reverse());
}

function renderSignupsCard(){
  const c=C();
  if(!SIGNUPS.length){
    emptyNote("#c-signups","No signups in the selected range.");
    $("#su-legend").innerHTML="";
    return;
  }
  const su=expand(SIGNUPS,2);
  legend("#su-legend",[{name:"Registered signups",color:c.s1},{name:"Guest sessions",color:c.s5}]);
  barChart($("#c-signups"),{labels:su.labels,h:220,every:10,series:[
    {name:"Registered signups",values:su.cols[0],color:c.s1},
    {name:"Guest sessions",values:su.cols[1],color:c.s5}]});
}

function renderRetentionCard(){
  const c=C();
  const rr=retention(0), rg=retention(1);
  const longest=Math.max(rr.length,rg.length);
  if(!longest){
    emptyNote("#c-retention","No accounts entered in the selected range yet.");
    $("#ret-legend").innerHTML="";
    return;
  }
  const rl=Array.from({length:longest},(_,i)=>"day-"+(i+1));
  legend("#ret-legend",[{name:"Started with an account",color:c.s1,line:1},{name:"Started as a guest",color:c.s5,line:1}]);
  lineChart($("#c-retention"),{labels:rl,h:250,every:1,pctAxis:true,yMax:1,
    xfmt:(lb,i)=>String(i+1), xcap:"days since first visit",
    fmt:v=>Math.round(v*100)+"%",
    series:[{name:"Started with an account",values:rr,color:c.s1,area:true},
            {name:"Started as a guest",values:rg,color:c.s5}]});
}

function renderGrowthCard(){
  const c=C(), weeks=growthWeeks();
  $("#growth-title").textContent="Weekly user flow \u2014 "+audienceLabel();
  if(!weeks.length){
    const note="The selected range holds no complete week.";
    emptyNote("#c-growth",note); emptyNote("#t-growth",note);
    $("#growth-legend").innerHTML="";
    return;
  }
  const col=k=>weeks.map(w=>w[k]);
  // Retained is the neutral base: s1 (brand brown) reads the same as the
  // churned red next to it in the dark theme.
  const up=[{name:"Retained",values:col("retained"),color:c.draw},
            {name:"Resurrected",values:col("back"),color:c.s3},
            {name:"New",values:col("fresh"),color:c.s2}];
  const down=[{name:"Churned",values:col("churned"),color:c.loss}];
  legend("#growth-legend",[...up,...down].map(s=>({name:s.name,color:s.color})));
  flowChart($("#c-growth"),{labels:weeks.map(w=>w.end),h:300,up,down,
    title:d=>"Week to "+long(d),
    extra:i=>{ const w=weeks[i]; return [{k:"Active that week",v:num(w.fresh+w.retained+w.back)},
      {k:"Net change",v:signed(w.fresh+w.back-w.churned)}]; }});
  table("#t-growth",["Week to","Active","New","Retained","Resurrected","Churned","Net"],
    weeks.map(w=>[long(w.end),w.fresh+w.retained+w.back,w.fresh,w.retained,w.back,w.churned,
      signed(w.fresh+w.back-w.churned)]).reverse());
}

// Releases that could move the trends, drawn as dashed lines. Add one line per
// release that changes what users can do; both trend cards read this list.
const RELEASES=[
  ["2026-09-18","Train open to guests"],
  ["2026-10-04","weekly leaderboards"],
  ["2026-11-19","Blunder Check"],
  ["2026-12-17","Threat Check"],
  ["2026-12-21","guests start on Train"],
  ["2026-12-29","Sparring"],
];
// Fixed axis tops whose quarters are round percentages.
const TREND_AXIS_TOPS=[.2,.4,.6,.8,1];
const DAY_MS=86400000;
const daysBetween=(from,to)=>Math.round((Date.parse(to)-Date.parse(from))/DAY_MS);
const addDays=(day,n)=>new Date(Date.parse(day)+n*DAY_MS).toISOString().slice(0,10);

/* One trend card. `points` are [{start, end, total, hits, low, high}], evenly
   spaced and oldest first, each covering the days start..end. A point with
   fewer than MIN_COHORT_USERS users is left out, and so are those before the
   first point that has enough. */
function trendCard({chart,numbers,releases,points,color,name,totalName,hitsName,emptyText}){
  const enough=p=>p.total>=MIN_COHORT_USERS;
  const from=points.findIndex(enough), shown=from<0?[]:points.slice(from);
  if(!shown.length){
    emptyNote(chart,emptyText); emptyNote(numbers,emptyText);
    $(releases).textContent="";
    return;
  }
  const first=shown[0], width=daysBetween(first.start,first.end)+1;
  // A point stands for its whole period, so it sits at the period's middle.
  const visible=RELEASES.map(([day,label])=>({day,label,at:(daysBetween(first.start,day)+.5)/width-.5}))
    .filter(r=>r.at>=0&&daysBetween(first.start,r.day)<width*shown.length);
  const fmt=v=>Math.round(v*100)+"%";
  const range=p=>enough(p)?fmt(p.low)+"\u2013"+fmt(p.high):DASH;
  const period=p=>short(p.start)+" \u2013 "+long(p.end);
  const top=Math.max(...shown.filter(enough).map(p=>p.high));
  lineChart($(chart),{labels:shown.map(p=>p.start),h:260,every:1,pctAxis:true,fmt,
    yMax:TREND_AXIS_TOPS.find(t=>t>=top)||1,
    marks:visible.map(r=>Math.min(r.at,shown.length-1)),
    series:[{name,color,values:shown.map(p=>enough(p)?p.hits/p.total:null),
      band:shown.map(p=>[p.low,p.high])}],
    title:(_,i)=>period(shown[i]),
    extra:i=>[{k:"Likely range",v:range(shown[i])},{k:totalName,v:num(shown[i].total)},
      ...visible.filter(r=>r.day>=shown[i].start&&r.day<=shown[i].end).map(r=>({k:short(r.day),v:r.label}))]});
  $(releases).textContent=visible.length
    ?"Dashed lines: "+visible.map(r=>short(r.day)+" "+r.label).join(" \u00b7 "):"";
  table(numbers,["Period",totalName,hitsName,"Share","Likely range"],
    shown.map(p=>[period(p),num(p.total),num(p.hits),pctText(p.hits,p.total),range(p)]).reverse());
}
// Mirror GUEST_GROUP_DAYS and DAYS_PER_WEEK in the backend.
const GUEST_GROUP_DAYS=14, WEEK_DAYS=7;
function renderGuestRegistrationCard(){
  trendCard({chart:"#c-guestreg",numbers:"#t-guestreg",releases:"#guestreg-releases",color:C().s5,name:"Registered within a day",
    points:GUESTREG.filter(r=>r[1]===GUEST_SOURCE).map(([start,,total,hits,low,high])=>
      ({start,end:addDays(start,GUEST_GROUP_DAYS-1),total,hits,low,high})),
    totalName:"New guests",hitsName:"Registered",
    emptyText:`No two-week group has ${MIN_COHORT_USERS} guests from this source yet.`});
}
function renderReturningCard(){
  trendCard({chart:"#c-returning",numbers:"#t-returning",releases:"#returning-releases",color:C().s1,name:"Came back",
    points:RETURNING.map(([end,total,hits,low,high])=>
      ({start:addDays(end,1-WEEK_DAYS),end,total,hits,low,high})),
    totalName:"Active the week before",hitsName:"Came back",
    emptyText:`No week has ${MIN_COHORT_USERS} established users yet.`});
}

function renderCohortRetentionCard(){
  const c=C(), curves=cohortCurves();
  $("#cohort-title").textContent="Retention by entry month \u2014 "+originLabel();
  if(!curves.length){
    const note=`No entry month in the selected range has ${MIN_COHORT_USERS} users with a full week behind them yet.`;
    emptyNote("#c-cohort",note); emptyNote("#t-cohort",note);
    $("#cohort-legend").innerHTML="";
    return;
  }
  const palette=[c.s1,c.s2,c.s3,c.s4,c.s5];
  const longest=Math.max(...curves.map(k=>k.values.length));
  const series=curves.map((k,i)=>({name:monthLabel(k.cohort),values:k.values,color:palette[i]}));
  legend("#cohort-legend",series.map((s,i)=>({name:`${s.name} \u00b7 ${num(curves[i].users)} users`,color:s.color,line:1})));
  const fmt=v=>Math.round(v*100)+"%";
  lineChart($("#c-cohort"),{labels:Array.from({length:longest},(_,i)=>"week-"+(i+1)),h:260,every:1,
    pctAxis:true,yMax:Math.min(1,niceMax(Math.max(...curves.flatMap(k=>k.values)))),
    xfmt:(lb,i)=>String(i+1),xcap:"weeks since first visit",fmt,series});
  table("#t-cohort",["Entry month","Users",...Array.from({length:longest},(_,i)=>"Wk "+(i+1))],
    curves.map(k=>[monthLabel(k.cohort),num(k.users),
      ...Array.from({length:longest},(_,i)=>i<k.values.length?fmt(k.values[i]):DASH)]).reverse());
}

/* `TENURE` rows are positional: [day, under 7 days, 7-29 days, 30+ days]. The
   bucket bounds live in activity_queries.py (TENURE_NEW_DAYS,
   TENURE_ESTABLISHED_DAYS); the labels here and in ActivityPage.tsx name them. */
function renderTrainTenureCard(){
  const c=C();
  if(!TENURE.length){
    const note="No completed Train sessions in the selected range.";
    emptyNote("#c-train-tenure",note); emptyNote("#t-train-tenure",note);
    $("#train-tenure-legend").innerHTML="";
    return;
  }
  const t=expand(TENURE,3), [fresh,settling,established]=t.cols;
  const series=[{name:"30+ days",values:established,color:c.s1},
                {name:"7\u201329 days",values:settling,color:c.s2},
                {name:"Under 7 days",values:fresh,color:c.s3}];
  legend("#train-tenure-legend",series.map(s=>({name:s.name,color:s.color})));
  barChart($("#c-train-tenure"),{labels:t.labels,h:240,every:5,series});
  table("#t-train-tenure",["Date","Completed","30+ days","7\u201329 days","Under 7 days"],
    TENURE.map(r=>[long(r[0]),r[1]+r[2]+r[3],r[3],r[2],r[1]]).reverse());
}

function renderFunnelCard(){
  const c=C();
  funnel($("#c-funnel-reg"),{color:c.s1,unit:"of registered accounts",
    rows:FUNNEL.map((f,i)=>({label:i?f[0]:"Account created",value:f[1]}))});
  funnel($("#c-funnel-guest"),{color:c.s5,unit:"of guest sessions",
    rows:FUNNEL.map((f,i)=>({label:i?f[0]:"Guest session started",value:f[2]}))});
  table("#t-funnel",["Stage","Registered","% of registered","Guests","% of guests"],
    FUNNEL.map(f=>[f[0],f[1],pctText(f[1],FUNNEL[0][1]),f[2],pctText(f[2],FUNNEL[0][2])]));
}

function renderConversionCard(){
  $("#conv-big").textContent=CONV.sessions?(100*CONV.converted/CONV.sessions).toFixed(1)+"%":DASH;
  if(!CONV.sessions){
    $("#conv-exp").textContent="There were no guest sessions in the selected range.";
  } else if(!CONV.avg_days_guest){
    $("#conv-exp").innerHTML=`<b>${CONV.converted}</b> of <b>${CONV.sessions}</b> guest sessions have since become
      registered accounts.`;
  } else {
    // Bug fix: read the payload's snake_case keys. This block used camelCase
    // (avgDaysConv/avgDaysGuest), which fetch_conversion never emits, so the line
    // rendered "NaN x" and "undefined active days against undefined". The payload
    // type is Record<string, number|string>, too loose for TS to catch it.
    $("#conv-exp").innerHTML=`<b>${CONV.converted}</b> of <b>${CONV.sessions}</b> guest sessions have since become
      registered accounts. Converters stay active <b>${(CONV.avg_days_converted/CONV.avg_days_guest).toFixed(1)}&times;</b> longer
      than guests who never sign up &mdash; ${CONV.avg_days_converted} active days against ${CONV.avg_days_guest}.`;
  }
}

function renderBotCard(){
  const c=C();
  if(!BOT.length){
    emptyNote("#c-bot","No bot games in the selected range.");
    emptyNote("#t-bot","No bot games in the selected range.");
    $("#bot-legend").innerHTML="";
  } else {
    const bt=expand(BOT,6), [bg,bu,be,bw,bd,bs]=bt.cols;
    const bl=bg.map((g,i)=>g-bs[i]-bw[i]-bd[i]);
    legend("#bot-legend",[{name:"Human win",color:c.win},{name:"Draw",color:c.draw},{name:"Bot win",color:c.loss},{name:"Sparring",color:c.s3}]);
    barChart($("#c-bot"),{labels:bt.labels,h:250,every:7,series:[
      {name:"Human win",values:bw,color:c.win},{name:"Draw",values:bd,color:c.draw},{name:"Bot win",values:bl,color:c.loss},
      {name:"Sparring",values:bs,color:c.s3}],
      extra:i=>[{k:"Players",v:bu[i]},{k:"Avg bot rating",v:be[i]||"—"}]});
    table("#t-bot",["Date","Games","Regular","Sparring","Players","Avg bot rating","Human score"],
      BOT.map(([day,games,players,elo,wins,draws,sparring])=>[long(day),games,games-sparring,sparring,players,
        elo??DASH,pctText(wins+draws/2,games-sparring)]).reverse());
  }

  if(!PERSONA.length){
    emptyNote("#c-persona","No bot games in the selected range.");
  } else {
    hbar($("#c-persona"),{rows:PERSONA.map((p,i)=>({label:p[0],value:p[1],color:[c.s1,c.s2,c.s3,c.s4,c.s5][i],
      sub:`${pctText(p[3]+p[4]/2,p[1])} human score`}))});
  }

  if(!ELO.length){
    emptyNote("#c-elo","No bot games in the selected range.");
  } else {
    hbar($("#c-elo"),{fmt:v=>Math.round(v*100)+"%",rows:ELO.map(e=>({label:e[0]+" bot",
      value:ratio(e[2]+e[3]/2,e[1]),color:c.s3,sub:`${e[1]} games`}))});
  }
}

/* Shared by all three Train modes. `rows` are positional:
   [day, sessions, users, completed, abandoned, open, served]. */
function renderSessionOutcomeCard(rows,{chart,table:tbl,legend:lg,servedLabel,empty}){
  const c=C();
  if(!rows.length){
    emptyNote(chart,empty);
    emptyNote(tbl,empty);
    $(lg).innerHTML="";
    return;
  }
  const r=expand(rows,6), [,,rc,ra,ro,rs]=r.cols;
  legend(lg,[{name:"Completed",color:c.win},{name:"Open",color:c.draw},{name:"Abandoned",color:c.loss}]);
  barChart($(chart),{labels:r.labels,h:240,every:5,series:[
    {name:"Completed",values:rc,color:c.win},{name:"Open",values:ro,color:c.draw},
    {name:"Abandoned",values:ra,color:c.loss}],
    extra:i=>[{k:servedLabel,v:rs[i]}]});
  table(tbl,["Date","Sessions","Users","Completed","Abandoned","Open",servedLabel],
    rows.map(x=>[long(x[0]),x[1],x[2],x[3],x[4],x[5],x[6]]).reverse());
}

function renderTrainCard(){
  renderSessionOutcomeCard(TRAIN,{chart:"#c-train",table:"#t-train",legend:"#tr-legend",
    servedLabel:"Puzzles served",empty:"No started puzzle sessions in the selected range."});
}

function renderBlunderCheckSessionsCard(){
  renderSessionOutcomeCard(BCSESS,{chart:"#c-bc-sessions",table:"#t-bc-sessions",
    legend:"#bc-sessions-legend",servedLabel:"Sequences composed",
    empty:"No Blunder Check sessions in the selected range."});
}

function renderThreatCheckSessionsCard(){
  renderSessionOutcomeCard(TCSESS,{chart:"#c-tc-sessions",table:"#t-tc-sessions",
    legend:"#tc-sessions-legend",servedLabel:"Sequences composed",
    empty:"No Threat Check sessions in the selected range."});
}

// First-session 0-solve share and second-session return
// share, cohorted by first-session date inside the selected window, plus a
// live all-time control line. Point-in-time ratios, not a time series, so
// this is text/big-number only -- no chart primitive, no new layout-harness
// fixture.
function renderTrainFunnelCard(){
  const f=TRAINFUN||{};
  const starters=f.starters||0, zero=f.zero_solve_users||0;
  const finishers=f.finishers||0, returners=f.returners||0;
  const atStarters=f.all_time_starters||0, atZero=f.all_time_zero_solve_users||0;
  const atFinishers=f.all_time_finishers||0, atReturners=f.all_time_returners||0;
  const since=f.entered_since;

  // The denominator is users who pressed Start/Resume, not users who opened
  // /train: the page composes a session on mount, so a row alone meant
  // nothing. Start presses are only recorded from `entered_since` on.
  $("#trf-zero-big").textContent=pctText(zero,starters);
  $("#trf-zero-exp").innerHTML=!since
    ? "Start presses are not recorded yet."
    : starters
      ? `<b>${zero}</b> of <b>${starters}</b> users who started their first Train session solved
        zero puzzles in it. Counted since ${long(since)}.`
      : `No first Train sessions started in the selected range (counted since ${long(since)}).`;

  $("#trf-return-big").textContent=pctText(returners,finishers);
  $("#trf-return-exp").innerHTML=finishers
    ? `<b>${returners}</b> of <b>${finishers}</b> users who completed a first session came back and
      completed a second.`
    : "No completed first sessions in the selected range.";

  $("#trf-alltime").textContent=`All-time control: ${pctText(atZero,atStarters)} zero-solve `+
    `(${atZero} of ${atStarters}), ${pctText(atReturners,atFinishers)} return rate `+
    `(${atReturners} of ${atFinishers}).`;
}

function renderSolvesCard(){
  const c=C();
  if(!SOLVES.length){
    emptyNote("#c-solves","No puzzles solved in the selected range.");
    emptyNote("#c-acc","No puzzles solved in the selected range.");
    $("#acc-legend").innerHTML="";
    return;
  }
  const sv=expand(SOLVES,4), labels=sv.labels;
  const [solvesCount,usersCount,rightMove,rightVerdict]=sv.cols;

  barChart($("#c-solves"),{labels,h:220,every:5,
    series:[{name:"Puzzles solved",values:solvesCount,color:c.s2}],
    extra:i=>[{k:"Users",v:usersCount[i]}]});
  legend("#acc-legend",[{name:"Right move",color:c.s3,line:1},{name:"Right verdict",color:c.s4,line:1}]);
  lineChart($("#c-acc"),{labels,h:220,every:5,pctAxis:true,yMax:1,
    fmt:v=>Math.round(v*100)+"%",series:[
      {name:"Right move",values:dailyRate(rightMove,solvesCount),color:c.s3},
      {name:"Right verdict",values:dailyRate(rightVerdict,solvesCount),color:c.s4}]});
}

// Below this many solved puzzles a row's shares are too noisy to compare, so
// the row is drawn faded and says so.
const PZ_DIFF_MIN_SOLVES=20;
// One row per DrillSource value (0 SR item, 1 red herring, 3 similar player's
// blunder, 2 retired sharp filler), in display order. Source is the only split:
// it already fixes game ownership (own game, another player's game, a similarly
// rated player's game, a retired lichess puzzle), so there is no 2x2. The
// retired filler row shows older solves only and is never merged into row 3.
const PZ_DIFF_ROWS=[
  {source:0,label:"Own flaw · own"},{source:1,label:"Herring · foreign"},
  {source:3,label:"Similar player's blunder"},
  {source:2,label:"Sharp filler (retired)"}];

function puzzleDifficultyRow(def,c){
  const r=PZDIFF.find(x=>x[0]===def.source);
  const [n,good,inaccuracy,verdict]=r?r.slice(1):[0,0,0,0];
  const wrong=n-good-inaccuracy, small=n>0&&n<PZ_DIFF_MIN_SOLVES;
  return {label:def.label,dim:small,
    value:n?`${pctText(good,n)} good`:DASH,
    // The verdict share and per-grade counts live in the table below: a longer
    // sub-line overruns the chart at phone widths.
    sub:n?`${num(n)} puzzles${small?" · small sample":""}`:"No puzzles solved yet.",
    segments:[{value:good,color:c.win},{value:inaccuracy,color:c.draw},{value:wrong,color:c.loss}],
    cells:[def.label,n,good,inaccuracy,wrong,n?pctText(good,n):DASH,n?pctText(verdict,n):DASH]};
}

function renderPuzzleDifficultyCard(){
  const c=C();
  if(!PZDIFF.length){
    const noData="No puzzles solved in the selected range.";
    emptyNote("#c-pz-difficulty",noData); emptyNote("#t-pz-difficulty",noData);
    $("#pz-difficulty-legend").innerHTML="";
    return;
  }
  const rows=PZ_DIFF_ROWS.map(d=>puzzleDifficultyRow(d,c));
  legend("#pz-difficulty-legend",[{name:"Good move",color:c.win},{name:"Inaccuracy",color:c.draw},
    {name:"Wrong move",color:c.loss}]);
  stackRows($("#c-pz-difficulty"),{rows});
  table("#t-pz-difficulty",["Puzzles","Solved","Good","Inaccuracy","Wrong","Good move","Right verdict"],
    rows.map(r=>r.cells));
}

/* Shared by Blunder Check and Threat Check: sequences judged, score % and the
   outcome mix per day. `rows` are positional: [day, windows, users, scored,
   possible, ...one count per outcome]; `mix` names the outcome columns in that
   order, `stack` is their order in the chart and the legend. */
function renderCheckWindowCards(rows,{windows,score,outcomes,legend:lg,empty:noData,mix,stack}){
  const c=C();
  const empty=()=>{
    [windows,score,outcomes].forEach(h=>emptyNote(h,noData));
    $(lg).innerHTML="";
  };
  if(!rows.length){ empty(); return; }
  const {labels,cols}=expand(rows,4+mix.length);
  if(!labels.length){ empty(); return; }
  const [nWin,nUsers,scored,possible,...counts]=cols;

  barChart($(windows),{labels,h:220,every:5,
    series:[{name:"Sequences judged",values:nWin,color:c.s2}],
    extra:i=>[{k:"Users",v:nUsers[i]}]});
  lineChart($(score),{labels,h:220,every:5,pctAxis:true,yMax:1,
    fmt:v=>Math.round(v*100)+"%",
    series:[{name:"Score %",values:dailyRate(scored,possible),color:c.s3}]});
  const series=stack.map(name=>{
    const at=mix.findIndex(m=>m.name===name);
    return {name,color:c[mix[at].color],values:counts[at]};
  });
  legend(lg,series);
  barChart($(outcomes),{labels,h:240,every:5,series});
}

function renderBlunderCheckWindowCards(){
  renderCheckWindowCards(BCWIN,{windows:"#c-bc-windows",score:"#c-bc-score",
    outcomes:"#c-bc-outcomes",legend:"#bc-outcome-legend",
    empty:"No Blunder Check sequences judged in the selected range.",
    mix:[{name:"Cleared",color:"s2"},{name:"Caught",color:"win"},{name:"Missed",color:"loss"},
      {name:"False alarm",color:"s4"}],
    stack:["Caught","Cleared","False alarm","Missed"]});
}

function renderThreatCheckWindowCards(){
  renderCheckWindowCards(TCWIN,{windows:"#c-tc-windows",score:"#c-tc-score",
    outcomes:"#c-tc-outcomes",legend:"#tc-outcome-legend",
    empty:"No Threat Check sequences judged in the selected range.",
    mix:[{name:"Cleared",color:"win"},{name:"Missed",color:"loss"},{name:"Wrong arrow",color:"s5"},
      {name:"False alarm",color:"s4"},{name:"Timeout",color:"draw"}],
    stack:["Cleared","Timeout","False alarm","Wrong arrow","Missed"]});
}

// Below this many judged windows a row's shares are too noisy to compare, so
// the row is drawn faded and says so.
const BC_DIFF_MIN_WINDOWS=20;
// The 2x2 of window type and game ownership, in display order. Success is
// Cleared for a red herring and Caught for a blunder window; it is always
// the first segment so the four success shares start at one left edge.
const BC_DIFF_ROWS=[
  {herring:1,own:1,label:"Herring · own"},{herring:1,own:0,label:"Herring · foreign"},
  {herring:0,own:1,label:"Blunder · own"},{herring:0,own:0,label:"Blunder · foreign"}];

function bcDifficultyRow(def,c){
  const r=BCDIFF.find(x=>x[0]===def.herring&&x[1]===def.own);
  const [n,cleared,caught,missed,falseAlarm]=r?r.slice(2):[0,0,0,0,0];
  const ok=def.herring?cleared:caught, okName=def.herring?"cleared":"caught";
  const small=n>0&&n<BC_DIFF_MIN_WINDOWS;
  return {label:def.label,dim:small,
    value:n?`${pctText(ok,n)} ${okName}`:DASH,
    // Per-outcome counts live in the table below: a sub-line listing them
    // overran the chart at phone widths (caught by the layout harness).
    sub:n?`${num(n)} sequences${small?" · small sample":""}`:"No sequences judged yet.",
    segments:[{value:ok,color:def.herring?c.s2:c.win},{value:missed,color:c.loss},
      {value:falseAlarm,color:c.s4}],
    cells:[def.label,n,cleared,caught,missed,falseAlarm,n?pctText(ok,n):DASH]};
}

function renderBlunderCheckDifficultyCard(){
  const c=C();
  if(!BCDIFF.length){
    const noData="No Blunder Check sequences judged in the selected range.";
    emptyNote("#c-bc-difficulty",noData); emptyNote("#t-bc-difficulty",noData);
    $("#bc-difficulty-legend").innerHTML="";
    return;
  }
  const rows=BC_DIFF_ROWS.map(d=>bcDifficultyRow(d,c));
  legend("#bc-difficulty-legend",[{name:"Cleared",color:c.s2},{name:"Caught",color:c.win},
    {name:"Missed",color:c.loss},{name:"False alarm",color:c.s4}]);
  stackRows($("#c-bc-difficulty"),{rows});
  table("#t-bc-difficulty",["Sequences","Judged","Cleared","Caught","Missed","False alarm","Success"],
    rows.map(r=>r.cells));
}

// Below this many answered questions a row's shares are too noisy to compare,
// so the row is drawn faded and says so.
const TC_DIFF_MIN_QUESTIONS=20;
// Question verdict (QuestionVerdict: 2 threat, 0 none, 1 unclear) by game
// ownership, in display order. Correct is always the first segment.
const TC_DIFF_ROWS=[
  {verdict:2,own:1,label:"Threat · own"},{verdict:2,own:0,label:"Threat · foreign"},
  {verdict:0,own:1,label:"No threat · own"},{verdict:0,own:0,label:"No threat · foreign"},
  {verdict:1,own:1,label:"Unclear · own"},{verdict:1,own:0,label:"Unclear · foreign"}];

function tcDifficultyRow(def,c){
  const r=TCDIFF.find(x=>x[0]===def.verdict&&x[1]===def.own);
  const [n,correct,smaller,missed,wrongArrow,falseAlarm,timeout]=r?r.slice(2):[0,0,0,0,0,0,0];
  const small=n>0&&n<TC_DIFF_MIN_QUESTIONS;
  return {label:def.label,dim:small,
    value:n?`${pctText(correct,n)} correct`:DASH,
    sub:n?`${num(n)} questions${small?" · small sample":""}`:"No questions answered yet.",
    segments:[{value:correct,color:c.win},{value:smaller,color:c.s2},{value:timeout,color:c.draw},
      {value:falseAlarm,color:c.s4},{value:wrongArrow,color:c.s5},{value:missed,color:c.loss}],
    cells:[def.label,n,correct,smaller,missed,wrongArrow,falseAlarm,timeout,n?pctText(correct,n):DASH]};
}

function renderThreatCheckDifficultyCard(){
  const c=C();
  if(!TCDIFF.length){
    const noData="No Threat Check questions answered in the selected range.";
    emptyNote("#c-tc-difficulty",noData); emptyNote("#t-tc-difficulty",noData);
    $("#tc-difficulty-legend").innerHTML="";
    return;
  }
  const rows=TC_DIFF_ROWS.map(d=>tcDifficultyRow(d,c));
  legend("#tc-difficulty-legend",[{name:"Correct",color:c.win},{name:"Smaller threat",color:c.s2},
    {name:"Timeout",color:c.draw},{name:"False alarm",color:c.s4},{name:"Wrong arrow",color:c.s5},
    {name:"Missed",color:c.loss}]);
  stackRows($("#c-tc-difficulty"),{rows});
  table("#t-tc-difficulty",["Questions","Answered","Correct","Smaller threat","Missed","Wrong arrow",
    "False alarm","Timeout","Success"],rows.map(r=>r.cells));
}

/* ---- Sparring: is it played, and is its tuning right? ---- */

function renderSparringSessionsCard(){
  const c=C();
  if(!SPSESS.length){
    const note="No Sparring games in the selected range.";
    emptyNote("#c-sp-sessions",note); emptyNote("#t-sp-sessions",note);
    $("#sp-sessions-legend").innerHTML="";
    return;
  }
  const s=expand(SPSESS,7), [,users,done,left,open,wins,draws]=s.cols;
  // A completed game always has an outcome, so what is neither won nor drawn is lost.
  const losses=done.map((n,i)=>n-wins[i]-draws[i]);
  // Win, draw and loss as in the Bot games chart; the unfinished games get colors of their own.
  legend("#sp-sessions-legend",[{name:"Human win",color:c.win},{name:"Draw",color:c.draw},{name:"Bot win",color:c.loss},
    {name:"Open",color:c.s3},{name:"Abandoned",color:c.s4}]);
  barChart($("#c-sp-sessions"),{labels:s.labels,h:240,every:5,series:[
    {name:"Human win",values:wins,color:c.win},{name:"Draw",values:draws,color:c.draw},
    {name:"Bot win",values:losses,color:c.loss},
    {name:"Open",values:open,color:c.s3},{name:"Abandoned",values:left,color:c.s4}],
    extra:i=>[{k:"Completed",v:done[i]},{k:"Users",v:users[i]},{k:"Human score",v:pctText(wins[i]+draws[i]/2,done[i])}]});
  table("#t-sp-sessions",["Date","Games","Users","Completed","Human win","Draw","Bot win","Open","Abandoned","Human score"],
    SPSESS.map(([day,games,nUsers,nDone,nLeft,nOpen,w,d])=>
      [long(day),games,nUsers,nDone,w,d,nDone-w-d,nOpen,nLeft,pctText(w+d/2,nDone)]).reverse());
}

function renderSparringReturnCard(){
  const {players=0,completed_first=0,eligible=0,returned=0}=SPRET;
  $("#sp-first-big").textContent=pctText(completed_first,players);
  $("#sp-first-exp").innerHTML=players
    ? `<b>${completed_first}</b> of <b>${players}</b> players completed the first game they started.`
    : "Nobody started a first Sparring game in the selected range.";
  $("#sp-return-big").textContent=pctText(returned,eligible);
  $("#sp-return-exp").innerHTML=eligible
    ? `<b>${returned}</b> of <b>${eligible}</b> players started another game on a later day.`
    : "No player's first day is over yet.";
}

// The question types (QuestionType in activity_sparring.py) behind each line of the score chart.
const SP_THREAT_TYPES=["threat","no_threat","unclear"];
const SP_CRITICAL_TYPES=["one_critical","several_good","critical_move"];
/* Totals of the rows that `match` picks: {n, full, part, scored, possible}. */
function sparringSum(match){
  const t={n:0,full:0,part:0,scored:0,possible:0};
  SPCHECKS.forEach(([day,type,n,full,part,scored,possible])=>{
    if(!match(day,type)) return;
    t.n+=n; t.full+=full; t.part+=part; t.scored+=scored; t.possible+=possible;
  });
  return t;
}

function renderSparringScoreCard(){
  const c=C();
  const days=[...new Set(SPCHECKS.map(r=>r[0]))].filter(d=>DAYS.includes(d));
  if(!days.length){
    const note="No Sparring answers in the selected range.";
    emptyNote("#c-sp-score",note); emptyNote("#t-sp-score",note);
    $("#sp-score-legend").innerHTML="";
    return;
  }
  // The blunder check has no points of its own (a blunder takes the turn's points back), so its line
  // is the share of moves that were no blunder. Its points still count in the total.
  const rows=days.map(day=>{
    const of=types=>sparringSum((d,t)=>d===day&&types.includes(t));
    const all=sparringSum(d=>d===day), threat=of(SP_THREAT_TYPES), critical=of(SP_CRITICAL_TYPES), move=of(["move"]);
    return [day,all.scored,all.possible,threat.scored,threat.possible,critical.scored,critical.possible,move.full,move.n];
  });
  const {labels,cols}=expand(rows,8);
  const series=[["Score %",c.s1],["Threats",c.s2],["Critical moves",c.s3],["No blunder",c.s4]]
    .map(([name,color],i)=>({name,color,values:dailyRate(cols[2*i],cols[2*i+1])}));
  legend("#sp-score-legend",series.map(s=>({name:s.name,color:s.color,line:1})));
  lineChart($("#c-sp-score"),{labels,h:260,every:5,pctAxis:true,yMax:1,fmt:v=>Math.round(v*100)+"%",series,
    extra:i=>[{k:"Points possible",v:num(cols[1][i])},{k:"Moves judged",v:num(cols[7][i])}]});
  table("#t-sp-score",["Date","Points","Score %","Threats","Critical moves","Moves","No blunder"],
    rows.map(([day,s,p,ts,tp,cs,cp,ok,n])=>[long(day),`${s} of ${p}`,pctText(s,p),pctText(ts,tp),
      pctText(cs,cp),n,pctText(ok,n)]).reverse());
}

// Below this many answers a row's shares are too noisy to compare, so the row is drawn faded.
const SP_MIN_ANSWERS=20;
const SP_TYPE_ROWS=[
  {type:"threat",label:"Threat to find"},{type:"no_threat",label:"No threat"},{type:"unclear",label:"Unclear"},
  {type:"one_critical",label:"Guess: one critical"},{type:"several_good",label:"Guess: several good"},
  {type:"critical_move",label:"Critical move played"},{type:"move",label:"Any move: no blunder"}];

function sparringTypeRow(def,c){
  const t=sparringSum((_,type)=>type===def.type), none=t.n-t.full-t.part;
  const small=t.n>0&&t.n<SP_MIN_ANSWERS;
  const score=def.type==="move"?pctText(t.full,t.n):pctText(t.scored,t.possible);
  return {label:def.label,dim:small,value:score,
    sub:t.n?`${num(t.n)} ${def.type==="move"||def.type==="critical_move"?"moves":"answers"}${small?" \u00b7 small sample":""}`:"None yet.",
    segments:[{value:t.full,color:c.win},{value:t.part,color:c.draw},{value:none,color:c.loss}],
    cells:[def.label,t.n,t.full,t.part,none,score]};
}

function renderSparringTypesCard(){
  const c=C();
  if(!SPCHECKS.length){
    const note="No Sparring answers in the selected range.";
    emptyNote("#c-sp-types",note); emptyNote("#t-sp-types",note);
    $("#sp-types-legend").innerHTML="";
    return;
  }
  const rows=SP_TYPE_ROWS.map(d=>sparringTypeRow(d,c));
  legend("#sp-types-legend",[{name:"Full points",color:c.win},{name:"Some points",color:c.draw},{name:"None",color:c.loss}]);
  stackRows($("#c-sp-types"),{rows});
  table("#t-sp-types",["Question","Answers","Full","Some","None","Score %"],rows.map(r=>r.cells));
}

function renderSparringBeltsCard(){
  const total=SPSCORES.reduce((sum,r)=>sum+r[2],0);
  if(!total){
    emptyNote("#c-sp-belts","No completed full-length games with all three checks in the selected range.");
    $("#sp-belts-legend").innerHTML="";
    return;
  }
  const c=C();
  legend("#sp-belts-legend",[{name:"Human win",color:c.win},{name:"Draw",color:c.draw},{name:"Bot win",color:c.loss}]);
  // `draws=0`: a server started before the draws column keeps serving without it.
  hbar($("#c-sp-belts"),{rows:SPSCORES.map(([belt,from,games,wins,draws=0])=>{
    const losses=games-wins-draws;
    return {label:from?`${belt[0].toUpperCase()}${belt.slice(1)} ${from}%`:`Under ${SPSCORES[1][1]}%`,
      value:games,color:c.draw,
      segments:[{value:wins,color:c.win},{value:draws,color:c.draw},{value:losses,color:c.loss}],
      sub:games?`${pctText(games,total)} of games \u00b7 ${wins} won, ${draws} drawn, ${losses} lost`:"No games"};
  })});
}

const SP_SWITCH_LABELS={check_threat:"Threats",check_critical:"Critical",check_blunder:"Blunders",live_feedback:"Live feedback"};
function renderSparringSwitchesCard(){
  const c=C();
  if(!SPSWITCH.some(r=>r[1])){
    emptyNote("#c-sp-switches","No Sparring games in the selected range.");
    return;
  }
  stackRows($("#c-sp-switches"),{rows:SPSWITCH.map(([key,games,off,users])=>({
    label:SP_SWITCH_LABELS[key],value:`${pctText(off,games)} off`,
    sub:`${num(off)} ${off===1?"game":"games"} \u00b7 ${num(users)} ${users===1?"player":"players"}`,
    segments:[{value:off,color:c.s5},{value:games-off,color:"transparent"}]}))});
}

function renderImportsCard(){
  if(!IMPORTS.length){
    emptyNote("#c-imports","No imports in the selected range.");
    emptyNote("#c-impusers","No imports in the selected range.");
    return;
  }
  const c=C();
  const im=expand(IMPORTS,4);
  barChart($("#c-imports"),{labels:im.labels,h:220,every:10,
    series:[{name:"Games imported",values:im.cols[2],color:c.s1}],
    extra:i=>[{k:"Jobs",v:im.cols[0][i]},{k:"Failed",v:im.cols[3][i]}]});
  barChart($("#c-impusers"),{labels:im.labels,h:220,every:10,
    series:[{name:"Importing users",values:im.cols[1],color:c.s2}]});
}

function render(){
  if(!D) return;
  chrome();
  renderGuestRegistrationCard();
  renderReturningCard();
  renderActivesCard();
  renderGrowthCard();
  renderSignupsCard();
  renderRetentionCard();
  renderCohortRetentionCard();
  renderFunnelCard();
  renderConversionCard();
  renderBotCard();
  renderTrainTenureCard();
  renderTrainCard();
  renderTrainFunnelCard();
  renderSolvesCard();
  renderPuzzleDifficultyCard();
  renderBlunderCheckSessionsCard();
  renderBlunderCheckWindowCards();
  renderBlunderCheckDifficultyCard();
  renderThreatCheckSessionsCard();
  renderThreatCheckWindowCards();
  renderThreatCheckDifficultyCard();
  renderSparringSessionsCard();
  renderSparringReturnCard();
  renderSparringScoreCard();
  renderSparringTypesCard();
  renderSparringBeltsCard();
  renderSparringSwitchesCard();
  renderImportsCard();
}

/* ---------- mount ---------- */
/* render.js is the RENDER layer only. Fetching, the live-status pill and the
   error banner belong to the React host (./ActivityPage.tsx). Keeping them out
   of here is what makes "the page never polls on a timer" structural rather
   than a convention someone can undo by accident. */
function mount(colors){
  bindCharts();
  window.__fc.setPalette(colors);
  let destroyed=false;
  const draw=()=>{ if(!destroyed) render(); };

  // Width only: mobile browsers fire `resize` when the URL bar collapses on
  // scroll, and that redraw would drop a tooltip the user just tapped open.
  let rt=null, lastWidth=window.innerWidth;
  const onResize=()=>{
    if(window.innerWidth===lastWidth) return;
    lastWidth=window.innerWidth;
    clearTimeout(rt);rt=setTimeout(draw,150);
  };
  addEventListener("resize",onResize);

  return {
    update(payload){ apply(payload); draw(); },
    setAudience(audience){ AUD=audience; draw(); },
    setGuestSource(source){ GUEST_SOURCE=source; if(!destroyed&&D) renderGuestRegistrationCard(); },
    // destroy() is not optional: React 19 StrictMode mounts effects twice in
    // dev, so without it the second mount leaves the first mount's resize
    // listener re-rendering into a detached DOM.
    destroy(){
      destroyed=true;
      removeEventListener("resize",onResize);
      clearTimeout(rt);
    },
  };
}

window.__fcApp={mount};
})();
