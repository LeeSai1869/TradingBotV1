"""Opt-in CPU/RSS sampling for one process (and optionally its descendants).

Does not read process arguments, environment, account data, or market databases.
CPU/RSS are not a measurement of electrical energy or battery life.
"""
import argparse
import json
import math
from pathlib import Path
import time
import psutil


def sample(pid, children=False):
    root=psutil.Process(pid)
    processes=[root]+(root.children(recursive=True) if children else [])
    rows=[];unreadable=0
    for process in processes:
        try:
            with process.oneshot():
                cpu=process.cpu_times()
                rows.append({'pid':process.pid,'created':process.create_time(),
                             'cpu_seconds':cpu.user+cpu.system,'rss_bytes':process.memory_info().rss})
        except (psutil.NoSuchProcess,psutil.AccessDenied):unreadable+=1
    return {'processes':rows,'unreadable':unreadable,'root_created':root.create_time()}


def summarize(samples):
    seen={};cpu=0.0
    for snap in samples:
        for row in snap['processes']:
            key=(row['pid'],row['created']);value=row['cpu_seconds']
            if key in seen:cpu+=max(0,value-seen[key])
            seen[key]=value
    elapsed=samples[-1]['elapsed_seconds']-samples[0]['elapsed_seconds'] if len(samples)>1 else 0
    rss=[sum(p['rss_bytes'] for p in s['processes']) for s in samples]
    return {'elapsed_seconds':round(elapsed,3),'observed_cpu_seconds':round(cpu,6),
            'average_cpu_one_core_percent':round(cpu/elapsed*100,3) if elapsed>0 else None,
            'rss_bytes_first':rss[0] if rss else None,'rss_bytes_last':rss[-1] if rss else None,
            'rss_bytes_peak_sampled':max(rss) if rss else None,
            'unreadable_process_observations':sum(s['unreadable'] for s in samples),
            'distinct_processes_observed':len(seen)}


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pid',type=int,required=True)
    parser.add_argument('--seconds',type=float,default=30)
    parser.add_argument('--interval',type=float,default=1)
    parser.add_argument('--children',action='store_true')
    parser.add_argument('--report',type=Path)
    args=parser.parse_args(argv)
    if args.pid<=0 or not math.isfinite(args.seconds) or not 1<=args.seconds<=300 or not math.isfinite(args.interval) or not .2<=args.interval<=10:
        parser.error('Use a positive PID, 1–300 seconds and 0.2–10 second intervals')
    started=time.monotonic();samples=[];created=None;status='complete'
    while True:
        try:snap=sample(args.pid,args.children)
        except (psutil.NoSuchProcess,psutil.AccessDenied):status='target_unavailable';break
        if created is not None and snap['root_created']!=created:status='target_pid_reused';break
        created=snap['root_created'];snap['elapsed_seconds']=time.monotonic()-started;samples.append(snap)
        remaining=args.seconds-(time.monotonic()-started)
        if remaining<=0:break
        time.sleep(min(args.interval,remaining))
    result={'format':1,'status':status,'include_children':args.children,'summary':summarize(samples),
            'limitations':['CPU and RSS are not energy measurements','Short-lived children may be missed',
                           'Summed process RSS may count shared pages more than once'],
            'samples':samples}
    rendered=json.dumps(result,indent=2)+'\n'
    print(rendered,end='')
    if args.report:
        args.report.parent.mkdir(parents=True,exist_ok=True);args.report.write_text(rendered)
    return 0 if status=='complete' else 1


if __name__=='__main__':raise SystemExit(main())
