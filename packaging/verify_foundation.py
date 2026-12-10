"""Run portable foundation checks with a fresh profile and no production services.

This is deliberately a named subset, not a claim that the whole suite passes.
"""
import argparse
import importlib.util
from importlib.metadata import version
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
import time

ROOT=Path(__file__).resolve().parents[1]
TESTS=ROOT/'Section_13_Development/tests'
MODULES=['test_import_boundary',
         'test_policy_lock.PolicyLockTests.test_nested_orchestrator_and_processor_lock_finishes_in_subprocess',
         'test_policy_lock.PolicyLockTests.test_other_process_cannot_write_until_outermost_scope_exits',
         'test_policy_lock.PolicyLockTests.test_other_thread_respects_timeout_and_exception_releases_lock',
         'test_portable_launchers','test_standalone',
         'test_paper_bot','test_shared_bot_wallet','test_portability_foundation',
         'test_drawings','test_range_volume_profile','test_market_changes_gateway','test_intel_installer','test_usb_migration','test_raw_migration','test_migration_finalisation','test_handover','test_portable_startup']
NODE=['drawings.test.mjs','drawings_interactions.test.mjs','drawing_background.test.mjs','session_breaks.test.mjs','chart_preferences.test.mjs','feature_legend.test.mjs','volume_average.test.mjs']


def preflight():
    missing=[name for name in ('numpy','pandas','jsonschema','psutil') if importlib.util.find_spec(name) is None]
    if not shutil.which('node'):missing.append('Node.js 24')
    else:
        node=subprocess.run(['node','--version'],capture_output=True,text=True)
        if node.returncode or not node.stdout.strip().startswith('v24.'):missing.append('Node.js 24 (unsupported installed version)')
    return missing


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--report',type=Path,help='Write machine-readable results outside the source tree')
    args=parser.parse_args(argv)
    missing=preflight()
    if missing:
        print('Missing verification dependencies: '+', '.join(missing),file=sys.stderr)
        print('Install packaging/requirements/development.txt and Node.js 24.',file=sys.stderr);return 2
    result={'scope':'portability-foundation subset','python':platform.python_version(),'platform':platform.platform(),'checks':[],'not_covered':['full numerical/replay suite','browser UI gate','native frozen-app release gate','energy and memory benchmarks']}
    result['dependencies']={name:version(name) for name in ('numpy','pandas','jsonschema','psutil')}
    result['node']=subprocess.check_output(['node','--version'],text=True).strip()
    if shutil.which('git'):
        revision=subprocess.run(['git','rev-parse','HEAD'],cwd=ROOT,capture_output=True,text=True)
        result['source_revision']=revision.stdout.strip() if revision.returncode==0 else None
        dirty=subprocess.run(['git','status','--porcelain'],cwd=ROOT,capture_output=True,text=True)
        result['source_dirty']=bool(dirty.stdout.strip()) if dirty.returncode==0 else None
    with tempfile.TemporaryDirectory(prefix='tradingbot-verify-') as temporary:
        root=Path(temporary)
        env={**os.environ,'HOME':str(root/'home'),'USERPROFILE':str(root/'home'),
             'TRADINGBOT_DATA_DIR':str(root/'profile'),
             'PYTHONPATH':str(TESTS)+os.pathsep+str(ROOT),'PYTHONDONTWRITEBYTECODE':'1'}
        (root/'home').mkdir()
        # Initialize in the child environment, before importing Core modules.
        commands=[('initialize',[sys.executable,'-c',"import os; from portable_app import initialize; initialize(os.environ['TRADINGBOT_DATA_DIR'])"]),
                  ('boundaries',[sys.executable,'Section_13_Development/diagnostics/core/check_imports.py']),
                  ('python-foundation',[sys.executable,'-m','unittest',*MODULES]),
                  ('javascript-drawings',['node','--test',*[str(TESTS/name) for name in NODE]])]
        for name,command in commands:
            started=time.monotonic()
            try:
                completed=subprocess.run(command,cwd=ROOT,env=env,timeout=300)
                code=completed.returncode
            except subprocess.TimeoutExpired:code=124
            result['checks'].append({'name':name,'exit_code':code,'seconds':round(time.monotonic()-started,3)})
            if name=='initialize' and code:break
    result['status']='PASS' if all(c['exit_code']==0 for c in result['checks']) else 'FAIL'
    print(json.dumps(result,indent=2))
    if args.report:
        args.report.parent.mkdir(parents=True,exist_ok=True)
        args.report.write_text(json.dumps(result,indent=2)+'\n')
    return 0 if result['status']=='PASS' else 1


if __name__=='__main__':sys.exit(main())
