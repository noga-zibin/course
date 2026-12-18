import React, {type ReactNode, useEffect} from 'react';
import {StyleSheet, type StyleProp, type TextStyle} from 'react-native';
import {colors} from './components';

// Web typography uses real clipped gradients and layered shadows; the native
// component retains equivalent readable colors and reduced-motion animation.
const CSS=`
.bp-name{font-family:system-ui,-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;display:inline-block;position:relative;max-width:100%;line-height:1.3;color:var(--name-color);font-weight:700;overflow-wrap:anywhere}
.bp-name.effect-serif{font-family:Georgia,serif;font-weight:500;letter-spacing:.045em}
.bp-name.effect-rounded{font-family:Arial,sans-serif;font-weight:900;letter-spacing:-.045em}
.bp-name.effect-shadow{font-weight:900;text-shadow:0 1px #c3cbd6,0 2px #768298,0 3px #46516a,0 5px 8px #0009;letter-spacing:.02em}
.bp-name.effect-signature{font-family:Georgia,serif;font-style:italic;font-weight:500;letter-spacing:-.025em}
.bp-name.effect-typewriter{font-family:monospace;font-weight:500;letter-spacing:.01em}
.bp-name.effect-spaced{font-weight:400;letter-spacing:.16em;font-variant:small-caps}
.bp-name.effect-outline{font-family:Georgia,serif;color:transparent;-webkit-text-stroke:.6px var(--name-color);letter-spacing:.035em}
.bp-name.effect-glow{color:#e9e0ff;text-shadow:0 0 3px #b7a2df,0 0 14px #8d64cb,0 0 25px #7544a970}
.bp-name.effect-neon{font-weight:400;letter-spacing:.065em;color:#e3fff9;text-shadow:0 0 2px #fff,0 0 7px #4de4b9,0 0 16px #26c2a8,0 0 30px #26c2a870}
.bp-name.effect-sunset,.bp-name.effect-arcade,.bp-name.effect-royal,.bp-name.effect-pulse,.bp-name.effect-aurora,.bp-name.effect-inferno,.bp-name.effect-cosmic{color:transparent;background-clip:text;-webkit-background-clip:text;background-size:220% 100%}
.bp-name.effect-sunset{font-weight:900;font-style:italic;background-image:linear-gradient(180deg,#fff2cc 0%,#ffa77e 43%,#682b65 49%,#ee9ac8 53%,#ffcd96 100%);filter:drop-shadow(0 2px 0 #3a1d42)}
.bp-name.effect-arcade{font-family:monospace;font-weight:900;letter-spacing:.025em;background-image:repeating-linear-gradient(0deg,#91eac3 0px,#91eac3 1px,#d3ffe7 1px,#d3ffe7 3px);filter:drop-shadow(2px 2px 0 #175c50)}
.bp-name.effect-electric{font-weight:900;font-style:italic;color:#f1f3ff;text-shadow:-1.5px 0 #58c8e3,1.5px 0 #ed6ca5;letter-spacing:.025em}
.bp-name.effect-pulse{font-weight:900;letter-spacing:.035em;background-image:linear-gradient(110deg,#a3b9ed 15%,#f2d7ff 30%,#fff 42%,#94e7de 55%,#b19adf 72%,#f1daff 90%);animation:bp-shimmer 5s linear infinite;filter:drop-shadow(0 0 7px #b598dd55)}
.bp-name.effect-royal{font-family:Georgia,serif;font-weight:700;letter-spacing:.055em;background-image:linear-gradient(115deg,#9e6d29 0%,#efc76c 23%,#fff2bf 40%,#bb8c40 55%,#fce4a4 70%,#a57529 100%);animation:bp-shimmer 7s linear infinite;filter:drop-shadow(0 1px 0 #61451e)}
.bp-name.effect-aurora{font-weight:600;letter-spacing:.04em;background-image:linear-gradient(110deg,#84e6c3,#9ec9f5,#d4acf0,#8be8cc,#a0c5f2);animation:bp-shimmer 6s linear infinite;filter:drop-shadow(0 0 8px #5f9eb744)}
.bp-name.effect-inferno{font-family:Georgia,serif;font-style:italic;font-weight:700;background-image:linear-gradient(0deg,#db442a 0%,#ed8141 30%,#ffe2a4 60%,#fff7db 73%,#ed8845 100%);background-size:100% 200%;animation:bp-ember 3s ease-in-out infinite alternate;filter:drop-shadow(0 -2px 4px #d65d3060)}
.bp-name.effect-cosmic{font-family:monospace;font-weight:700;letter-spacing:.055em;background-image:repeating-linear-gradient(112deg,#a5b7ee 0%,#e5c2f3 16%,#fff 24%,#a2ebed 32%,#c9b6ef 46%,#a5b7ee 60%);animation:bp-shimmer 4s linear infinite;filter:drop-shadow(1px 1px 0 #4d597c)}
.bp-name.effect-moonstone,.bp-name.effect-opal,.bp-name.effect-rose-quartz,.bp-name.effect-jade,.bp-name.effect-frosted{color:transparent;background-clip:text;-webkit-background-clip:text}
.bp-name.effect-moonstone{font-family:Georgia,serif;letter-spacing:.035em;font-weight:700;background-image:linear-gradient(180deg,#fff5c9 0%,#d0c3f5 48%,#9381bf 52%,#eee5ff 100%);filter:drop-shadow(0 1px 0 #554174)}
.bp-name.effect-opal{font-style:italic;font-weight:600;letter-spacing:.025em;background-image:linear-gradient(115deg,#a0e4d6 5%,#f9e7cb 26%,#d8b7ed 48%,#b4dbf2 70%,#f5d7df 95%);filter:drop-shadow(0 0 4px #b3d8eb55)}
.bp-name.effect-rose-quartz{font-weight:900;letter-spacing:.02em;background-image:linear-gradient(165deg,#fff0ee 5%,#f2b5c8 40%,#a45280 43%,#eab2d6 48%,#ffd7d5 80%);filter:drop-shadow(0 2px 0 #743b62)}
.bp-name.effect-jade{font-family:Georgia,serif;font-weight:700;letter-spacing:.06em;background-image:linear-gradient(180deg,#e6ffe1 0%,#8fdcb8 45%,#408f79 48%,#a4e8bd 65%,#d9f9bf 100%);filter:drop-shadow(0 1px 0 #235f50)}
.bp-name.effect-frosted{font-weight:800;letter-spacing:.03em;background-image:linear-gradient(180deg,#fff 0%,#cceafb 40%,#7b9abf 46%,#eefaff 52%,#b2d5ec 100%);-webkit-text-stroke:.35px #d9f3ff;filter:drop-shadow(0 2px 2px #51749a88)}
@keyframes bp-shimmer{from{background-position:220% 50%}to{background-position:0% 50%}}
@keyframes bp-ember{from{background-position:50% 10%;filter:drop-shadow(0 -1px 3px #d65d3040)}to{background-position:50% 90%;filter:drop-shadow(0 -3px 6px #ed783d88)}}
@media(prefers-reduced-motion:reduce){.bp-name{animation:none!important}}
`;
function install(){if(typeof document==='undefined'||document.getElementById('bp-name-effects'))return;const tag=document.createElement('style');tag.id='bp-name-effects';tag.textContent=CSS;document.head.appendChild(tag);}
export function CosmeticName({effect,color,children,style,testID,numberOfLines}:{effect?:string;color?:string;children:ReactNode;style?:StyleProp<TextStyle>;testID?:string;numberOfLines?:number}){
  useEffect(install,[]);
  const flat=StyleSheet.flatten(style)||{};
  const {textShadowColor,textShadowOffset,textShadowRadius,...rest}=flat;
  return <span data-testid={testID} className={`bp-name ${effect||''}`} style={{...rest,...(numberOfLines===1&&{whiteSpace:'nowrap',textOverflow:'ellipsis',overflow:'hidden'}),color:effect?undefined:color||colors.text,'--name-color':color||colors.text} as React.CSSProperties}>{children}</span>;
}
