# CareerPilot Assistant (browser extension)

Manifest V3, source in `extension/`. It talks only to the CareerPilot server you give it.

## Install (Chromium, Chrome, Edge, Brave)

1. In CareerPilot open **Browser Extension** and create a token. It is shown once, lasts 90 days and can be revoked.
2. Open `chrome://extensions`, switch on Developer mode, choose **Load unpacked** and select the `extension/` folder.
   For a zip: `python scripts/build_extension.py` writes `dist/careerpilot-assistant-<version>.zip`; the same sources give
   the same bytes, and the script prints the SHA-256.
3. In the extension's settings enter the server address and the token. The browser asks you to allow that one server.
   An address that is not this computer must use https.

## Use

On a vacancy page, press the toolbar button, choose the candidate, then **Assess this page** (eligibility, match, pay,
missing requirements, best resume, suggested answers, whether you applied before; nothing is stored), **Save vacancy**,
**Prepare documents** (the same tailoring and checks as in the application), and on the form **Fill the form**. After you
press submit yourself, **I submitted it** records it as your report.

## What it will not do

- Press submit or any button on the page.
- Tick boxes, choose radio buttons, or answer gender, ethnicity, disability and similar questions or declarations.
- Overwrite something you typed.
- Touch CAPTCHAs, passwords or logins, or hide that it is an extension.

## Permissions

`activeTab` and `scripting` (read or fill the current page only after you open the popup), `storage` (server address and
token, kept in the browser's extension storage, not encrypted), and access to your CareerPilot server, asked for when you
connect. There is no content script running on sites in the background.

## Verification and limits

`tests/test_extension.py` loads the extension into Chromium and runs pairing, assessment, saving, document preparation
and filling on two differently built mock forms, and checks that nothing was posted. The tested copy is pre-granted the
loopback hosts, because an automated browser cannot press the toolbar button or answer the permission prompt; **the
toolbar and prompt steps have not been tested by a person**. It has not been tried on a real recruitment site. Forms
inside iframes, multi-page wizards and custom widgets that are not native inputs are not filled. **Firefox: not tested.**
The sources avoid Chromium-only APIs (no service worker is needed) and declare a Gecko ID, so loading it with
`about:debugging` is the next step.
