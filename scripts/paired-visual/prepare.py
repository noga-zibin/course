"""Build only in the disposable visual CI checkout."""
import base64
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from PIL import Image, ImageDraw

assert os.environ.get('GITHUB_ACTIONS') == 'true'
portal = Path('frontends/portal')
here = Path(__file__).parent
cases = Path('scripts/site-visual/components.tsx').read_text()
# A separate closure per scenario keeps the component fixture's mock services
# scoped to their original state even if a promise resolves after unmount.
imports = re.findall('^import .*$', cases, re.M)
cases = re.sub('^import .*$', '', cases, flags=re.M)
cases = cases[cases.index('const context='):].replace('location.origin', "'http://127.0.0.1:8734'")
# Paired already owns the screen-level provider. A second provider inside
# its padded safe area would return zero insets to native modal windows.
cases = cases.replace('<SafeAreaProvider>', '').replace('</SafeAreaProvider>', '')
cases = cases.replace('export default function Cases','function Cases').replace('window.innerHeight','Dimensions.get("window").height')
cases = cases.replace("const canvas=document.createElement('canvas');", '/* canvas */')
start = cases.index('/* canvas */')
end = cases.index('const cells=', start)
cases = cases[:start]+cases[end:]
icon = Image.new('RGBA',(32,32))
for rect in [(2,13,29,18),(13,2,18,29)]:
    ImageDraw.Draw(icon).rectangle(rect,fill='#79eac2')
# Simulate a connection loss after the user has opened the confirmation.
cases = cases.replace('function EdgeState({mode,p,match}){', '''function EdgeState({mode,p,match}){
  const [online,setOnline]=React.useState(true);
  React.useEffect(()=>{
    if(mode!=='edit-disconnect')return;
    globalThis.reviewDisconnect=()=>setOnline(false);
    return ()=>{delete globalThis.reviewDisconnect;};
  },[mode]);''').replace("network:mode!=='undo-offline'", "network:online&&mode!=='undo-offline'")
cases = cases.replace("if(mode==='analytics-loading')return pending();",
    "if(mode==='analytics-loading')return pending();if(mode==='analytics-error')throw Error('Analytics unavailable');")
def png(im):
    buf = io.BytesIO()
    im.save(buf,format='PNG')
    return 'data:image/png;base64,'+base64.b64encode(buf.getvalue()).decode()
# Show the actual older result and its actions even on a short phone.
record_scroll='<ScrollView><PageContent page={guest?'
assert cases.count(record_scroll)==1
cases=cases.replace(record_scroll, """<ScrollView ref={record?globalThis.reviewRecord:undefined}>
        <PageContent page={guest?""")
# The fixture's vertical wrappers aren't app controls. Android can paint
# a fading scroll thumb here for another second after the first layout.
cases = cases.replace('<ScrollView', "<ScrollView showsVerticalScrollIndicator={Platform.OS!=='android'}")
cases = cases.replace('const viewport=React.useMemo(()=>new CatalogViewport(()=>null),[]);',
    '''const viewport=React.useMemo(()=>new CatalogViewport(()=>null),[]);
    React.useLayoutEffect(()=>viewport.resize(Dimensions.get('window').height),[viewport]);''')
cases = cases.replace("record||removed?[]:[local]", "record||removed?[]:mode==='two'?[local,{...local,id:'other'}]:[local]")
cases = cases.replace("'unlink','edit','region'", "'unlink','edit','edit-offline','edit-disconnect','region'").replace("network:online&&mode!=='undo-offline'", "network:online&&mode!=='edit-offline'&&mode!=='undo-offline'")
cases = cases.replace('canvas.toDataURL()',json.dumps(png(icon)))
backgrounds = json.loads(Path('static/backgrounds/catalog.json').read_text())
for bg in backgrounds:
    with Image.open(Path('static/backgrounds')/bg['file']) as im:
        im.thumbnail((512,320))
        bg['uri'] = png(im)
