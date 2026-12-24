# Periodic clock contract — 2026-12-25 JST

Base 5048e033b547bad36d4df40d9bb5155f274d9df6. This is a narrow numerical/API correctness change, not a claim of a continuous visual seam, physically simulated weather, or a full resource guard.

- One binary64 phase drives cloud, weather and fog time. Python finite real scalars only; booleans, arrays, complex and string coercion are rejected. In-cycle ordinary Python float renders retain the existing arithmetic. Outside the period, remainder precedes division to prevent overflow. Exact cycle endpoints match.
- The frame count is max(1, round(duration * fps)); the nominal sampling period is count/fps rather than the requested duration when rounding is needed. The reported duration is explicitly nominal, not a guarantee of codec time-base precision. Independent actual GIF .15 s at 24 fps has 4 nominal frames and .17 s quantized delay; MP4 .43 s at 10fps has four frames and .4 s verified duration. Frame-time list capped at 1,000,000 entries, not a full CPU/disk limit.
- Independent actual all-six preset comparisons at five ordinary timestamps: raw exact. Mixed weather test at six ordinary timestamps: raw exact. 10,000 binary64 extreme positive/negative phase cases, maximum cyclic error 1.2904e-16 versus exact rational arithmetic. Endpoint0/period same images all six. NumPy scalar inputs now intentionally normalize to binary64; old NumPy dtype-specific rendering not claimed identical.
- Important negative finding: at 32×48, nextafter(6,0) vs zero raw MAE golden .014389, dawn .037912, storm .004271, alpine .036131, crimson .048564, winter .004076. Old endpoint test alone cannot detect this. Stretch-specific lattice periods are not matched to the world-space drift. No fix to cloud shapes, stretch or drift was made.

Worst three remaining faults, worst first:
1. Genuine left-limit discontinuity in clouds/fog, across all six presets.
2. Stylized layered procedural appearance has not been validated against actual meteorological photography.
3. Overall CPU/disk resource budget and codec-specific timestamp behavior remain separate issues.

Timing: about 10 minutes of root development plus independent numerical/render QA; no new dependencies or fees. Tests do not require network. Actual local non-socket tests include real FFmpeg exports. No independent human artistic pass claimed.
