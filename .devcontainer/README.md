# Quote-to-Policy in Codespaces

The website starts by itself on port **8000**, and a browser tab opens when it is ready.

- Did the tab not open? Open the **PORTS** tab at the bottom and click the globe icon next to port 8000.
- Start over with fresh demo data: stop the site (Ctrl+C in its terminal), then run
  `cd part4_application && bash scripts/reset_demo.sh && bash ../.devcontainer/start.sh`
- Run the tests: `cd part4_application && python -m pytest -v tests`
- The website runs in the terminal named "postAttachCommand"; keep it open. To start it again: `bash .devcontainer/start.sh`

The first start builds the database and trains the models, which takes a few minutes.
This codespace uses your account's free monthly Codespaces hours. Stop or delete it when you are done
(github.com/codespaces).
