# Releasing Jump Master

A release is four signed files (JumpMaster.exe, freefall-windows.exe, JumpMasterPractice.exe,
the MSI), the portable zip, SHA256SUMS.txt, and an update manifest signed with the update key. The
ordinary build (`pc/package.ps1`, the Windows CI) stays unsigned. Only `pc/release.ps1`
signs, and it stops with no release if any .exe of ours in the MSI or the zip is unsigned
or does not verify. The bundled Python under `runtime` keeps python.org's own signatures.

Until the two things below exist, the app's update check says "Updates are not set up
in this build" and offers nothing. That is on purpose.

## What you need to obtain, once

1. **A code-signing certificate** for Authenticode, from a certificate authority
   (see [Ways to sign](#ways-to-sign)). Install it in the
   Windows certificate store of the release PC (CurrentUser\My or LocalMachine\My) with
   its private key, or on the hardware token the CA ships. Note its SHA-1 thumbprint
   (`Get-ChildItem Cert:\CurrentUser\My -CodeSigningCert | Format-List Subject,Thumbprint`).
   An EV certificate no longer gets past SmartScreen sooner: Microsoft
   [removed that in 2024](https://learn.microsoft.com/windows/apps/package-and-deploy/code-signing-options).
   With OV or EV, a new app [shows a warning](https://learn.microsoft.com/windows/apps/package-and-deploy/smartscreen-reputation)
   with the publisher's name until enough people have installed it. Keep the same certificate
   identity from release to release, so its reputation carries over.
2. **The Windows SDK signing tools** (signtool.exe), from the Windows SDK installer.
3. **An update signing key** (Ed25519). Make it yourself, on a PC you trust, and keep it
   off GitHub and out of this repository (a password manager or an offline drive):

       openssl genpkey -algorithm ed25519 -out D:\keys\freefall-update.pem

   Print the public half as an entry for the app:

       python scripts/ci/pc_release.py public-key --key-file D:\keys\freefall-update.pem --id 2027-01

   Add that line to `"keys"` in `src/freefall/update_keys.json` and commit it. Builds made
   from that commit on trust releases signed with this key. Anyone with the private key
   can ship an update to every user, so treat it like the code-signing key. To rotate,
   add the new public key in one release, sign the next with the new key, then remove
   the old entry.

### Ways to sign

For one developer publishing an open-source app. Prices and terms read on 22 December 2026.

| Route | Cost | Who can use it | With `pc/release.ps1` |
|---|---|---|---|
| [Azure Artifact Signing](https://learn.microsoft.com/windows/apps/package-and-deploy/code-signing-options) (was Trusted Signing) | about $9.99 a month | Individuals in the US or Canada only. An [AI-written answer on Microsoft Q&A](https://learn.microsoft.com/en-us/answers/questions/5810735/cant-create-a-new-trusted-signing-individual-ident) said in March 2026 that individual sign-up was paused; Microsoft's November 2026 page lists it. Check the Azure portal. | Needs a change: its certificates [last 72 hours](https://learn.microsoft.com/azure/artifact-signing/concept-certificate-management), so there is no fixed thumbprint to give |
| [Certum Open Source Code Signing in the Cloud](https://shop.certum.eu/open-source-code-signing-on-simplysign.html) | EUR 49 | One person publishing open source. The publisher shown is "Open Source Developer" and your name | Should work as it is, through Certum's SimplySign Desktop; not tried |
| [SignPath Foundation](https://signpath.org/terms.html) | free | Open-source projects with a verifiable reputation. The publisher shown is SignPath Foundation, not you | Needs a change: SignPath signs on its own service, from an automated build |

## Each release

1. Review the suggested model IDs against each provider's current model list, and
   replace any that the provider no longer serves: the `Models` line in `pc/App.cs` and
   the lists in `pc/features/Models.cs`. Add a model to
   `src/freefall/tested_models.json` only after someone has run a task with it.
2. Raise the version in all four places (a test fails if they disagree):
   `pc/VERSION` (the MSI and the desktop's file properties), `pc/features/Updates.cs` (`AppVersion`),
   `pc/freefall_pc/features/updates.py` (`VERSION`) and the title of `pc/README.md`.
3. On the release PC, in PowerShell 7 in the checkout root, with the developer tools in
   pc/README.md installed:

       ./pc/release.ps1 -Version 0.5.0 -UpdateKey D:\keys\freefall-update.pem -Thumbprint <thumbprint>

   (`FREEFALL_SIGN_THUMBPRINT` may give the thumbprint instead.) It builds, signs the three
   executables before they are packaged, builds the MSI and zip, signs the MSI, checks
   with `signtool verify /pa` and `Get-AuthenticodeSignature` that every signature is
   valid, timestamped and from this certificate, checks that the copies inside the MSI
   and the zip are the signed ones, then signs `freefall-update.json` with the update key
   and checks it against the keys pinned in `update_keys.json`.
4. Create the GitHub release `v0.5.0` in nadkilani/jump-master (not a draft, not a
   prerelease) and upload every file in `dist\release`, unchanged:
   `JumpMaster-Setup-x64.msi`, `JumpMaster-Portable-x64.zip`, `SHA256SUMS.txt`,
   `freefall-update.json`, `freefall-update.json.sig`.
5. From another PC, run `signtool verify /pa` on the downloaded MSI and on the three
   executables in the portable zip, and check SHA256SUMS.txt.

## Install, upgrade and uninstall on a clean Windows 11 machine

The Windows CI installs the MSI for its own account, upgrades it with a copy that differs
only in its version, and uninstalls it (`pc/msi_check.ps1`). That runner is not a clean
Windows 11 machine and does not run the app, so do this by hand for each release, in a
fresh Windows 11 virtual machine or Windows Sandbox, as a standard (not administrator) user:

1. Download the previous release's MSI and install it. For the first Jump Master
   release that is Freefall PC 0.4.0 (`FreefallPC-Setup-x64.msi` from
   nadkilani/freefall-pc); after installing Jump Master over it, also check that
   `%LOCALAPPDATA%\Freefall PC` and the `Freefall PC` Start menu entry are gone, that
   Apps lists only Jump Master, and that "Start in the system tray when I sign in" is
   on again only after you turn it on (the old sign-in shortcut goes with the old app). No SmartScreen warning for a
   signed release once the certificate has reputation; the publisher shows as yours.
2. Start Jump Master from the Start menu. In Settings, enter a model and key, change a
   setting, turn on "Start in the system tray when I sign in" and save.
3. Install the new MSI over it (or use Install in Settings once the previous release
   trusts the update key). Windows Installer shows its own window. After it finishes,
   start Jump Master: the settings and key from step 2 are still there, Settings shows the
   new version, and Apps in Windows Settings lists Jump Master once.
4. Sign out and in: Jump Master starts in the tray.
5. Uninstall from Apps in Windows Settings. Check that `%LOCALAPPDATA%\Jump Master` is
   gone, the Start menu entry is gone, and the sign-in shortcut
   (`shell:startup\Jump Master.lnk`) is gone. `%LOCALAPPDATA%\FreefallPC` (settings) is
   kept on purpose, under its old name, so settings and keys survive the rename;
   remove it by hand to forget everything.
6. With updates set up: on the old version, Check for updates offers the new version;
   serve a tampered manifest or an older release (pc/tests/test_updates.py shows how)
   and check that nothing is offered.
