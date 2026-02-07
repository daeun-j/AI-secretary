from __future__ import annotations

from pathlib import Path

import pytest

# Test vault structure for integration tests
VAULT_STRUCTURE = {
    "Project": {
        "TestProject": {
            "Idea.md": """\
---
title: Test Project Ideas
tags: [test, ml]
---

# Ideas

- **Diffusion models** for test generation
- Explore contrastive learning approaches
- [ ] Read more about VAEs
- [ ] Implement baseline

## Notes
Some notes about the project with [[Referenced Paper]] link.
""",
            "Reference.md": """\
---
title: References
---

# Key References

- [[Paper A]] - foundational work
- [[Paper B]] - recent extension
""",
        },
    },
    "Annotations": {
        "TestTopic": {
            "SamplePaper.md": """\
---
title: "A Sample Paper on Diffusion"
year: 2024
authors: ["Author One", "Author Two"]
tags: [diffusion, generative]
fields: ["cs.CV", "cs.AI"]
---

# Summary
This paper proposes a novel diffusion approach...
""",
        },
    },
}


@pytest.fixture
def test_vault(tmp_path: Path) -> Path:
    """Create a test Obsidian vault structure."""
    vault = tmp_path / "TestVault"
    _create_structure(vault, VAULT_STRUCTURE)
    return vault


def _create_structure(base: Path, structure: dict) -> None:
    base.mkdir(parents=True, exist_ok=True)
    for name, content in structure.items():
        path = base / name
        if isinstance(content, dict):
            _create_structure(path, content)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
