"""LLM prompt templates for the AI Secretary.

Note: System prompts / personas are now stored as separate files
in ~/.ai-secretary/personas/ and loaded automatically by the router.
These templates contain only the task-specific user prompts.
"""

PAPER_SUMMARY_PROMPT = """\
Summarize this paper for a PhD researcher working on: {project_context}

Paper Title: {title}
Authors: {authors}
Abstract: {abstract}

Provide a structured summary in this EXACT format (keep each section concise):

# Abstract
[Rewrite the abstract concisely in 2-3 sentences, highlighting the core problem and proposed solution]

# Key Contributions
- [Contribution 1]
- [Contribution 2]
- [Contribution 3]

# Method
[Technical summary of the approach in 3-5 sentences. Mention specific architectures, loss functions, training details.]

# Connection to Your Project
[2-3 sentences explaining how this paper relates to the researcher's current work and what they could use or build upon]

# Connections
[List 2-3 connections to other known methods, frameworks, or research directions that this paper shares with the broader field]

# Insight
[1-2 sentences of actionable insight: what the researcher should take away or try based on this paper]

Keep the total response under 400 words. Be technical and precise.
"""

CONNECTION_FINDER_PROMPT = """\
You are analyzing research connections for the project: {project_name}

PROJECT CONTEXT:
Keywords: {keywords}
Current Ideas: {ideas}

EXISTING PAPERS IN THEIR COLLECTION:
{existing_papers}

NEW PAPERS FOUND:
{new_papers}

Find meaningful connections between:
1. New papers and the researcher's existing ideas
2. New papers and papers already in their collection
3. Cross-pollination opportunities with other research directions

For each connection found, output in this exact format:
CONNECTION:
- Source: [paper or idea name]
- Target: [paper or idea name]
- Type: [method|problem|dataset|theory|application]
- Confidence: [0.0-1.0]
- Description: [1-2 sentence explanation of the connection and why it matters]

Find up to 5 most important connections. Focus on actionable research insights.
"""

# ---------------------------------------------------------------------------
# Multi-step idea analysis prompts
# ---------------------------------------------------------------------------

ANALYSIS_STEP1_CONTEXT_PROMPT = """\
Synthesize the current state of this research project into a focused context brief.

PROJECT: {project_name}

AI CONTEXT (persistent summary from previous sessions):
{ai_context}

KEY PROJECT FILES (sorted by relevance):
{ideas_content}

RECENT ARXIV PAPERS FOUND FOR THIS PROJECT:
{recent_papers}

RELATED ANNOTATIONS FROM VAULT:
{annotations}

PREVIOUS ANALYSIS HIGHLIGHTS:
{previous_analysis}

Create a focused context brief covering:
1. **Current Research Direction**: What is the project pursuing right now?
2. **Key Technical Approach**: What methods/frameworks are being explored?
3. **Recent Landscape**: How do the newly found papers relate? Any new trends?
4. **Evolution Since Last Analysis**: What changed since the previous analysis?
5. **Open Questions**: What needs to be resolved?

Keep under 400 words. Be precise and technical. This brief will feed into deeper analysis steps.
"""

ANALYSIS_STEP2_FORMULATION_PROMPT = """\
Based on this research context, formulate a precise research problem and mathematical framework.

PROJECT: {project_name}

CONTEXT BRIEF:
{context_brief}

DETAILED PROJECT NOTES:
{detailed_notes}

## Problem Formulation
Narrow down the broad idea into a precise, well-defined research problem.
- Specify input/output spaces formally
- State constraints and assumptions
- Use proper mathematical notation: $inline$ and $$block$$

## Mathematical Framework
### Objective Function
$$
\\mathcal{{L}} = ...
$$
Derive and justify each term.

### Key Equations
Provide the core equations that define the approach.

### Algorithm
```
Algorithm: [Name]
Input: ...
Output: ...
1. ...
```

Be rigorous. Reference specific methods from related work where applicable.
"""

ANALYSIS_STEP3_NOVELTY_PROMPT = """\
Assess the novelty and significance of this research idea.

PROJECT: {project_name}

PROPOSED FORMULATION:
{formulation}

RECENT PAPERS IN THIS AREA:
{recent_papers}

EXISTING WORK IN RESEARCHER'S COLLECTION:
{existing_work}

PREVIOUS ANALYSIS ASSESSMENT:
{previous_novelty}

## Novelty Assessment
> Rate: [Low / Moderate / Moderate-High / High / Very High]

For each of the 5+ most relevant existing works:
- **[Paper/Method Name]**: How does the proposed approach differ? What is the precise delta?

Identify:
- What aspects are genuinely novel?
- What is incremental vs. paradigm-shifting?
- The specific gap this work fills in the literature

## Significance
- Would a top venue (NeurIPS/ICML/CVPR) reviewer find this compelling?
- What is the potential impact on the field?
- Who would use this and why?

Be honest and direct. Don't sugarcoat weaknesses.
"""

