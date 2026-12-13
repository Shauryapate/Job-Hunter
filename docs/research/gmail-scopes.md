# Gmail API scopes for a draft-only, single-user job-hunting app

Checked on 2026-12-13

## Bottom line
- No Gmail scope creates drafts without also allowing send. `gmail.compose` is the narrowest scope for `drafts.create`, and the docs list it as an accepted scope for `users.drafts.send` and `users.messages.send` too. "Never send" must be enforced in our own code (never call those methods), not by the scope.
- Narrowest practical set: `gmail.readonly` (read, search, threads) plus `gmail.compose` (create and list drafts). `gmail.modify` alone covers everything but is broader (also allows send and label changes). Both `gmail.readonly` and `gmail.compose` are Restricted.
- In "Testing" status with the owner as the only test user, Google verification is not required. The cost: authorization (refresh token) expires 7 days after consent, so the owner must re-consent weekly.

## 1. Gmail scopes (category per the Gmail scopes page)
| Scope | Description | Category |
|---|---|---|
| https://www.googleapis.com/auth/gmail.addons.current.action.compose | Manage drafts and send emails when you interact with the add-on | Recommended (non-sensitive) |
| .../gmail.addons.current.message.action | View your email messages when you interact with the add-on | Recommended (non-sensitive) |
| .../gmail.labels | See and edit your email labels | Recommended (non-sensitive) |
| .../gmail.addons.current.message.metadata | View message metadata when the add-on is running | Sensitive |
| .../gmail.addons.current.message.readonly | View your email messages when the add-on is running | Sensitive |
| .../gmail.send | Send email on your behalf | Sensitive |
| https://mail.google.com/ | Read, compose, send, and permanently delete all your email | Restricted |
| .../gmail.readonly | View your email messages and settings | Restricted |
| .../gmail.compose | Manage drafts and send emails | Restricted |
| .../gmail.insert | Add emails into your Gmail mailbox | Restricted |
| .../gmail.modify | Read, compose, and send emails (no immediate permanent delete) | Restricted |
| .../gmail.metadata | View metadata (labels, headers), not the body | Restricted |
| .../gmail.settings.basic | See, edit, create, or change settings and filters | Restricted |
| .../gmail.settings.sharing | Manage sensitive mail settings (Workspace admin use via service account with domain-wide delegation) | Restricted |

The add-on scopes are for Workspace add-ons and are not relevant to a desktop app. The all-scopes page (oauth2/scopes) lists the same scopes but does not mark sensitivity; the category column comes from the Gmail scopes page.

## 2. Scopes accepted per method (from each reference page)
| Method | Accepted scopes |
|---|---|
| users.drafts.create | mail.google.com, gmail.modify, gmail.compose |
| users.drafts.list | mail.google.com, gmail.modify, gmail.compose, gmail.readonly |
| users.drafts.send | mail.google.com, gmail.modify, gmail.compose |
| users.messages.send | mail.google.com, gmail.modify, gmail.compose, gmail.send |
| users.messages.list | mail.google.com, gmail.modify, gmail.readonly, gmail.metadata |
| users.messages.get | mail.google.com, gmail.modify, gmail.readonly, gmail.metadata |
| users.threads.get | mail.google.com, gmail.modify, gmail.readonly, gmail.metadata |

- `gmail.readonly` cannot create drafts. `gmail.compose` is not listed for `messages.list`, `messages.get` or `threads.get`, so it cannot read inbox messages or threads.
- Drafts without send: no scope does this. `gmail.compose` permits `drafts.send` and `messages.send`. The only send-free read scope (`gmail.readonly`) cannot create drafts.
- `gmail.metadata` cannot use the `q` parameter on `messages.list`, so it cannot search job alerts.
- Recommended: request `gmail.readonly` + `gmail.compose`, and wrap the API client so only allowed methods are exposed (never `drafts.send` / `messages.send`).

