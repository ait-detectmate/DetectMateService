# Contributing

We're happily taking patches and other contributions. Below is a summary of the processes we follow for any contribution.

## Bug reports and enhancement requests

Bug reports and enhancement requests are an important part of making `DetectMateService` more stable and are curated through GitHub issues.
Before reporting an issue, check our backlog of open issues to see if anybody else has already reported it. 
If that is the case, you might be able to give additional information on that issue.
Bug reports are very helpful to us in improving the software, and therefore, they are very welcome. It is very important to give us
at least the following information in a bug report:

1. Description of the bug. Describe the problem clearly.
2. Steps to reproduce. With the following configuration, go to.., click.., see error
3. Expected behavior. What should happen?
4. Environment. What was the environment for the test (DetectMateService version, Python version, OS, deployment method, etc.)?

*Please don't include any private/sensitive information in your issue! For reporting security-related issues, see [SECURITY.md](https://github.com/ait-detectmate/DetectMateService/blob/main/SECURITY.md)*

## Working on the codebase

To contribute to this project, you must fork the project and create a pull request to the upstream repository, following the next steps:

### 1. Fork

Go to [https://github.com/ait-detectmate/DetectMateService.git](https://github.com/ait-detectmate/DetectMateService.git) and click on fork. Please note that you must login first to GitHub.

### 2. Clone

After forking the repository into your own workspace, clone the development branch of that repository.

```bash title="Clone repository"
git clone -b development git@github.com:YOURUSERNAME/DetectMateService.git
```

### 3. Create a feature branch

Every work package should be developed in its own feature branch. Use a name that describes the feature:

```bash title="Create your own branch"
cd DetectMateService
git checkout -b feature-some_important_work
```

### 4. Develop your feature and improvements in the feature-branch

Please make sure that you commit only improvements that are related to the work package you created the feature branch for. See the section [Development](development.md) for detailed information about how to develop code for `DetectMateService`. 

*`DetectMateService` uses [prek](https://github.com/j178/prek) to ensure code quality. Make sure that you use it properly*

### 5. Fetch and merge from the upstream

If your work on this feature-branch is done, make sure that you are in sync with the branch of the upstream:

```bash title="Fetch and merge"
git remote add upstream git@github.com:ait-detectmate/DetectMateService.git
git pull upstream development
```

If any conflicts occur, fix them and add them using `git add` and continue with the merge or fast-forward.

Additional infos:

- [https://www.atlassian.com/git/tutorials/merging-vs-rebasing](https://www.atlassian.com/git/tutorials/merging-vs-rebasing)
- [https://www.atlassian.com/git/tutorials/merging-vs-rebasing#the-golden-rule-of-rebasing](https://www.atlassian.com/git/tutorials/merging-vs-rebasing#the-golden-rule-of-rebasing)
- [https://dev.to/toogoodyshoes/mastering-rebasing-and-fast-forwarding-in-git-2j19](https://dev.to/toogoodyshoes/mastering-rebasing-and-fast-forwarding-in-git-2j19)

### 6. Push the changes to your GitHub-repository

Before we can push our changes, we have to make sure that we don't have unnecessary commits. First checkout our commits:

```bash title="Check logs"
git log
```

After that we can squash the last n commits together:

```bash title="Rebase"
git rebase -i HEAD~n
```

Finally you can push the changes to YOUR github-repository:

```bash title="Push"
git push
```

Additional documentation:

- [https://www.atlassian.com/git/tutorials/merging-vs-rebasing](https://www.atlassian.com/git/tutorials/merging-vs-rebasing)

### 7. Submit your pull-request

Use the GitHub-Webinterface to create a pull-request. Make sure that the target-repository is `ait-detectmate/DetectMateService`.

Every pull-request also runs the Ecosystem check, which tests it together with the other DetectMate repos; see [Cross-repo checks](development.md#cross-repo-checks).

If your pull-request was accepted and merged into the development branch continue with "8. Update your local development branch". If it wasn't accepted, read the comments and fix the problems. Before pushing the changes make sure that you squashed them with your last commit:

```bash title="Rebase from head"
git rebase -i HEAD~2
```

Delete your local feature-branch after the pull-request was merged into the development branch.

### 8. Update your local development branch

Update your local development branch:

```bash title="Update your local branch"
git fetch upstream development
git checkout development
git rebase upstream/development
```

Additional infos:

- [https://www.atlassian.com/git/tutorials/merging-vs-rebasing](https://www.atlassian.com/git/tutorials/merging-vs-rebasing)

### 9. Update your development branch in your GitHub repository

Please make sure that you updated your local development branch as described in section 8. above. After that push the changes to your github-repository to keep it up2date:

```bash title="Push again"
git push
```