animals = {}
for name in ('ant','bat','bee','butterfly','canary','snow-leopard','red-panda','leafy-seadragon','sugar-glider'):
    data = subprocess.check_output(['git','show','df0eea39676a51127702ed711e67b5314cdb3a06:static/avatars/shop/'+name+'.png'])
    animals[name] = png(Image.open(io.BytesIO(data)))
cases = cases.replace("'/static/backgrounds/'+backgrounds[index].file","backgrounds[index].uri")
cases = cases.replace("'/static/avatars/shop/'+animal+'.png'","require('./animals.json')[animal]")
# Account settings use literal URLs, unlike the rotating profile gallery.
# The paired clients have no avatar server. Use the same bundled artwork.
for animal in ('ant','bat'):
    url=f"'/static/avatars/shop/{animal}.png'"
    assert url in cases
    cases=cases.replace(url, f"require('./animals.json').{animal}")
(portal/'visual-backgrounds.json').write_text(json.dumps(backgrounds))
(portal/'animals.json').write_text(json.dumps(animals))
(portal/'pairedCases.tsx').write_text('\n'.join(imports)+"""
import {Dimensions,Platform} from 'react-native';
export function createCases(state,expectedInviteClock:Record<string,number>|null=null){
"""+cases+"""
  context.expectedInviteClock=expectedInviteClock;
  // Configure this instance before rendering. ChatState inherits context.p
  // through PlatformState, independently of how it builds the room roster.
  if(state.startsWith('platform-chat-')){
    Object.assign(context.p,{authConfig:{google_client_id:'visual-fixture'}});
  }
  return Cases;
}
""")
# Register the actual press callbacks. The visual client does not simulate
# operating system input. The separate chat journeys exercise real keyboards.
for name in ['components','Daily','Badges','ContactSelection','AccountDialog','PhoneCountryPicker','Store','Chats','screens','AvatarPicker','GameSearch','MatchReactions','Analytics','GameVote','ProfileBackdrop']:
    path=portal/'src/ui'/(name+'.tsx')
    data=path.read_text()
    if name=='ContactSelection':
        data=data.replace('<Pressable key={index}', '<Pressable testID={`contact-${index}`} key={index}')
    if name=='ProfileBackdrop':
        backdrop='<Image testID="profile-backdrop-image"'
        assert data.count(backdrop)==1
        data=data.replace(backdrop,backdrop+' onLoad={globalThis.reviewBackdrop(picture)}')
    data=re.sub(r'<(/?)Pressable([\s>])',r'<\1ReviewPressable\2',data)
    if name=='screens':
        invite_dialog="{onlineSetup&&!solo&&<Dialog visible avoidKeyboard"
        assert data.count(invite_dialog)==1
        data=data.replace(invite_dialog,invite_dialog+' scrollRef={globalThis.reviewInviteScroll}')
        # A resting horizontal match row can still flash its Android thumb
        # during deletion updates, independently of the outer scroll view.
        carousel='testID={testID} horizontal '
        assert data.count(carousel)==1
        data=data.replace(carousel,carousel+"showsHorizontalScrollIndicator={Platform.OS!=='android'} ")
    if name=='Badges':
        tier="testID={'pass-tier-'+b.id}"
        assert data.count(tier)==1
        data=data.replace(tier,tier+' onLayout={globalThis.reviewBadge(b.id)}')
    if name=='Store':
        data=data.replace('<TextInput accessibilityLabel=', '<ReviewInput accessibilityLabel=')
        equipped_row='<View key={kind} style={s.equippedRow}>'
        avatar_art='<StoreGridImage source={{uri}} accessibilityLabel={label}'
        item_sample='style={[s.sample,{height:small?92:124}]}'
        assert data.count(equipped_row)==data.count(avatar_art)==data.count(item_sample)==1
        data=data.replace(equipped_row, '<View key={kind} style={s.equippedRow} '
            'onLayout={globalThis.reviewEquippedItem(item.id)}>')
        data=data.replace(avatar_art, avatar_art+' onLoad={globalThis.reviewStoreArtwork(label)}')
        data=data.replace(item_sample, item_sample+' onLayout={globalThis.reviewStoreSample?.(item.id)}')
    if name=='AccountDialog':
        # The account form already owns the scroll ref it uses to reveal
        # login controls. Observe that ref instead of replacing it.
        account_scroll='scrollRef={loginScroll}'
        assert data.count(account_scroll)==1
        data=data.replace(account_scroll,'scrollRef={globalThis.reviewDialog=loginScroll}')
    if name=='PhoneCountryPicker':
        country_search="<Field label={copyText('Search countries or regions')}"
        assert data.count(country_search)==1
        data=data.replace(country_search, country_search+' onLayout={globalThis.reviewCountrySearch}')
    if name=='components':
        profile_card='<View testID={testID} style={[styles.card, style]}'
        assert data.count(profile_card)==1
        data=data.replace(profile_card,profile_card+
            " onLayout={testID==='account-profile-card'?globalThis.reviewAccountCard:undefined}")
        # Capture the resting dialog without Android's fading scroll indicator.
        dialog_scroll="ref={scrollRef} testID={web?'portal-dialog-scroll':undefined}"
        assert data.count(dialog_scroll)==1
        data=data.replace(dialog_scroll,dialog_scroll+" showsVerticalScrollIndicator={Platform.OS!=='android'}")
        data=data.replace('<Modal visible=', '<ReviewModal visible=').replace('</Modal>', '</ReviewModal>')
        data=data.replace('<TextInput {...props}', '<ReviewInput {...props}')
    path.write_text("import {ReviewPressable,ReviewInput,ReviewModal} from '../../controls';\n"+data)

