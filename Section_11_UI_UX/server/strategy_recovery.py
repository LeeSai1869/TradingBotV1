"""Recover validated strategy definitions from this user's migrated research copy.

Read original artifacts; add content-addressed configurations to the existing
workspace. Never start trading or overwrite an existing saved strategy.
"""
import json
import logging
from pathlib import Path
import os
import tempfile
from Section_1_Global_Core.paths import data_path


def recover(directory=None,roots=None):
    from Section_8_Decision_Engine import strategy_analyzer as analyzer
    home=Path.home()
    directory=Path(directory) if directory is not None else data_path('strategy_analyzer',home/'.tradingbot/strategy_analyzer')
    roots=roots if roots is not None else [home/'TradingIndicator-Research-Archive/Section_12_Research',
        home/'TradingIndicator-Source/Section_12_Research',home/'.tradingbot/strategy_analyzer']
    target=directory/'configs';target.mkdir(parents=True,exist_ok=True)
    imported=[];seen=set();invalid=0
    for root in roots:
        root=Path(root)
        if not root.is_dir():continue
        for folder in root.rglob('*'):
            if folder.name not in ('configs','strategy_configs') or not folder.is_dir():continue
            for source in folder.glob('*.json'):
                try:
                    resolved=source.resolve()
                    if resolved in seen or source.is_symlink() or not resolved.is_relative_to(root.resolve()):continue
                    seen.add(resolved)
                    if source.stat().st_size>2*1024*1024:continue
                    config=analyzer.validate_config(json.loads(source.read_text()))
                    destination=target/(analyzer.digest(config)+'.json')
                    if destination.exists():continue
                    with tempfile.NamedTemporaryFile(mode='w',dir=target,delete=False) as stream:
                        temporary=Path(stream.name);os.chmod(temporary,0o600);json.dump(config,stream)
                    # Exclusive final creation prevents replacing an existing save.
                    try:os.link(temporary,destination)
                    except FileExistsError:continue
                    finally:temporary.unlink(missing_ok=True)
                    imported.append({'name':config['id'],'source':str(source),'file':destination.name})
                except (OSError,ValueError,TypeError,KeyError):invalid+=1
    result={'imported':imported,'invalid_or_unreadable':invalid,'originals_retained':True}
    logging.warning('[strategy-recovery] checked=%d added=%d invalid_or_unreadable=%d; originals retained',len(seen),len(imported),invalid)
    if imported:
        fd=os.open(directory/'recovered-strategies.jsonl',os.O_CREAT|os.O_APPEND|os.O_WRONLY,0o600)
        with os.fdopen(fd,'a') as stream:
            for item in imported:stream.write(json.dumps(item)+'\n')
    return result
