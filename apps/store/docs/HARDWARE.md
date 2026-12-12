# Hardware test protocol (N8)

One table; the owner fills the **N8 result** column. Agents never mark a row pass. Status words are
exact: *compile-checked* (CI `.sis` build), *rendered*, **not verified on N8**.

As of 2026-12-12 **no row has been run on an N8**. Test rig: the `Symstore.sis` from a manual
`store-build-sis.yml` run. The numbered phone checklist lives in [../README.md](../README.md#phone-checklist-what-is-still-unproven);
Settings → Test this phone covers rows T1–T4.

| # | Test | Steps | Expected | N8 result | Date | Firmware |
|---|---|---|---|---|---|---|
| T1 | HTTPS to the catalog host | Settings → Test this phone | On Reborn CFW the TLS 1.2 patch works and the redirect to the asset host is followed; otherwise switch to Relay | untested | | |
| T2 | Open a downloaded `.sis` | Download one to `E:\\Symstore`, tap it | Installer opens via `QDesktopServices::openUrl` (or the `RApaLsSession::StartDocument` fallback) | untested | | |
| T3 | Registry lookup | Test this phone | `RSisRegistryEntry` finds an installed app by UID3 without capabilities | untested | | |
| T4 | Catalog signature | Test this phone, and a real catalog fetch | Ed25519 check passes in well under a second on the 680 MHz ARM11; a stripped signature is refused once a good one was seen | untested | | |
| T5 | App install | Install Symchat/Symspot/Symbiscord from the catalog | Installs and launches | untested | | |
| T6 | Update over sideloaded copy | Update an app that was sideloaded | Installs over it (same certificate + vendor) | untested | | |
| T7 | Self-update | Let Symstore update itself while running | Installs over itself | untested | | |
| T8 | Full bundle | Install `Symstore-full.sis` | Bundled catalog is taken signed; apps list | untested | | |
| T9 | Offline behaviour | Catalog host unreachable | Cached catalog still lists; error is one clear line | untested | | |
| T10 | Catalog size | Large catalog on the phone | List scrolls smoothly; memory steady | untested | | |
