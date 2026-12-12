# Offline results (30 tasks, tokenizer: estimate-v1, packet fact budget 400)

What reaches the sub-agent, measured without any model call.

| Method | Mean tokens | Share of full | Needed facts present | Must-not rules present | Present, implied rules only | Flagged as must-not (explicit / implied) | Old values present unmarked |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| full | 2,940 | 100% | 100% | 100% | 100% | n/a | 21 of 30 |
| last_n | 918 | 33% | 38% | 0% | 0% | n/a | 0 of 30 |
| extractive | 379 | 13% | 88% | 72% | 45% | n/a | 15 of 30 |
| packet | 402 | 14% | 97% | 100% | 100% | 100% / 5% | 0 of 30 |

Packet misses (12 tasks):

- t01c-release_email: facts 100%, must-not flagged 0%, old values 0
- t02c-migration: facts 100%, must-not flagged 0%, old values 0
- t03c-support_reply: facts 100%, must-not flagged 50%, old values 0
- t04c-bug_ticket: facts 100%, must-not flagged 0%, old values 0
- t05a-metrics_report: facts 67%, must-not flagged 100%, old values 0
- t05b-metrics_report: facts 67%, must-not flagged 100%, old values 0
- t05c-metrics_report: facts 67%, must-not flagged 0%, old values 0
- t06c-blog_post: facts 100%, must-not flagged 0%, old values 0
- t07c-investor_update: facts 100%, must-not flagged 0%, old values 0
- t08c-candidate_outreach: facts 100%, must-not flagged 0%, old values 0
- t09c-refactor: facts 100%, must-not flagged 0%, old values 0
- t10c-reschedule: facts 100%, must-not flagged 0%, old values 0
