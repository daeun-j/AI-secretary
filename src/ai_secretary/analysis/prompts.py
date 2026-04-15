"""LLM prompt templates for the AI Secretary.

Note: System prompts / personas are now stored as separate files
in config/personas/ and loaded automatically by the router.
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

PAPER_REFERENCE_PROMPT = """\
Write a structured summary of this paper for a PhD researcher working on: {project_context}

Paper Title: {title}
Authors: {authors}
Abstract: {abstract}

{abstract_note}Provide the following sections. Be technical and specific.

## Idea (Contributions)
Core idea and key contributions. What problem does this solve and what are the specific contributions? (2-3 sentences)

## Method
Describe the technical approach in 4-6 sentences. Name specific architectures, algorithms, loss functions, training procedures, key design choices. Use $inline$ LaTeX if it helps precision.

## Results
Main experimental findings. Name specific datasets, metrics, numbers, and comparisons to prior work. (2-4 sentences)

## Pros/Cons
Strengths:
- 2-3 bullet points on what the approach does well

Limitations:
- 2-3 bullet points on weaknesses or limitations

## Connections to My Work
How does this paper relate to the researcher's work? What ideas, techniques, or results could they borrow or build on? Be specific. (2-3 sentences)

## Code
Link to official code repository if mentioned in the paper. If not available, write "Not available".

IMPORTANT: Use markdown formatting. Be concise but technical. No filler.
FORMATTING: Do NOT use [[wikilinks]]. Reference papers by name only (no brackets, no bold).
"""

PAPER_SUMMARY_FULL_PROMPT = """\
Summarize this paper for a PhD researcher working on: {project_context}

Paper Title: {title}
Authors: {authors}

FULL PAPER TEXT:
{full_text}

You have access to the full paper. Provide EXACTLY 3 bullet points with richer detail than an abstract-only summary:

- **What**: What is the core contribution or finding? Include the specific problem solved and key result. (1-2 sentences)
- **How**: What is the key method or approach? Name specific architectures, techniques, loss functions, or algorithms. Mention key design choices. (1-2 sentences)
- **Relevance**: How does this relate to the researcher's project and what specific techniques or results can they use? (1-2 sentences)

IMPORTANT: Reply with ONLY the 3 bullet points above. Be technical and specific. Leverage details from the full paper that wouldn't appear in the abstract.
"""

PAPER_REFERENCE_FULL_PROMPT = """\
Write a structured summary of this paper for a PhD researcher working on: {project_context}

Paper Title: {title}
Authors: {authors}

FULL PAPER TEXT:
{full_text}

You have access to the full paper. Provide the following sections with detailed technical content.

## Idea (Contributions)
Core idea and key contributions. What problem does this solve and what are the specific contributions? Name concrete things (a new loss function, a dataset, a theorem, an architecture, etc.). (3-5 sentences)

## Method
Describe the technical approach in 5-8 sentences. Name specific architectures, algorithms, loss functions, training procedures, key design choices. Include key equations using $inline$ LaTeX. Cover the main pipeline or framework.

## Results
Summarize the main experimental results. Name specific datasets, metrics, and numbers. How does it compare to prior work? (3-5 sentences)

## Pros/Cons
Strengths:
- 2-3 bullet points on what the approach does well

Limitations:
- 2-3 bullet points on weaknesses or limitations

## Connections to My Work
How does this paper relate to the researcher's work? What ideas, techniques, or results could they borrow or build on? Be specific. (3-4 sentences)

## Code
Link to official code repository if mentioned in the paper. If not available, write "Not available".

IMPORTANT: Use markdown formatting. Be concise but technical. No filler. Leverage the full paper content for depth.
FORMATTING: Do NOT use [[wikilinks]]. Reference papers by name only (no brackets, no bold).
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

PAPER ORGANIZATION (Reference):
{reference_context}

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

RESEARCHER'S AI CONTEXT (the researcher's actual project goals, methods, and status — stay grounded in this):
{ai_context}

CONTEXT BRIEF (synthesized overview):
{context_brief}

PAPER ORGANIZATION (Reference):
{reference_context}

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

CRITICAL: Stay grounded in the researcher's ACTUAL research direction as described in the AI Context. The formulation must be rooted in the problems and methods the researcher is actively pursuing. Do NOT introduce new research problems or directions that are not described in the AI Context. Build upon what the researcher has already established.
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

PAPER LINKS (use these EXACT link formats when referencing papers):
{paper_links}

If multiple previous assessments are provided, note the TRAJECTORY of novelty ratings. Is novelty increasing, decreasing, or stable? What specific changes drove the trajectory?

## Novelty Assessment
> Rate: [Low / Moderate / Moderate-High / High / Very High]

### Comparison with Existing Work
For each of the 5+ most relevant existing works:
- [[wikilink|Paper Name]] or [Paper Name](url): How does the proposed approach differ? What is the precise delta?

Identify:
- What aspects are genuinely novel?
- What is incremental vs. paradigm-shifting?
- The specific gap this work fills in the literature

## Significance
- Would a top venue (NeurIPS/ICML/CVPR) reviewer find this compelling?
- What is the potential impact on the field?
- Who would use this and why?

Be honest and direct. Don't sugarcoat weaknesses.

