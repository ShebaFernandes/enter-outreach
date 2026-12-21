/// <reference types="vite/client" />
export const workspaceData=import.meta.env.VITE_OUTREACH_DATA==='mock'?'mock':'real';
export async function api<T>(path:string, method='GET', data?:unknown):Promise<T>{
 const headers:Record<string,string>={'Content-Type':'application/json'};
 if(method!=='GET'){const csrf=await fetch('/api/v1/auth/csrf/').then(r=>r.json());headers['X-CSRFToken']=csrf.csrfToken;}
 const response=await fetch('/api/v1/'+path,{method,headers,credentials:'same-origin',body:data===undefined?undefined:JSON.stringify(data)});
 if(!response.ok){const body=await response.json().catch(()=>({detail:'Request failed'}));throw new Error(Object.entries(body).map(([k,v])=>`${k}: ${typeof v==='string'?v:JSON.stringify(v)}`).join(' · '));}
 return response.status===204?undefined as T:response.json();
}
