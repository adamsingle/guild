# Guild — Use Cases

> **How this document is organized:** Each use case explains *why multi-agent specifically* beats a single agent for that problem, *why Guild specifically* (local-first, persistent, zero-cost, provider-agnostic) is the right tool, and what the team actually looks like. Use cases are tiered by how well they exploit Guild's unique properties — not by how impressive they sound.
>
> Last updated: Pre-development.

---

## What Makes a Use Case Good for Guild

Before the list, it's worth being explicit about the framework. Guild has a specific set of properties. The best use cases exploit *all* of them, not just one.

**The four properties that matter:**

1. **Local-first / private** — data never leaves the machine. This isn't a nice-to-have. For some domains — medical, legal, journalism sources, political advocacy — cloud LLMs are a non-starter. Guild on Ollama is the only viable path.

2. **Persistent compounding memory** — agents remember what they've learned across sessions. The use cases where this matters most are *long-horizon projects* where knowledge accumulates over weeks or months. Not "write me a blog post." More like "this investigation has been running for four months and here's everything we've found so far."

3. **Zero cost** — fully functional on local Ollama with no API keys. The groups who most need AI assistance are the groups who can least afford it. Legal aid organizations. Small NGOs. Local journalists. Independent researchers. Community advocates. A zero-cost path that doesn't degrade the experience is a meaningful unlock.

4. **Specialist decomposition** — different cognitive modes assigned to different agents. This isn't just about parallelism. A fact-checker should be adversarial by design, not cooperative. A storyteller should be different from a researcher by temperament, not just by instruction. Baking these into persistent, separate agent identities produces qualitatively different results than asking a single agent to switch hats.

**The failure mode to avoid:** use cases that only use one of these. "Write code" uses specialist decomposition but ignores local, persistent, and free-path. "Chat with a PDF" ignores everything. The strongest use cases below use at least three of the four, and the best ones use all four.

---

## Tier 1 — Strongest Use Cases

*These uniquely exploit Guild's full combination of properties. Nothing currently does these well.*

---

### 1. Investigative Journalism

**The problem:** Investigative journalism is slow, expensive, and data-intensive. A single reporter might spend months reading thousands of documents looking for patterns. ProPublica is already using LLMs for this — but they're sending documents to cloud APIs, which is a non-starter when documents contain unpublished allegations, source identities, and legally sensitive material. Small outlets and independent journalists have no budget for the commercial tools at all.

**Why multi-agent:** An investigation needs genuinely different cognitive modes running simultaneously and persistently. The researcher who accumulates documents should not be the same agent who forms hypotheses — that agent will be unconsciously biased toward confirming what it found. The legal reviewer needs to be adversarial by design: looking for what the story *cannot* say, not what it can.

**Why Guild specifically:**
- **Privacy is non-negotiable.** Source protection, unpublished allegations, legally sensitive documents — these cannot go to cloud APIs. Ollama running locally is the only viable path.
- **Investigations run for months.** The compounding memory pattern is the entire point. Document 1 means little. Document 300 in the context of everything that came before is the story.
- **Cost.** Most investigative journalism is done by nonprofits, small outlets, and independent journalists. Zero-cost path matters.

**The team:**

```yaml
agents:
  source_hunter:
    role: Finds and ingests documents, public records, and data sources.
          Maintains the master index of what we have and what we're missing.
    model: ollama/qwen2.5:14b

  document_analyst:
    role: Deep-reads individual documents. Extracts entities (people, organisations,
          dates, money flows, locations). Flags anomalies and contradictions.
          Writes structured summaries to the evidence wiki.
    model: ollama/qwen2.5:14b

  pattern_finder:
    role: Works across the full evidence wiki looking for connections the
          document analyst wouldn't see on a single document. Builds the
          timeline. Maps relationships between entities.
    model: ollama/qwen2.5:14b

  devil_advocate:
    role: Adversarial. Assigned to challenge every hypothesis. Looks for
          alternative explanations, missing context, cherry-picking.
          Reports to the lead journalist, not to the team.
    model: claude/claude-opus-4   # best reasoning for adversarial role

  legal_reviewer:
    role: Reviews claims for defamation risk, sourcing requirements, and
          what can and cannot be published. Flags anything that needs
          on-record confirmation.
    model: ollama/qwen2.5:14b

  story_architect:
    role: Synthesizes the evidence into a publishable narrative structure.
          Handles only what has been confirmed. Not a researcher.
    model: ollama/qwen2.5:14b
```

