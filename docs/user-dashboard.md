# User dashboard

After signing in, `/dashboard` shows the current plan, account status, implemented feature access, remaining quota, recent counters, and up to ten package metadata records. `/dashboard/settings` allows display-name and password changes, sign-out, and TOTP setup. Package records contain identifiers, sizes and counts only; local package bytes are not uploaded.

The local package identifier is metadata, not proof of remote ownership or availability. The dashboard cannot download a local package from another device. A local package can be deleted while its account metadata remains; cleanup UX can be added later.
