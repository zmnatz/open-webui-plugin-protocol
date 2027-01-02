# A report about Banjo itself

It goes to `https://github.com/zmnatz/open-webui-plugin-protocol/issues`, which everybody can read.

Do not use `create_issue` for it: that makes an issue in the repository of the user's own board. The exception is a user whose board is for `zmnatz/open-webui-plugin-protocol`: then use it, with that `repo`.

**Caution:** a problem that lets somebody do what they must not do, such as a way around the signature of the webhook, is not for a public issue. Send the user to **Report a vulnerability** in the **Security** tab of that repository, and stop.

1. **Be sure.** Read the page and the code for the subject. If Banjo does what it says, tell the user so. They can still ask for something else: that is a feature request.
2. **Look for the same issue**, open or closed: `gh issue list --repo zmnatz/open-webui-plugin-protocol --state all --search "banjo <words>"`, or the page of issues. If there is one, give the link, and offer to write a comment for it.
3. **Ask** only for what you cannot see: what the user did, what they expected, and the versions of Banjo and Open-WebUI.
4. **Write it** for somebody who knows nothing of this chat. The title starts with `Banjo: `.

   ```markdown
   ## Problem

   What happens, and what should happen. For a feature: what the user wants to do, and why they cannot.

   ## How to see it

   1. The steps, from the start.

   ## What I found

   What `board_status` or the log says, and the file and the function in the code, if you read them. Say what is a guess.

   ## Versions

   Banjo …, Open-WebUI …, the valves that are not at their default, and whether the board has a webhook, its issues in Jira, or a tracker of its own.
   ```

5. **Take out what is private:** names of repositories, people and machines, the titles and texts of the user's issues, paths, addresses, tokens. Write `owner/repo`, `#12` and `<checkout>` in their place.
6. **Show the whole text**, say that it is public and under the user's name, and wait for a yes.
7. **Send it** after the yes. With a shell, write the text to a temporary file, run `gh issue create --repo zmnatz/open-webui-plugin-protocol --title "…" --body-file <file>`, and remove the file. Without `gh`, or when it is not signed in to GitHub, give the user `https://github.com/zmnatz/open-webui-plugin-protocol/issues/new` and the text to paste. Give them the link of the issue.
