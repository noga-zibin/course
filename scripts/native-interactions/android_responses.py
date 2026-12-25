"""Physical input, AOSP frame timestamps, verified moves and optional Simpleperf stacks."""
import argparse,json,re,subprocess,time
from pathlib import Path
from xml.etree import ElementTree
from android import Device,BOARD,center
from response_frames import destination,response,spent_die_feedback
from response_store import verify

def control(d,label):
    for i in range(5):
        try:
            d.adb('shell','uiautomator dump --compressed /sdcard/buildplay-response.xml >/dev/null')
            tree=ElementTree.fromstring(d.adb('shell','cat','/sdcard/buildplay-response.xml'))
        except (subprocess.CalledProcessError,ElementTree.ParseError):
            time.sleep(.4)
            continue
        if any(n.get('package')=='android' and n.get('text')=="Quickstep isn't responding" for n in tree.iter('node')):
            close=next((n for n in tree.iter('node') if n.get('text')=='Close app'),None)
            if close is not None:
                d.adb('shell','cmd','input','tap',*center(tuple(map(int,re.findall(r'-?\d+',close.get('bounds'))))))
                continue
        for n in tree.iter('node'):
            if label in (n.get('content-desc'),n.get('text'),(n.get('resource-id') or '').split('/')[-1]):
                bounds=tuple(map(int,re.findall(r'-?\d+',n.get('bounds'))))
                if len(bounds)==4 and bounds[0]<bounds[2] and bounds[1]<bounds[3]:
                    return bounds
        time.sleep(.3)
    raise RuntimeError('Missing '+label)

def board_input(d,b,action,density,tap_ms):
    # The history strip and game status can change the stage's layout.
    left,top,right,bottom=control(d,BOARD)
    scale=min((right-left)/b['width'],(bottom-top)/b['height'])
    def project(v):
        return (round((left+right)/2+(v['x']-b['x']-b['width']/2)*scale),
                round((top+bottom)/2+(v['y']-b['y']-b['height']/2)*scale))
    p=project(action['at'])
    if 'to' in action:
        x,y=project(action['to'])
        y+=round(min(54*density,action['lift']*scale*.6+22*density,(bottom-top)/3))
        command=f'swipe {p[0]} {p[1]} {x} {y} 530'
    else:
        command=tap_command(p,tap_ms)
    return p,command,project(action['spentDie']) if 'spentDie' in action else None

def tap_command(p,duration):
    return f'swipe {p[0]} {p[1]} {p[0]} {p[1]} {duration}' if duration else f'tap {p[0]} {p[1]}'

