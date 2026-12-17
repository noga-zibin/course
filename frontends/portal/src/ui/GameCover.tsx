import React,{createContext,useContext,useMemo,useSyncExternalStore} from 'react';
import {Image,Platform,StyleSheet,View} from 'react-native';
import {parse,SvgAst} from 'react-native-svg';
import {diagnosticPath,recordDiagnosticLog} from '../core/diagnostics';
import {Copy,colors,registerStyleRebuild} from './components';
import {CoverQueue} from './cover-queue';

export class CatalogCovers extends CoverQueue {
  private images = new Map<string, string>();
  private listeners = new Map<string, Set<() => void>>();

  image(uri?: string) { return uri && this.images.get(uri); }

  subscribe(uri: string | undefined, listener: () => void) {
    if (!uri) return () => {};
    const listeners = this.listeners.get(uri) ?? new Set();
    listeners.add(listener);
    this.listeners.set(uri, listeners);
    return () => { listeners.delete(listener); if (!listeners.size) this.listeners.delete(uri); };
  }

  async load(uri: string, signal: AbortSignal): Promise<'retry' | void> {
    try {
      const response = await fetch(uri,{signal});
      // The Android transport has already tried its immediate gateway recovery.
      // Let the queue decide when to try again if the cover is visible.
      if (Platform.OS === 'android' && response.status === 504 && !signal.aborted) {
        recordDiagnosticLog('warn','game_cover_load_failed',diagnosticPath(uri));
        return 'retry';
      }
      if (!response.ok) throw new Error('Cover request failed');
      const source = await response.text();
      if (signal.aborted) return;
      if (Platform.OS === 'web') {
        this.images.set(uri, `data:image/svg+xml;charset=utf-8,${encodeURIComponent(source)}`);
      } else {
        this.images.set(uri, source);
      }
      this.listeners.get(uri)?.forEach(listener => listener());
    } catch {
      if (!signal.aborted) recordDiagnosticLog('warn','game_cover_load_failed',diagnosticPath(uri));
    }
  }

  close() {
    super.close();
    this.images.clear();
  }
}

export const CoversContext = createContext<CatalogCovers | null>(null);

export function GameCover({uri,label,height}:{uri?:string;label:string;height?:number}) {
  const covers = useContext(CoversContext)!;
  const image = useSyncExternalStore(listener => covers.subscribe(uri,listener), () => covers.image(uri));
  const art = useMemo(() => {
    if (!image || Platform.OS === 'web') return null;
    try { return parse(image); }
    catch { if (uri) recordDiagnosticLog('warn','game_cover_load_failed',diagnosticPath(uri)); return null; }
  },[image,uri]);
  // The default box is the catalog card's 132-tall cover. A caller may pass a
  // shorter height for a compact thumbnail (same art, same queue); the width
  // still comes from the parent.
  return <View style={height===undefined?styles.cover:[styles.cover,{height}]}>
    {Platform.OS === 'web' && image
      ? <Image source={{uri:image}} style={StyleSheet.absoluteFill} resizeMode="contain" accessibilityLabel={label}/>
      : art?.tag === 'svg'
        ? <SvgAst ast={art} override={{width:'100%',height:'100%',preserveAspectRatio:'xMidYMid meet',
            accessible:true,accessibilityRole:'image',accessibilityLabel:label}}/>
        : <Copy style={height===undefined?styles.placeholder:[styles.placeholder,{fontSize:Math.max(16,Math.round(44*height/132))}]}>◇</Copy>}
  </View>;
}

function buildStyles() {
  return StyleSheet.create({
  cover:{width:'100%',height:132,borderRadius:8,backgroundColor:colors.raised,
    overflow:'hidden',alignItems:'center',justifyContent:'center'},
  placeholder:{fontSize:44,color:colors.blue},
  });
}

let styles = buildStyles();
registerStyleRebuild(() => { styles = buildStyles(); });
