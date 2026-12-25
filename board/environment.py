"""Route public entry commands through this project's installed interpreter."""
from pathlib import Path
import os, subprocess, sys

PASSED_ON='MISS_DRAGON_PASSED_ON'

def between():
    """Pids of the Pythons that stand between this program and its caller: those that only chose the interpreter, and the
    starter that a virtual environment has on Windows."""
    starter=[os.getppid()] if os.name=='nt' and sys.prefix!=sys.base_prefix else []
    return [*(int(pid) for pid in os.environ.get(PASSED_ON,'').split() if pid.isdigit()),*starter]

def use_project_environment(script=None, *, module=None):
    root=Path(__file__).resolve().parents[1];env=root/'.venv'
    python=env/('Scripts/python.exe' if os.name=='nt' else 'bin/python')
    if python.is_file() and (Path(sys.prefix).resolve()!=env.resolve() or sys.flags.no_site):
        target=['-m',module] if module else [str(Path(script).resolve())]
        raise SystemExit(subprocess.run([str(python),'-B',*target,*sys.argv[1:]],env={**os.environ,PASSED_ON:' '.join(map(str,[*between(),os.getpid()]))}).returncode)
