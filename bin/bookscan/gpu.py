"""Make room on the GPU around a script's own calls to the local LLM (bin/gpu-models.py)."""
from contextlib import contextmanager
from pathlib import Path
import subprocess
import sys

GPU_MODELS = Path(__file__).resolve().parent.parent / 'gpu-models.py'


@contextmanager
def gpu_room(state, url, model):
    """Unload llama-server's other models and move voice-input's ASR to the CPU while the
    block runs, then put them back and unload MODEL. URL may end in /chat/completions."""
    base = url.split('/chat/completions')[0]

    def run(action):
        subprocess.run([sys.executable, str(GPU_MODELS), action, str(state), '--url', base,
                        '--llm', model] + (['--keep', model] if action == 'free' else []), check=False)

    run('free')
    try:
        yield
    finally:
        run('restore')
