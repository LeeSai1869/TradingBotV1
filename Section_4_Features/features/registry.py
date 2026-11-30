"""Registry of the numbered Section 4 calculation files."""
import importlib
from Section_4_Features.execution.context import MANIFEST
from Section_4_Features.execution.contract import FIELDS,snake

MODULES=tuple(name for name in MANIFEST['modules'] if '.' not in name)


def load():
    result=[]
    for name in MANIFEST['modules']:
        if '.' in name:continue
        module=importlib.import_module('Section_4_Features.features.'+name)
        result.append({'name':name,'inputs':('context',),'module':module,
                       'output_fields':tuple(snake(field) for field in sorted({field for entry in MANIFEST['manifest'] if entry['feature']==name for field in entry['outputs']}) if snake(field) in FIELDS)})
    from .momentum_anchors import EXPORTS
    for row in result:
        if row['name']=='momentum':row['output_fields']+=tuple(EXPORTS)
    from .structure_events import EXPORTS as STRUCTURE_EVENTS
    for row in result:
        if row['name']=='market_structure':
            from .pivot_rules import EXPORTS as PIVOT_RULE_FIELDS
            row['output_fields']+=tuple(STRUCTURE_EVENTS)+tuple(PIVOT_RULE_FIELDS)
    from .shared_measurements import GROUPS
    for row in result:
        row['output_fields']+=GROUPS.get(row['name'],())
    result.append({'name':'shared_measurements','inputs':('context',),
        'module':importlib.import_module('Section_4_Features.features.shared_measurements'),
        'output_fields':GROUPS['shared_measurements']})
    from .wick_measurements import EXPORTS as WICK_FIELDS
    result.append({'name':'wick_measurements','inputs':('context',),'module':importlib.import_module('Section_4_Features.features.wick_measurements'),'output_fields':tuple(WICK_FIELDS)})
    return result
