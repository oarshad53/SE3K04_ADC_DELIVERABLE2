"""Run GUI and network regressions without collecting Tk objects on HTTP workers."""
import gc,unittest
from pathlib import Path
if __name__=='__main__':
    gc.disable()
    try:
        root=Path(__file__).resolve().parent
        suite=unittest.defaultTestLoader.discover(str(root/'tests'),top_level_dir=str(root))
        result=unittest.TextTestRunner(verbosity=1).run(suite)
    finally:
        gc.collect();gc.enable()
    raise SystemExit(0 if result.wasSuccessful() else 1)
