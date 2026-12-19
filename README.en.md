# claude-token-saver

Cuts Claude Code subscription usage: heavy reading/searching goes to free models, noisy output and repeated reads are trimmed by hooks. Claude keeps all core logic and design. Unofficial; savings figures are estimates.

**Honest summary (measured on real transcripts, see `scripts/cache-report.py`):** the cache already works (98.4% hit); ~75% of weekly usage is cache reads = context size x turns, so one 2000-turn session cost about two thirds of a week. The biggest levers are short sessions (`/clear`, `/compact`) and an earlier auto-compact; `route` itself saves only a few percent. We removed blocking hooks (each block costs a whole extra turn), made the MCP version opt-in (`--with-mcp`), and rejected AST/LSP MCPs (vendor claims, no independent measurement). Details in [README.md](README.md).

**Parts:** `route` skill (`skills/route`, offloads read/search/OCR to local Qwen4 or Nvidia NIM via Free Claude Code, with automatic failover and a savings counter) + `route_guard` hook (`hooks/route_guard.py`, non-blocking: warns the user when context exceeds 250k tokens, hints `route` on explicit big-read prompts), `cache-report` (`scripts/cache-report.py`). Third-party hooks, installed with their own installers: [RTK](https://github.com/rtk-ai/rtk) (command-output compression), [read-once](https://github.com/Bande-a-Bonnot/Boucle-framework/tree/main/tools/read-once) (blocks re-reading unchanged files), built-in auto-compact (optional threshold, formula in the README), optional [caveman](https://github.com/JuliusBrussee/caveman).

**Install:** Claude Code -> [pi](https://pi.dev) (`curl -fsSL https://pi.dev/install.sh | sh`) -> [Free Claude Code](https://github.com/Alishahryar1/free-claude-code) with an Nvidia key from <https://build.nvidia.com/settings/api-keys> -> `python3 install.py` -> RTK / read-once per their READMEs. Optional local model: `scripts/download-qwen.sh` (ISTA-DASLab/Qwen4-35B-A3B-GSQ-RCO-GGUF @ `5ad37d06`, IQ3_XXS, llama.cpp b13146, ~57 GB, 12 GB VRAM) and set `qwen_start_cmd` in `~/.config/route/config.json`. Full steps (Russian): [README.md](README.md).

**Extras:** `mcp/route_mcp.py` (the same `route` as an MCP tool `route_delegate`; opt-in via `install.py --with-mcp`) (trim-2 proxy launcher was removed: independent research found aggressive compression can lower task success). MCP delegation idea from caveman (Apache-2.0), code written fresh.

MIT licensed.
