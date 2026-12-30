import {requirement, reward} from './achievementLabels';
import React, {useEffect, useRef, useState} from 'react';
import {Image, Platform, Pressable, StyleSheet, Text, TextInput, View, useWindowDimensions} from 'react-native';
import {Button, Card, Copy, Dialog, Notice, Row, Title, colors, usePendingAction} from './components';
import {useApp} from './context';
import {copyText, t} from '../platform/i18n';
import {CosmeticFrame} from './CosmeticFrame';
import {ProfileBackdrop} from './ProfileBackdrop';
import {CosmeticName} from './CosmeticName';
import {ApiError} from '../core/api';
import {reportClientIssue} from '../core/reporting';
import type {PassData} from '../core/feature-bundle';
import {readShopFavorites,shopFavoritesKey,toggleShopFavorite,readShopLooks,shopLooksKey,saveShopLook,removeShopLook,type SavedLook} from '../platform/shop-preferences';
import {SHOP_COLLECTIONS} from './shop-collections';
import {useNearViewport} from './PagedScrollView';
import {StoreGridImage} from './StoreGridImage';

function priceLabel(price: number) {
  return price === 1 ? copyText('1 token') : copyText('{price} tokens', {price});
}

function shortfallLabel(price: number) {
  return price === 1 ? copyText('1 more token') : copyText('{price} more tokens', {price});
}

type Kind = 'frame' | 'name_color' | 'name_effect' | 'avatar' | 'background';
type Cosmetic = {id: string; kind: Kind; name: string; price: number; color: string; picture: string; rarity?: string};
type Wallet = {token_balance: number; owned_cosmetic_ids: string[]; equipped_cosmetic_ids: string[]};
type Profile = {display_name: string; picture_url: string; frame: string; name_color: string; name_effect?: string; background?:string; original_picture_url?:string};
type CollectionRewards={verification_required:boolean;token_balance:number;collections:{id:string;claimed:boolean;reward_tokens:number}[]};
type Category = 'avatar' | 'frame' | 'names' | 'owned' | 'collections' | 'rewards' | 'background' | 'looks';
type Sort = 'rarity' | 'price-low' | 'price-high' | 'name';
const KINDS:Kind[]=['avatar','frame','name_color','name_effect','background'];
const KIND_LABELS:Record<Kind,string>={avatar:'Animal',frame:'Frame',name_color:'Name color',name_effect:'Name effect',background:'Background'};
const RARITIES = ['Common', 'Uncommon', 'Rare', 'Super Rare', 'Legendary'];
const TINTS: Record<string, string> = {Common: '#b8c2d5', Uncommon: '#78ddbe', Rare: '#81c9ff', 'Super Rare': '#c2a5ff', Legendary: '#f5cf7b'};

function absolute(path: string, base: string): string {
  try {return path ? new URL(path, base).href : '';} catch {return '';}
}

function PreviewAvatar({uri,label,size}:{uri:string;label:string;size:number}) {
  const [failed,setFailed]=useState('');
  if(uri&&uri!==failed)return <Image source={{uri}} accessibilityLabel={label} style={s.avatarImage} onError={()=>setFailed(uri)}/>;
  return <View testID="store-avatar-initial" style={{flex:1,backgroundColor:'#bacbff',alignItems:'center',justifyContent:'center'}}>
    <Text style={{color:'#192438',fontWeight:'800',fontSize:Math.max(12,size*.4)}}>{Array.from(label.trim())[0]?.toUpperCase()}</Text>
  </View>;
}

// The full avatar grid can exhaust the shared asset budget before the
// preview arrives. Keep every card and action mounted at its final size.
function StoreAvatar({uri,label,size,eager}:{uri:string;label:string;size:number;eager:boolean}) {
  const [loaded,setLoaded]=useState(false);
  const immediate=eager||loaded||Platform.OS!=='web'||typeof IntersectionObserver==='undefined';
  const {near,anchor}=useNearViewport(immediate);
  useEffect(()=>{if(near)setLoaded(true);},[near]);
  return <View {...anchor} testID="store-avatar-art" style={{width:size,height:size,borderRadius:size/2,backgroundColor:colors.raised}}>
    {(immediate||near)&&<StoreGridImage source={{uri}} accessibilityLabel={label} style={[s.picture,{width:size,height:size,borderRadius:size/2}]}/>}
  </View>;
}

