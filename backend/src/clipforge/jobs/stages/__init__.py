"""The list of stages the workers can run.

Heavy imports, such as PyTorch, belong inside a stage's run function. The API
also reads this list, and it must start quickly.
"""

from clipforge.jobs.stages import self_test
from clipforge.jobs.stages.base import Stage, StageContext, StageError

STAGES: dict[str, Stage] = {stage.name: stage for stage in (self_test.STAGE,)}

__all__ = ["STAGES", "Stage", "StageContext", "StageError"]
