import React, {useEffect, useState} from 'react';
import {createRoot} from 'react-dom/client';
import './style.css';
import './MailWorkspace.css';
import {api} from './api';
import {Workspace} from './Workspace';
import {Settings} from './Settings';
import './BrandPolish.css';
type User={username:string;role:string};
function App(){
 const [user,setUser]=useState<User|null>(null),[checking,setChecking]=useState(true),[tab,setTab]=useState(new URLSearchParams(window.location.search).has('gmail')?'Settings':'Workspace');
 const [username,setUsername]=useState(''),[password,setPassword]=useState(''),[error,setError]=useState(''),[busy,setBusy]=useState(false);
 useEffect(()=>{api<User>('auth/me/').then(setUser).catch(()=>{}).finally(()=>setChecking(false));},[]);
 async function login(e:React.FormEvent){e.preventDefault();setBusy(true);setError('');try{setUser(await api<User>('auth/login/','POST',{username,password}));setPassword('');}catch(e){setError((e as Error).message)}finally{setBusy(false)}}
 const section=tab==='Settings'?'Settings':'Workspace';
 if(checking)return <div className="loading">Opening ENTER Outreach…</div>;
 if(!user)return <div className="login"><form onSubmit={login}><div className="brand-lockup"><img className="official-enter-logo" src="/brand/enter-full-blue.png" alt="ENTER" width="132" height="37"/><span className="brand-product-name">OUTREACH</span></div><h1>Sign in</h1><label>Username<input value={username} onChange={e=>setUsername(e.target.value)} autoComplete="username" required/></label><label>Password<input value={password} onChange={e=>setPassword(e.target.value)} type="password" autoComplete="current-password" required/></label>{error&&<p className="error" role="alert">{error}</p>}<button disabled={busy} className="primary">{busy?'Signing in…':'Sign in'}</button></form></div>;
 return <div className="app"><aside className="sidebar"><div className="brand-lockup"><img className="official-enter-logo" src="/brand/enter-full-blue.png" alt="ENTER" width="132" height="37"/><span className="brand-product-name">OUTREACH</span></div><div className="workspace">BD WORKSPACE</div><nav aria-label="Main navigation"><button className={tab==='Workspace'?'active':''} onClick={()=>{setTab('Workspace');setError('')}}><svg className="nav-icon" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden="true"><rect x="3" y="3" width="14" height="14" rx="2"/><path d="M3 8h14M8 8v9"/></svg>Workspace</button></nav><div className="sidebar-settings"><button aria-label="Settings" className={tab==='Settings'?'active':''} onClick={()=>{setTab('Settings');setError('')}}><svg className="nav-icon" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden="true"><path d="m8 3 .6-1h2.8l.6 1 .4 1.5 1.3.8 1.5-.4 1.4 2.4-1 1.1v1.6l1 1.1-1.4 2.4-1.5-.4-1.3.8-.4 1.5-.6 1H8l-.6-1-.4-1.5-1.3-.8-1.5.4-1.4-2.4 1-1.1V8.4l-1-1.1 1.4-2.4 1.5.4L7 4.5Z"/><circle cx="10" cy="9.2" r="2.3"/></svg><span className="settings-label">Settings</span></button></div><div className="sidebar-bottom"><div className="avatar">{user.username.slice(0,2).toUpperCase()}</div><div><b>{user.username}</b><small>{user.role==='admin'?'Administrator':'Business development'}</small></div><button aria-label="Sign out" onClick={async()=>{try{await api('auth/logout/','POST');setUser(null);setError('')}catch(e){setError((e as Error).message)}}}>↗</button></div></aside>
 <main className={tab==='Workspace'?'mail-main unified-main':''}><header><div>ENTER <span>/</span> <b>{section}</b></div><span className="local"><span/>{import.meta.env.DEV?'Local workspace':'ENTER workspace'} · Real sending disabled</span></header><div className="content">{tab==='Settings'&&<div className="page-heading"><h1>Settings</h1></div>}
 {error&&<div role="alert" className="error">{error}</div>}
 {tab==='Settings'?<Settings/>:<Workspace/>}
 <div className="bottom-note">ENTER Outreach <span>{import.meta.env.DEV?'Local development':'ENTER Recruitment'} · Real sending disabled</span></div></div></main>

 </div>
}
createRoot(document.getElementById('root')!).render(<App/>);
