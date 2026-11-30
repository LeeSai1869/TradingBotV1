"""Compile conditional SELL outcomes into the existing causal standing-exit rules."""
from copy import deepcopy


def choices(node,path=()):
    if 'exit_action' in node:return [(path,node)]
    if 'if' in node:return [item for key in ('then','else') for item in choices(node[key],path+(key,))]
    if 'all' in node:return [item for i,child in enumerate(node['all']) for item in choices(child,path+('all',i))]
    return []


def validate(node,side,role=None,allowed=False):
    role=role or node.get('stage','activate')
    if 'exit_action' in node:
        if side!='SELL' or role!='activate' or not allowed:raise ValueError('Take profit/trailing outcomes belong directly in THEN/ELSE of an Activate SELL group')
        action=node['exit_action']
        if action=='TAKE_PROFIT':
            value=node.get('target_profit_pct')
            if set(node)!={'exit_action','target_profit_pct'} or type(value) not in (int,float) or not 0<value<=1000:raise ValueError('Conditional take profit needs a net target >0 and <=1000')
        elif action=='TRAILING_SELL':
            trail=node.get('trail',{})
            if set(node)!={'exit_action','trail'} or set(trail)!={'distance_pct','activation_profit_pct'} or any(type(v) not in (int,float) for v in trail.values()) or not 0<trail['distance_pct']<100 or not 0<=trail['activation_profit_pct']<=1000:raise ValueError('Conditional trailing SELL needs a distance and activation profit')
        else:raise ValueError('Unsupported conditional exit action')
        return
    if 'if' in node:
        validate(node['if'],side,role,False)
        validate(node['then'],side,role,True);validate(node['else'],side,role,True)
    else:
        for key in ('all','any','not'):
            if key in node:
                children=node[key] if key!='not' else [node[key]]
                for child in children:
                    if key!='all' and choices(child):raise ValueError('Place conditional exit actions in IF groups joined with AND, not OR/NOT')
                    validate(child,side,role if allowed else None,False)
                if key=='all' and sum(bool(choices(child)) for child in children)>1:raise ValueError('Use one conditional exit selector per SELL branch; add alternative SELL branches for other selectors')


def replace(node,selected,path=()):
    if 'exit_action' in node:return {'result':path==selected}
    if 'if' in node:return {**node,'if':deepcopy(node['if']),**{k:replace(node[k],selected,path+(k,)) for k in ('then','else')}}
    if 'all' in node:return {'all':[replace(child,selected,path+('all',i)) for i,child in enumerate(node['all'])]}
    return deepcopy(node)


def expand(branches):
    result=[]
    for branch in branches:
        actions=choices(branch['when'])
        if not actions:result.append(branch);continue
        # Boolean outcomes still use the ordinary parent SELL action.
        result.append({**branch,'when':replace(branch['when'],None)})
        for path,action in actions:
            label=' / '.join(str(p).upper() for p in path if p!='all')
            item={k:deepcopy(v) for k,v in branch.items() if k not in ('action','trail','target_profit_pct')}
            item.update(id=f"{branch['id']} [{label}: {action['exit_action']}]",parent_branch_id=branch['id'],action=action['exit_action'],when=replace(branch['when'],path))
            item.update({k:deepcopy(v) for k,v in action.items() if k!='exit_action'})
            result.append(item)
    if len(result)>128 or len({b['id'] for b in result})!=len(result):raise ValueError('Too many or duplicate compiled conditional exits')
    return result
