# Security and scope

ACP Core is for local development and small, trusted workspaces. Keep the HTTP server bound to loopback. Do not expose it through a proxy or tunnel. It has no TLS, tenant isolation, abuse controls or production identity service. All human members can read every task in the file.

- **Demo access** grants all three roles. Keep the printed URL private. The browser clears its fragment and holds the session in memory. Use synthetic tasks in demo mode.
- **Persistent access** requires a private database outside the checkout. Keep the directory and its backups accessible only to the operator. The file includes plaintext task content, evidence, history and retry receipts. The operator can change the file. History supports review and cannot prove tamper resistance.
- **Personal tokens** are printed when created or rotated. Store them privately and off the command line. Rotation also revokes delegated grants for tasks owned by that member.
- **Agent tokens** expire after 30 minutes and allow access to one task, including its history. Issuing a new grant, releasing the task, returning work for changes or reaching a terminal state revokes the old grant. Revocation does not stop a separate operating system process.
- **Evidence** is supplied by the executor. Reviewers must independently confirm the facts. Use harmless references and keep private URLs, credentials and raw logs out of task bodies and evidence.

To report a security problem, use the repository's private vulnerability reporting channel when available. Otherwise open a public issue requesting a private contact without revealing sensitive details. Please use fictional data for any reproduction.