def run(args):
    d=Device(args.serial);pkg=args.package
    if d.adb('shell','getprop','ro.kernel.qemu')!='1':raise RuntimeError('Requires a disposable emulator')
    d.adb('root');d.adb('wait-for-device');d.adb('shell','am','force-stop',pkg)
    dims=tuple(map(int,re.findall(r'\d+',d.adb('shell','wm','size').splitlines()[-1])))
    density=int(re.findall(r'\d+',d.adb('shell','wm','density').splitlines()[-1])[-1])/160
    directory='/data/user/0/'+pkg+'/files/BuildPlayShared'
    uid=d.adb('shell','stat','-c','%u:%g','/data/user/0/'+pkg)
    cases=json.loads((args.fixtures/'scenarios.json').read_text())
    if args.followup_gap_ms is not None:
        if args.followup_gap_ms<0 or args.profile:raise ValueError('A paired-gesture run requires a nonnegative gap and unprofiled input')
        cases=[c for c in cases if c['id']=='backgammon-pass-midgame']
        if not cases:raise ValueError('Midgame checker fixture missing')
    args.results.mkdir(parents=True,exist_ok=True)
    all_rows={}
    for case in cases:
        rows=[];folder=args.results/case['id'];folder.mkdir()
        try:
            d.adb('shell','am','force-stop',pkg)
            d.adb('logcat','-c')
            path=directory+'/'+case['filename']
            d.adb('shell','mkdir','-p',directory)
            d.adb('push',args.fixtures/case['id']/case['filename'],path)
            d.adb('shell','chown',uid,directory,path);d.adb('shell','restorecon','-R',directory)
            d.adb('shell','am','start','-W','-n',pkg+'/.MainActivity','--ez','buildplayLocalUiTest','true')
            control(d,BOARD)
            time.sleep(1.3)
            actions=case['actions'];gap=None
            if args.followup_gap_ms is not None:
                first,second=[board_input(d,case['bounds'],a,density,args.tap_ms)[1] for a in actions]
                time.sleep(.8)
                ticks=d.adb('shell',f'cmd input {first}; cat /proc/uptime; sleep {args.followup_gap_ms/1000}; cat /proc/uptime; cmd input {second}').splitlines()
                gap=round((float(ticks[1].split()[0])-float(ticks[0].split()[0]))*1000)
                actions=[]
            for action in actions:
                die=None
                if 'at' in action:
                    p,command,die=board_input(d,case['bounds'],action,density,args.tap_ms)
                else:
                    p=center(control(d,action['label']))
                    command=tap_command(p,args.tap_ms)
                time.sleep(.4)
                if args.profile:
                    pid=d.adb('shell','pidof',pkg);remote='/data/local/tmp/buildplay-samples.data'
                    d.adb('shell','rm','-f',remote)
                    sp=subprocess.Popen([*d.command,'shell','simpleperf','record','-e','cpu-clock','-f','400','--call-graph','dwarf,8192',
                        '-p',pid,'--duration','4' if 'spentDie' in action else '2','-o',remote],stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
                    time.sleep(.28)
                    ticks=d.adb('shell','cat /proc/uptime; cmd input '+command+'; cat /proc/uptime').splitlines()
                    (folder/(action['id']+'-sample-clock.json')).write_text(json.dumps(
                        {'input_boot_ms':[float(line.split()[0])*1000 for line in ticks]}))
                    _,err=sp.communicate(timeout=12)
                    if sp.returncode:raise RuntimeError('simpleperf: '+err.decode()[-500:])
                    d.adb('pull',remote,folder/(action['id']+'.perf.data'))
                else:
                    times,frames,bracket=d.record(folder,action['id'],command)
                    small=[f[::2,::2] for f in frames]
                    row=response(times,small,0,p,dims)
                    if die:
                        row.update(spent_die_feedback(times,small,0,bracket,die,dims))
                    if action['id'] in ('open-menu','close-menu','open-report','dismiss-report'):
                        row['dialog_landmark_ms']=destination(times,small,0)
                    rows.append({'action':action['id'],'point':p,'injection_ms':round(bracket,1),**row})
                    print(case['id'],action['id'],row['first_ms'],flush=True)
                if 'until' in action:control(d,action['until'])
                if action['id']=='open-report':control(d,'Screenshot captured before opening this report')
            time.sleep(1.8)
            data=json.loads(json.loads(d.adb('shell','cat',path))['value'])
            proof=verify([case],data)[case['id']]
            (folder/'verified.json').write_text(json.dumps(proof,indent=2))
            all_rows[case['id']]={'actions':rows,'proof':proof}
            if gap is not None:all_rows[case['id']].update(requested_gap_ms=args.followup_gap_ms,command_gap_ms=gap)
        except Exception as e:
            all_rows[case['id']]={'actions':rows,'error':str(e)}
            print(case['id'],str(e),flush=True)
            with (folder/'crash.log').open('w') as log:
                for cmd in (('logcat','-b','crash','-d'),('logcat','-d','-s','AndroidRuntime:E','ReactNativeJS:E','libc:F','DEBUG:E'),
                            ('shell','dumpsys','activity','exit-info',pkg)):
                    subprocess.run([*d.command,*cmd],stdout=log,stderr=subprocess.STDOUT,timeout=12)
            try:(folder/'last.xml').write_text(d.adb('shell','cat','/sdcard/buildplay-response.xml'))
            except Exception:pass
        (args.results/'responses.json').write_text(json.dumps(all_rows,indent=2))
    if not all(r.get('proof',{}).get('verified') for r in all_rows.values()):raise RuntimeError('Some scenarios did not verify')

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('fixtures',type=Path);p.add_argument('results',type=Path)
    p.add_argument('--tap-ms',type=int,default=55,help='Duration of a stationary touch, or zero to stress simultaneous down/up')
    p.add_argument('--followup-gap-ms',type=int,help='Inject two midgame drags back-to-back, then verify both saved moves')
    p.add_argument('--serial',required=True);p.add_argument('--package',default='fun.buildplay.debug');p.add_argument('--profile',action='store_true');run(p.parse_args())