path=portal/'src/ui/RecipientPicker.tsx'
data=path.read_text()
recipient_group='<View key={label} style={{gap: 6}}>'
recipient_toggle='<Button compact secondary onPress={() => toggle(person)}>'
assert data.count(recipient_group)==data.count(recipient_toggle)==1
# Both Ada and Bea have a Select button. Keep their real handlers and labels.
data=data.replace(recipient_toggle,recipient_toggle.replace('<Button ', '<Button testID={"recipient-"+person.id} '))
path.write_text(data.replace(recipient_group,
    '<View key={label} style={{gap: 6}} onLayout={globalThis.reviewRecipientGroup(label)}>'))

for file in ('controls.tsx','paired.tsx','extra.tsx','cases.json'):
    shutil.copy(here/file,portal/file)
(portal/'index.ts').write_text("import {registerRootComponent} from 'expo';import Paired from './paired';registerRootComponent(Paired);\n")
# The feedback pages construct a concrete client internally rather than taking
# one from context. Use a local adapter in this export only.
# Never send reports from the visual fixture. Keep the production forms
# and their consent / success / retry transitions.
for name in ['Build','BugReporter']:
    path=portal/'src/ui'/(name+'.tsx')
    data=path.read_text()
    submit='portalBugReports(p.baseUrl,p.account,p.locale).submit('
    assert submit in data
    path.write_text(data.replace(submit,'p.actions.reviewSubmit('))
path=portal/'src/ui/AutomaticReports.tsx'
data=path.read_text().replace('void automaticChoice(scope,client).then(',
    "void (id==='automatic'?Promise.resolve(true):automaticChoice(scope,client)).then(")
data=data.replace('await changeAutomaticChoice(scope,!choice.allowed,client);',
    "if(id==='automatic')throw Error('Storage unavailable');await changeAutomaticChoice(scope,!choice.allowed,client);")
path.write_text(data)
path=portal/'src/ui/PrivacyDialog.tsx'
data=path.read_text().replace('void Linking.openURL(url).catch(',
    "void Promise.reject(Error('This link could not be opened.')).catch(")
