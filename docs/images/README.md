# Diagrams of the Maintainer Guide

The figures in both maintainer guides are rendered from the Mermaid sources in [`src/`](src/). The summary, [`MAINTAINER_GUIDE.md`](../../MAINTAINER_GUIDE.md), shows the SVG files of this folder. The full Word guide, [`MAINTAINER_GUIDE.docx`](../../MAINTAINER_GUIDE.docx), contains PNG copies of the same diagrams.

| File | What it is |
|---|---|
| `src/NN-name.mmd` | **Master copy** of each diagram (Mermaid source). Edit these. |
| `NN-name.svg` | Rendered image, shown in `MAINTAINER_GUIDE.md`. Regenerate it after editing the source. |
| `mermaid-config.json` | Shared look: theme, font, colours, label wrapping. Use it for every render. |

After changing a `.mmd` file, re-render its SVG here, export a PNG of it, and replace the picture in the Word guide (right-click it, **Change Picture**). Appendix D of the Word guide lists which file each figure comes from.

## Re-render a diagram

**Option 1: Mermaid Live Editor (no installation).**

1. Open <https://mermaid.live>.
2. Paste the contents of `mermaid-config.json` into the **Config** tab.
3. Paste the `.mmd` source into the **Code** tab.
4. Download the result as **SVG** and save it here under the same name, for example `03-pipeline-run.svg`.
5. For the Word guide, also download it as **PNG**.

> **Note:** The diagrams describe the project's architecture only, with no credentials or personal data. Do not paste anything secret into an online tool.

**Option 2: Mermaid CLI (needs Node.js).**

```bash
npx -p @mermaid-js/mermaid-cli mmdc -c docs/images/mermaid-config.json \
    -i docs/images/src/03-pipeline-run.mmd -o docs/images/03-pipeline-run.svg
```

Run it from the repository root. Repeat for each changed file. For the Word guide, run it again with `-o <name>.png -s 3` to get a sharp PNG (`-s 3` renders at three times the size).

The current SVGs were rendered with Mermaid 11.17.2 and the config above, with `htmlLabels` off. That produces plain SVG text, which displays the same in GitHub and VS Code. The PNGs in the Word guide were rendered from these SVGs at three times their size.

## Colour key

| Colour | Meaning |
|---|---|
| Blue | Literature search and filtering |
| Amber | Article files and full-text sources |
| Purple | Language model (GPU) |
| Green | Files the projects produce or read |
| Red | A person decides or reviews |
| Light blue | Database |
| Grey | Website |
| White | Processing step or external service |
| Grey, dashed border | Skipped, dropped or cancelled |
