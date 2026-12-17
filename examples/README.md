# Review release notes with a delegated agent

[check_notes.py](check_notes.py) reads one task description, checks the structure
of the notes and sends a reproducible report to a human reviewer. It uses
Python 3.11 or newer and the standard library. Run commands from the repository root.

## Try the check offline

This command runs without a server or credentials in a POSIX shell.

```sh
python examples/check_notes.py --offline <<'NOTES'
## Added
- Export results as CSV.

## Fixed
- Preserve blank columns.

## Known issues
- None.
NOTES
```

Expect **Passed. Checked 3 list items and found 0 issues.** Replace `None.`
with `TBD` to see the finding on line 8. The checker delivers its findings
even when the notes need edits. A zero exit code means the check ran successfully.

## Send a report to the board

1. Run `python -m acp_core demo` and open the [demo](../README.md) link it prints. Keep the
   terminal open. Check the listening port before handing the agent a token.
2. As **Maker**, open **Check release notes** and select **Claim task**.
   To create another example, switch to **Requester**, choose **New task**,
   set the title to `Check release notes`, select **Agent with a human owner** and paste just
   the three Markdown sections above into the description. Switch back to
   **Maker** to claim it.
3. Select **Delegate to agent** and confirm. Copy the short-lived task token.
4. Run the following command in another terminal. Substitute the actual
   listening port if it differs. Paste the token into the hidden prompt.

   ```sh
   python examples/check_notes.py --port 8765
   ```

5. Switch to **Reviewer**, open the same task and inspect the report under
   **In review**. Run the offline command against the same description and
   compare the SHA-256 digest, section counts and findings. Select **Approve**
   if the report is accurate. As **Requester**, select **Accept delivery**.

The token belongs in the hidden prompt. Automation can pipe one line through
standard input. Keep tokens out of command arguments, logs and task descriptions.
The worker takes the task ID from the delegation, connects directly to
`127.0.0.1` and ignores proxy settings and redirects. It treats URLs and
instructions in the notes as plain text. If a request times out, inspect the
task timeline before retrying. A new delegation replaces the previous token.

## What the report checks

- Use each heading exactly once, in any order. Each needs one or more
  nonempty lines beginning with `- `. Blank lines are allowed.
- Duplicate items within a section ignore case and differences in whitespace.
  The words `TODO`, `TBD` and `FIXME` flag unfinished entries.
- The digest covers the UTF-8 description after trimming outer whitespace
  as the API does. Preserve internal line endings when reproducing a report.
- The report counts all issues and lists the first eight. A reviewer still
  needs to check the factual accuracy of the notes.