data=data.replace('<Text key={index} accessibilityRole="link"', '<ReviewLink key={index} accessibilityRole="link"').replace('</Text>:part;', '</ReviewLink>:part;')
path.write_text("import {ReviewLink} from '../../controls';\n"+data)
path=portal/'src/ui/Build.tsx'
path.write_text(path.read_text().replace('new PortalApi(p.baseUrl,()=>p.locale)', 'p.actions'))
path=portal/'src/ui/BugReporter.tsx'
path.write_text(path.read_text().replace('function BugReportForm(', 'export function BugReportForm('))
shutil.copy(here/'service.ts',portal/'service.ts')
# Keep the two connecting screens. Subsequent actions have two participants
# with synthetic camera surfaces. Exercise the real WebView placement and
# native profile overlay without a network, camera, microphone or signaling.
path=portal/'src/ui/CallOverlay.tsx'
data=path.read_text().replace("require('../../../../static/shared/call-engine.js')",
    """({start:({changed,onConnectionStatus})=>{
      if(globalThis.reviewConnected){changed({sample:null,peer:null});onConnectionStatus('connected');}
      return {mute(){},camera(enabled){globalThis.reviewCamera=enabled;},close(){}};
    }})""")
assert 'globalThis.reviewConnected' in data
path.write_text(data)
paint="linear-gradient(145deg,#195962 50%,#27517b 50%)"
path=portal/'src/platform/call-media.tsx'
path.write_text(path.read_text().replace("objectFit:'cover'", "objectFit:'cover',background:local&&!globalThis.reviewCamera?'black':'"+paint+"'"))
html=Path('static/call-media.html').read_text()
html=re.sub(r'<meta http-equiv=.*$', '', html,flags=re.M)
html=re.sub(r'<script.*?</script>', '', html)
media=Path('static/shared/native-call.js').read_text()
media=re.sub(r'const video=tile.firstElementChild;.*$', "if(options.video)tile.firstElementChild.style.background='"+paint+"';", media,flags=re.M)
assert paint in media
media=media.replace('position();}',"""position();
  if(layout.nativeLabels&&tiles.size===2&&[...tiles.values()].every(tile=>tile.lastElementChild.hidden&&tile.offsetWidth>0))
    requestAnimationFrame(()=>requestAnimationFrame(()=>post({type:'painted',compact:layout.compact})));
  }""")
assert "type:'painted'" in media
markup={}
for mode in ('connecting','connected'):
    # The camera switch can be tapped before the WebView has started.
    # Model both the initial media choice and subsequent control messages.
    stub="""window.BuildPlayCall={start(o){
      const camera=enabled=>{
        if(o.video)document.querySelector('video').style.background=enabled?'%s':'black';
      };
      %s
      return {close(){},mute(){},camera};
    }};"""%(paint,"o.changed({sample:{},peer:{}});camera(o.cameraEnabled);" if mode=='connected' else "")
    markup[mode]={'html':html.replace('</body>', '<script>'+stub+media+'</script></body>')}
(portal/'media.json').write_text(json.dumps(markup))
path=portal/'src/ui/CallOverlay.native.tsx'
data=path.read_text()
data=re.sub(r'source=\{\{uri:url\}\} originWhitelist=.*$',"""source={require('../../media.json')[globalThis.reviewConnected?'connected':'connecting']} originWhitelist={['*']}""",data,flags=re.M)
data=data.replace("if(Platform.OS==='android'){","if(false){")
data=data.replace("if(msg.type==='ready'){","if(msg.type==='painted'){globalThis.reviewPainted=msg.compact;return;}if(msg.type==='ready'){")
data=data.replace('void api.request(\'DELETE\',path,undefined,account).catch(()=>{});','void 0;')
assert 'reviewConnected' in data and 'reviewPainted' in data and "if(false){" in data
path.write_text(data)
path=portal/'src/ui/CallIdentity.tsx'
data=path.read_text().replace('return <PlayerIdentity','''React.useLayoutEffect(()=>{
    if(profile?.frame==='frame-tide'&&profile?.background&&label==='Ada')globalThis.reviewIdentity=compact;
  },[profile,compact,label]);
  return <PlayerIdentity''')
