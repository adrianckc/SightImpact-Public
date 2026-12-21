import {useRef,useState} from "react"
import {Context,Data,call,pretty,request,download} from "./client"

export function Reports({config,data,tr,lang,zone}:Context){
 const [language,choose]=useState(lang),[audience,mode]=useState("full")
 const [ai,enable]=useState(false),[busy,wait]=useState(false)
 const [message,tell]=useState(""),[error,warn]=useState("")
 async function save(kind:string){
   tell("");warn("");wait(true)
   try{
    const response=await request("/reports/"+kind,{case:data,options:{language,audience,zone,masked:true,local_ai:ai&&audience!=="technical"}})
    const name=config.name+"-"+language+"-"+audience+"-masked."+kind
    download(await response.blob(),name)
    tell(name+" · AI "+response.headers.get("X-Report-AI"))
   }catch(err){warn(String(err))}finally{wait(false)}
 }
 return <section>
  <h2>{tr("Masked review report","已遮蔽的覆核報告")}</h2>
  <p>{tr("The server recomputes findings for this input. Review small counts and times before sharing. No model text appears in a report.","伺服器會根據輸入重新計算。分享前請核對小樣本數據及時間。報告不會加入模型生成的文字。")}</p>
  <div className="bar">
   <label>{tr("Language","語言")} <select aria-label="Report language" value={language} onChange={e=>choose(e.target.value)}><option value="en">English</option><option value="zh-HK">繁體中文（香港）</option></select></label>
   <label>{tr("Audience","讀者")} <select aria-label="Audience" value={audience} onChange={e=>mode(e.target.value)}>
    <option value="full">{tr("Full report","完整報告")}</option>
    <option value="executive">{tr("Executive summary","管理層摘要")}</option>
    <option value="technical">{tr("Technical review","技術覆核")}</option>
   </select></label>
   <code>{zone}</code>
  </div>
  {config.ai&&audience!=="technical"&&<label><input type="checkbox" checked={ai} onChange={e=>enable(e.target.checked)}/> {tr("Let local AI prioritize one existing check using aggregate counts","只將統計數字及檢查代碼交給本機 AI，選擇一項優先檢查")}</label>}
  <div className="bar">{["html","pdf"].map(k=><button key={k} disabled={busy} className={k==="html"?"primary":""} onClick={()=>save(k)}>{tr("Download","下載")} {k.toUpperCase()}</button>)}</div>
  {error&&<p role="alert">{error}</p>}{message&&<p role="status">{message}</p>}
  <p>{tr("HTML works offline and can be printed. Direct PDF export needs the optional browser renderer.","HTML 可以離線使用和列印。直接匯出 PDF 需要另行安裝瀏覽器列印組件。")}</p>
 </section>
}

export function ImportPanel({config,data,tr,update}:Context){
 const [target,setTarget]=useState(Object.keys(config.imports)[0])
 const spec=config.imports[target]
 const [profile,choose]=useState("generic"),[source,edit]=useState("")
 const [mapping,map]=useState("{}"),[settings,setup]=useState(pretty(spec.settings||{}))
 const [path,setPath]=useState(""),[table,setTable]=useState("")
 const [preview,setPreview]=useState<Data>(),[error,warn]=useState("")
 const seq=useRef(0)
 function reset(){seq.current++;setPreview(undefined);warn("")}
 async function load(file?:File){
    if(!file)return
    reset()
    if(file.size>3800000){warn("Use an export under 3.8 MB");return}
    const n=seq.current
    try{const text=await file.text();if(n===seq.current)edit(text)}catch(err){if(n===seq.current)warn(String(err))}
 }
 async function test(){
    reset()
    const n=seq.current
    try{
      const result=await call("/import",{case:data,upload:{target,profile,data:source,path:path||null,table:table||null,mapping:JSON.parse(mapping),settings:JSON.parse(settings)}})
      if(n===seq.current)setPreview(result)
    }catch(err){if(n===seq.current)warn(String(err))}
 }
 const fields=Object.keys(spec.fields)
 return <section>
  <h2>{tr("Preview a scoped export","預覽已限定範圍的匯出資料")}</h2>
  <p>{tr("Prepare data for the same case and interval. Check the clock and map fields explicitly. No vendor API or live query is used.","請先限定同一個案及時段，確認時間欄位和欄位對應。工具不會查詢在線平台。")}</p>
  <div className="bar">
   <label>{tr("Target","目標")} <select aria-label="Target" value={target} onChange={e=>{const k=e.target.value;reset();setTarget(k);map("{}");setup(pretty(config.imports[k].settings||{}))}}>
    {Object.keys(config.imports).map(k=><option key={k}>{k}</option>)}</select></label>
   <label>{tr("Profile","格式")} <select aria-label="Profile" value={profile} onChange={e=>{reset();choose(e.target.value);setTable("");setPath("")}}>
   {Object.entries(config.profiles).map(([key,p]:[string,any])=><option key={key} value={key}>{p[0]}</option>)}</select></label>
   <label className="file">↑ CSV / JSON / JSONL<input type="file" aria-label="SIEM export" accept=".json,.jsonl,.csv" onChange={e=>{void load(e.target.files?.[0]);e.target.value=""}}/></label>
  </div>
  <p className="fields">{fields.map(k=><code key={k}>{k}{k===(spec.clock||"time")?" ← "+config.profiles[profile][1]:""}{spec.optional?.includes(k)?"?":""}</code>)}</p>
  <textarea aria-label="Export rows" value={source} onChange={e=>{reset();edit(e.target.value)}} rows={6} spellCheck={false} placeholder={tr("Paste exported records","貼上匯出資料")}/>
  <div className="split">
   <label>{tr("Map destination to source column","目標欄位對應原始欄位")}
     <textarea rows={3} aria-label="Mapping" value={mapping} onChange={e=>{reset();map(e.target.value)}}/></label>
   {spec.settings&&<label>{tr("Evidence settings","證據設定")}<textarea rows={8} aria-label="Evidence settings" value={settings} onChange={e=>{reset();setup(e.target.value)}}/></label>}
  </div>
  <div className="bar">
   {profile==="custom"&&<label>{tr("Records path","資料路徑")} <input value={path} placeholder="result.data" onChange={e=>{reset();setPath(e.target.value)}}/></label>}
   {profile==="sentinel"&&<label>{tr("Table","表格")} <input value={table} placeholder="PrimaryResult" onChange={e=>{reset();setTable(e.target.value)}}/></label>}
   <button className="primary" disabled={!source} onClick={test}>{tr("Preview import","預覽匯入")}</button>
  </div>
  {error&&<p role="alert">{error}</p>}
  {preview&&<div className="callout">
    <h3>{preview.audit.format} · {preview.audit.rows} {tr("rows","筆紀錄")}</h3>
    {preview.audit.warnings.map((w:string)=><p key={w} role="alert">{w}</p>)}
    <p>{tr("Verify scope and related records before applying these edits. Save your original case first.","套用前請先儲存原有案例，並核對資料範圍和相關紀錄。")}</p>
    <details><summary>{tr("Proposed case","修改後案例")}</summary><pre>{pretty(preview.case)}</pre></details>
    <button onClick={()=>update(preview.case)}>{tr("Apply import","套用匯入")}</button>
  </div>}
 </section>
}
