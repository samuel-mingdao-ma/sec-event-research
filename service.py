"""Install, update or stop the local macOS login service."""
import argparse
import os
from pathlib import Path
import plistlib
import shutil
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parent
SUPPORT = Path.home() / "Library/Application Support/SECEventResearch"
RUNTIME = SUPPORT / "runtime"
LABEL = "local.sec-event-research.collector"
PLIST = Path.home() / "Library/LaunchAgents" / (LABEL+".plist")
DOMAIN = f"gui/{os.getuid()}"
TARGET = DOMAIN + "/" + LABEL

def loaded():
    return subprocess.run(["launchctl","print",TARGET],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode==0

def unload():
    if loaded():
        subprocess.run(["launchctl","bootout",TARGET],check=True)
    deadline = time.monotonic() + 45
    while loaded():
        if time.monotonic() >= deadline:
            raise RuntimeError("launchd has not finished unloading the prior process")
        time.sleep(0.25)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=["install","stop","status"])
    action=parser.parse_args().action
    if action=="status":
        result=subprocess.run(["launchctl","print",TARGET],capture_output=True,text=True)
        if result.returncode:
            print("Service is not loaded.")
        else:
            print("\n".join(line.strip() for line in result.stdout.splitlines() if line.strip().startswith(("state =","pid =","runs =","last exit code ="))))
        return
    if action=="stop":
        unload()
        # Remove only our label so a stopped service also stays off at next login.
        PLIST.unlink(missing_ok=True)
        return
    RUNTIME.mkdir(parents=True,exist_ok=True)
    (SUPPORT/"logs").mkdir(exist_ok=True)
    PLIST.parent.mkdir(parents=True,exist_ok=True)
    for filename in ("collector.py","store.py","secsource.py","extractor.py"):
        tmp=RUNTIME/(filename+".new")
        shutil.copy2(ROOT/filename,tmp)
        tmp.replace(RUNTIME/filename)
    config={"Label":LABEL,"ProgramArguments":[sys.executable,"-u",str(RUNTIME/"collector.py"),"run"],
            "RunAtLoad":True,"KeepAlive":True,"ThrottleInterval":30,"WorkingDirectory":str(RUNTIME),
            "StandardErrorPath":str(SUPPORT/"logs/collector.log"),"StandardOutPath":str(SUPPORT/"logs/stdout.log")}
    if os.environ.get("SEC_USER_AGENT"):
        config["EnvironmentVariables"]={"SEC_USER_AGENT":os.environ["SEC_USER_AGENT"]}
    unload()
    with PLIST.open("wb") as f:
        plistlib.dump(config,f)
    subprocess.run(["launchctl","bootstrap",DOMAIN,str(PLIST)],check=True)
    print("Installed",TARGET)
if __name__=="__main__":
    main()