export function Store() {
  const {p, run, openAccount,navigate} = useApp();
  const {width, height} = useWindowDimensions();
  const wide = width >= 1000;
  const small = width < 600;
  const gap = small ? 10 : 16;
  const account = p.account, me = account?.canonical_user_id || account?.id;
  const scope = JSON.stringify([p.baseUrl, account?.id, me]);
  const currentScope = useRef(scope); currentScope.current = scope;
  const [shopVersion, setShopVersion] = useState(0);
  const [catalog, setCatalog] = useState<Cosmetic[]>([]);
  const [loadedWallet, setWallet] = useState<{scope: string; value: Wallet | null} | null>(null);
  const wallet = loadedWallet?.scope === scope ? loadedWallet.value : null;
  const [profile, setProfile] = useState<Profile | null>(null);
  const [error, setError] = useState('');
  const [category, setCategory] = useState<Category>('avatar');
  const [rarity, setRarity] = useState('All');
  const [query, setQuery] = useState('');
  const [tryOn, setTryOn] = useState<Partial<Record<Kind, Cosmetic>>>({});
  const [favorites,setFavorites]=useState<string[]>([]);
  const [favoritesOnly,setFavoritesOnly]=useState(false);
  const [affordableOnly,setAffordableOnly]=useState(false);
  const [unownedOnly,setUnownedOnly]=useState(false);
  const [sort,setSort]=useState<Sort>('rarity');
  const [detail,setDetail]=useState<Cosmetic|null>(null);
  const [reviewOpen,setReviewOpen]=useState(false);
  const [filtersOpen,setFiltersOpen]=useState(false);
  const [moreOpen,setMoreOpen]=useState(false);
  const [savedLooks,setSavedLooks]=useState<SavedLook[]>([]);
  const [lookName,setLookName]=useState('');
  const [replaceLook,setReplaceLook]=useState(false);
  const looksKey=shopLooksKey(p.baseUrl,me||'');
  const [equippedOpen,setEquippedOpen]=useState(false);
  const [collectionRewards,setCollectionRewards]=useState<CollectionRewards|null>(null);
  const [collectionError,setCollectionError]=useState('');
  const [collectionVersion,setCollectionVersion]=useState(0);
  const [pass,setPass]=useState<PassData|null>(null);
  const [passError,setPassError]=useState('');
  const [passVersion,setPassVersion]=useState(0);
  const favoriteKey=shopFavoritesKey(p.baseUrl,me||'');
  const [gridWidth, setGridWidth] = useState(0);
  const [layoutWidth, setLayoutWidth] = useState(0);
  const {pending, perform} = usePendingAction();

  useEffect(() => {
    let current = true;
    setTryOn({});setReplaceLook(false);
    setDetail(null);setReviewOpen(false);setError('');
    (async () => {
      try {
        const [items, owned, record, savedFavorites] = await Promise.all([
          p.actions.request('GET', '/store/cosmetics'),
          me ? p.actions.request('GET', '/users/me/store') : null,
          me ? p.actions.request('GET', `/users/${encodeURIComponent(me)}`) : null,
          me ? readShopFavorites(favoriteKey).catch(() => null) : [],
        ]);
        if (!current) return;
        setCatalog(items.map((item:Cosmetic)=>({...item,name:copyText(item.name)})));
        setProfile(record);
        setFavorites(savedFavorites ?? []);
        setWallet({scope, value: owned});
        setError(savedFavorites ? '' : copyText('Could not load your favorites.'));
      } catch (failure) {
        if (current) setError(failure instanceof Error ? failure.message : String(failure));
      }
    })();
    return () => {current = false;};
  }, [me, p.baseUrl, scope, p.locale, favoriteKey, shopVersion]);
  useEffect(()=>{
    let active=true;setSavedLooks([]);setLookName('');
    if(me)readShopLooks(looksKey).then(value=>{if(active)setSavedLooks(value);}).catch(()=>{if(active)setError(copyText('Could not load saved looks.'));});
    return()=>{active=false;};
  },[scope,looksKey]);
  useEffect(()=>{
    let active=true;setPass(null);setPassError('');
    if(me)p.actions.request('GET','/me/record',undefined,'inline').then(record=>{if(active)setPass(record.pass);}).catch(()=>{if(active)setPassError(copyText('Could not load rewards.'));});
    return()=>{active=false;};
  },[scope,passVersion]);
  useEffect(()=>{
    let active=true;setCollectionRewards(null);setCollectionError('');
    if(me&&category==='collections')p.actions.request('GET','/users/me/store/collections',undefined,'inline').then(value=>{if(active)setCollectionRewards(value);}).catch(()=>{if(active)setCollectionError(copyText('Could not load collection rewards.'));});
    return()=>{active=false;};
  },[scope,category,collectionVersion]);
  const refreshShop=async()=>{
    const [nextWallet,nextProfile]=await Promise.all([p.actions.request('GET','/users/me/store'),p.actions.request('GET',`/users/${encodeURIComponent(me||'')}`)]);
    if(currentScope.current!==scope)return;
    setWallet({scope,value:nextWallet});setProfile(nextProfile);await p.actions.refreshProfile();
  };
  const favorite=(item:Cosmetic)=>run(async()=>{
    const next=await toggleShopFavorite(favoriteKey,item.id);
    if(currentScope.current===scope)setFavorites(next);
  });
  const applyLook=()=>perform(()=>run(async()=>{
    const selected=Object.values(tryOn).filter((item):item is Cosmetic=>Boolean(item));
    if(!selected.length)return;
    const next:Wallet=await p.actions.request('POST','/users/me/store/look',{cosmetic_ids:selected.map(item=>item.id),buy_missing:true,replace_equipped:replaceLook});
    if(currentScope.current!==scope)return;
    setWallet({scope,value:next});
    setTryOn(old=>Object.fromEntries(Object.entries(old).filter(([,item])=>!selected.some(chosen=>chosen.id===item?.id))));
    setReviewOpen(false);setReplaceLook(false);await refreshShop();
  }));
  const claim=(tierId:string)=>perform(()=>run(async()=>{
    const next=await p.actions.request('POST','/me/pass/claim',{tier_id:tierId});
    if(currentScope.current!==scope)return;
    setPass(next.pass);await refreshShop();
  }));

  const claimCollection=(id:string)=>perform(()=>run(async()=>{
    const result=await p.actions.request('POST',`/users/me/store/collections/${encodeURIComponent(id)}/claim`,{});
    if(currentScope.current!==scope)return;
    setCollectionRewards(result);await refreshShop();
  }));

  const change = (method: 'POST' | 'PUT' | 'DELETE', item: Cosmetic) => perform(() => run(async () => {
    if (!wallet || (method === 'POST' && (wallet.token_balance < item.price || wallet.owned_cosmetic_ids.includes(item.id)))) return;
    const path = method === 'POST' ? `/users/me/cosmetics/${item.id}` : `/users/me/equipped/${item.id}`;
    let next: Wallet;
    try {next = await p.actions.request(method, path);} catch (failure) {
      if (!(method === 'POST' && failure instanceof ApiError && failure.status === 409)) throw failure;
      try {
        const reconciled: Wallet = await p.actions.request('GET', '/users/me/store');
        if (currentScope.current !== scope) return;
        setWallet({scope, value: reconciled});
        if (reconciled.owned_cosmetic_ids.includes(item.id) || reconciled.token_balance < item.price) return;
        throw failure;
      } catch (unresolved) {
        reportClientIssue('http_error', `HTTP 409 POST ${path} (could not reconcile the Store wallet)`);
        throw unresolved;
      }
    }
    if (currentScope.current !== scope) return;
    setWallet({scope, value: next});
    if (method !== 'POST') setTryOn(old => {const copy = {...old}; delete copy[item.kind]; return copy;});
    if (me) {
      const nextProfile = await p.actions.request('GET', `/users/${encodeURIComponent(me)}`);
      if (currentScope.current !== scope) return;
      setProfile(nextProfile);
    }
    await p.actions.refreshProfile();
  }));

  if (!account) return <View style={s.panel}>
    <Copy muted>{t('ui.store.login_note', {}, 'Log in to spend your tokens.')}</Copy>
    <Button secondary onPress={openAccount}>{copyText('Log in')}</Button>
  </View>;

  const owned = new Set(wallet?.owned_cosmetic_ids ?? []), worn = new Set(wallet?.equipped_cosmetic_ids ?? []);
  const equipped = (kind: Kind) => catalog.find(item => item.kind === kind && worn.has(item.id));
  const frame = tryOn.frame?.id ?? (replaceLook?undefined:equipped('frame')?.id ?? profile?.frame);
  const nameColor = tryOn.name_color?.color ?? (replaceLook?undefined:equipped('name_color')?.color ?? profile?.name_color);
  const nameEffect = tryOn.name_effect?.id ?? (replaceLook?undefined:equipped('name_effect')?.id ?? profile?.name_effect);
  // The wallet returned by Buy & wear can arrive before the profile refresh.
  const original = profile?.original_picture_url ?? account.picture_url;
  const knownLook = wallet && [...worn].every(id=>catalog.some(item=>item.id===id));
  const wornPicture = equipped('avatar')?.picture ?? (knownLook?profile?.original_picture_url:undefined) ?? profile?.picture_url;
  const picture = absolute(tryOn.avatar?.picture ?? (replaceLook?original:wornPicture) ?? account.picture_url ?? '',p.baseUrl);
  const background=absolute(tryOn.background?.picture ?? (replaceLook?'':equipped('background')?.picture ?? profile?.background ?? ''),p.baseUrl);
  const name = profile?.display_name ?? account.display_name;
  const balance = wallet?.token_balance;
  const previewing = Object.keys(tryOn).length > 0;
  const lookDetails = [
    catalog.find(item=>item.kind==='background'&&absolute(item.picture,p.baseUrl)===background),
    tryOn.avatar ?? catalog.find(item=>item.kind==='avatar'&&absolute(item.picture,p.baseUrl)===picture),
    catalog.find(item=>item.kind==='frame'&&item.id===frame),
    catalog.find(item=>item.kind==='name_color'&&item.color===nameColor),
    catalog.find(item=>item.kind==='name_effect'&&item.id===nameEffect),
  ].filter((item): item is Cosmetic=>Boolean(item));
  const selected=Object.values(tryOn).filter((item):item is Cosmetic=>Boolean(item));
  const missing=selected.filter(item=>!owned.has(item.id));
  const lookCost=missing.reduce((sum,item)=>sum+item.price,0);
  const passTier=(item:Cosmetic)=>pass?.tiers.find(tier=>tier.reward_item_id===item.id);
  const favoriteSet=new Set(favorites);
  const browsingOwned = category === 'owned';
  const sectionItems = catalog.filter(item => category === 'owned' ? owned.has(item.id) : category === 'names' ? ['name_color', 'name_effect'].includes(item.kind) : item.kind === category);
  const visible = catalog.filter(item => {
    if (category === 'owned' ? !owned.has(item.id)
      : category === 'names' ? !['name_color', 'name_effect'].includes(item.kind)
      : item.kind !== category) return false;
    return (!favoritesOnly||favoriteSet.has(item.id))
      && (browsingOwned || (
        (!affordableOnly || owned.has(item.id) || (balance !== undefined && item.price <= balance))
        && (!unownedOnly || !owned.has(item.id))
      ))
      && (rarity === 'All' || item.rarity === rarity)
      && item.name.toLocaleLowerCase(p.locale).includes(query.trim().toLocaleLowerCase(p.locale));
  });
  // Stable rarity grouping gives every desktop frame tier its own five-card row.
  visible.sort((a,b)=>Number(favoriteSet.has(b.id))-Number(favoriteSet.has(a.id))||(sort==='price-low'?a.price-b.price:sort==='price-high'?b.price-a.price:sort==='name'?a.name.localeCompare(b.name,p.locale):RARITIES.indexOf(a.rarity||'Common')-RARITIES.indexOf(b.rarity||'Common')));
  const visibleRarities=['All',...RARITIES].filter(value=>value==='All'||sectionItems.some(item=>item.rarity===value));
  const columns = wide ? 5 : width >= 700 ? 3 : 2;
  // One preview column plus five equally sized product columns on desktop.
  const sidebarWidth = layoutWidth ? Math.floor((layoutWidth - 5 * gap) / 6) : 184;
  const cardWidth = gridWidth ? Math.floor((gridWidth - (columns - 1) * gap) / columns) : undefined;
  const activeFilters=Number(favoritesOnly)+Number(!browsingOwned&&affordableOnly)+Number(!browsingOwned&&unownedOnly)+Number(sort!=='rarity');
  const resetFilters=()=>{setRarity('All');setFavoritesOnly(false);setAffordableOnly(false);setUnownedOnly(false);setSort('rarity');};
  const sampleSize = Math.min(small ? 84 : 112, Math.max(64, (cardWidth || 172) - 28));

  const previewItem = (item: Cosmetic) => {
    setTryOn(old => ({...old, [item.kind]: item}));
    if (!wide || Platform.OS !== 'web') setReviewOpen(true);
  };

  const renderItem = (item: Cosmetic,index:number) => {
    const isOwned = owned.has(item.id), isWorn = worn.has(item.id), isPreview = tryOn[item.kind]?.id === item.id;
    // A purchased item can still earn its token value. Only claiming the
    // milestone ends the offer. Item details still link to reward history.
    const rewardAvailable = pass?.tiers.some(tier=>tier.reward_item_id===item.id && !tier.claimed);
    const canAfford = balance !== undefined && balance >= item.price;
    const tint = TINTS[item.rarity || ''] || colors.muted;
    return <Card key={item.id} testID={`store-item-${item.id}`} style={[s.item, {width: cardWidth}, isWorn ? s.worn : isPreview ? s.trying : {}]}>
      <View style={s.itemTop}>
        <Copy small style={{color: tint, fontSize: 11, fontWeight: '700'}}>{item.rarity ? copyText(item.rarity) : item.kind === 'frame' ? copyText('Frame') : item.kind === 'name_color' ? copyText('Name color') : copyText(KIND_LABELS[item.kind])}</Copy>
        <View style={{flexDirection:'row',alignItems:'center',gap:4}}>
          <Pressable testID={`store-favorite-${item.id}`} accessibilityRole="button" accessibilityLabel={`${copyText(favoriteSet.has(item.id)?'Remove favorite':'Save favorite')}: ${item.name}`} accessibilityState={{selected:favoriteSet.has(item.id)}} onPress={()=>favorite(item)} style={{paddingHorizontal:4,minWidth:28,minHeight:28,alignItems:'center',justifyContent:'center'}}><Text style={{color:favoriteSet.has(item.id)?colors.accent:colors.muted,fontSize:22}}>{favoriteSet.has(item.id)?'★':'☆'}</Text></Pressable>
        </View>
      </View>
      <Pressable accessibilityRole="button" accessibilityLabel={`${copyText('View details')}: ${item.name}`} onPress={()=>setDetail(item)} style={[s.sample,{height:small?92:124}]}>
        {item.kind === 'background'?<StoreGridImage source={{uri:absolute(item.picture,p.baseUrl)}} accessibilityLabel={item.name} resizeMode="cover" style={{width:'100%',height:small?80:108,borderRadius:10}}/>:item.kind === 'avatar' ? <StoreAvatar uri={absolute(item.picture,p.baseUrl)} label={item.name} size={sampleSize} eager={index<10||isWorn}/>
          : item.kind === 'frame' ? <CosmeticFrame shopPreview="grid" id={item.id} size={sampleSize}><PreviewAvatar uri={picture} label={item.name} size={sampleSize}/></CosmeticFrame>
          : <CosmeticName effect={item.kind === 'name_effect' ? item.id : undefined} color={item.kind === 'name_color' ? item.color : nameColor} style={s.nameSample}>{copyText('Player')}</CosmeticName>}
      </Pressable>
      {p.presentation?.newStoreItems?.includes(item.id)&&<Text style={s.newBadge}>{copyText('New')}</Text>}
      <Text style={[s.itemName,small&&{fontSize:14,minHeight:34}]} numberOfLines={2}>{item.name}</Text>
      <View style={s.itemFoot}>
        <Copy small muted style={{textAlign:'center'}}>{isWorn?copyText('Wearing'):isOwned ? copyText('Owned') : priceLabel(item.price)}</Copy>
        {rewardAvailable&&<Pressable accessibilityRole="button" onPress={()=>setCategory('rewards')}><Copy small style={{fontSize:10,textAlign:'center',color:colors.blue}}>{copyText('Also available as a reward')}</Copy></Pressable>}
        <Button compact secondary disabled={pending} selected={isPreview} label={`${copyText('Preview')}: ${item.name}`} onPress={() => previewItem(item)}>{copyText('Preview')}</Button>
        {!isOwned ? <Button compact disabled={!canAfford || pending} onPress={() => change('POST', item)}>{copyText('Buy')}</Button>
          : isWorn ? <Button compact secondary disabled={pending} onPress={() => change('DELETE', item)}>{t('ui.store.take_off', {}, 'Take off')}</Button>
          : <Button compact disabled={pending} onPress={() => change('PUT', item)}>{t('ui.store.wear', {}, 'Wear')}</Button>}
        {!isOwned && balance !== undefined && !canAfford && <Copy small muted numberOfLines={1} style={s.shortfall}>{shortfallLabel(item.price - balance)}</Copy>}
      </View>
    </Card>;
  };

  // Leave room for the profile-size sample and all three item actions on phones.
  // The dialog still scrolls for longer labels and larger text settings.
  const detailSize=Math.max(120,Math.min(240,width-120,small?height-690:Infinity));
  const renderLook=(size:number,item?:Cosmetic)=>{
    const avatar=item?.kind==='avatar'?absolute(item.picture,p.baseUrl):picture;
    return <ProfileBackdrop picture={item?.kind==='background'?absolute(item.picture,p.baseUrl):background} style={{alignItems:'center',gap:small&&item?8:12,paddingVertical:small&&item?8:20,width:'100%'}}>
      <CosmeticFrame id={item?.kind==='frame'?item.id:frame} size={size}><PreviewAvatar uri={avatar} label={item?.name||name} size={size}/></CosmeticFrame>
      <CosmeticName color={item?.kind==='name_color'?item.color:nameColor} effect={item?.kind==='name_effect'?item.id:nameEffect} style={{fontSize:23,textAlign:'center',backgroundColor:'#111725dd',borderRadius:8,padding:8}}>{name}</CosmeticName>
    </ProfileBackdrop>;
  };
  const renderCollections=()=> <View style={{gap:14}}>
    <Title small>{copyText('Collections')}</Title>
    <Copy small muted>{copyText('Complete a collection to claim its one-time token reward.')}</Copy>
    {collectionError&&<><Notice error>{collectionError}</Notice><Button secondary compact onPress={()=>setCollectionVersion(value=>value+1)}>{copyText('Try again')}</Button></>}
    <View testID="store-collections" style={[s.grid,{gap}]} onLayout={event=>setGridWidth(event.nativeEvent.layout.width)}>
    {SHOP_COLLECTIONS.map(collection=>{
      const items=collection.items.map(id=>catalog.find(item=>item.id===id)).filter((item):item is Cosmetic=>Boolean(item));
      const reward=collectionRewards?.collections.find(item=>item.id===collection.id);
      const complete=items.length===collection.items.length&&items.every(item=>owned.has(item.id));
      const avatar=items.find(item=>item.kind==='avatar'),border=items.find(item=>item.kind==='frame'),tint=items.find(item=>item.kind==='name_color'),effect=items.find(item=>item.kind==='name_effect');
      return <Card key={collection.id} testID={`store-collection-${collection.id}`} style={[s.collectionCard,{width:wide&&gridWidth?(gridWidth-gap)/2:'100%'}]}>
        <View testID="store-collection-artwork" style={s.collectionArtwork}><CosmeticFrame id={border?.id} size={small?160:184}><PreviewAvatar uri={absolute(avatar?.picture||'',p.baseUrl)} label={avatar?.name||name} size={small?160:184}/></CosmeticFrame><CosmeticName effect={effect?.id} color={tint?.color} style={{fontSize:20}}>{name}</CosmeticName></View>
        <Copy small style={{color:colors.accent}}>{copyText('{owned} of {total} owned',{owned:items.filter(item=>owned.has(item.id)).length,total:collection.items.length})}</Copy>
        <Title small>{copyText(collection.name)}</Title><Copy small muted>{copyText(collection.description)}</Copy>
        <Copy small muted>{items.map(item=>item.name).join(' · ')}</Copy>
        <Button secondary disabled={items.length!==collection.items.length||pending} onPress={()=>{setTryOn(Object.fromEntries(items.map(item=>[item.kind,item])));setReplaceLook(false);setReviewOpen(true);}}>{copyText('Try complete look')}</Button>
        <View style={{borderTopWidth:1,borderColor:colors.border,paddingTop:10,gap:8}}>
          <Copy small muted>{copyText('Completion reward: {count} tokens',{count:collection.reward_tokens})}</Copy>
          {reward?.claimed?<Copy small style={{color:colors.accent}}>{copyText(collectionRewards?.verification_required?'Reward saved · verify your account to receive tokens':'Reward claimed')}</Copy>:<Button compact secondary disabled={!complete||!reward||pending||!p.network} onPress={()=>claimCollection(collection.id)}>{copyText(complete?'Claim {count} tokens':'Complete to unlock',{count:collection.reward_tokens})}</Button>}
          {!collectionRewards&&!collectionError&&<Copy small muted>{copyText('Loading reward…')}</Copy>}
        </View>
      </Card>;
    })}
    </View>
  </View>;
  const renderRewards=()=> <View testID="store-rewards" style={{gap:12}}>
    <Row>
      <View style={{flex:1,gap:5}}>
        <Title small>{copyText('Milestone rewards')}</Title>
        {pass?.tiers.some(tier=>tier.reward_item_id && tier.id.includes('streak')) &&
          <Copy small muted>{copyText('Earn cosmetics through achievements and streak milestones.')}</Copy>}
      </View>
      <Button secondary compact onPress={()=>navigate('record')}>{copyText('Achievements')}</Button>
    </Row>
    {passError?<View style={{gap:8}}><Notice error>{passError}</Notice><Button secondary compact onPress={()=>setPassVersion(value=>value+1)}>{copyText('Try again')}</Button></View>:!pass?<Copy muted>{copyText('Loading…')}</Copy>:(['wins','games','streaks'] as const).map(group=>{
      const tiers=pass.tiers.filter(tier=>Boolean(tier.reward_item_id)).filter(tier=>(tier.id.includes('win')?'wins':tier.id.includes('streak')?'streaks':'games')===group).sort((a,b)=>a.target-b.target);
      return tiers.length?<View key={group} testID={`store-pass-group-${group}`} style={{gap:10}}><Title small>{copyText(group==='wins'?'Wins':group==='games'?'Game variety':'Streaks')}</Title>{tiers.map(tier=>{
      const item=catalog.find(item=>item.id===tier.reward_item_id);
      return <Card key={tier.id} testID={`store-pass-${tier.id}`} style={{gap:10,padding:16}}>
        <Row>{item?.kind==='avatar'&&<Image source={{uri:absolute(item.picture,p.baseUrl)}} accessibilityLabel={item.name} style={{width:64,height:64,borderRadius:32}}/>}{item?.kind==='frame'&&<CosmeticFrame id={item.id} size={64}><PreviewAvatar uri={picture} label={name} size={64}/></CosmeticFrame>}<View style={{flex:1,gap:5}}><Copy style={{fontWeight:'700'}}>{requirement(tier)}</Copy><Copy small muted>{reward(tier)} · {tier.progress}/{tier.target}</Copy></View></Row>
        <View style={{height:5,backgroundColor:colors.border,borderRadius:4}}><View style={{width:`${Math.min(100,100*tier.progress/Math.max(1,tier.target))}%`,height:5,backgroundColor:colors.accent,borderRadius:4}}/></View>
        {tier.claimed?<Copy small style={{color:colors.accent}}>{copyText('Claimed')}</Copy>:<Button compact disabled={!tier.done||pending||!p.network} onPress={()=>claim(tier.id)}>{copyText(tier.done?'Claim reward':'Keep playing')}</Button>}
        {!tier.claimed&&item&&owned.has(item.id)&&<Copy small muted>{copyText('Already owned. Collect its token value instead.')}</Copy>}
      </Card>;
    })}</View>:null;})}
  </View>;
  const storeLook=()=>run(async()=>{
    const items=lookDetails.map(item=>item.id);
    if(!items.length||!lookName.trim())return;
    const next=await saveShopLook(looksKey,{id:`look-${Date.now()}-${Math.random().toString(36).slice(2,8)}`,name:lookName.trim().slice(0,40),cosmeticIds:items});
    if(currentScope.current===scope){setSavedLooks(next);setLookName('');}
  });
  const renderSavedLooks=()=> <View testID="store-saved-looks" style={{gap:14}}>
    <Title small>{copyText('Saved looks')}</Title>
    <Copy small muted>{copyText('Save up to 10 looks on this device for this account. Load a look to preview it before wearing.')}</Copy>
    <Card style={{gap:12,padding:16}}>
      <TextInput accessibilityLabel={copyText('Look name')} placeholder={copyText('Name this look')} placeholderTextColor={colors.muted} style={s.search} value={lookName} onChangeText={setLookName} maxLength={40}/>
      <Button compact disabled={!lookDetails.length||!lookName.trim()||pending} onPress={storeLook}>{copyText('Save current look')}</Button>
    </Card>
    {!savedLooks.length&&<Copy muted>{copyText('Your saved looks will appear here.')}</Copy>}
    {savedLooks.map(look=><Card key={look.id} testID={`store-saved-${look.id}`} style={{padding:16,gap:10}}>
      <Copy style={{fontWeight:'700'}}>{look.name}</Copy><Copy small muted>{look.cosmeticIds.map(id=>catalog.find(item=>item.id===id)?.name||copyText('Unavailable item')).join(' · ')}</Copy>
      <Button secondary compact disabled={pending||look.cosmeticIds.some(id=>!catalog.some(item=>item.id===id))} onPress={()=>{const items=look.cosmeticIds.map(id=>catalog.find(item=>item.id===id)!);setTryOn(Object.fromEntries(items.map(item=>[item.kind,item])));setReplaceLook(true);setReviewOpen(true);}}>{copyText('Load look')}</Button>
      <Button secondary compact onPress={()=>run(async()=>{const next=await removeShopLook(looksKey,look.id);if(currentScope.current===scope)setSavedLooks(next);})}>{copyText('Delete saved look')}</Button>
    </Card>)}
  </View>;
  const equippedHeader=
    <Pressable accessibilityRole="button" accessibilityLabel={copyText(wallet&&equippedOpen?'Hide equipped items':'Manage equipped items')} disabled={!wallet} accessibilityState={{disabled:!wallet,expanded:!!wallet&&equippedOpen}} onPress={()=>setEquippedOpen(value=>!value)} style={s.equippedHeader}>
      <Copy small style={{fontWeight:'700',flex:1}}>{copyText('Equipped items')}</Copy>
      <Text style={s.equippedCount}>{wallet ? KINDS.filter(kind=>equipped(kind)).length : '—'}/{KINDS.length}</Text>
      <Text style={{color:colors.muted,fontSize:16}}>{wallet&&equippedOpen?'⌃':'⌄'}</Text>
    </Pressable>;
  const renderLookControls=()=> <Card testID="store-equipped" style={{gap:12,padding:14}}>
    {previewing&&<><Copy small style={{fontWeight:'700'}}>{copyText('Your selected look')}</Copy><Copy small muted>{priceLabel(lookCost)} · {missing.length===1?copyText('1 new item'):`${missing.length} ${copyText('new items')}`}</Copy><Button compact onPress={()=>setReviewOpen(true)}>{copyText('Review look')}</Button></>}
    {equippedHeader}
    {wallet&&equippedOpen&&(KINDS.some(kind=>equipped(kind))?<View style={{gap:2}}>{KINDS.map(kind=>{
      const item=equipped(kind);if(!item)return null;
      return <View key={kind} style={s.equippedRow}>
        <View style={s.equippedIcon}>
          {kind==='avatar'||kind==='background'?<Image source={{uri:absolute(item.picture,p.baseUrl)}} style={{width:30,height:30,borderRadius:15}}/>
          :kind==='frame'?<CosmeticFrame id={item.id} size={30}><PreviewAvatar uri={picture} label={name} size={30}/></CosmeticFrame>
          :<CosmeticName effect={kind==='name_effect'?item.id:undefined} color={kind==='name_color'?item.color:nameColor} style={{fontSize:16}}>Aa</CosmeticName>}
        </View>
        <View style={{flex:1,minWidth:0,gap:2}}><Copy small muted style={{fontSize:10,lineHeight:14}}>{copyText(KIND_LABELS[kind])}</Copy><Copy small numberOfLines={2} style={{fontSize:12,lineHeight:16}}>{item.name}</Copy></View>
        <Pressable accessibilityRole="button" accessibilityLabel={`${copyText('Remove')}: ${item.name}`} accessibilityState={{disabled:pending}} disabled={pending} onPress={()=>change('DELETE',item)} style={({pressed})=>[s.equippedRemove,{opacity:pending?.5:pressed?.7:1}]}><Text style={{color:colors.muted,fontSize:19}}>×</Text></Pressable>
      </View>;
    })}</View>:<View style={s.equippedEmpty}><Copy small muted style={{fontSize:12,lineHeight:18}}>{copyText('Your default look is active. Wear an item from the shop to add it here.')}</Copy></View>)}
  </Card>;

  const shopReady=loadedWallet?.scope===scope;
  return <View style={[s.page,{gap:small?16:24}]}>
    <Copy muted>{copyText('Find your animal. Add your finishing touch.')}</Copy>
    {error ? <Notice error>{error}</Notice> : null}
    {!shopReady ? (error
      ? <Button compact secondary onPress={()=>setShopVersion(value=>value+1)}>{copyText('Try again')}</Button>
      : <>
          <Copy muted accessibilityLiveRegion="polite">{copyText('Loading…')}</Copy>
          <Card style={{padding:14}}>{equippedHeader}</Card>
        </>) :
    <View testID="store-layout" onLayout={event=>setLayoutWidth(event.nativeEvent.layout.width)} style={[s.layout, {gap,flexDirection: wide ? 'row' : 'column'}]}>
      <View style={[s.sidebar, wide ? {width: sidebarWidth, ...(Platform.OS==='web'?{position:'sticky' as any,top:16}:{})} : {width: '100%'}]}>
        {wide ? <>
        <Card testID="store-preview" style={[s.preview,previewing?s.trying:{}]}>
          <View style={s.previewHeader}>
            <Copy small muted style={{flex:1}}>{t('ui.store.your_look', {}, 'Your look')}</Copy>
            <Text style={[s.lookStatus,{color:previewing?colors.blue:colors.accent}]}>{copyText(previewing?'Preview':'Wearing')}</Text>
          </View>
          <ProfileBackdrop picture={background} style={s.previewStage}>
            {!background&&<View testID="store-preview-halo" pointerEvents="none" style={s.previewHalo}/>}
            <CosmeticFrame shopPreview="look" id={frame} size={sampleSize}><PreviewAvatar uri={picture} label={name} size={sampleSize}/></CosmeticFrame>
          </ProfileBackdrop>
          <CosmeticName effect={nameEffect} color={nameColor} style={s.name} testID="store-preview-name">{name}</CosmeticName>
          {lookDetails.length>0&&<View style={s.lookTags}>{lookDetails.map(item=><View key={item.id} style={s.lookTag}><Copy small numberOfLines={1} style={s.lookTagText}>{item.name}</Copy></View>)}</View>}
          {previewing&&<>
            <Copy small muted style={s.previewNote}>{copyText('Preview only · not equipped')}</Copy>
            <View style={{width:'100%'}}><Button secondary compact onPress={()=>{setTryOn({});setReplaceLook(false);}}>{copyText('Reset preview')}</Button></View>
          </>}
          <View testID="store-token-balance" style={s.previewWallet}>
            <Copy small muted>{t('ui.store.balance', {}, 'Your tokens')}</Copy>
            <Text accessibilityLiveRegion="polite" style={[s.balance,{fontSize:28}]}>{balance === undefined ? '—' : new Intl.NumberFormat(p.locale).format(balance)}</Text>
          </View>
        </Card>
        </> : <>
        <Card testID="store-preview" style={s.mobileSummary}>
          <ProfileBackdrop picture={background} shade style={{flexDirection:'row',alignItems:'center',gap:16,padding:12}}>
            <CosmeticFrame shopPreview="look" id={frame} size={80}><PreviewAvatar uri={picture} label={name} size={80}/></CosmeticFrame>
            <View style={{flex:1,minWidth:0,gap:7}}>
              <Copy small muted>{t('ui.store.your_look', {}, 'Your look')}</Copy>
              <CosmeticName effect={nameEffect} color={nameColor} style={{fontSize:17}} testID="store-preview-name">{name}</CosmeticName>
              <View testID="store-token-balance" style={{flexDirection:'row',alignItems:'center',gap:8,flexWrap:'wrap'}}>
                <Copy small muted>{t('ui.store.balance', {}, 'Your tokens')}</Copy>
                <Text accessibilityLiveRegion="polite" style={[s.balance,{fontSize:22}]}>{balance===undefined?'—':new Intl.NumberFormat(p.locale).format(balance)}</Text>
              </View>
            </View>
          </ProfileBackdrop>
          {previewing&&<View style={{flexDirection:'row',alignItems:'center',justifyContent:'space-between',gap:10}}><Copy small muted style={{flex:1,fontSize:11}}>{copyText('Preview only · not equipped')}</Copy><Button secondary compact onPress={()=>{setTryOn({});setReplaceLook(false);}}>{copyText('Reset preview')}</Button></View>}
        </Card>
        </>}
        {renderLookControls()}
      </View>
      <View style={s.catalog}>
        <View testID="store-primary-tabs" style={s.tabs}>
          {([['avatar','Profile pictures'],['frame','Frames'],['names','Names'],['background','Backgrounds']] as const).map(([value,label])=><Button key={value} compact secondary selected={category===value} label={copyText(label)} onPress={()=>{setCategory(value);setQuery('');setRarity('All');}}>{copyText(small&&value==='avatar'?'Animals':label)}</Button>)}
          <Button compact secondary label={copyText('More')} selected={['owned','collections','rewards','looks'].includes(category)} expanded={moreOpen} onPress={()=>setMoreOpen(true)}>{copyText('More')} ⋯</Button>
        </View>
        {category==='collections'?renderCollections():category==='rewards'?renderRewards():category==='looks'?renderSavedLooks():<>
        {category==='owned'&&<Row><Title small>{copyText('Your owned items')}</Title><Button secondary compact onPress={()=>setCategory('avatar')}>{copyText('Back to shop')}</Button></Row>}
          <View testID="store-rarity-bar" accessibilityLabel={copyText('Rarity')} style={s.rarityBar}>{visibleRarities.map(value=>{
            const count=value==='All'?sectionItems.length:sectionItems.filter(item=>item.rarity===value).length;
            const selected=rarity===value;
            return <Pressable key={value} testID={`store-rarity-${value.toLowerCase().replace(/ /g,'-')}`} accessibilityRole="button" accessibilityLabel={`${copyText(value)} (${count})`} accessibilityState={{selected}} {...(Platform.OS==='web'?{'aria-pressed':selected}:{})} onPress={()=>setRarity(value)} style={[s.rarityButton,{flexBasis:small?'30%':0},selected&&s.raritySelected]}>
              <Text style={[s.rarityText,{color:value==='All'?colors.text:TINTS[value]},selected&&{color:colors.accent}]}>{copyText(value)}</Text><Text style={[s.rarityCount,selected&&{color:colors.accent}]}>{count}</Text>
            </Pressable>;
          })}</View>

        <View testID="store-search-toolbar" style={{flexDirection:'row',gap:8,alignItems:'center'}}>
          <TextInput accessibilityLabel={copyText('Search the shop')} placeholder={copyText('Search the shop')} value={query} onChangeText={setQuery} placeholderTextColor={colors.muted} style={[s.search,{flex:1,minWidth:0}]} autoCorrect={false}/>
          <Button compact secondary label={copyText('Filters')} expanded={filtersOpen} selected={activeFilters>0} onPress={()=>setFiltersOpen(true)}>{copyText('Filters')}{activeFilters?` · ${activeFilters}`:''}</Button>
        </View>
        <Copy small muted>{visible.length===1?`${copyText('Total')} · 1`:copyText('{count} items',{count:visible.length})}{rarity!=='All'?` · ${copyText(rarity)}`:''}</Copy>
        <View style={[s.grid,{gap}]} onLayout={event => setGridWidth(event.nativeEvent.layout.width)}>{gridWidth>0&&visible.map(renderItem)}</View>
        {wallet && !visible.length && <Copy muted>{copyText('No items found.')}</Copy>}
        </>}
      </View>
    </View>}
    <Dialog visible={moreOpen} title={copyText('More from the shop')} onClose={()=>setMoreOpen(false)}>
      <View testID="store-more-menu" style={{gap:10}}>
        {([['looks','Saved looks'],['owned','Owned'],['collections','Collections'],['rewards','Milestone rewards']] as const).map(([value,label])=><Button key={value} secondary onPress={()=>{setCategory(value);setQuery('');setRarity('All');setMoreOpen(false);}}>{copyText(label)}</Button>)}
      </View>
    </Dialog>
    <Dialog visible={filtersOpen} title={copyText('Filters & sort')} onClose={()=>setFiltersOpen(false)}>
      <View testID="store-filter-panel" style={{gap:18}}>
        <View style={{gap:9}}><Copy style={{fontWeight:'700'}}>{copyText('Show only')}</Copy>
          <Row>{!browsingOwned && <><Button compact secondary selected={affordableOnly} onPress={()=>setAffordableOnly(value=>!value)}>{copyText('Affordable')}</Button><Button compact secondary selected={unownedOnly} onPress={()=>setUnownedOnly(value=>!value)}>{copyText('Not owned')}</Button></>}<Button compact secondary selected={favoritesOnly} onPress={()=>setFavoritesOnly(value=>!value)}>{copyText('Favorites')}</Button></Row>
          {favoritesOnly&&<Copy small muted>{copyText('Favorites are saved on this device for this account.')}</Copy>}
        </View>
        <View style={{gap:9}}><Copy style={{fontWeight:'700'}}>{copyText('Sort')}</Copy><Row>{([['rarity','Rarity'],['price-low','Price ↑'],['price-high','Price ↓'],['name','Name']] as const).map(([value,label])=><Button compact secondary key={value} selected={sort===value} onPress={()=>setSort(value)}>{copyText(label)}</Button>)}</Row></View>
        <Button secondary compact onPress={resetFilters}>{copyText('Reset filters')}</Button>
        <Button label={copyText('Show items')} onPress={()=>setFiltersOpen(false)}>{visible.length===1?`${copyText('Show items')} (1)`:copyText('Show {count} items',{count:visible.length})}</Button>
      </View>
    </Dialog>
    <Dialog visible={Boolean(detail)} title={detail?.name||copyText('Item details')} onClose={()=>setDetail(null)} wide compact={small}>
      {detail&&<View testID="store-item-details" style={{gap:small?8:14}}>
        {renderLook(detailSize,detail)}
        <Copy style={{textAlign:'center'}}>{copyText(detail.rarity||'Common')} · {owned.has(detail.id)?copyText('Owned'):priceLabel(detail.price)}</Copy>
        <Copy small muted style={{textAlign:'center'}}>{copyText('Shown large above. Your profile uses the same artwork at a smaller size.')}</Copy>
        <View style={{alignItems:'center'}}>{renderLook(52,detail)}<Copy small muted>{copyText('Profile size')}</Copy></View>
        <Button disabled={pending} onPress={()=>{setDetail(null);previewItem(detail);}}>{copyText('Try in my look')}</Button>
        <Button secondary onPress={()=>favorite(detail)}>{copyText(favoriteSet.has(detail.id)?'Remove favorite':'Save favorite')}</Button>
        {passTier(detail)&&<Button secondary onPress={()=>{setCategory('rewards');setDetail(null);}}>{copyText('Milestone rewards')}</Button>}
      </View>}
    </Dialog>
    <Dialog visible={reviewOpen} title={copyText('Review your look')} onClose={()=>setReviewOpen(false)} wide>
      <View testID="store-look-review" style={{gap:14}}>
        {renderLook(Math.max(120, Math.min(220, width - 120, height - 510)))}
        <Copy small muted>{copyText('Preview only · not equipped')}</Copy>
        {replaceLook&&<Copy small muted>{copyText('This saved look replaces your current outfit. Unlisted slots return to their defaults.')}</Copy>}
        {selected.map(item=><Row key={item.id}><View style={{flex:1,gap:3}}><Copy>{item.name}</Copy><Copy small muted>{copyText(KIND_LABELS[item.kind])}</Copy></View><Copy small>{owned.has(item.id)?copyText('Owned'):priceLabel(item.price)}</Copy><Button secondary compact disabled={pending} label={`${copyText('Remove from look')}: ${item.name}`} onPress={()=>setTryOn(old=>{const next={...old};delete next[item.kind];return next;})}>×</Button></Row>)}
        <Copy style={{fontWeight:'700'}}>{copyText('Total')}: {priceLabel(lookCost)}</Copy>
        <Copy small muted>{copyText('Only new items are charged. Owned items are free to equip.')}</Copy>
        <Button testID="store-apply-look" disabled={!selected.length||balance===undefined||lookCost>balance||pending||!p.network} onPress={applyLook}>{lookCost===1?copyText('Buy & wear · 1 token'):lookCost?copyText('Buy & wear · {price} tokens',{price:lookCost}):copyText('Wear look')}</Button>
        {balance!==undefined&&lookCost>balance&&<Copy small muted>{shortfallLabel(lookCost-balance)}</Copy>}
      </View>
    </Dialog>
  </View>;
}
const s = StyleSheet.create({
  newBadge:{position:'absolute',top:42,right:12,zIndex:1,fontSize:10,lineHeight:14,color:colors.accent,backgroundColor:'#283518',paddingHorizontal:7,paddingVertical:2,borderRadius:5},
  equippedHeader:{flexDirection:'row',alignItems:'center',gap:8,minHeight:36},
  equippedCount:{fontSize:11,color:colors.muted,fontVariant:['tabular-nums']},
  equippedRow:{flexDirection:'row',alignItems:'center',gap:8,paddingVertical:8,borderTopWidth:1,borderColor:colors.border},
  equippedIcon:{width:32,height:36,alignItems:'center',justifyContent:'center'},
  equippedRemove:{width:28,minHeight:40,alignItems:'center',justifyContent:'center',borderRadius:8},
  equippedEmpty:{borderTopWidth:1,borderColor:colors.border,paddingTop:10},
  tools:{gap:10,paddingVertical:4}, collectionCard:{gap:12,padding:18,minWidth:0},
  collectionArtwork:{alignItems:'center',gap:14,paddingVertical:16},
  panel: {gap: 12}, page: {padding: 0, paddingBottom: 40, gap: 24, width: '100%', alignSelf: 'stretch'},
  layout: {gap: 24, alignItems: 'flex-start'}, sidebar: {gap: 16, flexShrink: 0}, catalog: {flex: 1, gap: 14, minWidth: 0, width: '100%'},
  wallet: {gap: 8, padding: 14}, balance: {fontSize: 36, fontWeight: '800', color: colors.accent, fontVariant: ['tabular-nums']},
  mobileSummary:{padding:14,gap:12},
  preview: {alignItems: 'center', gap: 12, padding: 14, borderRadius:18},
  previewHeader:{width:'100%',flexDirection:'row',alignItems:'center',justifyContent:'space-between',gap:5},
  lookStatus:{fontSize:10,fontWeight:'700'},
  previewStage:{width:'100%',paddingVertical:14,alignItems:'center',justifyContent:'center',backgroundColor:'#111725',borderRadius:12,overflow:'hidden'},
  previewHalo:{position:'absolute',width:120,height:120,borderRadius:60,backgroundColor:'#232c40'},
  lookTags:{flexDirection:'row',flexWrap:'wrap',justifyContent:'center',gap:5,width:'100%'},
  lookTag:{borderWidth:1,borderColor:colors.border,borderRadius:6,paddingHorizontal:6,paddingVertical:3,maxWidth:'100%',backgroundColor:'#1c2434'},
  lookTagText:{fontSize:10,lineHeight:15,color:colors.muted},
  previewNote:{fontSize:11,lineHeight:17,textAlign:'center'},
  previewWallet:{width:'100%',paddingTop:12,borderTopWidth:1,borderColor:colors.border,gap:4}, avatarImage: {width: '100%', height: '100%'},
  name: {fontSize: 17, textAlign: 'center'}, tabs: {flexDirection: 'row', flexWrap: 'wrap', gap: 8},
  filters: {flexDirection: 'row', gap: 6, paddingBottom:2},
  rarityBar:{flexDirection:'row',flexWrap:'wrap',gap:6},
  rarityButton:{height:36,flexGrow:1,paddingHorizontal:10,borderWidth:1,borderColor:colors.border,borderRadius:10,backgroundColor:colors.surface,flexDirection:'row',gap:6,alignItems:'center',justifyContent:'center'},
  raritySelected:{borderColor:colors.accent,backgroundColor:'#283518'},
  rarityText:{fontSize:12,fontWeight:'700',color:colors.text,flexShrink:1},
  rarityCount:{fontSize:11,fontWeight:'700',color:colors.muted,fontVariant:['tabular-nums']},
  search: {borderWidth: 1, borderColor: colors.border, borderRadius: 12, padding: 13, color: colors.text, fontSize: 15, backgroundColor: colors.surface},
  grid: {flexDirection: 'row', flexWrap: 'wrap', gap: 14, width: '100%'},
  item: {padding: 12, gap: 8, borderRadius: 18, minWidth: 0}, worn: {borderColor: colors.accent}, trying: {borderColor: colors.blue},
  itemTop: {flexDirection: 'row', justifyContent: 'space-between', gap: 3, minHeight: 18}, sample: {height: 112, justifyContent: 'center', alignItems: 'center'},
  picture: {width: 108, height: 108, borderRadius: 54, backgroundColor: '#f8f3e7'}, itemName: {color: colors.text, fontSize: 16, fontWeight: '700', textAlign: 'center', minHeight: 36},
  itemFoot: {gap: 8, marginTop: 'auto', minHeight:112}, nameSample: {fontSize: 23}, shortfall: {fontSize: 11, lineHeight:16, minHeight:16, textAlign: 'center'},
});
