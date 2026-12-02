# pcb-tricolor-forge

Turn a color illustration into a manufacturable **decorative PCB** (ENIG gold + black soldermask + white silkscreen).
An image model (ByteDance Seedream via Volcengine Ark, the model behind Doubao) redraws the art into a strict
three-color reference; this tool then forces every pixel onto the palette and produces board geometry, an
EasyEDA Pro (JLCEDA) script and Gerbers. Ships as an **Agent Skill**, an **MCP server** and a **CLI**.

> Unofficial. Not affiliated with JLCPCB/EasyEDA or ByteDance.

| Color | RGB | On the PCB |
|---|---|---|
| Gold | 199,141,70 | copper ∩ soldermask opening, ENIG |
| White | 255,255,255 | silkscreen |
| Black | 0,0,0 | soldermask (nothing drawn) |

## Why two steps

Local quantization alone turns dark saturated areas (blue hair, clothes) into black and the figure disappears.
The image model alone always leaves anti-aliasing, gradients and shadows. So: **the model does semantic
recoloring, local code guarantees exact three colors** and reports measurable checks.

## Install

```bash
pip install -e ".[mcp]"      # core needs only numpy + Pillow
export ARK_API_KEY=...       # Volcengine Ark key; enable the Seedream model in the console first
```

## CLI

```bash
pcbforge plan  --out work/plan.json
pcbforge gen   --in art.png --out work --plan work/plan.json --dry-run
pcbforge gen   --in art.png --out work --plan work/plan.json -n 2
pcbforge quant --in work/gen/best.png --out work/tri --width 100
pcbforge board --in work/tri/tricolor.png --out work/board --width 100 --hole-d 2 --hole-x 50 --hole-y 4
pcbforge eda push --script work/board/create_in_eda.bridge.js     # needs the "Run API Gateway" extension
```

Providers: `ark` (official API, default, no watermark), `handoff` (you generate in Doubao manually, zero cost),
`browser` (experimental, off by default, may violate Doubao's ToS, output is watermarked).

## MCP

```json
{ "mcpServers": { "pcbforge": { "command": "pcbforge-mcp", "env": { "ARK_API_KEY": "..." } } } }
```

Claude Code: `claude mcp add pcbforge -e ARK_API_KEY=... -- pcbforge-mcp`

## Verification levels

1 local geometry (`checks.json`) · 2 script structure (`node tools/mock_eda.mjs`) · 3 live EDA · 4 Gerber
(direct-from-geometry + independent parser, not an EDA-native export) · 5 fab DFM. Don't call a board
"ready to order" without levels 3–5.

Not yet verified against real services: live Ark calls, the browser mode, `eda push` on a real EDA instance,
and the NPTH pad call. See the Chinese README for details. AGPL-3.0-or-later licensed.
