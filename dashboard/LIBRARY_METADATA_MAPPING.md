# Carolina Biblioteca metadata mapping

| Collection | Primary files | Metadata | Indexed detail |
| --- | ---: | --- | --- |
| Photos | 1,268 | `carolina_metadata.csv`, `carolina_analysis.csv` | Dimensions and descriptions matched by full numeric ID, including carousel child ID and original extension |
| Reels | 153 | `carolina-reels/metadata.csv`, `transcripts/*.txt` | Technical fields, original Instagram URL, 140 nonempty linked transcripts |
| Shorts | 28 | adjacent `.info.json` | Title, description, dimensions, duration, original URL when present |
| YouTube | 12 | adjacent `.info.json` | Same as Shorts; incomplete download excluded |

Local validation matched metadata and descriptions to all 1,268 photographs. The analysis CSV has 2,527 rows, including historical or renamed entries; it is not itself a count of present files. Source metadata is read, never rewritten. Future ingestion should retain full source records and conflict diagnostics. Historical engagement figures in source JSON are snapshots, not live metrics.