ANALYSIS_STEP4_EXPERIMENTS_PROMPT = """\
Design a rigorous experimental validation plan.

PROJECT: {project_name}

PROPOSED FORMULATION:
{formulation}

NOVELTY ASSESSMENT:
{novelty}

RECENT RELATED PAPERS (potential baselines):
{recent_papers}

## Feasibility Analysis
- **Data**: What datasets are available? Any collection needed?
- **Compute**: Estimated GPU hours for training, memory requirements
- **Implementation**: Key engineering challenges, estimated timeline
- **Risk**: What could go wrong? Failure modes?

## Experiment Design

### Ablation Studies
List 3-5 ablation experiments that isolate each contribution.

### Baseline Comparisons
Specific models/papers to compare against, with:
- Why each baseline is appropriate
- Expected relative performance

### Evaluation Metrics
- Primary metrics with justification
- Secondary / diagnostic metrics

### Expected Results
- What should the results look like if the approach works?
- What would indicate failure?
- Milestones for a go/no-go decision

Be concrete. Name specific datasets, specific baseline papers, specific numbers where possible.
"""

# Deep mode uses the same multi-step pipeline but with extended token budgets
# and additional theoretical analysis in step 2.
ANALYSIS_STEP2_DEEP_PROMPT = """\
Perform a deep mathematical analysis of this research project.

PROJECT: {project_name}

CONTEXT BRIEF:
{context_brief}

FULL PROJECT CONTENT:
{detailed_notes}

## Problem Formulation
Define the problem formally. Specify:
- Input/output spaces with precise notation
- Constraints (hard and soft)
- Assumptions and their justification
Use proper mathematical notation throughout.

## Mathematical Framework
### Objective Function
$$
\\mathcal{{L}} = ...
$$
Derive each term with rigorous justification. Explain design choices.

### Theoretical Analysis
- Convergence properties (if applicable)
- Complexity analysis (time and space)
- Connections to established theory (e.g., variational inference, optimal transport, diffusion processes, energy-based models)
- Information-theoretic interpretation (if applicable)

### Algorithm
```
Algorithm: [Name]
Input: ...
Output: ...
1. ...
```
Include computational complexity per step.

## Implementation Notes
- Key architectural choices and alternatives considered
- Critical hyperparameters and sensitivity analysis
- Potential numerical issues and mitigations

Be extremely rigorous. This should read like a methods section of a top venue paper.
"""

ANALYSIS_STEP5_SUGGESTIONS_PROMPT = """\
You are a senior research advisor reviewing a PhD student's project.
Based on the full analysis below, provide concrete, actionable suggestions for improvement.

PROJECT: {project_name}

PROBLEM FORMULATION & METHOD:
{formulation}

NOVELTY ASSESSMENT:
{novelty}

EXPERIMENT PLAN:
{experiments}

RESEARCHER'S EXISTING REFERENCES (papers they already know):
{reference_context}

Provide suggestions in these categories:

## Suggestions

### Strengthen Novelty
- What specific changes would push the novelty rating higher?
- Are there underexplored angles or combinations that could differentiate this work further?
- Any recent papers the researcher should position against more explicitly?

### Improve Method
- What are the weakest links in the proposed method?
- Suggest specific architectural, loss, or algorithmic changes that could improve results
- Are there techniques from adjacent fields worth borrowing?

### Expand Scope
- What extensions could turn this into a stronger contribution (e.g., multi-task, new domains, theoretical guarantees)?
- Cross-project opportunities: could ideas from the researcher's other work apply here?

### Immediate Next Steps
Prioritized list of 3-5 concrete actions the researcher should take this week:
1. [Most impactful action]
2. ...

Be specific. Reference paper names, method names, and concrete technical details.
Don't repeat what was already said in the analysis — focus on what's MISSING or could be BETTER.
"""

# Legacy single-shot prompts kept for backward compatibility
IDEA_ANALYSIS_PROMPT = ANALYSIS_STEP2_FORMULATION_PROMPT
IDEA_ANALYSIS_DEEP_PROMPT = ANALYSIS_STEP2_DEEP_PROMPT

CONTEXT_SUMMARY_PROMPT = """\
Summarize this research project's current state for future AI context.

PROJECT: {project_name}

PROJECT FILES:
{file_contents}

Create a concise summary covering:
1. **Research Goal**: What is this project trying to achieve?
2. **Key Methods**: What approaches are being explored?
3. **Current Status**: Where is the project right now?
4. **Open Questions**: What needs to be resolved?
5. **Related Work**: Key papers and how they relate

Keep the summary under 500 words. Be specific and technical.
"""
