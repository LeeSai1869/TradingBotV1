"""Verify a frozen build retains the source installation's exact formula identity."""
import json
import os
import platform
from pathlib import Path
import subprocess
import sys
import tempfile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from Section_4_Features.execution.components import current_signature
executable=Path('dist/TradingIndicator')/('TradingIndicator.exe' if os.name=='nt' else 'TradingIndicator')
with tempfile.TemporaryDirectory() as directory:
    result=subprocess.run([str(executable.resolve()),'--data-dir',str(Path(directory)/'Portable memory'),'--self-test'],text=True,capture_output=True)
    if result.returncode:
        print(result.stdout);print(result.stderr,file=sys.stderr)
        import base64
        diagnostic=base64.b64encode((result.stdout+'\n'+result.stderr).encode()).decode()
        print('::error::FROZEN_SMOKE_DIAGNOSTIC_BASE64='+diagnostic[-50000:])
        for line in result.stderr.splitlines()[-18:]:print('::error::'+line.replace('%','%25').replace('\r','%0D').replace('\n','%0A'))
        raise SystemExit(result.returncode)
    packet=json.loads(result.stdout)
    assert packet['formula_signature']==current_signature(),'Packaging changed formula identity'
    assert packet['status']=='PASS'
    report={'status':'PASS','formula_signature':packet['formula_signature'],'architecture':platform.machine(),'platform':platform.system(),'build_python':platform.python_version(),'source_revision':os.environ.get('GITHUB_SHA')}
    Path('dist/standalone-smoke.json').write_text(json.dumps(report,indent=2)+'\n')
    print(result.stdout)
