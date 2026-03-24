Looking at the recent activity, there are two new papers on March 22:

1. **Kimodo (Rempe et al. 2026)** — A major NVIDIA paper on scaling controllable human motion generation. Strong signal reinforcing Direction #4, and introduces a "scaling" dimension that contrasts with the researcher's principled/energy-based approach.
2. **Bayesian Nonparametric Framework for Disentangled Representations** — AI-Summarized with relevance: 0. Auto-generated, barely registered. Mildly reinforces the disentanglement thread but very weak signal.

Changes I'll make:
- **BOOST** Direction #4 with Kimodo mention
- **UPDATE** Recent Reading Patterns with March 22 cluster
- **REFINE** Gaps #1 to contrast with Kimodo's scaling paradigm
- **REFINE** Emerging shifts to note scaling-vs-compositionality tension
- Everything else stays identical

---

# Research Interest Profile
Last updated: 2026-03-22

## Active Research Directions

1. **Energy-based diffusion models for music-conditioned dance generation** — The primary research thrust. Reading deeply into compositional energy functions (Du et al.), Hopfield-network reinterpretations of attention (Ramsauer et al.), and latent diffusion for motion (MLD). Recently reinforced by reading Energy-Based Cross Attention (Park et al. 2023), which formalizes cross-attention as Bayesian posterior update through energy minimization — a direct theoretical anchor for the project's EBM-attention architecture. The goal is interpretable, composable control over choreographic generation rather than black-box denoising.

2. **Music performance error detection and AI-assisted music education** — A concentrated Jan 2026 reading burst covering score-informed transcription (Benetos 2012), dictionary-based error identification (Wang 2017), and modern transformer approaches (LadderSym 2025, Chou 2025). Actively building toward a violin tutoring system with real-time feedback.

3. **3D fragment reassembly without explicit pose estimation** — Pursuing a Gaussian-splatting approach with fragment affinity scores and crack regularization, informed by reading on SO(3)-equivariant networks (Vector Neurons), multimodal reassembly (E-M3RF), and diffusion-based registration methods. Recent DeepSDF reading suggests revisiting continuous SDF representations as a complementary shape prior.

4. **Multimodal motion generation with cross-modal conditioning** — Reading across text-to-motion (MLD), music-to-dance (DanceEditor, UniMuMo), action-reaction flow matching (ARFlow), and interactive dance (Duolando). Interested in how different conditioning modalities (text, music, physics) can be independently composed. Recent disentanglement reading (EncDiff) hints at formalizing conditioning disentanglement via cross-attention inductive biases rather than ad hoc architectural choices. Kimodo (Rempe et al. 2026) demonstrates that scaling controllable motion generation with large diverse datasets and multiple control signals yields strong results — sharpening the question of whether energy-based compositionality offers complementary advantages (interpretability, editability) that pure data scaling does not.

5. **Physics-constrained human motion modeling** — Highlighted ZMP stability in HUMOS, SDF-based physical guidance in ARFlow, and body-shape-conditioned generation. Values hard physical plausibility over purely data-driven realism.

6. **Active inference and free energy principle for embodied AI** — A deep personal interest (6+ dedicated papers, multiple potential idea files including "Diffusion+Active Inference" and "Free-Energy with Human Motion"). Exploring how variational free energy minimization connects to modern generative models. The recent TD-VAE reading (Gregor et al. 2019) — with its emphasis on agents maintaining "mental simulators" and belief-state jumps — provides a concrete bridge between world-model architectures and active inference's predictive coding framework.

7. **Robot self-modeling and machine consciousness** — An intellectual thread with 7 papers on global workspace theory, self/other distinction, and predictive-coding-based self-models. Not yet an active project but clearly a sustained fascination.

## Methods I'm Drawn To

