from __future__ import annotations

import os
import platform
import sys

import psutil
import torch


def collect_environment() -> dict[str, object]:
    memory = psutil.virtual_memory()
    return {
        "platform": platform.platform(),
        "python": platform.python_version(),
        "cpu_logical_count": os.cpu_count(),
        "cpu_physical_count": psutil.cpu_count(logical=False),
        "ram_total_bytes": memory.total,
        "ram_available_bytes": memory.available,
        "torch_version": torch.__version__,
        "torch_threads": torch.get_num_threads(),
        "torch_interop_threads": torch.get_num_interop_threads(),
        "cuda_available": torch.cuda.is_available(),
        "python_implementation": platform.python_implementation(),
        "python_executable_basename": os.path.basename(sys.executable),
    }
