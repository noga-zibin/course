"""Exercise opt-in contact import on a disposable Android emulator and guest account."""
from pathlib import Path
from runpy import run_path
import subprocess

NativeSmoke = run_path("frontends/portal/scripts/native-smoke.py")["NativeSmoke"]
package = "fun.buildplay.debug"
output = Path("contact-results")
output.mkdir(exist_ok=True)
subprocess.run(["adb", "install", "--no-streaming", "BuildPlay.apk"], check=True)
device = NativeSmoke(package, output, "adb")
shell = lambda *args: device.command("shell", *args)


def tap(label, dialog=False):
    device.tap_node(device.wait(label, clickable=True, scroll=True, dialog=dialog))


# Only this fresh emulator receives the fictional phone number.
base = "content://com.android.contacts/"
shell("content", "insert", "--uri", base + "raw_contacts",
      "--bind", "account_type:n:", "--bind", "account_name:n:")
raw = shell("content", "query", "--uri", base + "raw_contacts", "--projection", "_id").split("_id=")[-1].strip()
assert raw.isdecimal()
for mime, value in [("name", "PortalFixture"), ("phone_v2", "+12025550149")]:
    shell("content", "insert", "--uri", base + "data", "--bind", f"raw_contact_id:i:{raw}",
          "--bind", "mimetype:s:vnd.android.cursor.item/" + mime, "--bind", "data1:s:" + value)

shell("am", "start", "-a", "android.intent.action.VIEW", "-d", "buildplay:///portal#chats", package)
created = False
try:
    tap("Continue to chats")
    tap("Play as guest", dialog=True)
    device.tap_node(device.wait(("Display name", "Your name"), editable=True, scroll=True, dialog=True))
    shell("input", "text", "ContactsVerification")
    shell("input", "keyevent", "KEYCODE_BACK")
    tap("Continue as guest", dialog=True)
    created = True
    prompt = device.wait(("Not now", "Import contacts"), timeout=55)
    if "not now" in device.labels(prompt):
        tap("Not now")
    tap("Import contacts")
    tap("Allow")
    device.wait("PortalFixture", scroll=True)
    device.capture("imported")
    tap("Invite")
    # The OS must route the invitation to an external composer. Never send it.
    device.wait(("BuildPlay", "Chat and play with me", "Messages"), contains=True, timeout=20)
    resumed = shell("dumpsys", "activity", "activities")
    assert any(package not in line for line in resumed.splitlines() if "mResumedActivity" in line or "topResumedActivity" in line)
    print("Android permission, imported contact and external invitation composer verified.")
except Exception:
    device.capture("failure")
    raise
finally:
    if created:
        shell("am", "start", "-a", "android.intent.action.VIEW", "-d", "buildplay:///portal#chats", package)
        tap("Account menu")
        tap("Request account deletion", dialog=True)
        tap("Confirm account deletion", dialog=True)
