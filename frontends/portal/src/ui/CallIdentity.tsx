import React from 'react';
import {PlayerIdentity} from './PlayerIdentity';
import {colors} from './components';

// Keep the profile in an opaque footer so camera content cannot obscure it.
export function CallIdentity({profile,label,compact,video,presence}:{
  profile:React.ComponentProps<typeof PlayerIdentity>['profile'];
  label:string;compact:boolean;video:boolean;presence?:string;
}){
  return <PlayerIdentity profile={profile} label={label} singleLine stacked={compact&&!video}
    presence={compact?undefined:presence} profilePress={!compact}
    size={video?(compact?22:28):(compact?32:40)} nameStyle={compact?{fontSize:13}:undefined}
    style={{backgroundColor:colors.raised,...(!video&&{flex:1}),...(compact?
      video?{padding:3,gap:4}:{justifyContent:'center',paddingHorizontal:4,gap:6}:
      {padding:6})}}/>;
}
