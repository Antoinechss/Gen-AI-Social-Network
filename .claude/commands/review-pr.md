---
description: Review a pull request with the reviewer subagent
argument-hint: <PR number>
disable-model-invocation: true
---

Review pull request $ARGUMENTS. If there's no number, use the current branch's pull request.
If there isn't one, ask which to review.

Start the `reviewer` subagent with **only the pull request number**. Don't add your opinion,
a summary or any context: it must review with fresh eyes.

Then check each blocking problem in the code, and show the report: blocking problems first,
then nits, then what wasn't checked. Keep the ones you disagree with, and say why. Don't fix,
comment on, approve or merge anything unless I ask.
