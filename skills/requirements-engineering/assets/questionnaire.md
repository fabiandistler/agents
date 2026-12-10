# Questionnaire template

For a stakeholder who answers in writing. The requirements-engineering skill
fills the template below in the recipient's language and hands the result to
the user: printed in the chat, or written to a path outside the repository
that the user names. A questionnaire, blank or answered, never goes into the
repository; the entries made from its answers name the stakeholder and the
date of the answers as their source.

- Order the questions most important first: an answer in writing may be the
  only one you get.
- One idea per question, never two joined by "and".
- Start a question from a concrete case, or ask for a number with its unit.
- Add a "why this matters" line only where a question could be misread.
- Group the questions under one heading per theme once there are more than
  five, and number them across the whole questionnaire.

```markdown
# <Title: the topic, in the recipient's words>

**Purpose:** <what the answers decide, in one sentence>

**From:** <user>, **To:** <recipient>, **Please answer by:** <date>, about <minutes> minutes

**How your answers will be used:** <they become proposed requirements that you
confirm before anything is built; the answers themselves are not stored in the
project's repository>

## Context

<One paragraph on the project and why this recipient is asked: enough to
answer well, no more.>

## How to answer

Write below each question. "I don't know" and partial answers help; mark what
you are unsure of instead of skipping it. Examples from your daily work help
most.

## <Theme>

### 1. <Question from a concrete case: "Think of the last time you … What did you do first?">

_Why this matters: <only where the question could be misread>_

>

### 2. <Question asking for a number: "How many seconds may … take before it disrupts your work?">

>

## Terms

### 3. What exactly do you mean by "<term>"? What does it not include?

>

## Anything else?

### 4. What did we not ask that we should know, and who else should we ask?

>
```
