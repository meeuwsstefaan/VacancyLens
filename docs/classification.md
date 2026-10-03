# Classification and evaluation in 0.2

The canonical role categories are `ai-engineer`, `ai-related`, and `other`.
The old `is_ai_related` flag is retained for compatibility and is true for the
first two categories. Python alone never qualifies, and employer names alone
no longer qualify. Rules live in `app/services/classifier.py` and decisions store
their version and evidence with each vacancy.

## Engineering evidence

An engineering/developer/architect title with an explicit AI/ML/LLM/NLP/MLOps
topic qualifies. Commercial titles (sales/account management/marketing/etc.)
stay outside engineering. Generic engineering titles require responsibility
context near an action and an AI signal: for example, “You will deploy LLM
inference services.” Model API integration can qualify; “At OpenAI, you will
build budget dashboards” does not. Local text windows reduce accidental matches
between distant company boilerplate and unrelated duties.

Adjacent titles (Data Scientist, AI Consultant) and substantive description
signals without enough engineering evidence are `ai-related`. No evidence is
`other`. Reasons quote title signals or responsibility excerpts and list relevant
description signals. No score is presented as a probability.

These English heuristics cannot fully understand job duties, negation, foreign
language descriptions, or unusual titles. Data Scientist is deliberately an
adjacent category; some real data-science roles also perform engineering. Review
disagreements before broadening rules.

## Review protocol

1. Export real vacancies with `review-export`. Its round-robin sampling covers
   source/role groups rather than only predicted-positive newest jobs.
2. Independently read title and description; assign one expected category.
3. Record reviewer attribution and date. Leave uncertain rows unreviewed until
   resolved. Predicted labels are context, not ground truth.
4. Evaluate current rules. Investigate each false positive and false negative.
5. Reserve a separately reviewed held-out dataset before tuning thresholds/rules.

The default JSON baseline contains six **synthetic** suggested cases. Its review
fields are blank until human confirmation is obtained. Regression-test fixture
labels and the classifier's own predictions are not evidence of human-reviewed
production accuracy. The application does not silently promote either into
reviewed labels.

## Metrics

Metrics are one-vs-rest for each role. Precision is TP/(TP+FP), recall is
TP/(TP+FN), and F1 is their harmonic mean. Denominators of zero produce zero;
support is always shown to make that limit visible. The confusion matrix and
mistake list retain the exact category comparisons. Unreviewed examples are
skipped, and no reviewed examples means an error.

Small or synthetic samples only test basic behavior. Even a perfect score on
the six baseline cases does not establish performance across sources or markets.
Real, independently reviewed examples are needed to measure errors usefully.