FORMATTING RULE — CRITICAL:
- ONLY reference papers that appear in the PAPER LINKS list above.
- Copy the EXACT [[link|title]] format from the list. Example: if the list has "[[2023EDGE|EDGE]]", write exactly [[2023EDGE|EDGE]] — do NOT rearrange, add spaces, or modify.
- The separator between the link and display text is a PIPE character "|", NOT spaces or tabs.
- For papers NOT in the PAPER LINKS list, just use the plain paper name (no brackets, no bold).
- NEVER invent [[wikilinks]] for papers not in the list.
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

PAPER LINKS (use these EXACT link formats when referencing papers):
{paper_links}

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

FORMATTING RULE — CRITICAL:
- ONLY reference papers that appear in the PAPER LINKS list above.
- Copy the EXACT [[link|title]] format from the list. The separator is a PIPE character "|", NOT spaces or tabs.
- For papers NOT in the PAPER LINKS list, just use the plain paper name (no brackets, no bold).
- NEVER invent [[wikilinks]] for papers not in the list.
"""

# Deep mode uses the same multi-step pipeline but with extended token budgets
# and additional theoretical analysis in step 2.
ANALYSIS_STEP2_DEEP_PROMPT = """\
Perform a deep mathematical analysis of this research project.

PROJECT: {project_name}

RESEARCHER'S AI CONTEXT (the researcher's actual project goals, methods, and status — stay grounded in this):
{ai_context}

CONTEXT BRIEF (synthesized overview):
{context_brief}

PAPER ORGANIZATION (Reference):
{reference_context}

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

CRITICAL: Stay grounded in the researcher's ACTUAL research direction as described in the AI Context. The formulation must be rooted in the problems and methods the researcher is actively pursuing. Do NOT introduce new research problems or directions that are not described in the AI Context. Build upon what the researcher has already established.
"""

ANALYSIS_STEP5_SUGGESTIONS_PROMPT = """\
You are a senior research advisor reviewing {user_description}'s project.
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

PAPER LINKS (use these EXACT link formats when referencing papers):
{paper_links}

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

FORMATTING RULE — CRITICAL:
- ONLY reference papers that appear in the PAPER LINKS list above.
- Copy the EXACT [[link|title]] format from the list. The separator is a PIPE character "|", NOT spaces or tabs.
- For papers NOT in the PAPER LINKS list, just use the plain paper name (no brackets, no bold).
- NEVER invent [[wikilinks]] for papers not in the list.
"""

# Legacy single-shot prompts kept for backward compatibility
IDEA_ANALYSIS_PROMPT = ANALYSIS_STEP2_FORMULATION_PROMPT
IDEA_ANALYSIS_DEEP_PROMPT = ANALYSIS_STEP2_DEEP_PROMPT

CHAT_ROLLING_SUMMARY_PROMPT = """\
You maintain a rolling research-conversation summary for a PhD student on
project: {project_name}

Your job is to produce a compact narrative of WHERE THIS RESEARCH DISCUSSION
LEFT OFF so the next chat session can pick up the thread without asking
"wait, what were we talking about?".

PREVIOUS SUMMARY (may say "(none)" on the first save):
{previous_summary}

NEW CONVERSATION CHUNK (just saved by the researcher because they felt it
was worth keeping):
{new_chunk}

Produce an UPDATED summary that:

1. KEEPS items from the previous summary that are still relevant.
2. MERGES new threads, decisions, and open questions from the new chunk.
3. RETIRES items that were explicitly concluded, superseded, or pivoted away
   from in the new chunk. Do NOT just append — actively replace stale content.
4. Stays STRICTLY under {max_words} words total. Count carefully.
5. Uses these four section headers exactly, in this order:

   ## Topics
   ## Decisions
   ## Open threads
   ## Referenced materials

Style rules:

- Write in NARRATIVE voice about WHAT was discussed and WHERE it left off.
  Examples: "Critiqued E-M3RF for overlap handling", "Pivoted to learned
  fracture priors after reading a new paper", "Open: how to handle symmetric
  fragments".
- Do NOT write about the researcher's work patterns, habits, or behavior.
  That belongs in the behavioral profile, not here.
- Bullet points under each section. Max 5 bullets per section.
- If a section has no content, write "- _(none)_" rather than omitting it.

Wikilink rules (very important — broken links pollute the vault):

- Use [[wikilinks]] ONLY for things explicitly referenced in the new
  conversation chunk by name. Never invent names for concepts you think
  might have a page — if you are not certain a file exists, use **bold**
  instead of a wikilink.
