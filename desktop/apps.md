# Desktop apps

**Rescan & check updates** runs locally. It does not start programs, contact vendors or send project files. dyohelix looks for predefined system installations of QGIS (Linux and macOS), Inkscape, RStudio and ImageJ. It ignores arbitrary PATH entries and custom locations. **Not detected** may mean an unsupported layout, link or permission setting, not necessarily a missing app. Detection is not a publisher signature check.

**Launch** shows the executable in a native confirmation. Only approve software you trust. The tool opens separately, without your project or command-line inputs. To use data, export a copy and open it in the other app. A launch request does not guarantee that the tool finishes starting. Update or remove system copies through their normal installer.

## Portable ImageJ

1. **Install ImageJ** and review the native prompt. The free, account-free [ImageJ 1.54 archive](https://wsr.imagej.net/distros/cross-platform/ij154.zip) is downloaded from `wsr.imagej.net` over HTTPS (16 MiB limit). The host sees your IP and the request for that archive; no project content is uploaded. dyohelix does not request administrator privileges or run an installer. Cancellation is the default.
2. **Launch ImageJ** needs a separately installed desktop Java runtime. dyohelix checks `/usr/bin/java` on Linux (including system JVM alternatives), `/Library/Java/JavaVirtualMachines` on macOS, and standard Java or Eclipse Adoptium installations in `C:\Program Files` on Windows. Not every layout or runtime is compatible. Rescan after installing Java separately.
3. **Rescan & check updates** compares the saved archive with checksums shipped in this dyohelix release, not the newest version on the web. The known 1.50 archive is eligible for **Update** to 1.53. Unknown or modified copies cannot launch; **Repair** replaces the archive. Downloads are verified before replacement. Future reviewed versions require a new dyohelix release.
4. **Remove copy** deletes only `portable-imagej/imagej.zip` in dyohelix's profile, shared across projects. It does not uninstall Java, modify system apps, erase preferences or stop running sessions.

dyohelix checks the SHA-256 pin matched against both [ImageJ download paths](https://imagej.net/ij/download/zips/ij154.zip) before unpacking. Only the core `ImageJ/ij.jar` is materialized in a fresh session directory. Bundled plugins, macros and sample files are not installed. Close ImageJ before quitting dyohelix so it can clean up the session JAR; interrupted sessions may leave files behind. Save work outside session directories.

**Isolation is for installation, not execution.** Apps can access files, preferences and networks as your user and may load their own settings or extensions. Use trusted local images only. dyohelix does not verify third-party apps' data policies, accounts or fees.