assert 'reviewIdentity' in data
path.write_text(data)
# Avoid live requests inside the in-app reader. The same HTML from our
# disposable backend is served to WebKit and embedded in the native WebView.
path=portal/'src/ui/PublicPageDialog.native.tsx'
data=path.read_text().replace('source={{uri}}',
    "source={{html:require('../../reader.json')[page.id.slice(1)]}} onLoad={()=>{globalThis.reviewPageLoaded=page.id;}}")
assert 'globalThis.reviewPageLoaded' in data
path.write_text(data.replace('if(url===uri)', "if(url==='about:blank'||url===uri)"))
# Bind this signal to the sized plot, which only mounts after data and
# the graph's measured width are available. The loading card has no plot.
path=portal/'src/ui/Analytics.tsx'
data=path.read_text().replace('function AcquisitionTables(', 'export function AcquisitionTables(')
chart='{width>0&&<View pointerEvents="none"><Svg width={width} height={240}>'
assert data.count(chart)==1
path.write_text(data.replace(chart,chart.replace('<View ', '<View onLayout={globalThis.reviewChart(data.series.length)} ')))

# Isolate the account permission requests in visual fixtures too.
path=portal/'src/core/bug-report-outbox.ts'
path.write_text(path.read_text().replace('if(!account)return undefined;',
    'if(!account)return undefined; return {read:async()=>({}),change:async()=>({})};'))
path=portal/'src/ui/AIConsent.tsx'
path.write_text(path.read_text().replace('void client.read().then(value',
    "void (account.id==='sharing'?Promise.resolve({build:'allow:demo'}):account.id==='sharing-error'?Promise.reject(Error('Unavailable')):client.read()).then(value"))
# Extract the inline fragments used by App without starting authentication
# and background services for a simulated invitation.
app=(portal/'src/App.tsx').read_text()
invite=next(line.strip() for line in app.splitlines() if line.strip().startswith('{pendingInvite&&!p.account&&invitePreview?.usable&&'))
# Match the invitation-aware loading view independently of the startup guards.
loading_views=re.findall(r'\?\s*(<View style=\{s\.loading\}>.*?\{loadingInvite\?.*?</View>)',app)
assert len(loading_views)==1, 'Expected one invitation-aware loading view in App.tsx'
loading=loading_views[0]
storage=next(line.strip() for line in app.splitlines() if line.strip().startswith('{p.storageError &&'))
(portal/'entryState.tsx').write_text("""
import React from 'react';
import {View,ActivityIndicator} from 'react-native';
import {Button,Card,Title,Copy,Notice,Row,colors} from './src/ui/components';
import {copyText} from './src/platform/i18n';
export function EntryState({state}){
  const pendingInvite='sample',invitePreview={usable:true},loadingInvite=false;
  const p={account:null,storageError:'Device storage is unavailable.'};
  const s={loading:{minHeight:300,alignItems:'center',justifyContent:'center',gap:20}};
  return state==='invitation'?<>"""+invite+"""</>:state==='storage'?<>"""+storage+"""</>:"""+loading+""";
}
""")

# Pin only the fixture data and corresponding calendar readers. Keep native
# scheduling, network timeouts, measurement and animation clocks running.
for relative in ('service.ts','extra.tsx','pairedCases.tsx','src/ui/Chats.tsx','src/ui/ChatTranscript.tsx',
                 'src/ui/AccountDeletion.tsx','src/core/account-deletion.ts',
                 'src/ui/TurnClock.tsx','src/ui/Analytics.tsx'):
    path=portal/relative
    data=path.read_text()
    fixed='new Date(2026,11,19,10,15,0)'
    data=data.replace('new Date()',fixed).replace('Date.now()',fixed+'.getTime()')
    data=data.replace('const session='+fixed+'.getTime();','const session=Date.now();')
    path.write_text(data)

