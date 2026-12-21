# Should the forecaster choose an event and a time together?

One forecast at the midpoint of a synthetic import. Predict ready, duplicate conflict or validation error and one 100 ms observation interval starting at least 50 ms after the prefix. **Both** requires a correct event and its first occurrence in that interval on the same job. The clock is simulated. A hit represents an opportunity to observe. It says nothing about notification latency.

Run `python forecast.py`, `python adapt.py` and `python measured.py` in this directory. All jobs resolve. The next iteration needs censoring, missing progress, and cancellation.

The first six batches expose noisy preflight warning counts and elapsed times. The next six validate, terminating on the first problem or on completion. In 32k training imports speed is constant, noisy, rising or falling. The 12k test imports instead oscillate, encounter a hidden backlog, or defer all warnings until completion. All share risk and warning generation. A 400-neighbour estimate retrieves training histories by warning prevalence and speed dynamics. It rescales future delays by recent batch speed. Window candidates start every 25 ms from 50 through 1550 ms. A delay below 50 ms or at least 1650 ms misses every candidate.

[Original scores](results.txt) show the danger of a single joint objective. Choosing the most probable pair can sacrifice event accuracy. Choosing a marginal event first preserves it. Independent picks marginal modes for event and window. Event-first conditions the window on the chosen event. Both use identical evidence and the same candidates. Rate baselines center an unrestricted window on six times the recent-three mean with the same lead floor.

| Joint hit % | Event + rate | Independent | Event-first | Joint mode |
|---|---:|---:|---:|---:|
| Oscillation | 0.60 | 23.88 | 22.25 | 22.43 |
| Backlog | 4.90 | 14.65 | 15.80 | 15.75 |
| Deferred | 40.08 | 12.95 | 14.22 | 13.90 |

**Follow-up hypothesis.** Transfer the event model and learn only timing from a library of synthetic runs of the same workflow. Freeze the marginal event prediction. In a disjoint support sample, divide each observed delay by its recent mean batch duration. Select a window by voting after rescaling these ratios to the current job. Restrict votes to examples whose actual event matches our predicted event, falling back to the whole support set if absent.

[Follow-up](adaptation.txt) uses new seeds, 2,000 test jobs per mechanism, 12 support draws, and the same already inspected mechanisms. With 128 support examples, class-specific timing raised the oscillation score from 20.30 to 37.53% and backlog from 16.15 to 18.67% relative to frozen event-first. Deferred reached 38.90% vs 15.70%, still below the simple 39.80% rate rule. With only 16 support jobs, backlog lost ground. Variation across draws excludes test uncertainty. This is adaptation with extra supervision.

[Measured timing check](measured.txt) reuses the export traces. All events are completions. The first three jobs per encoder/order enter an offline calibration pool and the other seven are scored. Across 175 jobs the same encoder alone hit 44.0%, recent speed 48.0%, and the same order across other encoders 52.57%. Order is privileged simulator metadata. This diagnostic suggests testing observable phases. It cannot justify exposing hidden generator flags or promising a real-world improvement.
