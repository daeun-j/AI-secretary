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

{abstract_note}Provide EXACTLY 3 bullet points:

- **What**: What is the core contribution or finding? (1 sentence)
- **How**: What is the key method or approach? Name specific architectures, techniques, or algorithms. (1 sentence)
- **Relevance**: How does this relate to the researcher's project and what can they use? (1 sentence)

IMPORTANT: Reply with ONLY the 3 bullet points above. Be technical and specific. No headings, no extra text.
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

PROJECT TRACKER (researcher's manual status update):
{project_tracker}

KEY PROJECT FILES (sorted by relevance):
{ideas_content}

RECENT ARXIV PAPERS FOUND FOR THIS PROJECT:
{recent_papers}

RELATED ANNOTATIONS FROM VAULT:
{annotations}

PREVIOUS ANALYSIS HIGHLIGHTS:
{previous_analysis}

ANALYSIS EVOLUTION SUMMARY:
{analysis_evolution}

Create a focused context brief covering:
1. **Current Research Direction**: What is the project pursuing right now?
2. **Key Technical Approach**: What methods/frameworks are being explored?
3. **Recent Landscape**: How do the newly found papers relate? Any new trends?
4. **Evolution Since Last Analysis**: Reference the analysis evolution summary and tracker progress. What changed since the previous analysis? How has the formulation evolved?
5. **Current Blockers**: What is the researcher stuck on? (from tracker)
6. **Open Questions**: What needs to be resolved?

IMPORTANT: This is NOT a first analysis unless the evolution summary says so. Track what changed. Reference specific shifts in formulation, novelty ratings, and method evolution across previous analyses. If the researcher has updated their Project Tracker, incorporate their current focus and blockers.

Keep under 500 words. Be precise and technical. This brief will feed into deeper analysis steps.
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

If multiple previous assessments are provided, note the TRAJECTORY of novelty ratings. Is novelty increasing, decreasing, or stable? What specific changes drove the trajectory?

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

OPEN RESEARCH QUESTIONS (from Questions.md):
{open_questions}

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

### Address Open Questions
- Which open questions could be partially or fully answered by this analysis?
- What new experiments or readings could address the remaining open questions?
- Are there any new questions raised by this analysis?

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
The Idea.md and Progression.md files are provided in full — pay special attention to them.

PROJECT: {project_name}

PROJECT FILES:
{file_contents}

Create a thorough summary covering:
1. **Research Goal**: What is this project trying to achieve?
2. **Key Methods**: What approaches are being explored?
3. **Current Status**: Where is the project right now? What has been tried?
4. **Open Questions**: What needs to be resolved?
5. **Related Work**: Key papers and how they relate
6. **Progression**: How has the project evolved over time? Key milestones and pivots.

Be specific and technical. Use proper notation where appropriate.
Aim for around 1500 words — be thorough but concise.
"""

REFERENCE_ORGANIZER_PROMPT = """\
You are organizing a literature review for a PhD researcher's Obsidian vault.

PROJECT: {project_name}

PROJECT CONTEXT (keywords and ideas):
{project_context}

EXISTING REFERENCE.MD (researcher's current paper organization — preserve this structure):
{existing_reference}

NEW PAPERS TO INTEGRATE (with their Reference page wikilinks):
{paper_list}

Generate an organized Reference.md that categorizes ALL papers (existing + new) into a hierarchical structure.

RULES:
1. Use hierarchical headings: `# Category`, `## Subcategory`, `### Sub-subcategory`
2. Each paper entry: `- [[wikilink|Title]]` on its own line, followed by indented notes (use the exact wikilink provided in the paper list)
3. Use Obsidian highlight colors for conditioning/key properties:
   - <mark style="background: #BBFABBA6;">Text conditioned</mark> (green)
   - <mark style="background: #ADCCFFA6;">Music/Audio conditioned</mark> (blue)
   - <mark style="background: #FFF3A3A6;">Scene/Spatial conditioned</mark> (yellow)
   - <mark style="background: #D2B3FFA6;">Reinforcement Learning / special technique</mark> (purple)
4. Each paper should have 1-3 bullet points describing: method type, key contribution, conditioning
5. A paper can appear in multiple categories if relevant
6. PRESERVE all existing entries from the current Reference.md — do not remove anything
7. Mark new additions with a comment like `<!-- AI-added -->` at the end of the line
8. Categories should reflect the research domain (e.g., "Diffusion-based", "Autoregressive", "Latent Space", etc.)
9. Include a `# Others` section for papers that don't fit neatly

OUTPUT: The complete Reference.md content (no frontmatter, just the organized paper list).
"""

KEYWORD_UPDATE_PROMPT = """\
You are refining search keywords for a research project based on its current state.

PROJECT: {project_name}

CURRENT KEYWORDS IN CONFIG:
main_keywords: {current_main}
extra_keywords: {current_extra}

PROJECT FILES (ideas, notes — what the researcher is currently working on):
{project_content}

AI CONTEXT (persistent project summary):
{ai_context}

RECENT PAPERS FOUND (titles of papers the system found relevant):
{recent_papers}

PREVIOUS ANALYSIS KEY TOPICS:
{analysis_topics}

Refine the search keywords based on how the project has evolved:

1. **main_keywords** (3-8 terms): Core search terms that define the project scope.
   Each generates an independent ArXiv query. Be specific (2-4 words each).
   - Keep terms that still match the project direction
   - Add new terms reflecting evolved focus areas
   - Remove terms that are too broad or no longer relevant

2. **extra_keywords** (5-15 terms): Broadening terms combined with OR.
   These catch related work outside the main scope.
   - Add method names, architecture names, dataset names from recent papers
   - Add emerging sub-topics from analysis
   - Include alternative phrasings and abbreviations

Output ONLY valid YAML (no markdown fences, no explanation):
main_keywords:
  - "term one"
  - "term two"
extra_keywords:
  - "term one"
  - "term two"
"""

# ── Iterative Analysis: Critique and Refinement Prompts ──────────────

ANALYSIS_CRITIQUE_PROMPT = """\
You are a constructive peer reviewer evaluating a research formulation.
Identify weaknesses to make the work stronger, not to tear it down.

PROJECT: {project_name}

PROPOSED FORMULATION:
{formulation}

RECENT PAPERS IN THIS AREA:
{recent_papers}

Provide a structured critique:

## Critique

### Logical Gaps
- Are there unstated assumptions? Missing steps in the reasoning?
- For each gap, rate severity: [Minor / Moderate / Major / Fatal]

### Unsupported Claims
- What claims lack evidence or justification?
- Rate severity for each: [Minor / Moderate / Major / Fatal]

### Missing Baselines
- What obvious comparisons are absent?
- What prior work should be acknowledged or compared against?

### Unclear Novelty
- Where is the novelty claim weakest?
- What could a reviewer attack as incremental?

### Methodological Weaknesses
- What could break in practice?
- What are the failure modes and edge cases?

Rate each issue: [Minor / Moderate / Major / Fatal]
A "Fatal" rating means the approach needs fundamental rethinking.

End with a summary: list the top 3 issues that MUST be addressed.
"""

ANALYSIS_CRITIQUE_TOUGH_PROMPT = """\
You are a harsh, skeptical senior reviewer at a top venue (NeurIPS/ICML/CVPR).
Your job is to find every possible weakness. Better to hear it now than from Reviewer 2.

PROJECT: {project_name}

PROPOSED FORMULATION:
{formulation}

RECENT PAPERS IN THIS AREA:
{recent_papers}

Tear this apart:

## Critique (Tough Mode)

### Fatal Flaws
- What makes this unacceptable for a top venue as-is?
- What fundamental assumptions are wrong or unverified?

### Logical Gaps
- Every unstated assumption. Every missing step in the argument.
- Severity: [Minor / Moderate / Major / Fatal]

### Prior Work Overlap
- What existing work does this substantially overlap with?
- How does it NOT sufficiently differentiate from specific papers?
- Is this incremental over [cite specific papers from the list]?

### Experimental Validity Threats
- What confounds would undermine the results?
- What cherry-picking or unfair comparisons could be alleged?

### Missing Theoretical Justification
- What claims need formal proofs that are absent?
- What convergence / optimality / consistency guarantees are missing?
- Is the mathematical framework sound or hand-wavy?

### Presentation Issues
- What is unclear, ambiguous, or poorly motivated?

Rate every issue: [Minor / Moderate / Major / Fatal]

End with: "Recommendation: [Strong Reject / Reject / Weak Reject / Borderline / Weak Accept]"
and a 1-sentence justification.
"""

ANALYSIS_REFINED_FORMULATION_PROMPT = """\
Revise the research formulation below to address the critique.

PROJECT: {project_name}

ORIGINAL FORMULATION:
{formulation}

CRITIQUE:
{critique}

## Refined Formulation

For each critique point raised:
1. Acknowledge the weakness explicitly
2. Provide a concrete fix, mitigation, or justification
3. If a "Fatal" issue was raised, consider pivoting the approach

Then rewrite the complete formulation with:
- Strengthened and explicitly stated assumptions
- Addressed gaps with concrete solutions
- Clearer novelty positioning against specific prior work
- Added baseline comparisons or theoretical justifications
- Tighter mathematical framework where needed

Keep the same structure as the original:
## Problem Formulation
## Mathematical Framework
### Objective Function
### Key Equations
### Algorithm

But with ALL identified weaknesses addressed or mitigated.
Mark changes with > [!note] callouts explaining what was fixed and why.
"""

ANALYSIS_NOVELTY_PIVOT_PROMPT = """\
The novelty assessment rated this work as **{novelty_level}**. This is insufficient for a \
top venue. The researcher needs concrete direction to increase novelty.

PROJECT: {project_name}

CURRENT FORMULATION (after critique refinement):
{formulation}

NOVELTY ASSESSMENT:
{novelty}

RECENT PAPERS:
{recent_papers}

Suggest 2-3 specific pivots that preserve the core idea but substantially increase novelty:

### Pivot 1: [Descriptive Name]
- **What changes**: Specific modifications to the method/framework
- **What stays**: Core elements preserved from the current approach
- **Why more novel**: How this differentiates from existing work
- **Key papers to position against**: Specific papers from the list
- **Estimated difficulty**: [Low / Medium / High]
- **Timeline impact**: How this affects the research timeline

### Pivot 2: [Descriptive Name]
...

### Pivot 3: [Descriptive Name]
...

## Recommendation
Which pivot offers the best novelty/effort tradeoff? Why?
What is the minimum viable experiment to validate the pivoted approach?
"""

# ── Research Question Tracking Prompts ───────────────────────────────

QUESTION_CHECK_PROMPT = """\
Check if any of these recent papers address the researcher's open questions.

OPEN QUESTIONS:
{questions}

RECENT PAPERS (titles + summaries from ArXiv digests):
{papers}

For each question that has a matching paper, output:
QUESTION: [copy the question text]
MATCH: [Yes or Partial]
PAPER: [paper title]
EVIDENCE: [1 sentence explaining how the paper relates to the question]

Only report matches (Yes or Partial). Skip questions with no matches.
If no questions have matches, output: NO MATCHES FOUND
"""

QUESTION_EXTRACTION_PROMPT = """\
Extract research questions from this text. A research question is an unresolved \
inquiry about methodology, theory, feasibility, or experimental design.

TEXT:
{text}

Extract questions that are:
- Substantive (not rhetorical or definitional)
- Specific enough to be answerable through research
- Related to methodology, theory, experiments, or comparisons

Output each question on its own line, prefixed with "Q: ".
If no research questions are found, output: NO QUESTIONS FOUND
"""
