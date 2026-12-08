"""What the runtime report runs inside the sam2 runtime: which torch, whether it sees the card, that
SAM 2's image predictor and its backbone, a pinned source, import with hydra, its pinned antlr4 and
the stand-in for iopath, and that its compiled kernel is not there (optional, and never built)."""

from __future__ import annotations

import importlib.util
from typing import Any

from oneframe.node import Context


def run(ctx: Context) -> dict[str, Any]:
    import hydra
    import numpy
    import torch
    from sam2.build_sam import build_sam2  # the pinned sources, on the path the install wrote
    from sam2.modeling.backbones.hieradet import Hiera  # imports iopath: the stand-in
    from sam2.sam2_image_predictor import SAM2ImagePredictor

    return {
        "torch": torch.__version__,
        "cuda": torch.version.cuda,
        "cuda_available": torch.cuda.is_available(),
        "numpy": numpy.__version__,
        "hydra": hydra.__version__,
        "sam2": [build_sam2.__name__, Hiera.__name__, SAM2ImagePredictor.__name__],
        "kernel": importlib.util.find_spec("sam2._C") is not None,
    }