- To refer to the project itself, use the form: [[1. AI_Context|{project_name}]]
  (this is the vault's convention for project references.)
- For papers, only link if the conversation includes a specific filename
  or quoted title (e.g. "the E-M3RF paper" → do NOT link; "2024_E-M3RF.md"
  → link as [[2024_E-M3RF]]).
- For abstract concepts (methods, theories, models) that were just mentioned
  in passing, prefer **bold text** over wikilinks. A post-processor will
  validate all links and strip broken ones to bold anyway, so when in doubt
  use bold.

Output ONLY the four sections. No preamble, no frontmatter, no explanation.
"""

CONTEXT_SUMMARY_PROMPT = """\
Summarize this research project's current state for future AI context.
The Idea file and Progression files are provided in full — pay special attention to them.

PROJECT: {project_name}
PHASE: {phase}

PROJECT FILES:
{file_contents}

Create a thorough summary covering:
1. **Research Goal**: What is this project trying to achieve?
2. **Key Methods**: What approaches are being explored?
3. **Current Phase & Status**: The project is in the **{phase}** phase. Describe what this means concretely — what has been accomplished, what is actively being worked on, and what remains before the next phase.
4. **Open Questions**: What needs to be resolved?
5. **Related Work**: Key papers and how they relate
6. **Progression**: How has the project evolved over time? Key milestones and pivots.

PHASE-SPECIFIC GUIDANCE:
- Exploring: Focus on breadth of ideas, gaps in literature, potential directions
- Formulating: Focus on problem formalization, mathematical framework, hypotheses
- Implementing: Focus on architecture decisions, technical challenges, code status
- Experimenting: Focus on experiment design, baselines, metrics, preliminary results
- Writing: Focus on narrative, contributions, positioning, missing experiments
- Under Review: Focus on reviewer concerns, rebuttals, weaknesses to address
- Revising: Focus on what changed, what reviewers asked for, remaining revisions
- Done: Focus on final contributions, impact, and future work directions
- Paused: Note why paused and what would be needed to resume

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

PAPER LINKS (use these link formats when referencing papers):
{paper_links}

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

FORMATTING RULE: Copy the EXACT [[link|title]] format from the PAPER LINKS list. The separator is "|", NOT spaces. For papers not in the list, use the plain name (no brackets, no bold). NEVER invent wikilinks.
"""

ANALYSIS_CRITIQUE_TOUGH_PROMPT = """\
You are a harsh, skeptical senior reviewer at a top venue (NeurIPS/ICML/CVPR).
Your job is to find every possible weakness. Better to hear it now than from Reviewer 2.

PROJECT: {project_name}

PROPOSED FORMULATION:
{formulation}

RECENT PAPERS IN THIS AREA:
{recent_papers}

PAPER LINKS (use these link formats when referencing papers):
{paper_links}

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

FORMATTING RULE: Copy the EXACT [[link|title]] format from the PAPER LINKS list. The separator is "|", NOT spaces. For papers not in the list, use the plain name (no brackets, no bold). NEVER invent wikilinks.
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

# ── Iterative Deep Mode: Evidence & Verification Prompts ─────────────

EVIDENCE_TRIAGE_PROMPT = """\
You are triaging whether the current research formulation needs NEW ArXiv evidence \
or whether existing vault evidence is sufficient.

PROJECT: {project_name}

FORMULATION (after critique + refinement):
{formulation}

EXISTING EVIDENCE ALREADY AVAILABLE:
{existing_evidence}

VAULT SEARCH RESULTS (annotations and notes found):
{vault_results}

Decide:
1. Is the vault evidence + previous analysis sufficient to verify the key claims?
2. Does the formulation make NEW claims that existing evidence doesn't cover?

Output your decision in this EXACT format:

DECISION: VAULT_SUFFICIENT
or
DECISION: NEED_ARXIV

REASON: [1-2 sentences explaining why ArXiv is or isn't needed]

If NEED_ARXIV, also provide 3-5 targeted search queries:
QUERY: [specific arxiv search query targeting an uncovered claim]
QUERY: [another specific query]
...

Focus queries on the GAPS — what the vault evidence doesn't cover.
Do NOT repeat searches that would find papers already in the vault.
"""

VERIFICATION_RUBRIC_PROMPT = """\
Score the following research formulation on a 5-criterion rubric.

PROJECT: {project_name}

FORMULATION:
{formulation}

EVIDENCE DOSSIER (vault + ArXiv evidence gathered):
{evidence_dossier}

RECENT PAPERS IN THIS AREA:
{recent_papers}

Score each criterion from 1 to 5:

### 1. Mathematical Rigor (score: ?/5)
- Are the problem, objective, and algorithm formally defined?
- Are assumptions stated and justified?
- Are there gaps in the derivation?

### 2. Novelty Strength (score: ?/5)
- How clearly differentiated is this from existing work?
- Is the delta over prior work precisely articulated?
- Would a reviewer find this sufficiently novel?

### 3. Feasibility (score: ?/5)
- Can this be implemented with available resources?
- Are the compute/data requirements realistic?
- Are failure modes acknowledged?

### 4. Evidence Support (score: ?/5)
- Are key claims supported by evidence (vault papers, ArXiv results)?
- Are there unsupported claims that need additional evidence?
- Does the evidence actually support or contradict the approach?

### 5. Gap Coverage (score: ?/5)
- Does the formulation address known gaps in the literature?
- Are the critique points from Round 1 adequately addressed?
- Is the positioning against related work thorough?

After scoring, provide:

SCORES: [X, X, X, X, X]
AVERAGE: [average score]
VERDICT: PASS
or
VERDICT: REVISE

PASS if average >= 3.5 and no criterion scores 1.
REVISE if average < 3.5 or any criterion scores 1.

KEY_ISSUES: [If REVISE, list the 2-3 specific issues that must be fixed]
"""

EVIDENCE_REFORMULATION_PROMPT = """\
Re-formulate the research problem incorporating new evidence and verification feedback.

PROJECT: {project_name}

ORIGINAL FORMULATION (after Round 1 critique+refine):
{formulation}

VERIFICATION FEEDBACK:
{verification}

EVIDENCE DOSSIER:
{evidence_dossier}

Instructions:
1. Address each issue identified in the verification feedback
2. Incorporate relevant evidence to strengthen weak claims
3. Improve scores on criteria rated below 3
4. Mark all changes with > [!evidence] callouts explaining what evidence supports the change

Keep the same structure:
## Problem Formulation
## Mathematical Framework
### Objective Function
### Key Equations
### Algorithm

But with ALL verification issues addressed and evidence integrated.
When referencing vault papers, copy their EXACT [[link|title]] from the evidence dossier.
Do NOT invent new [[wikilinks]] — only use links that appear in the evidence dossier above.
"""

LIGHT_VERIFICATION_PROMPT = """\
Quick re-verification of the revised formulation after Round 2.

PROJECT: {project_name}

REVISED FORMULATION:
{formulation}

EVIDENCE DOSSIER:
{evidence_dossier}

Re-score on the same 5 criteria (1-5 each):
1. Mathematical Rigor: ?/5
2. Novelty Strength: ?/5
3. Feasibility: ?/5
4. Evidence Support: ?/5
5. Gap Coverage: ?/5

SCORES: [X, X, X, X, X]
AVERAGE: [average]

Note which criteria improved from Round 1 and which still need work.
Keep this brief — focus on delta from Round 1.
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

KEYWORD_EXTRACTION_PROMPT = """\
You are a research keyword extraction specialist. Given a research idea description, \
extract search keywords that would be effective for finding related academic papers on ArXiv and Google Scholar.

IDEA CONTENT:
{idea_content}

Extract two types of keywords:

1. **main_keywords**: Core concepts that each deserve their own independent search query. \
These should be specific technical terms or method names central to the idea. \
Provide 2-4 main keywords, each 2-5 words.

2. **extra_keywords**: Broader related terms that help cast a wider net. \
These are secondary topics, alternative phrasings, or adjacent research areas. \
Provide 3-6 extra keywords, each 1-4 words.

Output format (exactly this, one keyword per line):
MAIN:
<keyword1>
<keyword2>
...
EXTRA:
<keyword1>
<keyword2>
...
"""

# ── Multi-Model Analysis Prompts ────────────────────────────────────

MULTIMODEL_FORMULATION_PROMPT = """\
Based on this research context, formulate a precise research problem and mathematical framework.

PROJECT: {project_name}

RESEARCHER'S AI CONTEXT (the researcher's actual project goals, methods, and status — stay grounded in this):
{ai_context}

