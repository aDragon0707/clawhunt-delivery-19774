"""A private, persistent demo instance per source tree."""
import argparse
import hashlib
import time
from pathlib import Path
from runtime import ROOT, Session, reset

parser = argparse.ArgumentParser()
parser.add_argument("action", choices=["reset","serve","smoke"])
parser.add_argument("source", choices=["workspace","solution"])
args = parser.parse_args()
folder = ROOT / ".local" / args.source
if args.action == "reset":
    reset(folder)
    print("OK seed", hashlib.sha256((folder / "lots.json").read_bytes()).hexdigest())
else:
    if not (folder / "lots.json").exists():
        reset(folder)
    app = Session(ROOT / args.source,folder,fresh=False)
    try:
        print("Open",app.url,flush=True)
        if args.action == "smoke":
            status, lots = app.call("/v1/lots")
            if status!=200 or len(lots)!=3:
                raise RuntimeError("demo is not healthy")
            print("OK",[(l["id"],l["released"]) for l in lots])
        else:
            while app.proc.poll() is None:
                time.sleep(.25)
    except KeyboardInterrupt:
        pass
    finally:
        app.close()
