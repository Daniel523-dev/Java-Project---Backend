
import json, math, shlex, sys, threading, time
from pathlib import Path
ROOT=Path(__file__).resolve().parent
KEYMAP_FILE=ROOT/"controller_keys.txt"
PIPEIPC_DIR=next((p for p in (ROOT.parent/"PipeIPC-tmp",ROOT.parent/"PipeIPC",ROOT) if (p/"pipeipc.py").is_file()),None)
if PIPEIPC_DIR is None:raise SystemExit("PipeIPC Python files not found.")
sys.path.insert(0,str(PIPEIPC_DIR))
try:from pipeipc import Client, SharedVars
except ImportError as e:raise SystemExit(f"Could not import PipeIPC from {PIPEIPC_DIR}:{e}")
try:import keyboard
except ImportError:keyboard=None
PIPE_NAME="robot-backend"
MAX_RPM=5000.0
DEFAULT_KEYMAP={"left_stick":{"x_negative":"a","x_positive":"d","y_negative":"w","y_positive":"s"},"right_stick":{"x_negative":"j","x_positive":"l","y_negative":"i","y_positive":"k"},"dpad":{"up":"up","right":"right","down":"down","left":"left"},"buttons":{"a":"space","b":"e","x":"q","y":"r","left_bumper":"1","right_bumper":"3","left_trigger":"z","right_trigger":"c","back":"backspace","start":"enter","left_stick":"f","right_stick":"g"}}
KEYMAP_SECTIONS={"Left Stick":("left_stick","Move the left analog stick. No mechanism actions are bound to its axes.",("x_negative","x_positive","y_negative","y_positive")),"Right Stick":("right_stick","Move the right analog stick. No mechanism actions are bound to its axes.",("x_negative","x_positive","y_negative","y_positive")),"D-Pad":("dpad","Set the directional pad direction. No mechanism actions are bound to it.",("up","right","down","left")),"Buttons":("buttons","A: run shooter. B: extend climber. X: retract climber. Y, bumpers, triggers, Back, Start, and stick clicks have no command binding.",("a","b","x","y","left_bumper","right_bumper","left_trigger","right_trigger","back","start","left_stick","right_stick"))}
def format_keymap(data):
    lines=[]
    for title,(group,description,keys) in KEYMAP_SECTIONS.items():
        lines.extend((f"{title}:",f"\t# {description}","\tKey binds:"))
        lines.extend(f"\t\t{k}: {data[group][k]}" for k in keys)
        lines.append("")
    return "\n".join(lines).rstrip()+"\n"
def load_keymap():
    data=json.loads(json.dumps(DEFAULT_KEYMAP))
    if KEYMAP_FILE.exists():
        sections={}
        current=None
        invalid=set()
        seen=set()
        aliases={t.lower().replace(" ","").replace("-",""):g for t,(g,_,_) in KEYMAP_SECTIONS.items()}
        key_aliases={"xnegative":"x_negative","xpositive":"x_positive","ynegative":"y_negative","ypositive":"y_positive","leftbumper":"left_bumper","rightbumper":"right_bumper","lefttrigger":"left_trigger","righttrigger":"right_trigger","leftstick":"left_stick","rightstick":"right_stick"}
        for line in KEYMAP_FILE.read_text(encoding="utf-8").splitlines():
            s=line.strip()
            if not s or s.startswith("#"):continue
            if s.endswith(":") and ": " not in s[:-1] and s.lower()!="key binds:":
                current=aliases.get(s[:-1].lower().replace(" ","").replace("-",""))
                if current is None:continue
                if current in seen:invalid.add(current)
                seen.add(current)
                sections.setdefault(current,{})
                continue
            if current is None:continue
            if s.lower()=="key binds:":
                if "__header__" in sections[current]:invalid.add(current)
                sections[current]["__header__"]=True
                continue
            if ": " not in s:
                invalid.add(current)
                continue
            key,value=(x.strip() for x in s.split(": ",1))
            key=key.lower().replace(" ","_").replace("-","_")
            key=key_aliases.get(key.replace("_",""),key)
            if not key or not value or key in sections[current]:
                invalid.add(current)
                continue
            sections[current][key]=value.lower()
        for _,(group,_,keys) in KEYMAP_SECTIONS.items():
            section=sections.get(group,{})
            if group not in invalid and section.get("__header__") is True and set(section)-{"__header__"}==set(keys):data[group]={k:section[k] for k in keys}
    KEYMAP_FILE.write_text(format_keymap(data),encoding="utf-8")
    return data
