Category: Public surface
Location: cli/fetch.py:10
Criterion: Default retry count of new fetch option
Chosen: `--retries` defaults to 0; cli/sync.py:8 retries 3 times by default.
Cost to undo: Cron jobs relying on no retry would start retrying.
Lean: Align with sync; 0 only fails fast where nobody watches.
Raised in: thread 101

Category: Behaviour
Location: cli/fetch.py:17
Criterion: Wait per download attempt
Chosen: Each attempt waits 30 seconds, fixed, with no option to change it.
Cost to undo: A slow supplier fails the nightly job until a release adds an option.
Lean: Fine for a nightly job; name the limit in the help text.
