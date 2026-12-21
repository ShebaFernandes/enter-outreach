import {useEffect,useState} from 'react';
import {EmailStudio} from './EmailStudio';
export function Campaigns({initialCampaign='',initialDraft=''}:{initialCampaign?:string;initialDraft?:string;onOpenStudio:(campaignId:string,draftId?:string)=>void}){
 const [tab,setTab]=useState('Emails'),[dirty,setDirty]=useState(false);
 useEffect(()=>{if(initialCampaign||initialDraft)setTab('Emails')},[initialCampaign,initialDraft]);
 return <section className="refined-outreach"><div className="studio-tabs" role="tablist" aria-label="Outreach tabs">{['Emails','Templates'].map(t=><button key={t} role="tab" aria-selected={tab===t} className={tab===t?'active':''} onClick={()=>{if(t!==tab&&dirty&&!window.confirm('Discard unsaved edits?'))return;setTab(t);setDirty(false)}}>{t}</button>)}</div><EmailStudio key={tab} embedded workspaceTab={tab==='Templates'?'Templates':'Drafts'} initialCampaign={initialCampaign} initialDraft={tab==='Emails'?initialDraft:''} onDirtyChange={setDirty}/></section>
}
