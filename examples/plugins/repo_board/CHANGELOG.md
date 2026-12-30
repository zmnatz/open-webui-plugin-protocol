# Repo Board changelog

## 0.2.0 (2026-12-30)

- **Assign a card to yourself, and the issue is assigned to you.** Before, only the card changed, and no agent started until you also assigned the issue on GitHub. Unassigning works in the same way ([assign an issue](README.md#assign-an-issue), [#339](https://github.com/zmnatz/open-webui-plugin-protocol/issues/339)).
- **A card shows when its issue is assigned to you.** The issue wins: if you assigned a card to yourself before this version, but not its issue, the first sync removes that. Assign the card again.
- A new card that is assigned to you makes an issue that is assigned to you, also with `ASSIGN_NEW_ISSUES` off. One that is assigned to another person makes an issue that is assigned to nobody.
- The new tool method `assign_issue` does the same from a chat.
- For a board with [a tracker of its own](README.md#another-tracker), add `assign` to the tracker's command ([what it must do](skills/repo-board/references/own-tracker.md#what-it-must-do)). Until then, a card that you assign goes back.
- **The board removes what the work on an issue leaves on your machine.** After a merge, a close without a merge or a close of the issue, the worktree, the issue's own caches and temporary files, and its Docker objects go. Work that is not pushed stays, and the status says so. A cleanup that fails is tried again ([#342](https://github.com/zmnatz/open-webui-plugin-protocol/issues/342)).

## 0.1.1 (2026-12-30)

- **The chat of an issue no longer shows raw markup.** The text of the pull request, the diagram, the issue and its comments are now folded sections. Chats from before this update keep the old markup, and still work ([#338](https://github.com/zmnatz/open-webui-plugin-protocol/issues/338)).

## 0.1.0 (2026-12-27)

First version.
