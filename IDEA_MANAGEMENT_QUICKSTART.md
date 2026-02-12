# Idea Management - Quick Start Guide

## Overview

The AI Secretary now includes a complete idea management system to help you develop raw research ideas into concrete projects.

## Commands

```bash
# List all ideas with status
ai-secretary idea list

# Create a new idea note
ai-secretary idea new <name>

# Launch adversarial chat to develop an idea
ai-secretary idea develop <name>

# Promote idea to full project
ai-secretary idea promote <name> -n <project-name>
```

## Typical Workflow

### 1. Capture a Raw Idea

```bash
ai-secretary idea new "multimodal_active_inference"
```

This creates: `Project/idea/potential/multimodal_active_inference.md`

The note includes structured sections:
- **Core Intuition** - Your gut feeling/intuition
- **Problem** - What problem does this solve?
- **Approach Sketch** - High-level approach
- **Related Work / Inspiration** - Papers that inspired this
- **Open Questions** - What's unclear?
- **Notes** - Scratch space

### 2. Fill Out the Idea Note

Open in Obsidian and fill in the sections. Add:
- `tags:` - e.g., `[active-inference, vision, multimodal]`
- `related_interests:` - e.g., `[active-inference, vision-models]`

### 3. Develop the Idea

```bash
ai-secretary idea develop "multimodal_active_inference"
```

This launches an **adversarial chat session** that:
- Loads context from all interest folder digests
- Finds relevant papers from your vault annotations
- Challenges your assumptions
- Demands specifics for vague claims
- Suggests papers from the context
- Helps identify core novelty

**Interactive commands during development:**
- `/promote [ProjectName]` - Promote to full project
- `/save` - Save conversation for later
- `/refresh` - Reload idea content
- `/clear` - Clear chat history
- `/help` - Show commands
- `/exit` - End session

### 4. Promote to Project

When ready, promote inside the chat:
```
/promote Multimodal_Active_Inference
```

Or from command line:
```bash
ai-secretary idea promote "multimodal_active_inference" -n "Multimodal_Active_Inference"
```

This creates:
```
Project/Multimodal_Active_Inference/
  Idea.md           # Seeded with your idea + discussion notes
  Reference.md      # Empty, ready for papers
  Progression.md    # Empty, for milestones
  TODO.md          # Seeded with initial tasks
  Reference/        # Folder for summaries
  ArXiv_Digest/     # Folder for searches
  AI_Analysis/      # Folder for AI analysis
```

### 5. Configure & Search Papers

```bash
# Auto-add to config
ai-secretary config sync

# Or manually edit ~/.ai-secretary/config.yaml to add keywords

# Search papers
ai-secretary papers search -p "Multimodal_Active_Inference"
```

## Status Lifecycle

Your ideas go through stages:

```
raw → developing → ready → promoted
```

- **raw**: Just created, not yet developed
- **developing**: Actively working on it (auto-set when you run `idea develop`)
- **ready**: Manually mark when ready to promote
- **promoted**: Graduated to full project

## Example Session

```bash
$ ai-secretary idea list
Research Ideas
┏━━━━━━━━━━━━━━━━━━━━━━━━━━━━┳━━━━━━━━━━━━┳━━━━━━━━━━━━┳━━━━━━━━━━━━━━━┳━━━━━━━━━━━━━━━━━━━┓
┃ Name                       ┃ Status     ┃ Date       ┃ Tags          ┃ Related Interests ┃
┡━━━━━━━━━━━━━━━━━━━━━━━━━━━━╇━━━━━━━━━━━━╇━━━━━━━━━━━━╇━━━━━━━━━━━━━━━╇━━━━━━━━━━━━━━━━━━━┩
│ multimodal_active_inference│ developing │ 2026-02-11 │ active-infere │ active-inference, │
│                            │            │            │ nce, vision   │ vision-models     │
└────────────────────────────┴────────────┴────────────┴───────────────┴───────────────────┘

$ ai-secretary idea develop multimodal_active_inference

Idea Development Session: multimodal_active_inference
Status: developing | Tags: active-inference, vision
Commands: /promote, /save, /refresh, /clear, /help, /exit

You: I want to combine active inference with vision transformers

AI: Interesting idea. Let me probe the specifics:

1. **What exactly do you mean by "combine"?** Are you:
   - Using active inference as a training objective for ViTs?
   - Adding an active inference layer on top of ViT features?
   - Replacing self-attention with active inference message passing?
   - Something else?

2. **What problem does this solve** that standard ViTs don't?

3. Looking at the papers from your vault, I see you have:
   - [[Free Energy Principle and Active Inference]] (2020)
   - [[Attention Is All You Need]] (2017)

   How does your approach differ from applying variational inference
   to transformers (which is already done in probabilistic transformers)?

You: I want to use active inference to make the attention mechanism exploratory

AI: Now we're getting somewhere. So attention would be driven by expected
information gain rather than just similarity?

A few critical questions:

1. **Computationally**: Standard attention is O(n²). Active inference
   requires sampling and variational message passing. How do you handle
   the compute explosion?

2. **What's the simplest experiment** to validate this? Can you show
   that active-inference-driven attention beats standard attention on
   a toy task first?

3. [[Uncertainty-Driven Attention for Vision Transformers]] (2023) from
   your digests does something similar with epistemic uncertainty.
   How is your approach different?

You: /promote Multimodal_Active_Inference

Project created at: /Users/you/vault/Project/Multimodal_Active_Inference
Add keywords via 'ai-secretary config sync' or edit config.yaml
```

## Tips

1. **Use related_interests** to pull in relevant papers from your interests searches
2. **Save conversations** (`/save`) to track idea evolution
3. **Be specific** in the idea note - the more detail, the better the AI can help
4. **Challenge yourself** - the adversarial prompting is designed to strengthen ideas
5. **Don't promote too early** - develop the idea until you can answer "What's the simplest validating experiment?"

## Integration with Interests

If you've run `ai-secretary papers interests`, your idea development sessions will automatically load context from those searches. For example:

- `related_interests: [active-inference]` → Loads digests from `Project/idea/active-inference/ArXiv_Digest/`
- Tags match annotations → Loads relevant papers you've read from `Annotations/`

This gives the AI rich context about the research landscape for your idea.

---

Happy idea developing! 🚀
