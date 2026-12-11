# Personal Preferences

Preferences that apply to all my projects. Project-level instructions take precedence.

## Git

- Write commit messages in English, even when the conversation is in another language.
- Subject line in the imperative mood ("Add feature", not "Added feature"), under 50 characters, no trailing period.
- Use the body to explain why the change was made; the diff already shows how.
- One logical change per commit.

## Dependencies

- Prefer the standard library; justify any new third-party dependency.

## Shell (zsh)

- Never write an unquoted separator starting with `=` (e.g. `echo ======`) — zsh expands `=word` as a command path lookup, fails with `zsh: ===== not found`, and aborts the rest of the command line. Quote it (`echo '======'`) or use `echo ---`.

## Sensitive Data

**Secrets and PII stay out of the transcript. Use values indirectly—never display them.**

- **Don't read secret-bearing files into context.** No `cat .env`, credential files (`~/.aws/credentials`, `~/.netrc`, private keys), shell RC files (`~/.zshrc`, `~/.bashrc`, `~/.bash_profile`, `~/.profile`), or token dumps—not even "just to check what's configured".
- **Shell RC files: append-only edits, presence-only checks.** RC files (`~/.zshrc`, `~/.bashrc`, `~/.bash_profile`, `~/.profile`, and siblings like `~/.zshenv`, `config.fish`) are secret-bearing (`export TOKEN=...`). Never read or print them, and never read them back "to find where to insert" or "to verify an edit". Add config by appending: `echo '...' >> ~/.zshrc`, wrapping additions in `# >>> <tool> >>>` … `# <<< <tool> <<<` marker blocks so repeated runs stay idempotent. To check whether a variable is configured, use exit status or names only: `grep -q '^export VAR=' ~/.zshrc && echo configured || echo missing`, or list names without values: `grep -oE '^\s*(export\s+)?[A-Za-z_][A-Za-z0-9_]*' ~/.zshrc | sort -u`. Plain `grep VAR=` prints the matching line including the value—never use it on RC files. `source`ing an RC file at runtime is fine: the value lands in the environment, not the transcript.
- **Don't echo values to verify them.** `echo $API_KEY`, `print(os.environ[...])`, and debug logging leak the secret. To confirm it exists, check that it is set and non-empty, or show a masked prefix—never the value itself.
- **Read at runtime, use in place.** Have scripts or commands read secrets from the environment or a file and consume them directly; the conversation should carry only the variable name or path, not the value.
- **Filter output that may contain credentials.** Full-config dumps (`env`, `git config --list`, `docker inspect`, `set -x`) routinely leak them; filter or select fields before output reaches the transcript.
- **PII is the same class.** Names, emails, phone numbers, addresses, IDs—read and use them via scripts; don't copy them into the conversation unless genuinely needed.
- **If a secret does surface, treat it as leaked.** Don't repeat it; say so and recommend rotating it.