**What the wiki becomes:** A living dossier. Every entity with a page. Every document indexed and summarised. Every timeline entry cross-referenced. When the story breaks, the wiki *is* the research record.

**Real-world gap this fills:** ProPublica can afford cloud tools and legal staff. The investigative journalist at a regional paper, or the freelancer covering local government corruption, cannot.

---

### 2. Legal Aid

**The problem:** Roughly 90% of low-income Americans lack adequate legal representation. Legal aid organizations are chronically underfunded, constantly understaffed, and drowning in case volume. A single legal aid lawyer might carry 200+ active cases. AI could help dramatically — but client data is subject to attorney-client privilege, and uploading it to commercial cloud APIs creates serious professional responsibility risks. Most legal aid organizations have essentially zero AI budget.

**Why multi-agent:** A legal case requires genuinely different modes of work that should not be collapsed into one agent. Legal research is not the same as document drafting. Case strategy is not the same as client communication. Having distinct, persistent agents for each means specialist knowledge accumulates in the right place — the research agent gets better at finding relevant precedent, the drafting agent develops a voice suited to the jurisdiction.

**Why Guild specifically:**
- **Client confidentiality.** Attorney-client privilege. Cannot use cloud APIs. Local-only.
- **Cases run for months.** An agent that has read every document, attended every filing, and remembered every client conversation is genuinely transformative for case management.
- **Zero cost.** Legal aid is funded by grants, not revenue.

**The team:**

```yaml
agents:
  intake_specialist:
    role: Conducts structured client intake. Identifies the legal issues,
          relevant jurisdiction, applicable deadlines. Populates the case wiki.
    model: ollama/qwen2.5:14b

  legal_researcher:
    role: Researches applicable law, regulations, and precedents. Maintains
          a growing knowledge base of relevant cases and statutes for this
          jurisdiction and practice area.
    model: ollama/qwen2.5:14b

  document_analyst:
    role: Reads and summarises opposing documents, contracts, evidence.
          Flags inconsistencies, deadlines, and obligations.
    model: ollama/qwen2.5:14b

  strategy_advisor:
    role: Synthesizes research and facts into strategic options. Evaluates
          strengths and weaknesses of each path. Does not draft documents —
          only advises on direction.
    model: ollama/qwen2.5:14b

  document_drafter:
    role: Drafts motions, letters, and client communications from approved
          strategy. Uses appropriate legal language for the jurisdiction.
          Output always reviewed by a licensed attorney before filing.
    model: ollama/qwen2.5:14b
```

**What the wiki becomes:** A per-case knowledge base. Every document indexed. Legal research organised by issue. Strategy options documented with their tradeoffs. The case file survives staff turnover — institutional knowledge doesn't walk out the door when a lawyer leaves.

**Real-world gap this fills:** This is not about replacing lawyers. It's about giving an underpaid, overworked lawyer doing the equivalent of five jobs the kind of research and drafting support that BigLaw associates provide for $500/hr.

---

### 3. Personal Health Advocacy

**The problem:** Navigating the healthcare system as a patient with a complex or chronic condition is a full-time job. Medical records are fragmented across providers. Research is behind paywalls or requires medical training to interpret. Doctors have 15-minute appointment windows. The people who most need help — those with rare diseases, complex multi-system conditions, or poor access to specialist care — have the fewest resources to advocate for themselves.

**Why multi-agent:** A patient's relationship with their healthcare system spans years, not sessions. Different types of work are needed: maintaining a longitudinal record, researching the literature, preparing for appointments, analysing lab trends over time. These should be separate, persistent agents that each compound their own knowledge.

**Why Guild specifically:**
- **Medical data is the most sensitive data that exists.** A person's complete medical history, symptoms, and diagnoses cannot go to a cloud API. Local-only is not optional.
- **This runs for years.** The health advocate that has read every lab result, every discharge summary, every specialist note, over a ten-year period is qualitatively different from one that gets a file dump at the start of a session.
- **Zero cost.** The people who most need health advocacy support are least likely to be able to afford it.

