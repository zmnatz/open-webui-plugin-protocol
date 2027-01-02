"""What the work leaves on the machine, and when it goes."""

from banjo_bench import close_pull, git, worked


def tidy_up(board):
    board.step("sync_board")
    return board.step("follow_pull_requests")


def left_of(board) -> dict:
    return board.status()[0].get("left_on_your_machine", {})


def docker_objects(docker) -> set:
    return {id for objects in docker.objects.values() for id in objects}


def test_the_work_that_is_over_leaves_nothing(board, github, docker):
    """After a merge, a close without a merge, and a close of the issue, the worktree, the issue's
    own folders and its Docker objects go. A shared cache, an image that was there before and the
    work of another issue stay.

    By hand: work an issue that builds a Docker image, end it, and look on the machine after a
    sync."""
    shared = board.checkout.parent / "shared-cache"
    shared.mkdir()
    merged, closed, dropped, other = 12, 13, 14, 15
    work = worked(board, github, docker, merged, closed, dropped, other)
    close_pull(board, github, work[merged], merged, merged=True)
    close_pull(board, github, work[closed], closed, merged=False)
    github.issues[dropped] |= {"state": "CLOSED", "state_reason": "NOT_PLANNED"}
    tidy_up(board)

    assert left_of(board) == {}
    stays = docker_objects(docker)
    for number in (merged, closed, dropped):
        assert not work[number]["tree"].exists()
        assert not any(folder.exists() for folder in work[number]["folders"])
        assert not {id for id in stays if id.endswith(f"-{number}")}
        assert work[number]["project"] not in stays
        # The local branch goes only with a merge: else another try can go on from it.
        branches = git(board.checkout, "branch", "--list", f"agent/issue-{number}")
        assert bool(branches) == (number != merged)
    assert work[other]["tree"].exists() and shared.exists()
    assert {"pre-existing", f"image-{other}", work[other]["project"]} <= stays
    assert not any("prune" in arguments for arguments in docker.seen)


def test_a_worktree_with_work_that_is_not_pushed_stays(board, github, docker):
    """The status says that it stays, and why. The rest goes.

    By hand: commit in the worktree without a push, close the pull request, and ask for the status
    of your boards."""
    work = worked(board, github, docker, 12)[12]
    close_pull(board, github, work, 12, merged=False)
    (work["tree"] / "mine.txt").write_text("mine")
    tidy_up(board)
    assert "not committed" in left_of(board)["12"]
    git(work["tree"], "add", ".")
    git(work["tree"], "commit", "-m", "only here")
    tidy_up(board)
    assert "not pushed" in left_of(board)["12"]

    assert (work["tree"] / "mine.txt").exists()
    assert not any(folder.exists() for folder in work["folders"])
    assert "container-12" not in docker_objects(docker)


def test_a_cleanup_that_failed_is_tried_again(board, github, docker):
    """While Docker does not answer, its objects stay. Docker also refuses to remove an image that
    something uses. The status says so, the rest goes, and each sync tries again.

    By hand: stop Docker, merge a pull request, sync, start Docker, and sync. For the image, start a
    container of your own from it before the merge."""
    work = worked(board, github, docker, 12)[12]
    close_pull(board, github, work, 12, merged=True)
    docker.fail = True
    tidy_up(board)
    assert "Cannot connect" in left_of(board)["12"]
    assert "container-12" in docker_objects(docker)

    docker.fail = False
    docker.in_use_images.add("image-12")
    tidy_up(board)
    assert "being used" in left_of(board)["12"]
    assert "image-12" in docker_objects(docker) and "container-12" not in docker_objects(docker)
    assert not work["tree"].exists()

    docker.in_use_images.clear()
    tidy_up(board)
    assert left_of(board) == {} and "image-12" not in docker_objects(docker)


def test_a_merge_that_closed_the_issue_is_tidied_up(board, github, docker):
    """In review, the issue is not over: only its caches and temporary files go. GitHub closes the issue at
    the merge, so its card is done before the plugin saw the merge. The worktree and the branch still go,
    once the worktree has no changes left.

    By hand: let an agent finish, sync, and look at the folders. Merge its pull request into the default
    branch, and look at the worktrees after a sync."""
    work = worked(board, github, docker, 12)[12]
    tidy_up(board)
    assert board.cards()[12].status == "in-review" and work["tree"].exists()
    assert not any(folder.exists() for folder in work["folders"])
    assert "container-12" in docker_objects(docker)

    mine = work["tree"] / "mine.txt"
    mine.write_text("not committed")
    close_pull(board, github, work, 12, merged=True)
    github.issues[12] |= {"state": "closed", "state_reason": "completed"}
    board.step("sync_board")
    assert board.cards()[12].status == "done"
    assert board.step("follow_pull_requests") == {"moved": {}}
    assert mine.exists() and git(board.checkout, "branch", "--list", "agent/*")
    data = board.cards()[12].data["banjo"]
    assert "not committed" in data["left"] and not data.get("cleaned")

    mine.unlink()
    assert board.step("follow_pull_requests") == {"moved": {}}
    assert not work["tree"].exists() and not git(board.checkout, "branch", "--list", "agent/*")
    assert board.cards()[12].data["banjo"]["cleaned"]
