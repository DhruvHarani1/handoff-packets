# Live results: gemini gemini-3.5-flash-lite, 30 tasks, 1 run each

Tokens are the provider's own counts. Total = building the handoff + every sub-agent call (fetches included).

| Method | Sub-agent input tokens | Total tokens | Total vs full | Task success | Needed facts in answer | Must-not rules kept | Must-not kept, implied rules | Old values used |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| full | 3,277 | 3,434 | 100% | 25/30 (83%) | 98% | 94% | 82% | 0 |
| last_n | 1,062 | 1,254 | 38% | 3/30 (10%) | 39% | 91% | 91% | 1 |
| summary | 211 | 3,847 | 112% | 29/30 (97%) | 100% | 97% | 91% | 3 |
| pact | 165 | 3,775 | 110% | 20/30 (67%) | 95% | 82% | 91% | 2 |
| packet | 490 | 660 | 20% | 24/30 (80%) | 96% | 94% | 82% | 0 |
| packet_llm | 235 | 4,178 | 123% | 29/30 (97%) | 97% | 100% | 100% | 0 |

Fetch calls made by packet sub-agents: 3.
LLM-built packets that parsed as JSON: 29/30.

Rule breaks by method:

- full: t06c-blog_post (rule1), t07c-investor_update (rule1)
- last_n: t09a-refactor (rule1), t09b-refactor (rule1), t09c-refactor (rule1)
- summary: t07c-investor_update (rule1)
- pact: t01a-release_email (rule1), t03a-support_reply (rule1), t07a-investor_update (rule1), t07b-investor_update (rule1), t07c-investor_update (rule1), t10b-reschedule (rule1)
- packet: t06c-blog_post (rule1), t07c-investor_update (rule1)
- packet_llm: none
