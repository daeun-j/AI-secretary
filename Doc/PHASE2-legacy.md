# Phase 2: Idea Management System - Implementation Summary

## Implementation Complete ✅

Phase 2 has been successfully implemented, adding comprehensive idea management functionality to the AI Secretary project.

## Files Modified

### 1. `src/ai_secretary/vault/writer.py`
**Added:**
- `IDEA_NOTE_TEMPLATE` constant - Template for new idea notes with sections:
  - Core Intuition, Problem, Approach Sketch, Related Work, Open Questions, Notes
- `PROJECT_TEMPLATE` dict - Templates for promoted projects (Idea.md, Reference.md, Progression.md, TODO.md)
- `write_idea_template()` - Writes Obsidian-compatible template to vault's Template/ folder
- `write_idea_note()` - Creates new idea note from template in Project/idea/potential/
- `write_promoted_project()` - Converts idea to full project folder with complete structure

**Lines added:** ~150 lines

### 2. `src/ai_secretary/vault/reader.py`
**Added:**
- `_parse_idea_sections()` - Helper function to parse markdown sections from idea note body
- `VaultReader.discover_ideas()` - Finds all idea notes in potential/ folder
- `VaultReader.read_idea_note()` - Reads and parses a single idea note into IdeaNote model

**Lines added:** ~50 lines

### 3. `src/ai_secretary/cli.py`
**Added:**
- `IDEA_DEVELOP_SYSTEM_PROMPT` constant - System prompt for adversarial idea development chat
- `_update_idea_status()` - Helper function to update status in idea note frontmatter
- `@cli.group() idea` - New command group for idea management
- `idea list` - List all ideas with status, date, tags, and related interests
- `idea new <name>` - Create new idea note from template
- `idea develop <name>` - Launch adversarial chat session to develop idea with:
  - Context from ALL interest folder digests
  - Relevant annotations matched by keywords
  - Interactive commands: /promote, /save, /refresh, /clear, /help, /exit
- `idea promote <name>` - Graduate idea to full project folder

**Lines added:** ~300 lines

### 4. `tests/test_idea_management.py` (NEW)
**Created:**
Comprehensive test suite covering:
- Template format validation
- Template writing
- Idea note creation
- Project promotion
- Section parsing
- Idea discovery
- Idea note reading
- Error handling

**Lines added:** ~220 lines

## New Models (Already Existed)

The `IdeaNote` model was already defined in `src/ai_secretary/vault/models.py` (lines 92-105):
```python
@dataclass
class IdeaNote:
    name: str
    path: Path
    status: str = "raw"  # raw | developing | ready | promoted
    tags: list[str]
    related_interests: list[str]
    core_intuition: str
    problem: str
    approach_sketch: str
    open_questions: list[str]
    raw_content: str
    date: str
```

## Configuration

The config already includes:
```python
class OutputConfig(BaseModel):
    arxiv_digest_folder: str = "ArXiv_Digest"
    analysis_folder: str = "AI_Analysis"
    context_file: str = "AI_Context.md"
    questions_file: str = "Questions.md"
    idea_potential_folder: str = "idea/potential"      # ← Used for ideas
    discussion_folder: str = "AI_Discussion"           # ← Used for /save
    template_folder: str = "Template"                  # ← Template storage
```

## CLI Commands Added

```bash
# List all ideas
ai-secretary idea list

# Create a new idea note
ai-secretary idea new <name>

# Launch adversarial development session
ai-secretary idea develop <name> [--role thinker]

# Promote idea to full project
ai-secretary idea promote <name> -n <project-name>
```

## Features

### Idea Development Session
Interactive chat with:
- **Context Loading:**
  - All interest folder ArXiv digests (last 3 per interest)
  - Relevant annotations matched by tags/related_interests
- **Adversarial Prompting:**
  - Challenges assumptions
  - Demands specifics
  - Suggests relevant papers
  - Tests novelty
- **Interactive Commands:**
  - `/promote [project-name]` - Promote to project (includes discussion in Idea.md)
  - `/save` - Save conversation to `idea/potential/AI_Discussion/<name>_<timestamp>.md`
  - `/refresh` - Reload idea note content
  - `/clear` - Clear conversation history
  - `/help` - Show commands
  - `/exit` - End session

### Project Promotion
Creates complete project structure:
```
Project/<ProjectName>/
  Idea.md           # Seeded with idea content + discussion notes
  Reference.md      # Empty, ready for papers
  Progression.md    # Empty, for milestones
  TODO.md          # Seeded with initial tasks
  Reference/       # Folder for paper summaries
  ArXiv_Digest/    # Folder for search digests
  AI_Analysis/     # Folder for AI analysis outputs
```

## Workflow

1. **Capture Idea**: `ai-secretary idea new <name>` → Edit in Obsidian
2. **Develop**: `ai-secretary idea develop <name>` → Adversarial chat to strengthen
3. **Promote**: `/promote <ProjectName>` or `ai-secretary idea promote <name> -n <ProjectName>`
4. **Configure**: `ai-secretary config sync` or edit `~/.ai-secretary/config.yaml`
5. **Search**: `ai-secretary papers search -p <ProjectName>`

## Status Lifecycle

```
raw → developing → ready → promoted
 ↑       ↑          ↑         ↑
 new   develop    manual   promote
```

## Testing

All functionality validated with:
- ✅ Template generation
- ✅ Idea note creation
- ✅ Duplicate detection
- ✅ Project promotion
- ✅ Section parsing
- ✅ Idea discovery
- ✅ Note reading
- ✅ Error handling

Run tests:
```bash
python -m pytest tests/test_idea_management.py -v
```

## Syntax Validation

All files compile successfully:
```bash
✓ vault/writer.py
✓ vault/reader.py
✓ cli.py
✓ tests/test_idea_management.py
```

## Integration Points

- **With config**: Uses `output.idea_potential_folder`, `output.discussion_folder`, `output.template_folder`
- **With LLM router**: `idea develop` uses `thinker` role by default (configurable via `--role`)
- **With vault reader**: Discovers ideas, reads notes, finds annotations
- **With interests**: Loads ALL interest digests for context
- **With annotations**: Matches by tags and related_interests

## Code Quality

- Follows existing patterns (Click CLI, dataclasses, Pydantic config)
- Uses `from __future__ import annotations`
- Includes docstrings for all functions
- Error handling with try/except
- Rich console formatting
- Type hints throughout

## Next Steps (Future Enhancements)

Potential additions:
- Idea tagging system for categorization
- Bulk status updates
- Idea archiving
- Cross-idea connections
- Idea templates for specific domains
- Integration with `papers search` to auto-tag related interests

---

**Implementation Date:** 2026-02-11
**Total Lines Added:** ~720 lines across 4 files
**Status:** ✅ Complete and tested
