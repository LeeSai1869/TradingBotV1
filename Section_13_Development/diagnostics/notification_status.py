"""Read-only desktop/mobile setup and signal-delivery diagnostics; no test alerts sent."""

if __package__ in (None, ""):
    import sys as _sys
    from pathlib import Path as _Path
    _sys.path.insert(0, str(_Path(__file__).resolve().parents[2]))

import argparse
import json
import os
from pathlib import Path
import sqlite3


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--output',type=Path);parser.add_argument('--data-dir',type=Path);args=parser.parse_args()
    selected=args.data_dir or os.environ.get('TRADINGBOT_DATA_DIR')
    installed=Path.home()/'TradingIndicatorData'
    if not selected and (installed/'profile.json').is_file():selected=installed
    if selected:os.environ['TRADINGBOT_DATA_DIR']=str(Path(selected).expanduser().resolve())
    from Section_11_UI_UX.server.delivery_diagnostics import report
    try:packet=report()
    except (OSError,ValueError,sqlite3.Error):parser.exit(1,'Cannot read notification configuration/store; check local file access.\n')
    text=json.dumps(packet,indent=2,allow_nan=False)+'\n'
    if args.output:args.output.write_text(text)
    print(text,end='')

if __name__=='__main__':main()
