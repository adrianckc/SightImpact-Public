export type Data=Record<string,any>
export type Translate=(en:string,hk:string)=>string
export type Context={config:Data,data:Data,report:Data,tr:Translate,time:(s:string)=>string,zone:string,lang:string,update:(data:Data)=>void,sample:string,open:(tab:string)=>void}
export const pretty=(obj:any)=>JSON.stringify(obj,null,2)
export async function request(path:string,data:any){
 const r=await fetch(path,{method:"POST",headers:{"Content-Type":"application/json","X-Local-Review":"1"},body:typeof data==="string"?data:JSON.stringify(data)})
 if(!r.ok){
    const item=await r.json().catch(()=>({}))
    throw Error(typeof item.detail==="string"?item.detail:"Check input ("+r.status+")")
 }
 return r
}
export async function call(path:string,data:any){return (await request(path,data)).json()}
export function download(data:Blob|string,filename:string){
 const a=document.createElement("a")
 a.href=URL.createObjectURL(typeof data==="string"?new Blob([data],{type:"application/json"}):data)
 a.download=filename;a.click()
 setTimeout(()=>URL.revokeObjectURL(a.href),4000)
}