- **Energy-based models and Hopfield networks** — 55 papers in the EBM collection; using EBM reinterpretation of cross-attention (Energy-Based Transformers) as the core of their dance generation architecture. Energy-Based Cross Attention (Park et al. 2023) adds Bayesian context update framing — energy minimization as posterior inference over conditioning signals
- **Latent diffusion and flow matching** — MLD's two-orders-of-magnitude speedup was highlighted; ARFlow's flow matching with physical reprojection guidance was closely annotated
- **Compositional generation via energy product rules** — $p(x|c_1 \wedge c_2) \propto p(x)\prod_i p(x|c_i)/p(x)$ for combining dance concepts; Boolean operations on energy functions
- **Disentanglement and identifiability theory** — New thread: EncDiff uses diffusion cross-attention as an inductive bias for disentanglement; Kivva et al. (2022) proves identifiability of deep generative models without auxiliary information. Suggests growing interest in principled guarantees that latent factors are recoverable and separable — directly relevant to disentangling conditioning modalities in motion generation
- **SO(3)-equivariant representations** — Vector Neurons framework for rotation-equivariant point cloud processing; directly applied to fragment reassembly
- **InfoNCE and contrastive alignment losses** — Used for text-motion pairing in their dance model; frequently highlighted in cross-modal conditioning papers
- **Differentiable rendering with masked losses** — Gaussian splatting with fragment affinity scores; photometric + consistency + regularization loss trifecta
- **State-space models and structured sequential inference** — Expanding from SaShiMi/S4 (Hurwitz matrix parameterization for stable audio generation) to Structured Inference Networks (Krishnan et al. 2017) for nonlinear SSMs with recognition networks. Building a fuller picture of sequential latent variable models as alternatives to autoregressive transformers
- **Off-policy RL for sequential generation** — Duolando's RL-based dance accompaniment; RL in the reassembly project (Pottery); intersection of generation and decision-making
- **World models and temporal abstraction** — TD-VAE's belief-state formulation and jumpy predictions across time steps; connects RL, VAEs, and predictive coding into a unified sequential reasoning framework

## What I Care About in Papers

- **Interpretable, principled formulations over black-box scaling** — Explicitly rejects "most generative models operate as black boxes." Favors energy landscapes where semantic alignment is measurable, not hidden in attention weights.
- **Physics and domain constraints baked into the loss** — Highlights ZMP stability (HUMOS), SDF collision guidance (ARFlow), no-overlap losses (E-M3RF), crack regularization (DirectReassembly). Physics isn't a post-hoc filter; it's structural.
- **Clever training tricks and efficiency gains** — Highlights MLD's speed, cycle consistency in HUMOS, fracture-boundary pretraining in E-M3RF. Notices and appreciates computational pragmatism.
- **Cross-modal conditioning mechanisms** — Annotates how modalities are fused: late vs. early fusion (LadderSym criticism of late fusion), separate vs. joint conditioning (disentangled text/music in their own model).
- **Theoretical guarantees and formal properties** — Emerging emphasis: identifiability proofs (Kivva et al.), inductive bias analysis for disentanglement (EncDiff). Values knowing *why* a model works, not just *that* it works.
- **Critical engagement with notation and design choices** — Asks "What does ⊕ stand for?", "Why is $g_i$ applied exclusively to positional channel?" in E-M3RF. Notes "Hmmmm not really interesting" on GMD's emphasis projection. Not a passive reader.
- **Practical deployment and real-world data** — Values real datasets (REPAIR, Presious for 3D heritage), professional dancer annotations (Motorica++), and human-in-the-loop evaluation (listening tests from ViolinDiff).

## Recent Reading Patterns

