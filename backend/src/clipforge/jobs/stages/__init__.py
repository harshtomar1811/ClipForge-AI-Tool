"""The list of stages the workers can run.

Heavy imports, such as PyTorch, belong inside a stage's run function. The API
also reads this list, and it must start quickly.
"""

from clipforge.jobs.stages import (
    download,
    framing,
    highlights,
    prepare,
    render,
    self_test,
    speech,
)
from clipforge.jobs.stages.base import Stage, StageContext

STAGES: dict[str, Stage] = {
    stage.name: stage
    for stage in (
        self_test.STAGE,
        download.STAGE,
        *prepare.STAGES,
        *speech.STAGES,
        *highlights.STAGES,
        *framing.STAGES,
        *render.STAGES,
    )
}

__all__ = ["STAGES", "Stage", "StageContext"]
