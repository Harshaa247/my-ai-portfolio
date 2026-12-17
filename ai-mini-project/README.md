# News Headline Categorizer & Daily Brief

## Problem and Dataset Source
Categorizes news headlines, detects clickbait, and generates a short daily brief from `data/headlines.csv`.

## AI Workflow and Prompts
Cleans duplicate headlines with pandas, categorizes and summarizes batches using Groq, and displays counts and a daily brief. Prompts are stored in `prompts/`.

## Model Used
`openai/gpt-oss-20b` via Groq API.

## Test Results
Tested 10 cases in `test-log.md` (pass/fail), including two headlines covering the same event differently and a satire headline.

## Prompt Improvement and Re-Test
Updated one prompt instruction and re-tested to check whether results improved.

## Responsible AI Checks
Uses neutral wording grounded in the input headlines and snippets, avoids personal data, and keeps the API key out of code.

## Live App Link
To be added after Streamlit deployment.