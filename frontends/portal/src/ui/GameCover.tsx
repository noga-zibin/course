import React,{createContext,useContext,useEffect,useMemo,useSyncExternalStore} from 'react';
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

  async load(uri: string, signal: AbortSignal, visible = false): Promise<'retry' | 'transport-error' | void> {
    try {
      const options: RequestInit & {priority?: 'high' | 'low'} = {signal};
      if (Platform.OS === 'web') options.priority = visible ? 'high' : 'low';
      const response = await fetch(uri,options);
      // BuildPlay's admission limit asks for a one-second pause. The queue's
      // backoff already waits longer and retries only when the cover is visible.
      const rateLimited = response.status === 429 && response.headers.get('X-BuildPlay-Busy') === '1';
      if ((response.status === 504 || rateLimited) && !signal.aborted) {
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
    } catch (error) {
      if (signal.aborted) return;
      recordDiagnosticLog('warn','game_cover_load_failed',diagnosticPath(uri));
      if (error instanceof TypeError) return 'transport-error';
    }
  }

  close() {
    super.close();
    this.images.clear();
  }
}

export const CoversContext = createContext<CatalogCovers | null>(null);

export function GameDetailCover({uri,label,height}:{uri:string;label:string;height:number}) {
  const covers = useMemo(() => new CatalogCovers(), [uri]);
  useEffect(() => {
    covers.row('game-detail', () => [{key:uri,visible:true,load:signal => covers.load(uri,signal,true)}]);
    return () => covers.close();
  }, [covers,uri]);
  return <CoversContext.Provider value={covers}>
    <GameCover uri={uri} label={label} height={height}/>
  </CoversContext.Provider>;
}

export function GameCover({uri,label,height}:{uri?:string;label:string;height?:number}) {
  const covers = useContext(CoversContext)!;
  const image = useSyncExternalStore(listener => covers.subscribe(uri,listener), () => covers.image(uri));
  const art = useMemo(() => {
    if (!image || Platform.OS === 'web') return null;
    try { return parse(image); }
    catch { if (uri) recordDiagnosticLog('warn','game_cover_load_failed',diagnosticPath(uri)); return null; }
  },[image,uri]);
  // The default box is the catalog card's 132-tall cover. A caller may pass a
  // custom height for a thumbnail or a detail page; the width
  // still comes from the parent.
  // Copy's normal 23-point line clips the upper half of a 44-point
  // diamond in native Text. Scale the line with the thumbnail glyph.
  const fontSize = height===undefined ? 44 : Math.min(44,Math.max(16,Math.round(44*height/132)));
  return <View style={height===undefined?styles.cover:[styles.cover,{height}]}>
    {Platform.OS === 'web' && image
      ? <Image source={{uri:image}} style={StyleSheet.absoluteFill} resizeMode="contain" accessibilityLabel={label}/>
      : art?.tag === 'svg'
        ? <SvgAst ast={art} override={{width:'100%',height:'100%',preserveAspectRatio:'xMidYMid meet',
            accessible:true,accessibilityRole:'image',accessibilityLabel:label}}/>
        : <Copy style={[styles.placeholder,{fontSize,lineHeight:Math.ceil(fontSize*1.25)}]}>◇</Copy>}
  </View>;
}

function buildStyles() {
  return StyleSheet.create({
  cover:{width:'100%',height:132,borderRadius:8,backgroundColor:colors.raised,
    overflow:'hidden',alignItems:'center',justifyContent:'center'},
  placeholder:{color:colors.blue},
  });
}

let styles = buildStyles();
registerStyleRebuild(() => { styles = buildStyles(); });