## 3. Restricted and sensitive scopes in Testing status
- Both needed scopes are Restricted.
- Verification: the Google Cloud help page says verification is not required "while its publishing status is set to Testing". A public app using sensitive/restricted scopes must complete verification (Gmail scopes page).
- Testing status is limited to up to 100 test users listed on the consent screen. Add the owner as a test user.
- "Authorizations by a test user will expire seven days from the time of consent" (Manage app audience page). The OAuth2 doc says an External project in Testing status gets a refresh token that expires in 7 days, unless the only scopes are a subset of name, email and profile. Gmail scopes are not in that exception, so the 7-day expiry applies. The owner must redo consent weekly.
- Other refresh-token invalidators (OAuth2 doc): revoked access, 6 months of inactivity, password change when the token has Gmail scopes, too many live refresh tokens per account.
- Ways to avoid weekly re-consent (not confirmed on fetched pages): publish to production unverified, or use a Workspace org with an Internal audience. Personal Gmail cannot be Internal.

## 4. Create OAuth Desktop-app credentials (free)
Per the Gmail Python quickstart and the create-credentials guide:
1. Create or choose a Google Cloud project.
2. Enable the Gmail API in the Cloud console.
3. Menu > Google Auth platform > Branding. Enter app name, support email and contact email. Choose External audience for a personal Gmail. Accept the API Services User Data Policy and click Create.
4. Add scopes `gmail.readonly` and `gmail.compose` (the quickstart says scopes can be added later).
5. Keep publishing status as Testing and add the owner's Gmail as a test user (exact click path not on fetched pages).
6. Menu > Google Auth platform > Clients > Create Client. Set Application type to "Desktop app", name it, and click Create.
7. Download the JSON, save it as `credentials.json`, and keep it out of git.
8. First run opens a browser for consent. Store the token locally.

## 5. Method names
- List messages with a query: `users.messages.list`, GET /gmail/v1/users/{userId}/messages. Parameters: `q` (same format as the Gmail search box), `labelIds[]`, `pageToken`.
- Get a message: `users.messages.get`, GET /gmail/v1/users/{userId}/messages/{id}, with a `format` parameter (values not on the fetched page).
- Create a draft: `users.drafts.create`, POST /gmail/v1/users/{userId}/drafts (upload URI /upload/gmail/v1/users/{userId}/drafts). The body is a base64url RFC 2822 MIME message in `message.raw`. The drafts guide does not cover attachments.
- List drafts: `users.drafts.list`, GET /gmail/v1/users/{userId}/drafts. Parameters: `maxResults` (default 100, max 500), `pageToken`, `q`, `includeSpamTrash`.
- Get a thread: `users.threads.get`, GET /gmail/v1/users/{userId}/threads/{id}. `format` is full, metadata or minimal.
- Incremental sync: `users.history.list` with `startHistoryId`. A 404 means a full sync is needed.

## 6. Detecting that a draft was sent
- The drafts guide: on send, "the draft is automatically deleted and a new message with an updated ID is created with the SENT system label". After the owner sends manually:
  - The draft ID no longer appears in `drafts.list` (what `drafts.get` returns for a missing draft was not confirmed).
  - `threads.get` for the thread shows a message with label SENT, with a new message ID.
- The draft ID is stable while its inner message ID changes on each edit. Store the draft ID and thread ID, not the message ID.
- Whether the thread ID stays the same after send is not stated explicitly. Verify in testing.
- Detect replies (design inference, not a documented recipe): poll `threads.get` for the stored thread ID, or use `history.list`. A message after the SENT one, without the SENT label and with a From header that is not the owner, is a reply.

## Sources
- https://developers.google.com/gmail/api/auth/scopes
- https://developers.google.com/identity/protocols/oauth2/scopes
- https://developers.google.com/gmail/api/reference/rest/v1/users.drafts/create
- https://developers.google.com/gmail/api/reference/rest/v1/users.drafts/send
- https://developers.google.com/gmail/api/reference/rest/v1/users.drafts/list
- https://developers.google.com/gmail/api/reference/rest/v1/users.messages/send
- https://developers.google.com/gmail/api/reference/rest/v1/users.messages/list
- https://developers.google.com/gmail/api/reference/rest/v1/users.messages/get
- https://developers.google.com/gmail/api/reference/rest/v1/users.threads/get
- https://developers.google.com/gmail/api/guides/drafts
- https://developers.google.com/gmail/api/guides/sync
- https://developers.google.com/identity/protocols/oauth2#expiration
- https://developers.google.com/workspace/guides/create-credentials
- https://developers.google.com/gmail/api/quickstart/python
- https://support.google.com/cloud/answer/10311615
- https://support.google.com/cloud/answer/15549945

Checked on 2026-12-13