# Observe both trusted drawer actions in the native fixture. The normal menu
# can paint before its separately laid-out footer reaches the compositor.
path=portal/'src/ui/PortalHeader.tsx'
data=path.read_text()
drawer_row='<Pressable testID={`header-${kind}`} accessibilityRole="button" accessibilityLabel={label}'
assert data.count(drawer_row)==1
path.write_text(data.replace(drawer_row, drawer_row+' onLayout={globalThis.reviewDrawerRow?.(kind)}'))

# The menu and the board can both mount without the details dialog.
# Observe the actual payout row and the clock rendered by its effect.
path=portal/'src/ui/MatchStage.tsx'
data=path.read_text()
payout='<Copy style={{color:colors.accent}}>{copyText("Your payout:")} {tokenCountLabel(match.token_payouts'
assert data.count(payout)==1
path.write_text(data.replace(payout, payout.replace('<Copy ', '<Copy onLayout={globalThis.reviewPayout} ')))
path=portal/'src/ui/TurnClock.tsx'
data=path.read_text()
marker="  if(!Number.isFinite(expires)||!clock)return null;"
assert data.count(marker)==1
path.write_text(data.replace(marker,
    "  useEffect(()=>{if(clock&&!compact)globalThis.reviewClock?.(clock);},[clock,compact]);\n"+marker))

# Challenge and streak countdowns use UTC deadlines. Pin the clock read on
# mount as well as the interval tick, without changing the system timers.
path=portal/'src/ui/Countdown.tsx'
data=path.read_text()
assert 'useState(Date.now)' in data and 'setNow(Date.now())' in data
path.write_text(data.replace('useState(Date.now)', 'useState(Date.UTC(2026,11,19,10,15))')
                    .replace('setNow(Date.now())', 'setNow(Date.UTC(2026,11,19,10,15))'))

# Build and approvals use the shared formatter's default day. Without
# this the same fixture switches to "Yesterday" partway through a run.
path=Path('static/shared/activity-timestamp.js')
data=path.read_text()
assert 'today = calendarDay(new Date())' in data
path.write_text(data.replace('today = calendarDay(new Date())', 'today = calendarDay('+fixed+')'))

# Keep the three reactions visible while the OS is busy. Do not change
# the animation or the production lifetime of reaction chips.
path=portal/'src/core/reactions.ts'
data=path.read_text()
assert 'REACTION_DISPLAY_MS = 4000;' in data
path.write_text(data.replace('REACTION_DISPLAY_MS = 4000;', 'REACTION_DISPLAY_MS = 60000;'))

# The overlay mounts empty. Observe each chip after the incoming reaction
# effect has populated it, preserving the platform’s own animation behavior.
path=portal/'src/ui/MatchReactions.tsx'
data=path.read_text()
chip='<ReviewPressable style={styles.chip}'
assert data.count(chip)==1
path.write_text(data.replace(chip,chip+''' onLayout={event=>{
  const {width,height}=event.nativeEvent.layout;
  if(width>0 && height>0)globalThis.reviewReactions.add(reaction.id);
}}'''))

# Freeze only the visible countdown and its corresponding control. The
# renderer also uses real elapsed time for board motion and input locks.
path=portal/'src/game/GameRenderer.tsx'
data=path.read_text()
start=data.index('function DeadlineButton(')
end=data.index('const styles=StyleSheet.create',start)
clock=data[start:end].replace('useState(Date.now)', 'useState('+fixed+'.getTime())')
path.write_text(data[:start]+clock.replace('Date.now()', fixed+'.getTime()')+data[end:])