def show_status(shared):
    data=shared.get("telemetry",{}) or {}
    if not isinstance(data,dict):
        print("No telemetry received yet.")
        return
    for group,prefix in (("ROBOT","robot."),("CONTROLLER","controller."),("SHOOTER","shooter."),("CLIMBER","climber.")):
        print(f"\n{group}")
        rows=[(k,v) for k,v in sorted(data.items()) if k.startswith(prefix)]
        for k,v in rows:print(f"  {k[len(prefix):]:24} {v}")
        if not rows:print("  (no data)")
    print(f"\nPIPEIPC available={shared.get('ipc_available',False)} ready={shared.is_ready()} revision={shared.get_revision()}")
    if shared.last_sync_error():print("SYNC ERROR:",shared.last_sync_error())
def main():
    keymap=load_keymap()
    client=Client(PIPE_NAME)
    shared=None
    connected=False
    thread=None
    stop=threading.Event()
    def put(k,v):setattr(shared,k,v)
    def zero_controller():
        for k in ("controller_left_x","controller_left_y","controller_right_x","controller_right_y","controller_left_trigger","controller_right_trigger"):put(k,0.0)
        put("controller_dpad",-1.0)
        for k in ("controller_a","controller_b","controller_x","controller_y","controller_lb","controller_rb","controller_back","controller_start","controller_ls","controller_rs"):put(k,False)
    def stop_keys():
        stop.set()
        if thread and thread.is_alive():thread.join(timeout=1)
        if shared is not None:
            put("controller_emulation_enabled",False)
            zero_controller()
    def stop_all(disable=False):
        put("shooter_enabled",False)
        put("climber_direction","STOP")
        if disable:
            stop_keys()
            put("control_enabled",False)
    def is_down(key):
        if not key:return False
        if isinstance(key,list):return any(keyboard.is_pressed(k) for k in key)
        return keyboard.is_pressed(str(key))
    def axis(group,negative,positive):return float(is_down(keymap[group].get(positive)))-float(is_down(keymap[group].get(negative)))
    def poll(hz):
        delay=1.0/hz
        while not stop.is_set():
            try:
                lx,ly=axis("left_stick","x_negative","x_positive"),axis("left_stick","y_negative","y_positive")
                rx,ry=axis("right_stick","x_negative","x_positive"),axis("right_stick","y_negative","y_positive")
                for x,y in ((lx,ly),(rx,ry)):
                    mag=math.hypot(x,y)
                    if mag>1:
                        if x==lx and y==ly:lx,ly=x/mag,y/mag
                        else:rx,ry=x/mag,y/mag
                for k,v in (("controller_left_x",lx),("controller_left_y",ly),("controller_right_x",rx),("controller_right_y",ry)):put(k,v)
                up,right,down,left=(is_down(keymap["dpad"].get(k)) for k in ("up","right","down","left"))
                dpad=45 if up and right else 135 if down and right else 225 if down and left else 315 if up and left else 0 if up else 90 if right else 180 if down else 270 if left else -1
                put("controller_dpad",float(dpad))
                names={"a":"controller_a","b":"controller_b","x":"controller_x","y":"controller_y","left_bumper":"controller_lb","right_bumper":"controller_rb","back":"controller_back","start":"controller_start","left_stick":"controller_ls","right_stick":"controller_rs"}
                for source,target in names.items():put(target,is_down(keymap["buttons"].get(source)))
                for k in ("left_trigger","right_trigger"):put("controller_"+k,float(is_down(keymap["buttons"].get(k))))
            except Exception as e:
                print(f"Keyboard polling stopped: {e}")
                stop.set()
                break
            stop.wait(delay)
        if shared is not None:zero_controller()
    def start_keys(hz):
        nonlocal thread
        if keyboard is None:raise RuntimeError("Install keyboard: py -m pip install keyboard")
        if thread and thread.is_alive():
            print("Keyboard emulation already running.")
            return
        stop.clear()
        zero_controller()
        put("controller_emulation_enabled",True)
        thread=threading.Thread(target=poll,args=(hz,),daemon=True)
        thread.start()
        print(f"Keyboard controller active at {hz:g} Hz. Mapping: {KEYMAP_FILE}")
    try:
        print(f"Connecting to {PIPE_NAME} using {PIPEIPC_DIR}...")
        client.connect()
        shared=SharedVars(client)
        connected=True
        deadline=time.monotonic()+10
        while time.monotonic()<deadline and shared.get("ipc_available") is not True:time.sleep(.05)
        if shared.get("ipc_available") is not True:raise RuntimeError("Backend IPC not detected. Start simulateJavaRelease.")
        probe=f"python-{time.monotonic_ns()}"
        put("control_probe",probe)
        deadline=time.monotonic()+3
        while time.monotonic()<deadline and shared.get("control_probe_ack")!=probe:
            if shared.last_sync_error():raise RuntimeError(shared.last_sync_error())
            time.sleep(.02)
        if shared.get("control_probe_ack")!=probe:raise RuntimeError("Java did not acknowledge PipeIPC test.")
        for k,v in (("shooter_target_rpm",0.0),("shooter_enabled",False),("climber_direction","STOP"),("controller_emulation_enabled",False),("control_enabled",False)):put(k,v)
        zero_controller()
        print(f"Connected. Mapping file: {KEYMAP_FILE}")
        print("Commands: enable, disable, keys on [Hz], keys off, status, watch [Hz], vars,")
        print("shooter <0-5000|on|off>, climber <extend|retract|stop>, stop, estop, keymap, reloadkeys, quit.")
        print("Type enable before keys on. Press Ctrl+C to stop watch.")
        while True:
            try:parts=shlex.split(input("\nrobot> ").strip())
            except (EOFError,KeyboardInterrupt):
                print()
                break
            if not parts:continue
            cmd,args=parts[0].lower(),parts[1:]
            try:
                if cmd in ("quit","exit","q"):break
                elif cmd=="enable":put("control_enabled",True);print("Remote controller enabled.")
                elif cmd=="disable":stop_all(True);print("Remote control disabled.")
                elif cmd in ("stop","estop"):stop_all(cmd=="estop");print("Mechanisms stopped.")
                elif cmd=="keys":
                    if not args or args[0].lower() in ("off","stop"):stop_keys();print("Keyboard emulation off.")
                    elif args[0].lower()=="on":
                        hz=float(args[1]) if len(args)>1 else 30.0
                        if not 5<=hz<=100:raise ValueError("Polling rate must be 5-100 Hz.")
                        start_keys(hz)
                    else:raise ValueError("Usage: keys on [Hz] | keys off")
                elif cmd=="shooter":
                    if len(args)!=1:raise ValueError("Usage: shooter <0-5000|on|off>")
                    a=args[0].lower()
                    if a in ("off","stop"):put("shooter_enabled",False)
                    elif a=="on":
                        target=shared.get("shooter_target_rpm",0)
                        if not isinstance(target,(int,float)) or target<=0:raise ValueError("Set positive RPM first.")
                        put("shooter_enabled",True)
                    else:
                        rpm=float(a)
                        if not math.isfinite(rpm) or not 0<=rpm<=MAX_RPM:raise ValueError("RPM range is 0-5000.")
                        put("shooter_target_rpm",rpm)
                        put("shooter_enabled",rpm>0)
                elif cmd=="climber" and len(args)==1:
                    d=args[0].upper()
                    if d not in ("EXTEND","RETRACT","STOP"):raise ValueError("Use extend|retract|stop.")
                    put("climber_direction",d)
                elif cmd=="status":show_status(shared)
                elif cmd=="watch":
                    hz=float(args[0]) if args else 2
                    if not .2<=hz<=20:raise ValueError("Watch rate 0.2-20 Hz.")
                    try:
                        while True:
                            print("\033[2J\033[H",end="")
                            show_status(shared)
                            time.sleep(1/hz)
                    except KeyboardInterrupt:print("Watch stopped.")
                elif cmd=="vars":
                    for k,v in sorted(shared.snapshot().items()):print(f"{k}: {v}")
                elif cmd=="keymap":print(KEYMAP_FILE.read_text(encoding="utf-8"))
                elif cmd=="reloadkeys":keymap=load_keymap();print("Reloaded",KEYMAP_FILE)
                else:print("Unknown command. Type help.")
            except (ValueError,TypeError,RuntimeError) as e:print("Error:",e)
    finally:
        if connected and shared is not None:
            try:
                stop_keys()
                stop_all(True)
                time.sleep(.15)
                shared.close()
            except Exception as e:print("Cleanup warning:",e)
        if connected:
            try:client.disconnect()
            except Exception:pass
        print("Disconnected. Controller zeroed and mechanisms commanded to stop.")
if __name__=="__main__":main()