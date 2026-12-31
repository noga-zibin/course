import React,{useEffect,useState} from 'react';
import {adAllowed,hasAdOffer,setAdAllowed} from '../core/web-acquisition';
import {Copy,Notice} from './components';
import {text,useApp} from './context';

export function AdMeasurement(){
  const {p}=useApp();
  const [allowed,setAllowed]=useState<boolean|null>(null);
  useEffect(()=>{void adAllowed().then(setAllowed);},[]);
  const [saving,setSaving]=useState(false);
  const [failed,setFailed]=useState(false);
  if(allowed===null||(!allowed&&(p.account||p.accounts.length||!hasAdOffer())))return null;
  const change=async(value:boolean)=>{
    setSaving(true);
    setFailed(false);
    try{await setAdAllowed(value);setAllowed(value);}
    catch{setFailed(true);setAllowed(await adAllowed());}
    finally{setSaving(false);}
  };
  return <>
    <label style={{display:'flex',alignItems:'flex-start',gap:8,cursor:'pointer'}}>
      <input type="checkbox" disabled={saving} checked={allowed} onChange={e=>void change(e.target.checked)}/>
      <Copy small>{text(p,'ui.ads.measure','I’m 18 or older and agree to share my ad click ID and the time I first play with an invited friend with Google for ad measurement.')}</Copy>
    </label>
    {failed&&<Notice error>{text(p,'ui.ads.failed','Could not confirm your choice. Please try again.')}</Notice>}
  </>;
}
