# Security

## Report a problem

Please don't open a public issue. Use **Security › Report a vulnerability**
on the GitHub page, or write to contact.lyemna@gmail.com. Say what you
found, how to reproduce it, and which version you use.

We aim to answer within 7 days. We will tell you when it is fixed and, if
you wish, thank you by name in the release notes.

## Supported versions

Only the latest release gets security fixes.

## Good to know

- **The screen is not a safety device.** The E-stop must be wired in
  hardware. A bug that moves the machine unexpectedly is urgent: report it
  the same way.
- Plugins run with the controller's own rights. Install only plugins you
  trust.
- The controller is made for a computer on a trusted workshop network.
  Don't expose it to the internet.
- Each release has a `SHA256SUMS` file, and a signed record of how it was
  built: `gh attestation verify <file> --repo lyemna/lyemna-controller`.
