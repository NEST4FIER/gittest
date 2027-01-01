# The hourly check

GitHub runs `watch.py` once an hour, for free. It looks at FierCoin from outside and only reads. It
can't pay, sign or change anything, and it holds no keys or passwords.

| It tells you when | The limit |
|---|---|
| the Explorer (your server) doesn't answer | 3 tries in a row |
| no new block has come | 60 minutes |
| a deposit still has no wFIER | 6 hours |
| an unwrap isn't paid | 30 minutes |
| there is less FIRC than wFIER | at once |
| the bridge couldn't be checked | 3 tries, 90 seconds apart |

**How it tells you:** it opens one issue, "FierCoin needs you", in this project and assigns it to you.
GitHub then sends you an email. You get another email only when something new goes wrong, or when all
is well again. Then the issue closes by itself. Issues here are public, like the blockchain itself.

**Try it:** on GitHub, open Actions, then "FierCoin hourly check", then "Run workflow". Tick "Send a
practice alert". If no email comes, look at github.com/settings/notifications. The next hourly look
closes the practice alert.

**Change a limit:** edit `settings.json`. If you settled a deposit or an unwrap in another way, put the
deposit's transaction or the unwrap's number in `ignore_deposits` or `ignore_unwraps`.

**Good to know**

- GitHub may start the check late when it is busy, sometimes by many minutes.
- GitHub switches hourly jobs off after 60 days without any change in the project. It emails you
  first, and one click switches the job on again.
- This is a second pair of eyes. What the bridge itself calls due is what counts for payouts.

Look now, without telling anyone: `python3 fiercoin-release/watch/watch.py`
Tests: `python3 -m unittest discover -v -s fiercoin-release/watch`
