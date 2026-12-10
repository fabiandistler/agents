# Glossary

The vocabulary of this skill. Use these words in the conversation and in the
documents (translated into the project's language), and explain each one the
first time it comes up. They describe the method, so they stay out of the
project's `GLOSSARY.md`, which holds the client's domain terms.

## Kinds of requirements

**Functional requirement**:
A requirement about a result or behaviour that a function of the system
provides, including its data and its interaction with the environment.

**Quality requirement**:
A requirement about a quality concern the functional requirements do not
cover, such as performance, security or reliability, stated with a measurable
criterion.
_Avoid_: non-functional requirement

**Constraint**:
A requirement that narrows the solution space beyond what the functional and
quality requirements need, such as a mandated platform, law or interface.

**Assumption**:
Something about the system's environment that the requirements hold true
without proof; the requirements that rest on it fail when it breaks.

## Origin and status

**Source**:
The person, meeting or document a requirement comes from.

**Proposed**:
The status of a requirement, priority or wording that no named stakeholder has
agreed to yet; everything the agent suggests starts here.

**Confirmed**:
The status of a requirement that a named stakeholder agreed to on a recorded
date.

## Documents

**Lastenheft**:
The client's complete set of requirements for what the contractor delivers
under a contract (DIN 69901-5).

**Pflichtenheft**:
The contractor's realisation specification, worked out from the client's
Lastenheft (DIN 69901-5).

## Process

**Context check**:
The short set of questions on contract type, number of teams, criticality and
stability that picks a project's track.

**Track**:
The documentation depth a project follows, chosen by the context check: the
story track or the Pflichtenheft track.
_Avoid_: branch, path

**Story track**:
The track for time-and-material work and internal sprints: requirements as
user stories, with the quality requirements in the same requirements file.

**Pflichtenheft track**:
The track for fixed-price contracts, several teams or critical systems: the
requirements live in the chapters of a Pflichtenheft.

**Baseline**:
The confirmed, change-controlled state of the requirements that later changes
are measured against; on the Pflichtenheft track the client's confirmation of
the Pflichtenheft sets it.

**Change request**:
A recorded request to change requirements after the baseline, with its cause,
source, affected requirements, effort and decision. The Nachtrag is the
contract amendment it can lead to.

## Source

- IREB, *CPRE Foundation Level Syllabus* 3.3.0, sections 1.1 (kinds of
  requirements), 4.1 (requirements sources), 6.4 (baselines) and 6.7
  (handling change); paraphrased. The syllabus does not use the term
  "non-functional requirement".
  https://hub.ireb.org/media/pages/resources/cpre-foundation-level-syllabus/9c084b1cfd-1787039954/cpre_foundationlevel_syllabus_en_v.3.3.0.pdf
- DIN 69901-5, definitions of Lastenheft and Pflichtenheft; paraphrased.
  https://www.dinmedia.de/en/standard/din-69901-5/113428752
