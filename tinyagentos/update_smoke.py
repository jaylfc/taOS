"""The import check every update runs in a fresh interpreter before the restart.

One module that cannot be loaded stops the update on every install, so a module
that only works inside another program (Blender) must still load without it.
"""

SMOKE_SCRIPT = """\
import importlib, pkgutil, sys, traceback
import tinyagentos
errors = []
for m in pkgutil.walk_packages(tinyagentos.__path__, prefix='tinyagentos.'):
    name = m.name
    # Skip optional dev/test scaffolding; stay on production code paths.
    if any(part in name for part in ('test', '_pycache_', '.scripts.')):
        continue
    try:
        importlib.import_module(name)
    except Exception:
        errors.append(name + ':\\n' + traceback.format_exc())
if errors:
    print('Import smoke FAILED for', len(errors), 'modules:\\n')
    print('\\n---\\n'.join(errors[:10]))
    sys.exit(1)
print('Import smoke OK')
"""
