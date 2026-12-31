### Added

- Connect Jellyfin users to Solarr without creating a second password: household members can sign in on the login page using their Jellyfin username and password or Quick Connect (when enabled on the server), and admins can import, link, or switch linked accounts back to a local password in **Settings → Users** or through `solarr user` (`external-sign-in`, `import-list`, `import`, `link`, `unlink`).
- Automatic first-sign-in creation is on by default for the **Requester** role whenever **Requests** is enabled, using the default weekly request limits. **Settings → General** reminds admins to review or turn off automatic sign-in in **Settings → Users** when enabling Requests with a media server connected.
