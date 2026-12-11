# Eliciting requirements

How to find out what stakeholders need: choosing a technique, preparing an
interview, observation, stories and scenarios, the interview loop with the
user, and turning meeting notes into entries. The Elicit mode opens this page.

## Contents

- [Choose the technique](#choose-the-technique)
- [Check the subject against the current state](#check-the-subject-against-the-current-state)
- [Interview guide](#interview-guide)
- [Observation](#observation)
- [Stories and scenarios](#stories-and-scenarios)
- [Interview loop](#interview-loop)
- [Questionnaires](#questionnaires)
- [Meeting notes and transcripts](#meeting-notes-and-transcripts)
- [Recording consent](#recording-consent)
- [Raw material stays out of the repository](#raw-material-stays-out-of-the-repository)
- [Source](#source)

## Choose the technique

**Problem:** each technique finds some requirements and misses others, so a
project that relies on one technique has gaps nobody sees.

Gathering techniques fall into four groups; combine at least two:

- Questioning: interviews and questionnaires. Finds what stakeholders know and
  can put into words.
- Collaboration: a workshop with several stakeholders. Finds where they
  disagree, and settles terms and priorities together.
- Observation: watching the real work. Finds what people do without saying it.
- Artifact-based: existing documents, forms, the system being replaced, laws
  and policies. Finds what is already written down or built.

The requirements come from the stakeholders, not from the model. The agent
drafts guides, asks the user and proposes wordings; it never invents what a
stakeholder would answer. LLM-generated user stories are less diverse than
those people write, so a gap in the stakeholders' answers stays an open
question until a stakeholder fills it.

## Check the subject against the current state

**Problem:** an issue, a document or a system description ages; findings get
fixed by later changes, so an Elicit round built on a stale or wrongly
checked claim produces requirements for work that is already done.

When the subject is an existing issue, document or system, do this before the
first interview round:

1. List each claim the elicitation would rely on: a finding, a defect, a
   missing feature, a number, a "still open".
2. Check each one against the current state: the code, the merged pull
   requests and commits since the subject was written, and the current
   version of the document it names.
3. Before calling a claim unconfirmed, search with a second pattern: another
   spelling, notation or abbreviation of the same thing (`ADR-0026` versus
   `[0026]` or `0026-`), or a search by file instead of by text. One search
   that finds nothing is not evidence.
4. Tell the user, per claim, one of: confirmed, already fixed, or partly
   fixed, each with its evidence (file and line, commit, pull request, or the
   document's section). Build the interview only on the confirmed and the
   still-open parts.
5. A claim neither search can confirm or refute is not an entry: record it
   in the README's open questions, with the stakeholder or document that can
   settle it.

## Interview guide

**Problem:** "What do you want?" gets a wish list or silence; people describe
their work well only from a concrete case.

The user leads the interview; the agent prepares the guide and hands it over
outside the repository, as
[Raw material](#raw-material-stays-out-of-the-repository) says. A guide holds,
in this order:

1. Goal: what this interview has to settle, including the README's open
   questions this stakeholder can answer.
2. Interviewee: name, role, and what they know or decide, from the README's
   stakeholder list.
3. Opening case: a concrete starting point instead of an abstract question,
   such as "Walk me through the last time you …", a document from their
   daily work, or a prototype or sketched screen: "What would you do first
   here?"
4. Questions, most important first, one idea each, open ("How …", "What
   happens when …").
5. Terms to ask after: words from their documents or earlier meetings whose
   meaning is unclear.
6. Close: "What have I not asked that I should know?" and "Who else should we
   talk to?"

Rules for the interview itself; put them at the top of the guide:

- Start from the case, not from the system: ask about the work and its
  problems before features.
- Ask after jargon. Every term that an outsider could read differently gets
  "What exactly do you mean by …?"; a settled term goes into the project's
  `GLOSSARY.md`.
- Ask after "obvious" knowledge: what is so normal to the stakeholder that
  they would not mention it, such as rules, exceptions, limits, or "of course
  we always …". Ask "Why?" and "What happens if not?"; tacit requirements hide
  there.
- Stay open to surprises. Follow a topic the guide did not foresee, and do not
  steer the stakeholder towards a solution already planned.
- Ask for a number wherever a quality comes up: "fast" becomes "How many
  seconds before it disrupts your work?"
- Note who said what, with the meeting, the date and the timestamp, so that
  each requirement gets its source.

## Observation

**Problem:** people describe their work as it should run, not as it runs;
routines, workarounds and interruptions they no longer notice never come up in
an interview.

Suggest that the user watches a stakeholder do the real work, at their place,
when:

- the work is routine or expert work done without thinking about it;
- the practised process probably differs from the documented one, or the
  interviewees contradict each other about it;
- work passes between several people or systems;
- an existing system is replaced, and the workarounds around it must not get
  lost.

Interviews stay better for goals, business rules, future needs and rare
events. Observation shows today's work, not what a new system could change,
and people who are watched may work differently. It needs the stakeholders'
agreement; recording it falls under the [consent rule](#recording-consent).

Tell the user what to note: the steps in order, the tools and documents used,
workarounds (paper lists, side spreadsheets), interruptions and waiting, and
questions to ask afterwards.

## Stories and scenarios

**Problem:** a stakeholder's story is vivid but loose; written up as
requirements directly, its failure cases and side activities get lost.

A story is the stakeholder's own account of one real situation. Ask for it
with the opening case of the guide, and write it down in their terms:

```markdown
Story: <title>, told by <stakeholder>, <meeting, date>
- Situation: <who, when, where>
- Course: <what happened or would happen, in a few sentences>
- Why it matters: <what goes better or worse for them>
```

A scenario structures one story into five parts. Fill each part with the
stakeholder; an empty part is a question for them:

```markdown
Scenario: <title> (from the story of <stakeholder>, <meeting, date>)
- Initial assumption: <what holds before it starts: who, which state, which data>
- Normal flow: <the numbered steps when everything goes right>
- What can go wrong: <each deviation, and how it is handled>
- Other activities: <what can happen at the same time, such as a second user editing the same record>
- End state: <what holds when the scenario has finished>
```

Turn the parts into entries, each with the story's source and status
proposed:

- Normal flow: one functional requirement per behaviour, as a user story on
  the story track, otherwise as an event-driven EARS sentence.
- What can go wrong: an unwanted-behaviour sentence ("Falls … dann" / "If …
  then") or a failure scenario in the acceptance of the entry it belongs to.
- Initial assumption: the "Gegeben sei" / "Given" of the acceptance; a fact
  about the environment that the system cannot ensure becomes an assumption
  (`A-001`).
- Other activities: requirements on concurrent use, and quality requirements
  such as time behaviour or capacity.
- End state: the "Dann" / "Then" of the acceptance.

Stories and scenarios are working steps: draft them in the chat. What stays
are the entries they yield.

## Interview loop

**Problem:** settling many decisions one by one in conversation takes hours,
and a question asked before its prerequisite is settled gets answered on a
guess.

When the user knows the domain or has just come from a meeting, interview the
user in rounds. If `grilling` is available, use it for the rounds; points 5
and 6 below still apply. Otherwise:

1. Collect the open points: the README's open questions, empty scenario parts,
   quality requirements without a value, contradictions between entries.
2. A round holds every open point whose prerequisites are settled. Ask them
   all at once, numbered, each with a recommended answer that "yes" accepts
   and one line of reason.
3. Wait for the answers, then collect again and ask the next round. A
   question that depends on another one in the same round waits for the next.
4. Facts are the agent's job: look up what the repository, the documents or
   the existing system can answer instead of asking.
5. A point only a stakeholder can decide, such as a business rule, a priority
   or a number they own, gets no recommended answer. It goes into the
   README's open questions with the stakeholder to ask, or into a
   questionnaire.
6. The loop ends when no open point is left that the user can settle. Each
   answer becomes or changes an entry with the user and the date as its
   source; it stays proposed until the stakeholder who owns it confirms it.

One question looks like this:

```markdown
**1. <short title>**: <the question, with the options where there are some>
Recommended: <answer>, because <reason>.
```

## Questionnaires

**Problem:** a stakeholder who answers in writing answers once, without
follow-up questions, so a vague question gets a vague answer that nobody can
clarify.

1. Ask the user, in one round: who receives it (role, what they know that the
   user does not), and what the user needs back (the open questions for this
   stakeholder).
2. Fill [../assets/questionnaire.md](../assets/questionnaire.md) in the
   recipient's language: most important questions first, one idea per
   question, each starting from a concrete case or asking for a number with
   its unit, and no question the documents or the repository already answer.
3. Hand it over outside the repository, as
   [Raw material](#raw-material-stays-out-of-the-repository) says.
4. When the answers come back, treat them like meeting notes: proposed
   entries whose source is the stakeholder and the date of their answers.

If `to-questionnaire` is available, suggest the user run it instead, from a
directory outside the repository: it writes the questionnaire into the
current directory. It asks the user the same two questions as step 1.

## Meeting notes and transcripts

**Problem:** after a meeting, requirements live in notes nobody rereads, and
when they are written up later, nobody knows who said what and when.

1. Before the first transcript or recording of the project is used, apply the
   [consent rule](#recording-consent).
2. Read the notes or the transcript where the user provides them, in the chat
   or at a path outside the repository. Copy them nowhere.
3. For each need, rule, number or complaint a participant stated, write one
   proposed entry in the entry shape of the Write mode. The statement is
   the agent's wording, never a verbatim quote of a person. The source is
   `<meeting>, <date>, <timestamp>`, with the timestamp of the passage; notes
   without timestamps give the meeting and the date. A priority is proposed at
   most.
4. A participant's statement about the environment becomes an assumption,
   with the same source.
5. Contradictions, vague words without a number, and points left open become
   open questions in the README, each with the stakeholder to ask. A gap the
   agent notices itself is an open question too, not an entry, because it has
   no source.
6. A term the meeting settled goes into the project's `GLOSSARY.md`.
7. Tell the user which IDs were added, and which stakeholder has to confirm
   them.

## Recording consent

**Problem:** recording a conversation or using its transcript without the
participants' consent can be a criminal offence in Germany, and a transcript
is personal data.

- Before the first transcript or recording of a project is used, ask the user
  once: "Did every participant agree that the meetings of this project are
  recorded and transcribed?" Record the answer, who gave it and the date in
  the README's recording-consent section. Later sessions read it there and do
  not ask again, unless the user reports that it changed.
- Yes: transcripts may be sources.
- No, or not sure: do not use the transcript or the recording. Work from the
  notes the user wrote, and suggest asking the participants for consent at the
  start of the next meeting.

The legal background:

- § 201 StGB makes it punishable to record another person's non-public spoken
  words without authorisation, or to use such a recording. Treat a meeting
  tool's automatic transcript like a recording: every participant has to
  agree.
- Under the GDPR, a transcript that names people and their statements is
  personal data (Art. 4). Its processing needs a legal basis such as consent
  (Art. 6), the participants have to be informed (Art. 13), and data
  minimisation and storage limitation (Art. 5) favour storing a pointer to the
  meeting over storing its content.
- For a concrete case, such as participants abroad, a works agreement
  (Betriebsvereinbarung) or the client's own policy, suggest involving the
  data protection officer or a lawyer.

## Raw material stays out of the repository

**Problem:** everyone with repository access can read its content for as
long as the history exists, and personal conversation content does not belong
there.

- Interview guides, questionnaires (blank or answered), raw notes, transcripts
  and recordings never go into the repository, not even for a moment.
- Print them in the chat for the user to copy, or write them to a path
  outside the repository that the user names; ask for the path.
- When the user's notes or transcript lie inside the repository, ask the user
  to move them out, and never stage or commit them.
- The repository holds only the entries and the README. Their sources point
  to the meeting with date and timestamp, the person, or the document.

## Source

- IREB, *CPRE Foundation Level Syllabus* 3.3.0, sections 4.1 (requirements
  sources) and 4.2 (the four groups of gathering techniques, combining
  techniques); paraphrased.
  https://hub.ireb.org/media/pages/resources/cpre-foundation-level-syllabus/9c084b1cfd-1787039954/cpre_foundationlevel_syllabus_en_v.3.3.0.pdf
- Ian Sommerville, *Software Engineering* (German edition), chapter 4,
  sections 4.2 to 4.6: interview rules, observation, stories and scenarios
  with the five scenario parts. Paraphrased from the maintainer's notes on the
  chapter, not checked against the book.
- Matt Pocock's `grilling` and `to-questionnaire` skills (MIT License): the
  round structure of the interview loop and the questionnaire's outline,
  restated in this skill's words.
  https://github.com/mattpocock/skills
- Giovanni Quattrocchi, Liliana Pasquale, Paola Spoletini, Luciano Baresi,
  "Can LLMs Generate User Stories and Assess Their Quality?", IEEE
  Transactions on Software Engineering 2026: stories from LLM-emulated
  interviews show lower diversity and creativity than human ones.
  https://arxiv.org/abs/2507.15157
- § 201 StGB, consolidated text of the Federal Ministry of Justice:
  https://www.gesetze-im-internet.de/stgb/__201.html
- Regulation (EU) 2016/679 (GDPR), Articles 4, 5, 6 and 13; official text at
  https://eur-lex.europa.eu/eli/reg/2016/679/oj, read through the mirror
  https://gdpr-info.eu/

As of 2026-12-10, the technique groups follow the CPRE Foundation Level
syllabus 3.3.0, and § 201 StGB and the GDPR articles above were read in their
consolidated versions.
