# Security and data handling

## Reporting a vulnerability

If this repository's **Security** tab offers **Report a vulnerability**, use it for private disclosure. Otherwise use a private contact channel listed by the maintainer. If none is available, open a public issue asking for a private channel without describing the vulnerability. Do not post secrets, production logs or exploit details publicly.

Security fixes target the latest released version. Include the affected version, platform, a minimal synthetic example and the impact. If you exposed a real credential, revoke it with its issuer rather than relying on deleting the post.

## What runs locally

- The calculator reads retained Codex session logs, including archived logs. To discover linked workers it examines the first metadata record in candidate files, which can include private instructions. For selected threads it scans records to extract usage. It does not copy transcripts, write analytics or make network requests.
- The optional CLI provider runs under your account over local standard input and output. It receives a Codex status snapshot. It has no network listener or callable tool action. Its process caches a short result in memory and exits with its client. Choosing to display names, directories or thread IDs can reveal them on screen.
- The Stop hook receives an event from Codex that can contain text from your chat. It uses the event type, thread and turn identifiers and the filename to find usage. Its output is a status notice. An optional macOS banner can expose the estimate on a locked screen.
- A manual `$session-cost` request uses Codex. The resulting counts and costs can enter the conversation. The default summary omits model names. Explicit breakdowns and catalog checks may include private IDs. A requested public price review may use web access.
- The installer changes the local skill directory and, unless instructed otherwise, the user hooks file. A changed installation can leave a backup under the Codex home. Backups may include your custom rates and aliases. Protect them as you would the original files. The installer does not approve trust or edit your provider credentials.

## Safe deployment

Review the Python files and hook command before enabling them. Keep the installed folder writable only by trusted users. No administrative privileges, extra API keys or gateway access are needed. Install from a trusted source outside project-controlled hook paths. Use local Codex sessions on a machine you control.

Use synthetic examples in issues and screenshots. Remove private URLs, file paths, thread and workspace IDs, account names, prompts, model aliases, git remotes and keys. Never attach a real rollout, a full catalog, your home directory or a settings dump.

The estimate can be incomplete or wrong, including when a gateway silently changes routing. Use enforced provider limits for spending controls.
