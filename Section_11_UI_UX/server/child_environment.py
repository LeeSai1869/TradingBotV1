"""Keep a frozen Python bundle from changing a native/helper Python runtime."""
import os


def isolated():
    values=dict(os.environ)
    for key in ('PYTHONHOME','PYTHONPATH','__CFBundleIdentifier'):
        values.pop(key,None)
    for key in ('LD_LIBRARY_PATH','DYLD_LIBRARY_PATH','DYLD_FALLBACK_LIBRARY_PATH','DYLD_FRAMEWORK_PATH'):
        original=values.pop(key+'_ORIG',None)
        if original is None:values.pop(key,None)
        else:values[key]=original
    return values