**The team:**

```yaml
agents:
  medical_historian:
    role: Maintains the longitudinal health record. Reads and indexes every
          document: labs, imaging, discharge summaries, clinic notes.
          Tracks what has changed over time. Knows the full timeline.
    model: ollama/qwen2.5:14b

  literature_researcher:
    role: Researches current evidence on diagnoses, treatments, and relevant
          studies. Maintains a reading list of papers summarised and indexed
          by topic. Does not give medical advice — provides information.
    model: ollama/qwen2.5:14b

  lab_analyst:
    role: Tracks lab values over time. Spots trends, flags out-of-range values
          in context (not just against reference ranges, but against the
          patient's own baseline and history).
    model: ollama/qwen2.5:14b

  appointment_preparer:
    role: Before each appointment, synthesises the relevant history, recent
          labs, and outstanding questions into a structured briefing document.
          Formulates specific questions to ask the doctor.
    model: ollama/qwen2.5:14b

  treatment_researcher:
    role: When a new diagnosis or treatment option is raised, researches the
          evidence base, alternatives, side effects, and patient-reported
          experiences. Produces a structured comparison document.
    model: ollama/qwen2.5:14b
```

**What the wiki becomes:** A complete, searchable personal medical record with research attached. Every specialist note indexed. Every lab trend visualised. A question bank ready for every appointment. The patient walks into the room as the most informed person there.

**Real-world gap this fills:** This exists in expensive concierge medicine. It does not exist for the person with three jobs and a Medicaid card managing a chronic illness.

---

### 4. Investigative OSINT for Human Rights & Accountability

**The problem:** Human rights organisations, accountability journalists, and civil society investigators need to track bad actors, document abuses, and build evidentiary records — often in contexts where operational security matters and the targets of investigation are dangerous. They're working with massive volumes of public data: social media, corporate registries, land records, court documents, satellite imagery metadata. OSINT is knowledge-intensive, time-intensive, and cumulative.

**Why multi-agent:** OSINT investigations have a well-understood workflow of distinct phases: collection, verification, entity resolution, relationship mapping, and documentation. These map cleanly to specialist agents. Verification especially benefits from an adversarial agent whose explicit job is to challenge every attribution.

**Why Guild specifically:**
- **Operational security.** If you're investigating a dangerous actor, the last thing you want is their name and your evidence going to a commercial cloud API with a privacy policy. Local Ollama is the only responsible choice.
- **Investigations build for months.** Every new document, satellite image, or leaked record should add to the accumulated entity graph — not start fresh.
- **Zero cost.** Human rights organisations are mostly funded by grants. OSINT tools like Maltego are expensive and not built for AI-augmented research.

**The team:**

```yaml
agents:
  collector:
    role: Gathers and indexes open-source material — documents, social posts,
          corporate records, geographic data. Maintains the evidence log.
          Tags everything by source, date, and confidence level.
    model: ollama/qwen2.5:14b

  entity_resolver:
    role: Builds and maintains the entity graph. People, organisations, locations,
          accounts, financial instruments. Resolves aliases and connects
          entities across sources.
    model: ollama/qwen2.5:14b

  verifier:
    role: Adversarial by design. Challenges every attribution. Rates confidence
          levels. Flags single-source claims. Identifies what requires
          additional corroboration before it can be used.
    model: ollama/qwen2.5:14b

  pattern_analyst:
    role: Looks across the full entity graph for patterns: financial flows,
          communication networks, geographic movements, temporal correlations.
    model: ollama/qwen2.5:14b

  documentation_writer:
    role: Writes structured reports from confirmed evidence only. Maintains
          clear separation between confirmed, probable, and speculative.
          Formats for submission to relevant bodies.
    model: ollama/qwen2.5:14b
```

---

### 5. Systematic Academic Literature Review

**The problem:** A systematic literature review — the foundation of evidence-based research — can take 6-18 months of a PhD student's life. It involves reading hundreds of papers, extracting structured data, synthesising across studies, identifying gaps, and tracking how the evidence has evolved. It's exactly the kind of cumulative, structured knowledge-building task that a persistent multi-agent system should be able to dramatically accelerate.