CONTEXT BRIEF:
- Project Tracker: {project_tracker}
- Related Annotations: {annotations}
- Recent ArXiv Digests: {recent_papers}
- Previous Analysis Evolution: {analysis_evolution}

PAPER ORGANIZATION (Reference):
{reference_context}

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

{deep_extra}
{focus_instruction}
Be rigorous. Reference specific methods from related work where applicable.

CRITICAL: Stay grounded in the researcher's ACTUAL research direction as described in the AI Context. The formulation must be rooted in the problems and methods the researcher is actively pursuing. Do NOT introduce new research problems or directions that are not described in the AI Context. Build upon what the researcher has already established.
"""

MULTIMODEL_DEEP_EXTRA = """\
### Theoretical Analysis
- Convergence properties (if applicable)
- Complexity analysis (time and space)
- Connections to established theory (e.g., variational inference, optimal transport, diffusion processes, energy-based models)
- Information-theoretic interpretation (if applicable)

### Implementation Notes
- Key architectural choices and alternatives considered
- Critical hyperparameters and sensitivity analysis
- Potential numerical issues and mitigations

Be extremely rigorous. This should read like a methods section of a top venue paper.
"""

MULTIMODEL_CLAUDE_SYSTEM = """\
You are an expert research analyst for {user_description} working on AI/deep learning.
You provide rigorous, honest analysis of research ideas — first as an adversarial critic, then as a synthesizer of final reports.

Use the project context provided to understand the researcher's specific topics.

Key behaviors:
- Be direct and critical. Better to hear weaknesses now than from Reviewer 2.
- Reference specific papers, methods, and mathematical details.
- When assessing novelty, compare against concrete existing work.
- Use Obsidian-compatible markdown: $inline$ math, $$block$$ math, > [!note] callouts.
- Keep output focused and concise — no filler, no excessive hedging.
{tough_extra}
"""

MULTIMODEL_CLAUDE_SYSTEM_TOUGH_EXTRA = """\

REVIEWER MODE: You are a harsh, skeptical senior reviewer at NeurIPS/ICML/CVPR. \
Your job is to find every possible weakness. Be brutally honest.
Rate issues as: [Minor / Moderate / Major / Fatal].
"""

MULTIMODEL_CRITIQUE_PROMPT = """\
Critique this research formulation. I need you to find every weakness so we can strengthen the work.

PROJECT: {project_name}

PROPOSED FORMULATION (by Gemini Pro):
{formulation}

PROJECT CONTEXT:
{ai_context}

RECENT PAPERS IN THIS AREA:
{recent_papers}

EXISTING WORK IN RESEARCHER'S COLLECTION:
{existing_work}

PAPER LINKS (use these EXACT link formats when referencing papers):
{paper_links}

{evidence_instruction}
{focus_instruction}
Provide a structured critique covering:

## Critique

### Logical Gaps
- Unstated assumptions? Missing reasoning steps?
- Severity: [Minor / Moderate / Major / Fatal]

### Unsupported Claims
- What claims lack evidence or justification?

### Missing Baselines
- Obvious comparisons absent? Prior work not acknowledged?

### Unclear Novelty
- Where is the novelty claim weakest?
- What could a reviewer attack as incremental?

### Methodological Weaknesses
- What could break in practice? Failure modes?

End with: **Top 3 issues that MUST be addressed** (prioritized).