# Capture the real reduced-motion rendering on the simulators as on WebKit.
for relative in ['src/ui/CosmeticName.tsx','src/ui/CosmeticFrame.tsx','src/game/GameRenderer.tsx']:
    path=portal/relative
    data=path.read_text()
    assert 'AccessibilityInfo.isReduceMotionEnabled()' in data
    path.write_text(data.replace('AccessibilityInfo.isReduceMotionEnabled()', 'Promise.resolve(true)'))

# The playback controls can advance before the board. Use the same painted
# position as the caption so a previous move cannot satisfy waitForStep.
path=portal/'src/ui/Walkthrough.tsx'
data=path.read_text()
marker="  const positionReady = current !== null && paintedMove === current.moveCount && !animating;"
assert data.count(marker)==1
path.write_text(data.replace(marker,marker+'''
  useEffect(()=>{
    globalThis.reviewWalkthrough(current&&!busy&&positionReady ? {
      step:current.index+1,move:current.moveCount,finished,speed
    } : null);
  },[current,busy,positionReady,speed,finished]);'''))

# Confirm that both account choices decoded before capturing their frames.
path=portal/'src/ui/AvatarPicker.tsx'
data=path.read_text()
avatar='<Image source={{uri: absolute(entry.picture_url)}}'
assert data.count(avatar)==1
data=data.replace(avatar,avatar+' onLoad={globalThis.reviewAvatar(entry.picture_url)}')
# WebKit now renders a paced <img> grid. Bind the observer at render time
# and keep the real success callback that advances the queue. An error also
# advances the queue, but must never count as a decoded picture.
loaded='onLoad={() => finish(index)}'
assert data.count(loaded)==1
path.write_text(data.replace(loaded,'onLoad={globalThis.reviewAvatar(entry.picture_url, () => finish(index))}'))

# These asynchronous views can be one screen behind the action registry
# on a busy simulator. Observe the actual layout of the requested stage.
path=portal/'src/ui/GameVote.tsx'
data=path.read_text()
for marker, stage in [
    ('<Copy small testID="game-rating-label"', 'summary'),
    ('<View testID="game-vote-card"', 'prompt'),
    ("{stage === 'thanks' && <Copy muted", 'thanks'),
]:
    assert data.count(marker)==1
    data=data.replace(marker, marker+' onLayout={globalThis.reviewRating.'+stage+'}')
path.write_text(data)

# Observe each board's own rows or empty message before changing tabs.
path=portal/'src/ui/Leaderboard.tsx'
data=path.read_text()
rank='<Copy style={s.rank}>{index + 1}'
weekly='<Copy style={s.rank}>{row.rank'
weekly_empty="""<Copy muted>{copyText('No points yet this week.')}"""
empty='if (data.entries.length === 0) return <Copy muted'
rules="""<Copy>{copyText('Global shows up to 20 players."""
assert data.count(rank)==data.count(weekly)==data.count(weekly_empty)==data.count(empty)==data.count(rules)==1
data=data.replace(rules,rules.replace('<Copy>', '<Copy onLayout={globalThis.reviewRankingRules}>'))
data=data.replace(weekly, """<Copy style={s.rank}
  onLayout={globalThis.reviewRank('weekly',row.rank-1,row.display_name)}>{row.rank""")
data=data.replace(weekly_empty,weekly_empty.replace('<Copy ', """<Copy onLayout={globalThis.reviewEmptyBoard('weekly')} """))
data=data.replace(empty,empty+' key={scope} onLayout={globalThis.reviewEmptyBoard(scope)}')
path.write_text(data.replace(rank, '''<Copy style={s.rank} key={scope}
  onLayout={globalThis.reviewRank(scope,index,entry.user_id)}>{index + 1}'''))