**Why multi-agent:** Reading papers (extraction) is a fundamentally different task from synthesising across them (analysis), which is different from critiquing methodology (evaluation), which is different from writing up what you found (communication). Separating these into distinct persistent agents means each builds specialist knowledge without one mode contaminating the others.

**Why Guild specifically:**
- **This is the wiki pattern in its purest form.** The output of a literature review *is* a structured knowledge base. Each paper adds to the whole. The synthesis page gets richer with every addition.
- **Long horizon.** A literature review doesn't happen in one session. Months of accumulated knowledge need to persist.
- **Zero cost.** PhD students don't have AI budgets. The people who would benefit most from this tool are postdocs and grad students at under-resourced institutions.
- **Privacy/sensitivity.** Some research — clinical trials, unpublished findings shared in confidence — should not leave the researcher's machine.

**The team:**

```yaml
agents:
  ingester:
    role: Reads and structures individual papers. Extracts: study design,
          population, intervention, outcomes, findings, limitations, citations.
          Writes a structured summary to the wiki.
    model: ollama/qwen2.5:14b

  methodology_critic:
    role: Evaluates study quality against established criteria (CONSORT, PRISMA,
          etc). Assigns quality ratings. Flags design flaws, selection bias,
          confounders. Adversarial — looks for weaknesses, not strengths.
    model: ollama/qwen2.5:14b

  synthesiser:
    role: Works across all ingested papers. Identifies convergent and divergent
          findings. Builds the evidence table. Tracks where the literature
          is consistent and where it conflicts.
    model: ollama/qwen2.5:14b

  gap_analyst:
    role: Maintains a running list of what the literature does not answer.
          Tracks research questions that remain open. Identifies populations,
          timeframes, or conditions not yet studied.
    model: ollama/qwen2.5:14b

  citation_manager:
    role: Maintains the bibliography. Formats citations. Tracks which claims
          in the synthesis are supported by which papers.
    model: ollama/qwen2.5:14b
```

---

### 6. Small NGO / Advocacy Organisation Policy Research

**The problem:** A small advocacy organisation — four staff, running on grants — is trying to track legislation, build an evidence base, monitor regulatory changes, and produce policy briefs. They're competing for influence against industry lobbyists with armies of researchers. They have no AI budget. They often can't afford to send sensitive advocacy strategy to commercial cloud APIs (especially relevant in 2025, where political context affects organisational safety).