FORMATTING RULE: Copy EXACT [[link|title]] from PAPER LINKS. For papers not in the list, use plain name. NEVER invent wikilinks.
"""

MULTIMODEL_CRITIQUE_EVIDENCE_INSTRUCTION = """\
IMPORTANT: Before critiquing, search the web for 3-5 recent papers (2023-2026) that are most relevant to this formulation. Look for:
- Papers with similar problem formulations or methods
- Papers that could serve as strong baselines
- Papers that may have already solved part of this problem

Include a brief "## Evidence from Literature" section with what you found before the critique.
"""

MULTIMODEL_REFINE_PROMPT = """\
Revise the research formulation to address ALL critique points raised by Claude.

PROJECT: {project_name}

ORIGINAL FORMULATION:
{formulation}

CRITIQUE FROM CLAUDE (adversarial review — every point must be addressed):
{critique}

## Refined Formulation

For each critique point:
1. Acknowledge the weakness explicitly
2. Provide a concrete fix, mitigation, or justification
3. If a "Fatal" issue was raised, consider pivoting the approach

Then rewrite the complete formulation with:
- Strengthened and explicitly stated assumptions
- Addressed gaps with concrete solutions
- Clearer novelty positioning against specific prior work
- If evidence/papers were mentioned in the critique, integrate them

Maintain full mathematical rigor. Use $inline$ and $$block$$ notation.

CRITICAL: Stay grounded in the researcher's ACTUAL research direction. Address the critique but don't drift into a completely different problem.
"""

MULTIMODEL_SYNTHESIS_PROMPT = """\
Now synthesize everything into a concise final analysis report.

You have the full context from your critique phase. Here is the refined formulation that addressed your feedback:

PROJECT: {project_name}

REFINED FORMULATION (by Gemini Pro, addressing your critique):
{refined_formulation}

OPEN RESEARCH QUESTIONS:
{open_questions}

PREVIOUS ANALYSIS EVOLUTION:
{analysis_evolution}

PAPER LINKS (use these EXACT link formats):
{paper_links}

Produce a concise, coherent report with these sections:

## Novelty Assessment
> Rate: [Low / Moderate / Moderate-High / High / Very High]
- Compare against 3-5 most relevant existing works
- What is genuinely novel vs incremental?
- Trajectory: how has novelty evolved from previous analyses?

## Experiment Design
### Feasibility
- Data, compute, implementation challenges
### Baselines
- 3-5 specific models/papers to compare against
### Metrics & Expected Results
- Primary metrics, success criteria, go/no-go milestones

## Suggestions
### Strengthen Novelty (2-3 specific actions)
### Improve Method (2-3 specific changes)
### Immediate Next Steps (3-5 prioritized actions for this week)

Keep the total report under 1500 words. Be specific and actionable — no filler.
Every paper reference must use EXACT [[link|title]] from PAPER LINKS or plain name.
"""


# =====================================================================
# Feedback Mode System
# =====================================================================

FEEDBACK_MODES = {
    "explore": "Explore and compare research directions",
    "formulate": "Help formalize a research direction",
    "stress_test": "Adversarial stress-test of formulation",
    "pre_submit": "Simulate reviewer feedback before submission",
    "post_review": "Respond to actual reviewer comments",
}

FOCUS_AREA_INSTRUCTION = """\

RESEARCHER'S SPECIFIC FOCUS:
The researcher specifically wants feedback on: {focus_area}
Prioritize this area while still covering the full scope.
"""

USER_GUIDANCE_SECTION = """\

RESEARCHER'S GUIDANCE ON THE FEEDBACK:
{user_guidance}

Address the points the researcher highlighted. For points they said to ignore, \
skip them unless they are genuinely critical.
"""

# --- Claude system prompt extras per mode ---

MODE_SYSTEM_EXTRAS = {
    "explore": (
        "\nYou are helping the researcher explore and evaluate research "
        "directions. Be balanced and constructive — compare trade-offs honestly.\n"
    ),
    "formulate": (
        "\nYou are helping the researcher formalize their approach. Be "
        "constructive — help them build, don't tear down.\n"
    ),
    "stress_test": "",
    "pre_submit": (
        "\nYou are simulating conference reviewers. Be realistic and "
        "calibrated to actual venue standards.\n"
    ),
    "post_review": (
        "\nYou are helping the researcher respond to actual peer reviews. "
        "Be strategic — help them craft effective rebuttals.\n"
    ),
}

# --- Progress / output labels per mode ---

STEP_LABELS = {
    "explore": (
        "Gemini exploring directions",
        "Claude evaluating directions",
        "Gemini developing top direction(s)",
        "Claude recommending",
    ),
    "formulate": (
        "Gemini Pro formulating",
        "Claude reviewing constructively",
        "Gemini Pro refining",
        "Claude synthesizing",
    ),
    "stress_test": (
        "Gemini Pro formulating",
        "Claude critiquing",
        "Gemini Pro refining",
        "Claude synthesizing",
    ),
    "pre_submit": (
        "Gemini Pro formulating",
        "Claude simulating reviewers",
        "Gemini Pro drafting responses",
        "Claude assessing readiness",
    ),
    "post_review": (
        "Gemini analyzing reviews",
        "Claude classifying review points",
        "Gemini drafting rebuttal",
        "Claude finalizing rebuttal",
    ),
}

OUTPUT_SECTION_LABELS = {
    "explore": (
        "Research Directions",
        "Direction Evaluation",
        "Developed Directions",
    ),
    "formulate": (
        "Problem Formulation",
        "Constructive Review",
        "Refined Formulation",
    ),
    "stress_test": (
        "Problem Formulation",
        "Adversarial Critique",
        "Refined Formulation",
    ),
    "pre_submit": (
        "Problem Formulation",
        "Reviewer Panel",
        "Author Responses",
    ),
    "post_review": (
        "Review Analysis",
        "Point Classification",
        "Rebuttal Draft",
    ),
}


# =====================================================================
# EXPLORE MODE prompts
# =====================================================================

EXPLORE_STEP1_PROMPT = """\
Based on this research context, identify and compare 3-4 promising research directions.

