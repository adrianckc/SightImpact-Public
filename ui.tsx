import {useEffect,useRef,useState} from "react"
import {createRoot} from "react-dom/client"
import "./style.css"
import {Review,theme} from "./view"
import {ImportPanel,Reports} from "./tools"
import {StageTransfer} from "./StageTransfer"
import {call,download,Data,pretty,Translate} from "./client"

function Desk({config}:{config:Data}){
 const cases=config.cases,first=Object.keys(cases)[0]
 const [sample,choose]=useState(first)
 const [raw,edit]=useState(pretty(cases[first]))
 const [report,show]=useState<Data>()
 const [error,warn]=useState("")
 const [note,explain]=useState("")
 const [zone,setZone]=useState("UTC")
 const [lang,language]=useState("en")
 const [tab,open]=useState("review")
 const [busy,wait]=useState(false)
 const seq=useRef(0)
 const tr:Translate=(en,hk)=>lang==="en"?en:hk
 function reset(s:string,name=""){
    ++seq.current;choose(name);edit(s);show(undefined);warn("");explain("");wait(false)
 }
 async function submit(s:string,ai=false){
    const n=++seq.current
    wait(true);warn("");explain("")
    try{
      const out=await call(ai?"/explain":"/analyze",s)
      if(n===seq.current){
        if(ai)explain(out.note)
        else {show(out);open("review")}
      }
    }catch(e){if(n===seq.current){warn(String(e));if(!ai)open("edit")}}
    finally{if(n===seq.current)wait(false)}
 }
 useEffect(()=>{void submit(raw)},[])
 useEffect(()=>{document.documentElement.lang=lang},[lang])
 function load(s:string,name=""){reset(s,name);void submit(s)}
 function update(data:Data){load(pretty(data))}
 function time(s:string){
  if(!s||isNaN(Date.parse(s)))return "—"
  return new Intl.DateTimeFormat(lang==="en"?"en-GB":"zh-HK",{timeZone:zone==="HKT"?"Asia/Hong_Kong":"UTC",day:"2-digit",month:"short",hour:"2-digit",minute:"2-digit",second:"2-digit",hourCycle:"h23"}).format(new Date(s))
 }
 const data=report?JSON.parse(raw):undefined
 const labels=theme(tr)
 const ctx={config,data,report:report!,tr,time,zone,lang,update,sample,open}
 return <main>
  <header className="mast">
    <div className="brand"><svg width="31" height="31" viewBox="0 0 32 32" aria-hidden="true"><path d={labels.mark} stroke="currentColor" strokeWidth="2.4" fill="none" strokeLinecap="round" strokeLinejoin="round"/></svg>{config.name}</div>
    <span className="edition">v{config.release}</span>
    <div className="spacer"/>
    <span className="model">AI {config.ai?tr("ON REQUEST","按需啟用"):tr("OFF","已關閉")}</span>
    <select aria-label="Time zone" value={zone} onChange={e=>setZone(e.target.value)}><option>UTC</option><option>HKT</option></select>
    <button className="locale" onClick={()=>language(tr("zh-HK","en"))}>{tr("繁體中文","English")}</button>
  </header>
  <div className="lead">
   <div><small>{labels.eyebrow}</small><h1>{labels.title}</h1></div>
   <label className="sample">{tr("Synthetic scenarios","合成情境")}
    <select aria-label="Scenario" value={sample} onChange={e=>{const name=e.target.value;if(name)load(pretty(cases[name]),name)}}>
     {!sample&&<option value="">{tr("Custom case","自訂案例")}</option>}
     {Object.keys(cases).map((k,i)=><option key={k} value={k}>{lang==="en"?k:(labels.samples[i]||k)}</option>)}
    </select>
   </label>
  </div>
  <nav aria-label="Workspace">
   {Object.entries({review:labels.review,imports:tr("SIEM import","匯入資料"),reports:tr("Reports","報告"),edit:tr("Case editor","案例編輯")}).map(([k,v])=>
      <button key={k} data-tab={k} aria-pressed={tab===k} disabled={!report&&k!=="edit"} onClick={()=>open(k)}>{v}</button>)}
   <div className="spacer"/>
   <label className="file">{tr("Open case","開啟案例")} ↑<input type="file" aria-label="Open case" accept=".json" onChange={async e=>{
     const el=e.target,file=el.files?.[0];el.value="";if(!file)return
     if(file.size>4000000){warn(tr("Use a file under 4 MB.","請選擇 4 MB 以下的檔案。"));return}
     const n=++seq.current
     try{const text=await file.text();if(n===seq.current)load(text)}
     catch(err){if(n===seq.current)warn(String(err))}
   }}/></label>
  </nav>
  {busy&&<p role="status">{tr("Checking…","核對中…")}</p>}
  {error&&<p role="alert">{error}</p>}
  {tab==="edit"&&<section className="editor">
    <h2>{tr("Case editor · JSON","案例編輯 · JSON")}</h2>
    <p>{tr("Use a single authorized scope. Save a copy before changing scenarios. Raw files can contain sensitive evidence.","請只使用同一個已授權範圍的資料。切換情境前請先儲存。原始檔案可能包含敏感證據。")}</p>
    <textarea aria-label="Case JSON" rows={17} spellCheck={false} value={raw} onChange={e=>reset(e.target.value)}/>
    <div className="bar"><button className="primary" disabled={busy} onClick={()=>submit(raw)}>{tr("Run analysis","執行分析")} →</button>
      <button onClick={()=>download(raw,config.name+"-case.json")}>{tr("Save case","儲存案例")}</button>
      <a href="/schema" target="_blank" rel="noopener noreferrer">{tr("Input schema","輸入格式")}</a></div>
  </section>}
  {report&&<div className="workspace" key={report.input_sha256}>
    {tab==="review"&&<Review {...ctx}/>}
    {tab==="imports"&&<ImportPanel {...ctx}/>}
    {tab==="reports"&&<Reports {...ctx}/>}
    {tab==="review"&&<>
     <div className="bar export">
      <button onClick={()=>open("reports")}>{tr("Prepare report","準備報告")} →</button>
      <button onClick={()=>download(pretty(report),config.name+"-findings.json")}>↓ {tr("Export findings","匯出結果")}</button>
      <button onClick={()=>download(raw,config.name+"-case.json")}>↓ {tr("Save case","儲存案例")}</button>
      {config.ai&&<button disabled={busy} onClick={()=>submit(raw,true)}>{tr("Ask local AI","詢問本機 AI")}</button>}
     </div>
     {note&&<section className="callout"><small>{tr("Unverified model questions","未經核實的模型提問")}</small><p>{note}</p></section>}
     <StageTransfer tool={config.name} raw={raw} zh={lang==="zh-HK"}/>
     <details><summary>{tr("Full findings · JSON","完整結果 · JSON")}</summary><pre>{pretty(report)}</pre></details>
    </>}
  </div>}
  <footer>{sample?tr("Synthetic scenario","合成情境"):tr("Custom input","自訂輸入")} · {tr("Single-user local lab. Save your work before switching cases. Raw JSON includes original values.","單人本機環境。切換案例前請先儲存。JSON 檔案會保留原始內容。")}</footer>
 </main>
}
fetch("/examples").then(r=>r.json()).then(config=>createRoot(document.getElementById("root")!).render(<Desk config={config}/>))
 .catch(()=>{document.getElementById("root")!.textContent="Unable to load the local service. Check /health/ready."})