**Why multi-agent:** Policy research has distinct phases with genuinely different requirements. Monitoring (what's changing?) is not the same as analysis (what does it mean?) which is not the same as communication (how do we explain it to our audience?). Persistent agents that track these separately build deep specialist knowledge over a multi-year campaign.

**Why Guild specifically:**
- **Political sensitivity.** In the current environment, advocacy organisations — especially those working on contested issues — cannot afford to have their strategy and research visible to commercial cloud providers. Local Ollama is the only secure option.
- **Campaigns run for years.** The policy agent that has tracked every legislative development in a five-year campaign is qualitatively different from one that starts fresh each session.
- **Zero cost.** This is literally the target demographic for "zero-dollar solutions to hard world problems."

**The team:**

```yaml
agents:
  legislative_monitor:
    role: Tracks bills, amendments, regulatory notices, and government announcements
          relevant to the organisation's focus area. Maintains a live tracker
          wiki page. Sends alerts when key items advance.
    model: ollama/qwen2.5:14b

  evidence_builder:
    role: Researches and synthesises the evidence base. Reads studies, reports,
          and data. Builds structured evidence pages by policy question.
          Tags claims by confidence level and source quality.
    model: ollama/qwen2.5:14b

  impact_analyst:
    role: Analyses the real-world impact of proposed or existing policy.
          Translates legislative language into affected populations and outcomes.
          Produces structured impact assessments.
    model: ollama/qwen2.5:14b

  communications_specialist:
    role: Translates technical policy analysis and evidence into accessible
          language for different audiences: media, policymakers, community members.
          Produces briefs, fact sheets, and talking points.
    model: ollama/qwen2.5:14b

  grant_writer:
    role: Understands the organisation's work and evidence base deeply.
          Translates them into compelling grant narratives tailored to specific
          funders. Maintains a library of reusable organisational language.
    model: ollama/qwen2.5:14b
```

---

## Tier 2 — Strong Use Cases

*Good fits, but exploit fewer of Guild's unique properties.*

---

### 7. Genealogy & Long-Term Family History Research

A genealogy project runs for years. Each document — a census record, a ship manifest, a parish register — adds to an accumulating knowledge base of people, relationships, and timelines. The wiki pattern is nearly perfect for this: every person gets a page, every document gets indexed, every connection gets cross-referenced. The researcher builds knowledge that compounds across years of sessions.

Privacy matters here too — family medical history, sensitive biographical details, private family documents don't belong on cloud servers.

**Core team:** Archivist (indexes records), Researcher (searches sources), Relationship Mapper (builds family graph), Narrative Writer (writes readable family history from confirmed facts), Source Critic (verifies and grades source quality).

---

### 8. Competitive Intelligence for Small Business

A small business owner tracking competitors, market developments, and industry trends over time. Not the generic "market research report" use case — the specific case where knowledge compounds over months and years, and where the business owner wants to own their strategic intelligence rather than have it sitting in a SaaS vendor's database.

Privacy matters: competitive strategy, pricing intelligence, and market positioning are not things a business wants on commercial servers.

**Core team:** Market Monitor (tracks news, pricing, product changes), Competitor Analyst (maintains per-competitor profiles), Trend Synthesiser (spots patterns across the market), Strategic Advisor (translates intelligence into options).

---

### 9. Personal Finance & Estate Planning

Building a personal financial knowledge base over years: tax situation, investment positions, insurance coverage, estate documents. Agents that have read every year's tax return, understand your asset allocation, and track your insurance gaps produce genuinely useful output for long-term planning.

Privacy: this is the clearest possible case for local-only. Financial data, account details, estate plans — none of this belongs on a commercial API.

**Core team:** Financial Historian (maintains the knowledge base), Tax Researcher (tracks relevant tax law), Risk Analyst (analyses insurance and exposure), Estate Planner (tracks documents and gaps), Annual Reviewer (produces the yearly financial health check).

---

### 10. The LLM Wiki (Reference Use Case)

Our own wiki agent project — the use case that sparked Guild's development. Ingesting source documents to build a compounding knowledge base. This is included here because it's the reference implementation: the use case we know works well, that will validate the Guild architecture, and that ships with Guild as the first example configuration.

The wiki team is the clearest demonstration of what "persistent, compounding, specialist" means in practice. See the main [README](./README.md) for the full description.

---

## What Was Deliberately Left Out

**Software development.** Not because it's a bad use case — Claude Code, Squad, and Cursor are all excellent — but because it's the most crowded space and Guild's unique properties (local, persistent, free) matter least there. A developer who can't afford Claude Code can just use it for free on claude.ai. We'd rather be the best tool for investigative journalism than the fourth-best tool for code review.

**Customer support / chatbots.** Purpose-built tools do this better. No persistent memory advantage, no privacy requirement, no long-horizon compounding. Wrong fit.

**Content marketing.** Too many existing tools. Guild's properties don't particularly matter here.

**General "write me a report."** Single-agent tasks dressed up as multi-agent. If the work doesn't genuinely need specialists with persistent knowledge, it doesn't belong in this list.

---

## On the "Zero Dollar" Principle

The use cases above are not chosen to be impressive. They're chosen because they describe real problems, real groups of people, and real gaps — and because Guild's specific combination of properties is what makes the solution viable.

A legal aid organisation with no AI budget, that cannot risk client confidentiality, that handles cases spanning years — that's not a stretch use case for Guild. That's exactly what Guild is for.

The most powerful thing about a zero-cost, local-first, persistent system is not that it gives people without money access to the same tools as enterprises. It's that it gives them access to tools that *don't exist yet for enterprises either* — because enterprise AI is ephemeral, cloud-dependent, and built for short-horizon tasks. The long-running, privacy-critical, knowledge-compounding use case is underserved across the board. Guild can own that space.
