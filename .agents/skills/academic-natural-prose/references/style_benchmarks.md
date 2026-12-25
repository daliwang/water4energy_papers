# Empirical Style Benchmarks, Complexity Caps & Natural-Prose Rewrite Patterns

Measured directly from published 2023–2025 Elsevier *Climate Services* open-access articles:
- **Chinyoka & Steeneveld (2023)**, *Climate Services* 30, 100380 (quantitative seasonal rainfall/WRF/CFSv2 evaluation)
- **Willis et al. (2024)**, *Climate Services* 33, 100445 (integrated water-allocation climate service)
- **Linés & Werner (2025)**, *Climate Services* 39, 100595 (seasonal streamflow forecast user-value modeling)

## Quantitative Voice & Complexity Benchmarks

| Metric | Published *Climate Services* Range | Target Gate (`--strict`) |
|---|---|---|
| Abstract length | 163–290 words (median ~250) | ≤ 260 words |
| Practical Implications | 250–380 words, plain prose paragraphs | ≤ 400 words, 0 italic lists |
| Average sentence length | 25.2–29.7 words | ≤ 27.0 words |
| Sentences ≥ 35 words | 16.2%–29.6% | ≤ 25.0% |
| Em-dashes (`---` / `—`) | 0.0 / 1k words | 0 |
| Hype / LLM rhetoric words | 0.09–0.25 / 1k words | ≤ 0.5 / 1k words |
| Inline prose `\textbf{}` | 0 | 0 |
| Monospace `\texttt{}` in prose | 0 | 0 |
| Italic-lead numbered lists (`\item \textit{...}`) | 0 | 0 |
| Unique ALL-CAPS acronyms in main prose | ~27–35 (up to ~45 w/ station codes) | ≤ 40 (aim ≤ 35) |
| Prose numeric density | 29–115 numbers / 1k words | ≤ 120 / 1k words |
| Revision scar-tissue hits (`C1`–`C10`, meta-draft, code underscores) | 0 | 0 |

## Plain-Verb Replacement Guide

| Avoid (AI-Favored / Hype) | Prefer (Natural Scientific Voice) |
|---|---|
| unlocks skill / unlocks guidance | provides skill / yields skill / improves forecasts |
| cures lag bias / fixes drift | reduces lag bias / removes lag bias / avoids drift |
| proves decisively / decisively resolves | shows / indicates / clarifies / explains |
| blueprint / three verified pillars | framework / approach / three operational options |
| breakthrough / high-leverage priority | clear improvement / useful next step / practical priority |
| underscores / highlights / mirrors | shows / reflects / is consistent with |
| Taken together, ... | Overall, ... *(or omit opener)* |
| thrives / collapses catastrophically | performs well / drops sharply / loses skill |
| vastly outperforms | substantially outperforms / performs much better than |
| sharpens the divide / preserves nuance | widens the contrast / remains important to note |

## Structural Anti-Patterns to Replace

1. **45-word stacked sentences with semicolons and trailing participles:**
   - *Before:* *"Second, although ERA5 tracks interannual flows closely, only ERA5 dried while CPC wetted; live frozen ERA5-soil outlooks fail, whereas CPC soil retains skill supporting dry-winter hedging."*
   - *After:* *"Although ERA5 captures interannual streamflow variability well, its land model dried over the 42-year record while NOAA CPC and USGS winter flows increased. As a result, prospective winter outlooks using frozen ERA5 soil lose skill. Replacing ERA5 soil with gauge-forced CPC soil or local streamflow preserves positive skill, though economic value is limited to dry-winter refill hedging."*
2. **Repetitive `Four findings emerge: 1. \textit{Claim.} ...` templates across every subsection:**
   - Replace with normal paragraphs that open by naming the table/figure or physical question.
3. **Em-dash parentheticals (`...decisions---winter budgeting, spring refill, and cooling-water compliance---3 to 12 months...`):**
   - Replace with commas, parentheses, or a clean follow-up sentence.
4. **Revision scar tissue after Co-Scientist / reviewer passes:**
   - Never narrate obsolete prior-draft bugs (e.g., old temporal sampling, retired straw-man models, legacy gauge subsets, internal fold-collapse fixes) inside main text. Fix bugs quietly (`Fix-Silent`) or document full sensitivity matrices cleanly in `Supplementary_Material.pdf` (`Supplement-SI`).
5. **Acronym soup in narrative prose:**
   - Spell out low-frequency shorthand in prose (*"cross-validation"*, *"land-surface model"*, *"area-weighted"*, *"reliability and resolution"*, *"August--October"*, *"rainfall-to-streamflow regression"*) so readers only track essential domain acronyms.
