# AutoPy Hub 1.3.4 · Linux preview

Run the single file in a terminal with Python 3.10 or newer. The Hub opens a loopback page in your browser. Keep the terminal open. Stop it with Ctrl+C. A private address is available from the terminal with --no-browser.

## Task and signal status

An open brief with no running request no longer shows a retry warning. A long-running model request shows its pending time. Hub's drafting workflow produces model replies inside Hub. Automatic delivery to the existing Desktop or Codex session requires a separate connection.

The local signal panel distinguishes unlocked files, partial lock coverage and different lock owners. Minute includes its last sample interval and flags a failed check or a gap. These readings indicate local activity. They do not verify manager admission, delivery, or a development cycle.

## Browser update

Hub 1.3.2 fixes a rejected browser form submission seen on 1.3.1. The browser keeps same-origin information for local requests. The Hub continues to require its exact origin. The Connections panel shows the outcome in place when JavaScript is enabled. A failed check leaves the editor open. A test sends only a fresh challenge and its short instructions to the selected model. It never sends the task.

Use the new tab opened at launch. A link from an earlier Hub session will no longer work. If a 403 appears, copy any unsaved text before reopening the current address from the active Hub terminal. Avoid sharing the address.

## Web header and launch artwork

The New task heading uses the mint accent. The header crops the helix at three times its previous scale.

The white laurel and solid A on the transparent header icon are the monochrome AutoPy mark for dark backgrounds. The splash keeps the original colour artwork.

Hub 1.3.3 shows the AutoPy wreath with the five API or local model options. The logos show compatibility. They do not check account access, signal readiness or indicate endorsement. All artwork is bundled locally. See NOTICES.txt for credits.

The splash appears for 2.8 seconds on the first browser navigation to the Hub in a supported browser. Click or press Escape to dismiss. Use **View splash** in the header to reopen it until dismissed. Reduced motion, --no-splash and AUTOPY_NO_SPLASH=1 skip automatic display. A manual preview is still available.

1.3.3 uses the same task history as 1.3.0, 1.3.1 and 1.3.2. If a previous version is open, finish any running request and stop that Hub before launching 1.3.3. No change to the separate Desktop controller or Hub 1.2.1 is needed.

## Start with local models and manual handoffs

    python3 -I -B ~/Downloads/AutoPy-Hub-1.3.4-review.pyz

Save a brief. Start with a fictional example. To work in an existing app, open **Review and edit the handoff**, inspect the preview, copy it, open the app and paste. Return to the Hub and choose **Paste a reply from an AI app**. Select its source and record the answer. The website shortcuts open a blank destination without sending a brief. Your browser may use your existing login. A pasted reply is labelled manual. The Hub does not control app windows or reuse browser credentials.

Hub also checks for Ollama at 127.0.0.1 on port 11434. Its local list excludes models reported as remote. No cloud provider is enabled by default.

## Connect APIs for automated text requests

    python3 -I -B ~/Downloads/AutoPy-Hub-1.3.4-review.pyz --connect claude gemini openai mistral

Include only providers you plan to use. At startup, for each one, enter an accessible text model ID from its API console, then its API key at the hidden terminal prompt. For Gemini, omit the models/ prefix. Never put a key in a brief, in chat, in the model ID or on the command line. Web subscriptions and API access are separate here. Provider charges and data policies may apply. You can also set these optional environment variables in a trusted launcher.

| Provider | Model ID variable | Key variable |
| --- | --- | --- |
| Claude | AUTOPY_CLAUDE_MODEL | ANTHROPIC_API_KEY |
| Gemini | AUTOPY_GEMINI_MODEL | GEMINI_API_KEY |
| OpenAI | AUTOPY_OPENAI_MODEL | OPENAI_API_KEY |
| Mistral | AUTOPY_MISTRAL_MODEL | MISTRAL_API_KEY |

The sidebar shows configuration. Use **Test with a fresh code** to check a selected connection. This sends one short message with a random code and can incur an API charge. A code match confirms a reply for the requested route. Hosted model aliases can change.

Save a brief and choose the writer, reviewer and reviser. Leave a selection at **Same as draft** to reuse the writer. Hub shows the route before you submit. Check the cloud sharing box if sending to an API. One submission runs the selected sequence. The two-step button skips the revision. At the end the task awaits your review. Acceptance closes only that Hub task.

## Data and recovery

- Draft and single answer requests send the original brief. A critique includes the answer under review. Revision includes the brief, draft and critique. Automated requests do not use edits to the manual preview. Notes, local status readings, unrelated history and files stay out of model requests.
- The Hub checks for some common credential and private path patterns. This cannot identify arbitrary confidential material. Share only content approved for every selected destination.
- A held response stops the sequence. Inspect provider history before any retry. An interrupted request may already have incurred charges. A retry repeats the unconfirmed pass and continues remaining steps. There is no automatic retry or automatic provider substitution.
- The local history in ~/.local/state/autopy-hub-1.3 is separate from older versions. The database and exports contain plain text. Protect them and the private Hub address. Connection keys are held in process memory. The Hub does not intentionally store them in the database.
- The existing status panel reads local AutoPy and Watchdog information. This build does not install a scheduler, approve commands, change other installations, execute answers or publish project decisions.

## Optional verification

    python3 -I -B ~/Downloads/AutoPy-Hub-1.3.4-review.pyz --self-test

Runs isolated checks with simulated services and a temporary loopback server. No API keys needed.

    python3 -I -B ~/Downloads/AutoPy-Hub-1.3.4-review.pyz --connect claude gemini --prove-route

This second command makes up to three real, potentially billable API calls using only a synthetic example. The first model writes, the second critiques and the first revises. Add a third provider before --prove-route to use a different reviser. The test reopens temporary history, checks the recorded routes, content hashes, draft and critique references and a random marker in the final answer. It does not use saved tasks. This tests the text route only. It cannot certify answer quality or a development cycle.

## API references

- [Anthropic Messages](https://platform.claude.com/docs/en/api/messages/create)
- [Google GenerateContent](https://ai.google.dev/api/generate-content)
- [OpenAI Responses](https://developers.openai.com/api/reference/resources/responses/methods/create)
- [Mistral chat completions](https://docs.mistral.ai/api/endpoint/chat)
