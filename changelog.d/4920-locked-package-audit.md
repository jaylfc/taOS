### Security

- lxml-html-clean is raised to 0.4.7 (CVE-2026-141555) for updates that use uv (the normal case), fresh installs and the Mac app. taOS was not affected: it removes all comments from saved pages, and only a cleaner that keeps comments had the fault.
- multidict is raised to 6.9.1 (CVE-2026-104874, a memory leak) for updates that use uv (the normal case), fresh installs and the Mac app. No code in taOS or in the web libraries it uses was found to call the leaking operators.
- The Mac app now ships the same h2, python-multipart and starlette versions as other installs. Its own list was older and had published security advisories.
- pypdf, which reads PDFs in the Library, is raised to 7.x (CVE-2026-150312): a specially made PDF could use up the memory of the machine. A few PDFs that do not follow the PDF standard can no longer be read; the Library now says so and what to do. Reading a large PDF no longer holds up other requests.
