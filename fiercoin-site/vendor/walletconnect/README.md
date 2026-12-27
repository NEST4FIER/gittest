# WalletConnect's sign client, for the wrap page

`wrap.html` loads this file only when somebody picks "Wallet app on a phone" to unwrap, and only
if a WalletConnect project number is set in the page (`WC_PROJECT_ID`). The browser refuses the file if
it isn't exactly this one: the page names its SHA-384.

| | |
|---|---|
| Package | `@walletconnect/sign-client` 2.21.8 from npm, `dist/index.umd.js`, unchanged |
| Package's npm integrity | `sha512-lTcUbMjQ0YUZ5wzCLhpBeS9OkWYgLLly6BddEp2+pm4QxiwCCU2Nao0nBJXgzKbZYQOgrEGqtdm/7ze67gjzRA==` |
| SHA-256 of the file | `4e5ce6ef30cd325e62b273f873a040305958061985f4ca572a37caef69d70a4a` |
| License | Apache 2.0, see `LICENSE` |

Why 2.21.8 and not a newer one: from 2.21.9 on the library has a license of its own, with limits and duties
that the website's owner would have to agree to first. 2.21.8 is the last one under Apache 2.0. npm marks it as
outdated, so look at this choice again now and then.

To check the file: `npm pack @walletconnect/sign-client@2.21.8`, unpack it, and compare `dist/index.umd.js`.
