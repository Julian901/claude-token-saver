# claude-token-saver

Cuts Claude Code subscription usage: heavy reading/searching goes to free models, noisy output and repeated reads are trimmed by hooks. Claude keeps all core logic and design. Unofficial; savings figures are estimates.

**Parts:** `route` skill (`skills/route`, offloads read/search/OCR to local Qwen4 or Nvidia NIM via Free Claude Code, with automatic failover and a savings counter) + `route_guard` hook (`hooks/route_guard.py`, blocks broad `grep -r`/read sprees and points to `route`). Third-party hooks, installed with their own installers: [RTK](https://github.com/rtk-ai/rtk) (command-output compression), [read-once](https://github.com/Bande-a-Bonnot/Boucle-framework/tree/main/tools/read-once) (blocks re-reading unchanged files), built-in auto-compact (set to 70%), optional [caveman](https://github.com/JuliusBrussee/caveman).

**Install:** Claude Code -> [pi](https://pi.dev) (`curl -fsSL https://pi.dev/install.sh | sh`) -> [Free Claude Code](https://github.com/Alishahryar1/free-claude-code) with an Nvidia key from <https://build.nvidia.com/settings/api-keys> -> `python3 install.py` -> RTK / read-once per their READMEs. Optional local model: `scripts/download-qwen.sh` (ISTA-DASLab/Qwen4-35B-A3B-GSQ-RCO-GGUF @ `5ad37d06`, IQ3_XXS, llama.cpp b13146, ~57 GB, 12 GB VRAM) and set `qwen_start_cmd` in `~/.config/route/config.json`. Full steps (Russian): [README.md](README.md).

**Extras:** `mcp/route_mcp.py` (the same `route` as a native MCP tool `route_delegate`, registered by `install.py`) and `scripts/claude-trim.sh` (optional: runs `claude` through [Caveman](https://github.com/JuliusBrussee/caveman)'s local proxy with the trim-2 line-selection model; offline benchmark reproduced -85.7% wire tokens, claimed -42.9% session cost not re-verified; terminal only, not end-to-end tested here). MCP delegation idea from caveman (Apache-2.0), code written fresh.

MIT licensed.