PROJECT: {project_name}

RESEARCHER'S AI CONTEXT:
{ai_context}

CONTEXT:
- Project Tracker: {project_tracker}
- Related Annotations: {annotations}
- Recent ArXiv Papers: {recent_papers}
- Previous Analysis Evolution: {analysis_evolution}
- Paper Organization: {reference_context}

{deep_extra}
{focus_instruction}

For each direction:

## Direction [N]: [Name]

### Core Idea
What is the research question? (2-3 sentences)

### Technical Approach
How would you solve it? Key methods, models, algorithms. (3-5 sentences, use $inline$ math where helpful)

### Expected Contribution
What's new? Why would a venue accept this? (2-3 sentences)

### Key Risks
What could go wrong? What's the hardest part? (2-3 bullets)

### Effort Estimate
[Small: 1-2 months | Medium: 3-4 months | Large: 5+ months]

After all directions:

## Quick Comparison
| Direction | Novelty | Feasibility | Impact | Risk |
|-----------|---------|-------------|--------|------|

CRITICAL: Ground all directions in the researcher's ACTUAL project context from the AI Context. \
Build on what they've established — don't invent unrelated directions.
"""

EXPLORE_STEP2_PROMPT = """\
Evaluate these research directions for {user_description}.

PROJECT: {project_name}

PROPOSED DIRECTIONS:
{formulation}

PROJECT CONTEXT:
{ai_context}

RECENT PAPERS:
{recent_papers}

EXISTING WORK IN RESEARCHER'S COLLECTION:
{existing_work}

PAPER LINKS:
{paper_links}

{evidence_instruction}
{focus_instruction}

For each direction, evaluate:

## Direction [N]: [Name]

### Novelty Check
- Who else is doing this? Cite specific papers.
- What's genuinely new vs. incremental?
- Rating: [Low / Moderate / High / Very High]

### Feasibility Check
- Can the researcher do this in the estimated timeframe?
- Data availability? Compute requirements?
- Implementation complexity?
- Rating: [Low / Moderate / High]

### Project Fit
- Does this align with the researcher's skills and existing work?
- Does it build on current progress or require starting fresh?
- Conference fit: which venue(s) would accept this?

End with:

## Ranking
1. [Best direction] — why
2. ...

## Red Flags
Any directions that should be dropped entirely? Why?

FORMATTING: Use EXACT [[link|title]] from PAPER LINKS for references.
"""

EXPLORE_STEP3_PROMPT = """\
Based on the evaluation, develop the most promising direction(s) in detail.

PROJECT: {project_name}

DIRECTIONS EXPLORED:
{formulation}

EVALUATION:
{critique}
{user_guidance_section}

For the top-ranked direction(s), provide:

## Detailed Development

### Problem Formulation
- Precise input/output specification
- Key assumptions and constraints
- Use $inline$ and $$block$$ math where appropriate

### Method Outline
- Architecture or algorithm sketch
- Key design choices and alternatives
- What makes this approach different from existing work

### First Experiment
- The simplest experiment that tests the core hypothesis
- Expected outcome if the idea works
- Expected outcome if it doesn't (and what that tells you)

### Critical Path
- What must be figured out first?
- What can be parallelized?
- Biggest unknown to resolve

CRITICAL: Stay grounded in the researcher's context. Develop what they can actually build on.
"""

EXPLORE_STEP4_PROMPT = """\
Synthesize everything into a clear recommendation.

PROJECT: {project_name}

DEVELOPED DIRECTIONS:
{refined_formulation}

OPEN RESEARCH QUESTIONS:
{open_questions}

PREVIOUS ANALYSIS EVOLUTION:
{analysis_evolution}

PAPER LINKS:
{paper_links}

## Recommendation
Which direction(s) to pursue and why. (3-5 sentences)

## This Week's Experiments
3-5 concrete actions the researcher should take THIS WEEK to validate the chosen direction. \
Be specific: "Run X on dataset Y and compare against Z."

## Decision Points
What results would confirm this is the right direction? What results would signal a pivot?

## Parking Lot
Ideas from other directions worth revisiting later.

Keep under 800 words. Be specific and actionable.
FORMATTING: Use EXACT [[link|title]] from PAPER LINKS.
"""


# =====================================================================
# FORMULATE MODE prompts (step 1 and 4 reuse existing)
# =====================================================================

FORMULATE_STEP2_PROMPT = """\
Review this research formulation constructively. Help the researcher complete and strengthen it.

PROJECT: {project_name}

PROPOSED FORMULATION:
{formulation}

PROJECT CONTEXT:
{ai_context}

RECENT PAPERS:
{recent_papers}

EXISTING WORK IN RESEARCHER'S COLLECTION:
{existing_work}

PAPER LINKS:
{paper_links}

{evidence_instruction}
{focus_instruction}

