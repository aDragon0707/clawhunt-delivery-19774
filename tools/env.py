"""Check prerequisites without installing software or changing global settings."""
import importlib.metadata
import os
from pathlib import Path
import shutil
import subprocess
import sys

print(sys.version.split()[0])
if sys.version_info < (3,10):
    raise SystemExit("Python 3.10+ required")
subprocess.run(["go","version"],check=True)
for line in (Path(__file__).with_name("requirements.lock")).read_text("utf8").splitlines():
    name,version=line.split("==")
    actual=importlib.metadata.version(name)
    print(name,actual)
    if actual!=version:
        raise SystemExit("replay dependency mismatch")
from playwright.sync_api import sync_playwright
with sync_playwright() as pw:
    exe=os.getenv("CHROME") or shutil.which("google-chrome") or shutil.which("chromium")
    if not exe and os.name=="nt":
        exe=str(Path(os.environ["ProgramFiles"])/"Google/Chrome/Application/chrome.exe")
    b=pw.chromium.launch(executable_path=exe,headless=True,args=["--disable-background-networking"])
    print("Chromium",b.version)
    b.close()
print("OK environment")
