# Asset-Evaluation-Master
This is the project repository for our Software Engineering Practice course 2026 summer. It implements an asset evaluation agent and was developed collaboratively by the two of us.

## Second-hand platform search

The `xianyu-image-workflow/` module currently implements the first platform adapter: Qwen image recognition followed by direct Xianyu keyword search. Platform plugins and browser providers are maintained inside this repository without npm dependencies; the default Provider speaks the compatible Browser Bridge daemon protocol through Node's built-in `fetch`.

See `xianyu-image-workflow/docs/完整集成与使用指南.md` for setup and integration details.