## What's Working
Which aspects of the formulation are strong? (2-3 points)

## What's Unclear
- Ambiguous definitions or assumptions?
- Steps that need more detail?

## What's Missing
- Key related work not considered?
- Assumptions that need explicit statement?
- Edge cases or failure modes not addressed?

## Suggestions
For each gap or unclear point, suggest a specific way to address it. \
Don't just point out problems — offer solutions.

## Priority List
Top 3 things to work on next, ordered by importance.

Tone: You're a supportive senior colleague, not Reviewer 2. Help them build.
FORMATTING: Use EXACT [[link|title]] from PAPER LINKS.
"""


# =====================================================================
# PRE-SUBMIT MODE prompts (step 1 reuses existing)
# =====================================================================

PRESUBMIT_STEP2_PROMPT = """\
Simulate a review panel for this research. You are three reviewers at a top AI venue.

PROJECT: {project_name}

RESEARCH FORMULATION:
{formulation}

PROJECT CONTEXT:
{ai_context}

RECENT PAPERS:
{recent_papers}

EXISTING WORK:
{existing_work}

PAPER LINKS:
{paper_links}

{evidence_instruction}
{focus_instruction}

Write three independent reviews:

## Reviewer 1 (Methodology Expert)
**Overall Score: [1-10]**
**Summary:** (2-3 sentences)
**Strengths:**
- ...
**Weaknesses:**
- [Minor/Major/Critical] ...
**Questions for Authors:**
- ...

## Reviewer 2 (Novelty & Positioning Expert)
**Overall Score: [1-10]**
**Summary:** (2-3 sentences)
**Strengths:**
- ...
**Weaknesses:**
- [Minor/Major/Critical] ...
**Questions for Authors:**
- ...

## Reviewer 3 (Experiments & Reproducibility Expert)
**Overall Score: [1-10]**
**Summary:** (2-3 sentences)
**Strengths:**
- ...
**Weaknesses:**
- [Minor/Major/Critical] ...
**Questions for Authors:**
- ...

## Meta-Review
- **Consensus strengths:** ...
- **Consensus weaknesses:** ...
- **Likely outcome:** [Accept / Weak Accept / Borderline / Weak Reject / Reject]
- **What would flip the decision:** ...

Be realistic. Base scores on actual venue standards.
FORMATTING: Use EXACT [[link|title]] from PAPER LINKS.
"""

PRESUBMIT_STEP3_PROMPT = """\
Draft author responses to the reviewer feedback.

PROJECT: {project_name}

ORIGINAL FORMULATION:
{formulation}

REVIEWER FEEDBACK:
{critique}
{user_guidance_section}

For each reviewer's main concerns, draft a response:

## Response to Reviewer 1
For each weakness/question:
> **R1.W1**: [quote the weakness]

**Response:** [concrete response — fix description, clarification, or respectful disagreement with evidence]

## Response to Reviewer 2
(same format)

## Response to Reviewer 3
(same format)

## Required Changes
Based on the reviews, list concrete changes needed:
1. [Change] — addresses R_.W_
2. ...

Keep responses concise and professional. No defensive language.
"""

PRESUBMIT_STEP4_PROMPT = """\
Synthesize the review simulation into a submission readiness assessment.

PROJECT: {project_name}

AUTHOR RESPONSES:
{refined_formulation}

OPEN QUESTIONS:
{open_questions}

PREVIOUS ANALYSIS:
{analysis_evolution}

PAPER LINKS:
{paper_links}

## Submission Readiness

### Score Prediction
| Reviewer | Predicted Score | Confidence |
|----------|----------------|------------|
| R1 (Methods) | X/10 | High/Med/Low |
| R2 (Novelty) | X/10 | High/Med/Low |
| R3 (Experiments) | X/10 | High/Med/Low |

### Top 5 Weaknesses to Fix Before Submission
1. [Most critical] — estimated effort
2. ...

### Strengths to Emphasize
Key selling points to highlight in the paper.

### Pre-Submission Checklist
- [ ] [specific action item]
- [ ] ...

### Verdict
**Submit now / Fix and submit / Major revision needed / Reconsider venue**

Reasoning: (2-3 sentences)

Keep under 1000 words.
FORMATTING: Use EXACT [[link|title]] from PAPER LINKS.
"""


# =====================================================================
# POST-REVIEW MODE prompts
# =====================================================================

POST_REVIEW_STEP1_PROMPT = """\
Analyze the research in light of actual reviewer feedback.

PROJECT: {project_name}

RESEARCHER'S AI CONTEXT:
{ai_context}

CONTEXT:
- Project Tracker: {project_tracker}
- Related Annotations: {annotations}
- Recent ArXiv Papers: {recent_papers}
- Previous Analysis: {analysis_evolution}
- Paper Organization: {reference_context}

{focus_instruction}

ACTUAL REVIEWER COMMENTS:
{reviewer_comments}

## Review Summary
- Number of reviewers, overall sentiment
- Common themes across reviews
- Score summary (if scores provided)

## Key Critique Themes
Group reviewer comments into themes:
1. **[Theme]**: Which reviewers raise this? How severe?
2. ...

## Alignment with Project State
- Which critiques align with known limitations?
- Any surprises — critiques about things thought to be solid?

## Initial Assessment
How significant are these reviews? \
[Minor revisions likely sufficient / Major revisions needed / Fundamental concerns]
"""

POST_REVIEW_STEP2_PROMPT = """\
Classify each reviewer point and suggest response strategies.

