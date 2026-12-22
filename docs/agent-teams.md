# Several agents on one codebase

[AGENTS.md](../AGENTS.md) has the rules. This page has the way of working behind them and the evidence, gathered on
22 December 2026. That day 62 pull requests were open with about 84,500 added lines: twelve for one supplier-quote
feature, twelve about one research question, and stacks six deep.

## Who does what

| Role | At once | Writes to |
| --- | --- | --- |
| Maintainer | 1 | priorities, risky decisions, merges |
| Planner | 1 | issues, assignments, proposals to close; no code |
| Writers | up to 3 | their own worktree and branch, only the files they were given |
| Reviewers | 1 or 2 | findings; no code |
| Researchers | up to 5 | a report to the planner |

- Many agents to read, few to write. Two writers never own the same file.
- The planner assigns the work. The issue number goes in the branch name, and the first push is the claim.
- A different vendor's agent is worth more as a reviewer than as the author of a rival version.
- One merge at a time, each on a green Windows run of the exact commit.
- Stop starting work when a cap is reached, `main` is red, two tries have failed, or the scorecard drops.

The numbers in the table are our judgement, not a finding from the sources.

## Evidence

- Parallel agents help when parts are separate and an outside check judges them. 16 agents built a compiler, but when
  all met the same bug, more agents [did not help](https://www.anthropic.com/engineering/building-c-compiler).
- On joined work they do worse. In one small study success fell from 68.6% with two agents to
  [30% with four](https://arxiv.org/html/2601.13295).
- In 600 rejected agent pull requests, 38% were abandoned by reviewers and
  [23% were duplicates](https://arxiv.org/html/2601.15195).
- Pull requests from different vendors' agents conflicted 41.7% of the time, against
  [19.8% for the same agent](https://arxiv.org/abs/2607.04697).
- One swarm without clear owners made three rival packages and
  [70,000 merge conflicts](https://cursor.com/blog/agent-swarm-model-economics); with owners, under 1,000.
- DORA advises [three or fewer active branches](https://dora.dev/capabilities/trunk-based-development/), merged at least
  daily.
- Context files [did not generally raise success and added over 20% cost](https://arxiv.org/abs/2602.11988), so
  AGENTS.md stays short.
- Thoughtworks marks stacked pull requests ["Caution"](https://www.thoughtworks.com/radar/techniques/stacked-pull-requests).
  We found no data on the best depth.
- Runs that pass once can fail when repeated: [the same task, the same agent](https://arxiv.org/abs/2604.17849). A
  scorecard result needs three runs or more.

Most of these studies used older models, and the vendors report on themselves. None studied one maintainer with several
vendors' agents.

## Not yet

- A merge queue: GitHub offers it only to [repositories owned by an
  organization](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/configuring-pull-request-merges/managing-a-merge-queue).
- A self-hosted runner: GitHub advises against it for public repositories.
- Agents that merge their own work, automatic updates, and coverage targets.

## Earlier sources

- GitHub, [Agent pull requests are everywhere. Here's how to review them](https://github.blog/ai-and-ml/generative-ai/agent-pull-requests-are-everywhere-heres-how-to-review-them/):
  edit the description down, review your own diff first, a test that fails on the old
  behaviour, the red flags of weakened CI and duplicated helpers.
- Google engineering practices, [Small CLs](https://google.github.io/eng-practices/review/developer/small-cls.html)
  and [Writing good CL descriptions](https://google.github.io/eng-practices/review/developer/cl-descriptions.html):
  one self-contained change, the size guide, splitting by layer and stacking, refactoring
  apart, a reviewer may turn a change down for size alone.
- Rootly, [Why we got rid of our small PR rule](https://rootly.com/blog/why-we-got-rid-of-our-small-pr-rule.md):
  risk matters more than line count.
- Meltano, [Agentic coding](https://docs.meltano.com/contribute/agentic-coding), and
  Processing, [AGENTS.md](https://raw.githubusercontent.com/processing/processing4/main/AGENTS.md):
  say when an agent wrote it, the same bar for everyone, the contributor understands and owns
  the change.
- [agents.md](https://www.mintlify.com/agentsmd/agents.md/guides/what-to-include): list the
  commands so an agent checks its work before opening a pull request.
