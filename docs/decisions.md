# Decisions

## Differs from handbook rev 1.0

To be confirmed at the Friday review. None of these touches the ICD.

| Handbook | Here | Reason | Consult |
|---|---|---|---|
| Flask API | FastAPI | S2's choice (2.2): typed schemas, generated API description | S3, S1 |
| Plain HTML, CSS, JavaScript served by Flask | TypeScript, React, Vite; still served offline by the API | Types shared with the API | S3, who owns the dashboard |
| Dashboard on port 5000 | Port 8000 | macOS AirPlay Receiver holds port 5000 | S3 |
| Other pages poll every 5 s | Machine state every 2 s, page data every 5 s | The header shows an alarm on every page | S3 |
| Not specified | Commissioning sessions are recorded but not judged | They define what healthy is | S1 |
| Not specified | Labels may not overlap; `Rig A` and `rig-a` are one machine | Protects the training data | S1, S3 |
| Code in `host/` | Logic in `edgesentinel/`, commands still in `host/` | Layers; the commands in the ICD keep working | |

## Open points

- **Repository package v1.2 was not available when this was written.** The packet codec
  follows the byte table in ICD 3.4 and matches its CRC check value and the 15 reference
  header bytes. The simulator's features follow ICD 3.3. Both still need the golden
  vectors: copy `fpga/vectors/` next to `backend/` and run the tests.
- **Merging with v1.2.** Its `host/` has modules with the same names; this one
  replaces them. S1's loaders read the old schema: compare it with
  `infrastructure/persistence/database.py` before the first campaign.
- **Fault classes** are in `domain/models.py` and must match `CLASSES` in
  `golden/config.py`.
- **Hysteresis counts** (3, 6, 8) are S2's proposal. S1 decides what counts as an alarm.
