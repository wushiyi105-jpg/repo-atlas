# Reference research

Read on 2026-12-03; original implementation, no code copied and no fork/history import.

## Aider

Pinned commit: 5dc9490bb35f9729ef2c95d00a19ccd30c26339c. GitHub license metadata: Apache-2.0; LICENSE.txt path verified.

- https://github.com/Aider-AI/aider/blob/5dc9490bb35f9729ef2c95d00a19ccd30c26339c/aider/repomap.py
- https://github.com/Aider-AI/aider/blob/5dc9490bb35f9729ef2c95d00a19ccd30c26339c/pyproject.toml

Inspected the symbol/tag extraction, ranked graph and rendering structure. Repo Atlas uses its own bounded Python AST facts and line-linked edges for the initial scope; it does not import Aider, tree-sitter or its ranking implementation. Runtime call-path claims require future dedicated evidence.

## Repomix

Pinned commit: a4dbfd8119952283e016805b055735a051c67e09. MIT license inspected.

- https://github.com/yamadashy/repomix/blob/a4dbfd8119952283e016805b055735a051c67e09/src/core/file/fileSearch.ts
- https://github.com/yamadashy/repomix/blob/a4dbfd8119952283e016805b055735a051c67e09/package.json
- https://github.com/yamadashy/repomix/blob/a4dbfd8119952283e016805b055735a051c67e09/LICENSE

Inspected ignore/file discovery and dependency boundaries. The initial Repo Atlas reader uses an explicit root, its own exclusions, size limits and symbolic-link handling; it does not claim full Git-ignore compatibility. These are research references rather than runtime dependencies.