# A disabled or absent Claim action alone does not prove that the claimed
# milestone has appeared. Require its actual label to lay out.
path=portal/'src/ui/Streak.tsx'
data=path.read_text()
claimed="<Copy small muted>{copyText('Claimed')}</Copy>"
assert data.count(claimed)==1
path.write_text(data.replace(claimed,claimed.replace('<Copy ', '<Copy onLayout={globalThis.reviewClaimed} ')))

# Changing the day replaces the rows without necessarily resizing the
# dialog. Observe layout for the first player on the requested board.
path=portal/'src/ui/DailySeed.tsx'
data=path.read_text()
entry='<View key={entry.user_id} style='
assert data.count(entry)==1
path.write_text(data.replace(entry, '''<View key={board.date+entry.user_id}
  onLayout={entry.rank===1?globalThis.reviewStandings(board.date):undefined} style='''))
# A chat can first render the inbox, then the room, then the search results.
# Observe layout of error notices and the saved-match deletion receipt.
path=portal/'src/ui/components.tsx'
notice='<View role={role} style={[styles.notice,'
notice_text='<Copy style={[{flex: 1}, error && {color: colors.error}]}>{children}</Copy>'
data=path.read_text()
assert data.count(notice)==data.count(notice_text)==1
data=data.replace(notice_text,notice_text.replace('<Copy ','''<Copy
    testID={globalThis.reviewInviteScroll&&error?'review-invite-error':undefined} '''))
path.write_text(data.replace(notice,'''<View onLayout={event=>{
    const {width,height}=event.nativeEvent.layout;
    if((error || message==='Deleted 1 match.') && width>0 && height>0)globalThis.reviewNotice=message;
  }} role={role} style={[styles.notice,'''))
# Wait for populated inbox rows and the conversation's own scroll view.
# The inbox preview and the player's public appearance resolve separately.
path=portal/'src/ui/PlayerIdentity.tsx'
data=path.read_text()
avatar='<Image testID="player-picture"'
assert data.count(avatar)==1
path.write_text(data.replace(avatar,avatar+' onLoad={globalThis.reviewProfile(presence,profile,stacked,size)}'))

path=portal/'src/ui/Chats.tsx'
data=path.read_text()
assert data.count('testID="chat-transcript"')==1
loading="<Copy muted>{copyText('Loading…')}</Copy>"
assert data.count(loading)==1
data=data.replace(loading,loading.replace('<Copy muted','<Copy muted onLayout={globalThis.reviewRoster}'))
data=data.replace('onContentSizeChange={(_width,height)=>{',
                  'onContentSizeChange={(_width,height)=>{if(height>0)globalThis.reviewThread=true;')
preview='<Copy muted numberOfLines={2} style={{flex:1}}>{preview}</Copy>'
bubble="i.kind==='text'?<Copy selectable"
assert data.count(preview)==1 and data.count(bubble)==1
data=data.replace(preview, preview.replace('<Copy ', '<Copy onLayout={globalThis.reviewPreview(preview,messageKey(i))} '))
data=data.replace(bubble, bubble+' onLayout={i===latest?globalThis.reviewLatest(i.text,messageKey(i)):undefined}')
assert 'globalThis.reviewThread=true' in data
path.write_text(data)

# Keep UIKit's real spinners in their stopped, visible state. Their tint,
# bounds and surrounding copy stay in the pixel comparison. Android already
# disables animations in the emulator. WebKit pauses CSS in web.cjs.
for relative in ['entryState.tsx', 'src/ui/LoadingSpinner.tsx', 'src/ui/MatchStage.tsx']:
    path=portal/relative
    data=path.read_text()
    assert '<ActivityIndicator ' in data
    path.write_text("import {Platform as CapturePlatform} from 'react-native';\n"+
        data.replace('<ActivityIndicator ','''<ActivityIndicator
          {...(CapturePlatform.OS==='ios'?{animating:false,hidesWhenStopped:false}:{})} '''))