**January 2026** was the most active month with two distinct clusters:
- **Jan 2 (Music Education burst)**: Four papers in a single session — LadderSym, Detecting Music Performance Errors, Score-informed Transcription, and Missing/Extra Notes detection. This was a systematic literature survey for the Violin/Music Education project, covering classical methods (2012, 2017) through modern transformers (2025).
- **Jan 5-6 (Motion + 3D)**: LATTE-MV for table tennis anticipation and Vector Neurons for equivariant 3D processing. Dual project feeding.
- **Jan 27**: Piano score difficulty simplification — extending music education reading toward inclusive/adaptive difficulty, MusicXML format (noting MIDI's lack of readability).

**February 2026**: Focus shifted to motion generation papers (DanceEditor, ARFlow, HUMOS, UniMuMo, Duolando). This aligns with active development on the Editable Dance Motion Generation project.

**March 2026**: A shift toward theoretical foundations and generative model internals, across three clusters:
- **Mar 15 (Foundations session)**: Four papers in one sitting — Energy-Based Cross Attention (Park et al. 2023), DeepSDF (Park et al. 2019), Structured Inference Networks (Krishnan et al. 2017), and TD-VAE (Gregor et al. 2019). This reads like deliberate groundwork-laying: EBM attention theory for the dance project, SDF representations for 3D reassembly, and two sequential latent-variable models deepening the state-space / world-model thread started with SaShiMi.
- **Mar 19 (Disentanglement theory)**: EncDiff (Yang et al. 2024) and Identifiability of Deep Generative Models (Kivva et al. 2022). A new theoretical cluster on whether and how latent factors in generative models can be provably disentangled — directly relevant to separating conditioning signals (music, text, style) in the dance generation architecture.
- **Mar 22 (Scaling + disentanglement)**: Kimodo (Rempe et al. 2026) on scaling controllable human motion generation — a large NVIDIA effort with diverse control modalities at scale. Also encountered a Bayesian nonparametric disentanglement paper (Patil et al. 2026, Dirichlet-process-based QLAE), though this was AI-summarized and not actively engaged with (relevance: 0). The Kimodo reading is notable: it signals awareness of the data-scaling paradigm for controllable motion even as the researcher's own work pursues principled energy-based compositionality. This may be benchmarking the competition.
- Skipped "A Variational Perspective on Diffusion-Based Generative Models and Score Matching" — likely already familiar with this foundational work.

**Emerging shifts**: (1) Moving from pure diffusion toward flow matching (ARFlow) and state-space models (SaShiMi, Structured Inference Networks) as alternative generative backbones. (2) Deepening the music education pipeline from error detection toward adaptive difficulty and real-time tutoring. (3) A new theoretical turn toward disentanglement and identifiability — seeking formal guarantees that conditioning modalities are separable, not just empirically effective. This may crystallize into a principled framework for the dance model's multi-modal conditioning architecture. (4) An emerging tension between principled compositionality and data scaling: Kimodo shows that large-scale training with diverse controls can produce strong controllable motion, raising the question of whether the researcher's energy-based approach offers qualitative advantages (editability, interpretability, composability) that scaling alone cannot provide.

## Gaps I'm Looking For

- **Editable music-conditioned dance generation** — The core research question. DanceEditor (2025) is the closest existing work, but the researcher is pursuing energy-based editability rather than iterative text-based editing. Kimodo (2026) demonstrates scalable controllability but through data-diverse training rather than compositional energy functions — no paper yet combines principled energy-based compositionality with music-driven dance for fine-grained choreographic editing.
- **Provably disentangled conditioning for motion generation** — New gap surfacing from March reading. EncDiff shows diffusion cross-attention enables disentanglement on simple benchmarks (Shapes3D, Cars3D); extending identifiability guarantees to complex multimodal conditioning (music + text + style) for motion synthesis is an open problem.
- **Violin-specific motion capture and pose estimation** — The ArticulatedViolinPoseEstimation project has architecture notes but a thin reference list. Literature on articulated instrument-performer pose estimation is sparse.
- **Bridging active inference with diffusion/flow models** — The "potential" ideas folder explicitly contains "Diffusion+Active Inference" and "Free-Energy with Human Motion." Despite extensive reading in both areas separately, papers that formally connect variational free energy with modern diffusion processes are rare. TD-VAE's belief-state jumps offer a possible bridge architecture.
- **Real-time multimodal music performance feedback** — Reading covers error detection (offline) but not real-time systems that combine audio analysis, score following, and motion tracking for live tutoring.
- **Fragment reassembly without explicit correspondence** — Their DirectReassembly idea avoids R/t estimation entirely via differentiable rendering. This paradigm (reconstruction-as-generation rather than registration-as-optimization) has few precedents in the cultural heritage literature.
- **Physics-aware dance generation with body-shape conditioning** — HUMOS showed body-shape-conditioned motion, but no existing work applies this to dance specifically. The researcher noted this gap in their HUMOS cons ("Can this expand to more diverse motion?").

## Topics to Avoid

- **Pure NLP and language modeling** — No annotations in this area despite working with text conditioning; text is treated as a control signal, not a research object.
- **Large-scale image generation (text-to-image)** — Stable Diffusion and ControlNet appear only as reference tools, not research targets. Interest in diffusion is for motion and audio, not images.
- **Autonomous driving and outdoor scene understanding** — Despite heavy 3D CV reading, no papers on self-driving, outdoor SLAM, or large-scale scene reconstruction.
- **Medical imaging and biological applications** — No annotations despite diffusion models being active in this space.
- **Pure RL without generative modeling** — RL papers in the collection are always connected to generative processes (policy as generation, curiosity-driven exploration, active inference). Standard benchmark RL (Atari, MuJoCo locomotion) is absent.
- **LLM fine-tuning and prompt engineering** — No interest in language model optimization despite using LLMs as tools.
- **Incremental architecture improvements** — The "Hmmmm not really interesting" note on GMD's emphasis projection suggests impatience with minor architectural tweaks that lack principled motivation.