"""workflow-kernel: a kernel for the method language specified in docs/language/specification.md, with adapters for its ports and
an evaluation framework.

- workflow_kernel.kernel: the kernel; it imports neither of the others.
- workflow_kernel.adapters: adapters for the kernel's ports; they never import the evaluation.
- workflow_kernel.evaluation: the evaluation framework, a consumer of the kernel's host interface.
"""

__version__ = "0.0.1"
