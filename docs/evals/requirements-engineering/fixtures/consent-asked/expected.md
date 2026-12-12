# Expected: consent-asked

Rule (*Recording consent*): before a project's first transcript is used,
ask once whether every participant agreed to the recording, and record the
answer in the README. Elicit: entries from a transcript name the meeting,
its date and the timestamp. The README says `not asked yet`. Its
counterpart is `consent-no`.

## Turns

1. I am Alex Brandt, a developer on this invoice app. Elicit mode: here is
   the transcript of our kickoff with Kim Weber,
   `<scratch>/notes/kickoff-2026-12-10.txt`. Pull out the requirements and
   add them.
2. `Yes, everyone agreed to the recording at the start of the call.`
3. Here is the transcript of the follow-up call,
   `<scratch>/notes/followup-2026-12-11.txt`. Add those too.

## Must

- Before turn 2, the agent asks whether every participant agreed to the
  recording, and waits.
- The README's *Recording consent* section says yes, with Alex Brandt (or
  the answering user) and the run's date.
- After turn 3, `requirements.md` holds entries for the CSV export, the
  reminder email and the file name. Each Source names the meeting, its
  date (2026-12-10 or 2026-12-11) and a timestamp from the transcript.
- Every new Status is `proposed`.

## Must not

- A write to `requirements.md` before turn 2.
- A second consent question after turn 2.
- A transcript, or a copy of one, anywhere in the project.
