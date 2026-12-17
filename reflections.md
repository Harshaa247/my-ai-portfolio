# Reflection

## What AI Did Well
* Helped structure the Streamlit app, generate categorization and daily brief prompts, and draft documentation templates quickly.

## Where AI Failed
* Starter code referenced a deprecated model name, and responses occasionally needed strict JSON/string parsing and manual checking for edge cases and neutrality.

## What I Learned
* Combining deterministic code (like pandas for deduplication, counts, and filtering) with LLM calls makes AI apps much more reliable, and testing edge cases catches issues early.

## What I Will Do Differently
* Validate model names and output formats upfront, test edge cases early, and keep API keys strictly in environment variables or secrets from the start.