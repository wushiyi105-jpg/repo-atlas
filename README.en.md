# Repo Atlas

A source-linked map for onboarding into an unfamiliar Python repository.

Development foundation: bounded source reading, AST definitions, local static import edges and JSON/Markdown export. The Web workbench and model-driven judgment, explanation, generation and tool planning are pending. No commercial acceptance is claimed.

```bash
python -m pip install -e .
repo-atlas scan ./examples/fulfillment --format markdown
```

The scanner does not execute repository code or contact a model. Dynamic imports, external packages and other languages remain unresolved. Read docs/PRODUCT_BRIEF.md for the execution plan and docs/PRODUCT_STANDARD.md for delivery requirements.

Author: Luo Zhizhi · GitHub [@wushiyi105-jpg](https://github.com/wushiyi105-jpg) · 15071889700.

MIT licensed; original implementation, no forks or imported project history.
