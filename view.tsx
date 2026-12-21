import {useState} from "react"
import {Context,Data,Translate,call} from "./client"

export function theme(tr:Translate){return {
 mark:"M16 3L30 10L16 17L2 10ZM2 16L16 23L30 16M2 22L16 29L30 22",
 eyebrow:tr("DETECTION ENGINEERING","偵測工程"),title:tr("Coverage trade-offs","偵測覆蓋與取捨"),review:tr("Simulator","模擬器"),
 samples:["01 停用端點日誌","02 縮短保留期","03 降低收集比例","04 欄位缺失"]}}

const money=(n:number)=>(n/100).toLocaleString("en-HK",{minimumFractionDigits:2,maximumFractionDigits:2})
function Rules({tr,data:c,update}:Context){
 const [kind,select]=useState("sigma"),[source,edit]=useState(""),[res,show]=useState<Data>(),[err,warn]=useState("")
 const [assets,toggle]=useState<string[]>(c.assets.map((a:Data)=>a.id))
 const [busy,wait]=useState(false)
 function reset(){show(undefined);warn("")}
 async function submit(){
   reset();wait(true)
   try{show(await call("/rule-preview",{kind,case:c,text:source,assets}))}catch(e){warn(String(e))}finally{wait(false)}
 }
 return <details><summary>{tr("Import a Sigma or Sentinel rule","匯入 Sigma 或 Sentinel 規則")}</summary>
 <p>{tr("Paste a simple selection or Scheduled rule. Review its inferred path before adding. Queries are never run.","貼上簡單的 selection 或 Scheduled 規則，核實推算路徑後才加入。系統不執行查詢。")}</p>
 <div className="bar"><select disabled={busy} aria-label="Rule format" value={kind} onChange={e=>{reset();edit("");select(e.target.value)}}><option value="sigma">Sigma YAML</option><option value="sentinel">Sentinel JSON</option></select>
 {c.assets.map((a:Data)=><label key={a.id}><input type="checkbox" disabled={busy} checked={assets.includes(a.id)} onChange={e=>{reset();toggle(e.target.checked?[...assets,a.id]:assets.filter(k=>k!==a.id))}}/>{a.id}</label>)}</div>
 <textarea aria-label="Rule input" disabled={busy} value={source} rows={6} onChange={e=>{reset();edit(e.target.value)}}/>
 <button disabled={busy||!source||!assets.length} onClick={()=>void submit()}>{tr("Preview path","預覽依賴路徑")}</button>
 {err&&<p role="alert">{err}</p>}{res&&<div className="callout"><pre>{JSON.stringify(res.rule,null,2)}</pre>
 {tr("Baseline coverage","基準覆蓋")} {res.coverage} · {tr("Lost","失去")} {res.lost} <button onClick={()=>update(res.case)}>{tr("Add rule","加入規則")}</button></div>}</details>
}
export function Review(ctx:Context){
 const {tr,report:r,data:c,update}=ctx
 const a=r.baseline,b=r.scenario,d=r.alternative
 const [id,focus]=useState<string>(c.sources[0].id)
 const [days,keep]=useState(b.levels[id].days),[rate,sample]=useState(b.levels[id].sample)
 const [floor,limit]=useState(c.preserve_percent??100)
 const [loss,filter]=useState(false)
 const controls=[{v:rate,f:sample,label:tr("Collected","收集比例"),unit:"%",min:0,max:100},
 {v:floor,f:limit,label:tr("Minimum preserved","最低保留覆蓋"),unit:"%",min:0,max:100}]
 const list=(rows:Data[])=>rows.map(x=>x.rule).join(" · ")||"—"
 const labels:Data={asset:tr("Asset scope","資產範圍"),fields:tr("Missing fields","缺少欄位"),offline:tr("Disabled","已停用"),sampling:tr("Sampling","抽樣率"),retention:tr("Retention","保留期")}
 const costs=[tr("Current","原有"),tr("Proposed","建議"),tr("Lowest feasible","最低可行成本")]
 const max=Math.max(1,a.cost_cents,b.cost_cents,d.cost_cents)
 return <>
 <div className="between"><h2 className={b.passes&&a.coverage?"good":"warn"}>{!a.coverage?tr("No baseline coverage","基準未有覆蓋"):b.passes?tr("Within coverage limits","符合覆蓋要求"):tr("Coverage requirement missed","未達覆蓋要求")}</h2>
 <code>{r.search.required} / {a.coverage} {tr("required · all critical pairs protected by the search","最低要求 · 搜尋保留所有關鍵配對")}</code></div>
 <div className="metrics">{[tr("Saved per month · HKD","每月節省港元"),tr("Pairs retained","保留配對"),tr("Critical pairs lost","失去關鍵配對"),tr("Existing gaps","原有缺口")].map((k,i)=><div key={k}><b>{[money(b.savings_cents),(a.coverage-b.lost)+" / "+a.coverage,b.critical_lost,r.uncovered_before][i]}</b>{k}</div>)}</div>
 <div className="split budget">
 <section className="plot"><div className="between"><h3>{tr("Source controls","資料來源設定")}</h3>
 <select aria-label="Log source" value={id} onChange={e=>{let k=e.target.value;focus(k);keep(b.levels[k].days);sample(b.levels[k].sample)}}>{c.sources.map((s:Data)=><option key={s.id}>{s.id}</option>)}</select></div>
 <div className="tune">{controls.map((ctl,i)=><label key={ctl.label}><span>{ctl.label} <b>{ctl.v}{ctl.unit}</b></span><input type="range" aria-label={i?"Coverage floor":"Collection rate"} min={ctl.min} max={ctl.max} value={ctl.v} onChange={e=>ctl.f(+e.target.value)}/></label>)}</div>
 <div className="between"><label>{tr("Retention days","保留日數")} <input aria-label="Retention days" type="number" min="1" max="3650" value={days} onChange={e=>keep(e.target.value)}/></label>
 <button className="primary" disabled={!(Number.isInteger(+days)&&+days>=1&&+days<=3650)} onClick={()=>update({...c,preserve_percent:floor,scenario:{...c.scenario,[id]:{days:+days,sample:rate}}})}>{tr("Run scenario","執行模擬")} →</button></div>
 <p>{tr("0% disables a source. Changes apply to the simulation only.","0% 代表停用來源。變更只會套用於模擬。")}</p>
 </section>
 <section className="plot"><h3>{tr("Monthly spend · HKD","每月支出 · 港元")}</h3>
 {[a,b,d].map((p,i)=><div className="cost" key={i}><span>{costs[i]}</span>
 <svg width="100%" height="17" aria-hidden="true"><rect fill="#203346" width="100%" height="17" rx="3"/><rect fill={["#7391b0","#feb477","var(--accent)"][i]} width={100*p.cost_cents/max+"%"} height="17" rx="3"/></svg>
 <code>{money(p.cost_cents)}</code></div>)}
 <p>{r.search.feasible} / {r.search.combinations} {tr("feasible combinations","組可行組合")} · {tr("Best savings","最多可慳")} {money(d.savings_cents)}</p>
 <div className="bar"><button onClick={()=>update({...c,scenario:d.levels})}>{tr("Try lowest cost","試用最低成本方案")}</button>
 <button onClick={()=>update({...c,scenario:{}})}>{tr("Restore baseline","回復基準")}</button></div></section></div>
 <h2>{tr("Source plan","來源方案")}</h2>
 <div className="scroll"><table><thead><tr>{[tr("Source","來源"),...costs,tr("Current → proposed HKD","原有 → 建議港元")].map(v=><th key={v}>{v}</th>)}</tr></thead><tbody>
 {c.sources.map((s:Data)=><tr key={s.id}><td>{s.id}</td>{[a,b,d].map((p,i)=>{const l=p.levels[s.id];return <td key={i} className={l.sample?"":"warn"}>{l.sample?l.sample+"% · "+l.days+tr("d","日"):tr("Off","停用")}</td>})}<td>{money(a.by_source[s.id])} → {money(b.by_source[s.id])}</td></tr>)}</tbody></table></div>
 <div className="between"><h2>{tr("Asset and technique coverage","資產及技術覆蓋")}</h2><label><input type="checkbox" checked={loss} onChange={e=>filter(e.target.checked)}/>{tr("Lost pairs only","只顯示失去的配對")}</label></div>
 <div className="scroll coverage"><table><thead><tr>{[tr("Asset","資產"),tr("Technique","技術"),...costs].map(k=><th key={k}>{k}</th>)}</tr></thead><tbody>
 {r.pairs.filter((p:Data)=>!loss||p.before.length&&!p.after.length).map((p:Data,i:number)=><tr key={i}><td>{p.asset} {p.critical&&<small>{tr("CRITICAL","關鍵")}</small>}</td><td>{p.technique}</td>
 <td>{list(p.before)}</td><td className={!p.after.length?"bad":"good"}>{list(p.after)}</td><td>{list(p.alternative)}</td></tr>)}</tbody></table></div>
 <details><summary>{tr("Unavailable rule paths","失效的規則路徑")} · {b.unavailable.length}</summary>
 {b.unavailable.map((q:Data,i:number)=><div key={i} className="callout"><strong>{q.rule} · {q.asset}</strong>{q.failed.map((f:Data)=><p key={f.path}>#{f.path} {f.needs.map((n:Data)=>n.source+" / "+n.codes.map((k:string)=>labels[k]).join(", ")+" "+n.missing_fields.join(", ")).join(" · ")}</p>)}</div>)}</details>
 <Rules {...ctx}/>
 </>
}