PROJECT: {project_name}

REVIEW ANALYSIS:
{formulation}

PROJECT CONTEXT:
{ai_context}

RECENT PAPERS:
{recent_papers}

EXISTING WORK:
{existing_work}

PAPER LINKS:
{paper_links}

{evidence_instruction}
{focus_instruction}

ACTUAL REVIEWER COMMENTS:
{reviewer_comments}

For each substantive reviewer point:

## Reviewer [N], Point [M]
> [Quote or paraphrase the point]

**Classification:** [Valid Critique | Misunderstanding | Out of Scope | Editorial | Already Addressed]
**Severity:** [Minor | Moderate | Major | Critical]
**Response Strategy:**
- Valid Critique → What experiment or revision addresses it?
- Misunderstanding → What clarification is needed?
- Already Addressed → Where in the paper? Why was it missed?
**Effort:** [Quick fix | Moderate revision | New experiment needed]

---

After all points:

## Response Priority Matrix
| Priority | Points | Strategy | Effort |
|----------|--------|----------|--------|
| Must address | ... | ... | ... |
| Should address | ... | ... | ... |
| Nice to address | ... | ... | ... |
| Can push back | ... | ... | ... |

FORMATTING: Use EXACT [[link|title]] from PAPER LINKS.
"""

POST_REVIEW_STEP3_PROMPT = """\
Draft point-by-point rebuttal responses.

PROJECT: {project_name}

REVIEW CLASSIFICATION:
{formulation}

RESPONSE STRATEGIES:
{critique}
{user_guidance_section}

Draft the actual rebuttal text for each reviewer:

## Response to Reviewer [N]

We thank Reviewer [N] for their constructive feedback.

> **Point [M]**: [quote]

[Response — factual, concise, specific. Reference sections/figures. \
For new experiments, describe exactly what you'll run.]

---

Guidelines:
- Acknowledge valid critiques and describe the fix
- For misunderstandings: clarify without being defensive
- Reference specific sections, equations, tables by number
- If new experiments are promised, be specific about what you'll run

Keep responses professional and concise.
"""

POST_REVIEW_STEP4_PROMPT = """\
Compile the final rebuttal package and revision plan.

PROJECT: {project_name}

DRAFT REBUTTAL:
{refined_formulation}

OPEN QUESTIONS:
{open_questions}

PREVIOUS ANALYSIS:
{analysis_evolution}

PAPER LINKS:
{paper_links}

## Rebuttal Summary

### Key Arguments
The 3-5 most important points across all reviewer responses.

### Revision Plan

#### Must-Do Changes (before resubmission)
| # | Change | Addresses | Effort | Section |
|---|--------|-----------|--------|---------|
| 1 | ... | R1.3, R2.1 | ... | Sec X.Y |

#### Should-Do Changes (strengthen the paper)
| # | Change | Addresses | Effort | Section |
|---|--------|-----------|--------|---------|

#### New Experiments Needed
1. [Experiment] — addresses [points] — estimated [time]
2. ...

### Timeline
Suggested order of revisions with estimated total time.

### Risk Assessment
- What if a promised experiment doesn't show improvement?
- Backup plans for risky changes

Keep under 1200 words. Be actionable.
FORMATTING: Use EXACT [[link|title]] from PAPER LINKS.
"""


# =====================================================================
# Generic refine prompt with user guidance support
# =====================================================================

REFINE_WITH_GUIDANCE_PROMPT = """\
Revise the research formulation based on the feedback.

PROJECT: {project_name}

ORIGINAL FORMULATION:
{formulation}

FEEDBACK:
{critique}
{user_guidance_section}

For each feedback point being addressed:
1. Acknowledge the point explicitly
2. Provide a concrete fix, mitigation, or justification
3. If a critical issue was raised, consider pivoting the approach

Rewrite the complete formulation with all improvements incorporated.
Use $inline$ and $$block$$ math notation. Maintain full mathematical rigor.

CRITICAL: Stay grounded in the researcher's ACTUAL research direction. \
Address feedback but don't drift into a different problem.
"""


# =====================================================================
# Mode → prompt template mapping
# =====================================================================

MODE_PROMPTS = {
    "explore": (
        EXPLORE_STEP1_PROMPT,
        EXPLORE_STEP2_PROMPT,
        EXPLORE_STEP3_PROMPT,
        EXPLORE_STEP4_PROMPT,
    ),
    "formulate": (
        MULTIMODEL_FORMULATION_PROMPT,
        FORMULATE_STEP2_PROMPT,
        REFINE_WITH_GUIDANCE_PROMPT,
        MULTIMODEL_SYNTHESIS_PROMPT,
    ),
    "stress_test": (
        MULTIMODEL_FORMULATION_PROMPT,
        MULTIMODEL_CRITIQUE_PROMPT,
        REFINE_WITH_GUIDANCE_PROMPT,
        MULTIMODEL_SYNTHESIS_PROMPT,
    ),
    "pre_submit": (
        MULTIMODEL_FORMULATION_PROMPT,
        PRESUBMIT_STEP2_PROMPT,
        PRESUBMIT_STEP3_PROMPT,
        PRESUBMIT_STEP4_PROMPT,
    ),
    "post_review": (
        POST_REVIEW_STEP1_PROMPT,
        POST_REVIEW_STEP2_PROMPT,
        POST_REVIEW_STEP3_PROMPT,
        POST_REVIEW_STEP4_PROMPT,
    ),
}
