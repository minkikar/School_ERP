# Security model

What protects Satrika today, and what is left to do. Nothing here has been checked by an outside security firm.

## Signing in

- Passwords are hashed with Argon2id. They need 10 characters and can't be a common word with digits added, or contain the person's name or email.
- A wrong password and an unknown account take the same time and get the same answer.
- After signing in, the browser holds a 15-minute access token in memory only, and a refresh token in a cookie: `HttpOnly`, `SameSite=Strict`, limited to `/api/v1/auth`. In production it must also be `Secure`.
- The refresh token changes each time it is used. If an old one appears again, someone has copied it, so the whole session is ended.
- Requests that use the cookie also need the header `X-Satrika-Client`, which another site can't add.
- People see where they are signed in and can end any session. Changing a password ends all the others.
- Sign-in, registration, password reset, uploads and public forms are limited by address and account.
- Parents and students without email get a one-time password from the school. It is shown once and must be changed at first sign-in.

## Permissions

81 permissions such as `fees.collect`. Roles are sets of them. 18 roles come ready, and schools can make their own.

- **Checked on the server, on every request.** The web app hides what a person can't use, for clarity only.
- **Scope.** Teachers see only the sections they teach. Families see only their own children, through separate endpoints, and hold no staff permissions at all.
- **Plans.** A module outside the school's plan answers 403, whatever the role.
- **Confidential areas.** Counselling isn't given to administrators by default. Granting it is recorded.
- **Two people.** See [ARCHITECTURE.md](ARCHITECTURE.md).
- **Changes apply at once.** Removing access ends the person's sessions.

## Data

- One school can't see another's: [TENANT_ISOLATION.md](TENANT_ISOLATION.md).
- Every value reaches SQL as a parameter.
- React escapes what it shows, and nothing uses raw HTML from users.
- Uploads are checked by their first bytes as well as their name, limited in size, and always served as a download or a known safe type with `nosniff`.
- PDF templates can load only inline data, so a stored value can't make the server open a file or an address.
- Exports to Excel and CSV put a quote before cells that start with `=`, `+`, `-` or `@`, so they can't run as formulas.
- Bank account numbers are kept as the last four digits. Card numbers, UPI PINs and gateway secrets are never stored.

## Payments

No provider is connected. The local one simulates. The code path is the real one: an order is created, a signed callback is verified, and each event is handled once. Every simulated payment is marked in the database, on the receipt and on screen.

## Records of who did what

`audit_logs` holds who, what, when, from which address, and the values before and after. The application can add to it but has no right to change or delete it.

## Secrets

`scripts/init-env` creates `.env` with random values. It isn't committed, and no secret is built into an image.

## Threats considered

| Threat | Answer |
|---|---|
| A parent changes an id in the address bar | Family endpoints check the child belongs to them. 404 otherwise. |
| A teacher opens payroll by its address | 403 from the API |
| A stolen refresh cookie | Rotation with reuse detection |
| A cashier gives themselves a refund | Someone else must approve, and both names are logged |
| A double click or a retry on a payment | The same key returns the first receipt |
| A school administrator reads counselling notes | Not in their role. Granting it is logged. |
| Guessing online test answers from the network | Answers are never sent to the browser during a test |
| Changing the device clock during a test | The server keeps the time |

## Before real data goes in

1. HTTPS, with `Secure` cookies and HSTS.
2. A second factor for administrators, accounts and the platform team. **Not built yet.**
3. An independent penetration test.
4. Virus scanning of uploads. **Not built yet.**
5. Encryption at rest for the database and storage volumes, and encrypted backups kept somewhere else.
6. Central logs, alerts and a tested incident plan. See [PRIVACY.md](PRIVACY.md).
7. A strict Content-Security-Policy on the server that delivers the web app.
