# Research: Is it safe to move off the yanked pyubx2 1.3.0 / pyrtcm 1.1.12 / pynmeagps 1.1.4, and what should the floors be?

> **Resolved: 2026-12-21** · Ticket [#323](https://github.com/rodenj1/sp-rtk-base/issues/323) · Type: research (AFK)
> **Verdict: Yes, it's safe. Bump the lock to pyubx2 1.4.3 / pyrtcm 1.2.4 / pynmeagps 1.2.2 and raise the floors to `pyubx2>=1.4.3` and `pyrtcm>=1.2.4`. pynmeagps stays transitive.** The yanks are routine housekeeping: upstream marks almost every older release "obsolete" on a rolling basis. They are not bug or protocol yanks. Nothing we use from the config-key database changed: all 525 keys we reference encode and decode byte-for-byte the same on both versions. The bump needs **two small code changes** to keep main green. (1) Three #285 regression tests use GLONASS slot 25 as their "unmappable" cell, and pyrtcm 1.2.4 now maps slot 25, so they fail. Move them to slot 30. (2) `pyright src` reports 8 new errors because pyubx2's `UBXReader.read()` return type now includes `str`. Add `not isinstance(parsed, str)` at 4 sites. The #286 skip-unmappable workaround is still needed and still correct. Unit tests plus a short bench smoke on one base are enough. A full hardware test campaign isn't needed.

---

## 1. Question (from the ticket)

`uv.lock` on main (`b9ca601`) pins three semuconsulting packages that have since been yanked on PyPI with the reason "obsolete":

| Package | Locked | Latest | Pulled in by |
|---|---|---|---|
| pyubx2 | 1.3.0 (yanked) | 1.4.3 | direct (`pyubx2>=1.2.43`) |
| pyrtcm | 1.1.12 (yanked) | 1.2.4 | direct (`pyrtcm>=1.1.12`) + pyubx2 |
| pynmeagps | 1.1.4 (yanked) | 1.2.2 | pyrtcm, pyubx2 |

Fresh Pi installs (`pip`) skip yanked releases and resolve the latest versions, while CI tests the lock. CI and the field therefore run different parser versions. Existing Pis keep what they first installed. The ticket asks: why were these versions yanked, did anything break for what we call (UBXMessage/UBXReader, the config DB, RTCMReader/`parse_msm`, MSM PRN handling and #285/#286), did the F9P/X20P keys change, what is the minimum Python, and which floors and how much testing are needed.

---

## 2. Why each version was yanked: housekeeping, not defects

PyPI JSON for each project lists a yank flag and a reason for every release ([pyubx2](https://pypi.org/pypi/pyubx2/json), [pyrtcm](https://pypi.org/pypi/pyrtcm/json), [pynmeagps](https://pypi.org/pypi/pynmeagps/json)). Read on 2026-12-21:

| Package | Releases yanked | Reason on our locked version | Non-obsolete yank reasons in the whole history | Oldest *un*-yanked release |
|---|---|---|---|---|
| pyubx2 | every release up to and including 1.3.8 (~120) | 1.3.0: `obsolete` | 1.2.54: "incorrect fix - corrected in 1.2.55". Early 0.x: "Deprecated" | 1.3.9 (2026-10-19) |
| pyrtcm | every release up to and including 1.1.12 | 1.1.12: `obsolete` | 1.1.3: "error in 1302 message processing" | 1.2.0 (2026-07-14) |
| pynmeagps | every release up to and including 1.1.6 | 1.1.4: `obsolete` | 1.0.47: "Conda build issue" | 1.1.7 (2026-08-10) |

- The author yanks old releases on a rolling basis. Only the last ~5 releases of each package stay installable. The cut-off for all three lines up with a coordinated release on 2026-10-19 (pyubx2 1.3.9, pyrtcm 1.2.1, pynmeagps 1.1.8).
- The few releases yanked because of a real defect say so in the reason ("incorrect fix", "error in 1302…"). Our three versions just say `obsolete`.
- No upstream issue or README text explains the policy. A GitHub issue search for "yank" across `org:semuconsulting` returned 0 hits. So the policy is inferred from the PyPI data above, not documented.
- **Consequence:** whatever floor we pick will itself be yanked within weeks to months. That's harmless. pip only refuses a yanked release when something else is available, and it still honours an exact `==` pin ([PEP 592](https://peps.python.org/pep-0592/)). A `>=` floor that points at a yanked version still resolves to the newest release. What matters is that the floor guarantees the minimum behaviour we tested.

What actually changed between the locked and latest versions, from the upstream release notes at the release tags ([pyubx2 `v1.4.3` @ f306c3b](https://github.com/semuconsulting/pyubx2/blob/v1.4.3/RELEASE_NOTES.md), [pyrtcm `v1.2.4` @ 205a717](https://github.com/semuconsulting/pyrtcm/blob/v1.2.4/RELEASE_NOTES.md), [pynmeagps `v1.2.2` @ 1a3e077](https://github.com/semuconsulting/pynmeagps/blob/v1.2.2/RELEASE_NOTES.md)):

| Release | Change | Relevant to us? |
|---|---|---|
| pyubx2 1.3.1 | Fix spurious type validation in `X` CFG-VALGET attributes ([#204](https://github.com/semuconsulting/pyubx2/issues/204)) | Bug fix in our readback path. Harmless. |
| pyubx2 1.3.2–1.3.5, 1.3.8 | NAV-DAHEADING, ZED-X20P/X20D keys, F11/M11 GEOFENCE keys | Only adds keys/messages |
| pyubx2 1.3.6 | `UBXReader(msgfilter=…)`. `parsing` becomes `PARSE_NONE/FULL/META` (0/1/2), and `PARSE_META` returns a `str` | Default `PARSE_FULL` = 1 = the old `True`. **Changes the typed return of `read()`** (see §3.3) |
| pyubx2 1.3.7 | ZED-X20 HPG 2.11 keys. Notes that "CFG-NAVCOR-ENABLE_HOST removed" (a firmware note. The key is still in the DB, and we don't use it) | No |
| pyubx2 1.3.9 / 1.4.0 | Internal refactor ("no functional changes"). RXM-PMP userData reshaped. GAL OSNMA MGA | No (we don't use RXM-PMP) |
| pyubx2 1.4.1 | Alternative MON-RF payload ([#216](https://github.com/semuconsulting/pyubx2/issues/216)). Python 3.10 dropped from upstream CI | MON-RF `reserved0` is split into `msgSource`. We don't read MON-RF fields |
| pyubx2 1.4.2 | X20P HPG 2.12 keys. Requires pynmeagps ≥1.2.1 / pyrtcm ≥1.2.4 | Sets transitive floors |
| pyubx2 1.4.3 (2026-12-20) | ~67% faster parsing. Payload type constants are now `(type, size)` tuples, and `ubxtypes_core` constants were renamed (`L`→`L1`, `SCALn`→`E1_Nn`, …). Reverse key lookup | "No change in API", per upstream. We import none of those internals (§3.1) |
| pyrtcm 1.2.0 | `msgfilter`, `PARSE_*` levels | No |
| pyrtcm 1.2.2 | Fix MSM2 DF420 definition typo | No (we read MSM4/MSM7) |
| pyrtcm 1.2.3 | ~70% faster parsing | Covered by the tests in §6 |
| pyrtcm 1.2.4 (2026-12-14) | **"Extend GLONASS PRN mapping - fixes error where PRN > 25 would print as 'N/A'"** ([PR #99](https://github.com/semuconsulting/pyrtcm/pull/99), [commit 09eb092](https://github.com/semuconsulting/pyrtcm/commit/09eb092ed9)) | **Yes, this is the #285 code path** (§4) |
| pynmeagps 1.1.5–1.2.2 | Quectel PQTM msgs, ALC fix, `readline()` buffer limit ([#102](https://github.com/semuconsulting/pynmeagps/issues/102)), dechunk CRLF fix ([#104](https://github.com/semuconsulting/pynmeagps/issues/104)), ~25% faster, PUBX SVSTATUS2, `utc2wnotow` edge-case fix | Only used indirectly, by UBXReader when NMEA shares the stream. No API we call directly |

---

## 3. API and behaviour changes for what we call (pyubx2)

### 3.1 What we import

On `origin/main @ b9ca601`:
- `services/drivers/ublox.py` imports `POLL, SET, UBXMessage, UBXReader`.
- `cli/config_audit.py` imports `UBX_CONFIG_DATABASE, UBXMessage, UBXReader`.
- The tests import `GET/POLL/SET/UBXMessage/UBXReader` and `pyubx2.ubxtypes_configdb.UBX_CONFIG_DATABASE`.

**Nothing imports `ubxtypes_core`, `ubxhelpers`, or the payload dictionaries.** `UBX_PAYLOADS_GET` only appears in a comment. That matters, because the helper signatures did change (sdist diff):
- `bytes2val(valb, att)` became `bytes2val(valb, typ, siz)`.
- `val2bytes(val, att)` became `val2bytes(val, typ, siz)`.
- `val2signmag` and `val2twoscomp` now take `bits`.
- The type constants were renamed, as listed in §2.

The public methods we call keep their signatures: `config_set(layers, transaction, cfgData)`, `config_poll(layer, position, keys)`, `config_del(layers, transaction, keys)`, `serialize()`, `UBXReader(stream, protfilter=…, quitonerror=…)`, `UBXReader.parse()`. `UBXMessage(..., parsebitfield=…)` still exists ([ubxmessage.py @ v1.4.3](https://github.com/semuconsulting/pyubx2/blob/v1.4.3/src/pyubx2/ubxmessage.py)).

### 3.2 `UBX_CONFIG_DATABASE` shape unchanged

It is still `name → (keyID:int, type:str)` with the same `"U001"`-style type strings. The renamed constant `L1 = "L001"` has the same value as the old `L = "L001"`. So the tuple-unpacking in `tests/unit/ublox_sim.py`, `tests/fixtures/simulated_ublox.py` and `config_audit.get_keys_for_group()` works unchanged.

### 3.3 One static-typing break: `UBXReader.read()` may now return `str`

From 1.3.6 the inferred return type is `tuple[bytes | None, UBXMessage | NMEAMessage | RTCMMessage | str | None]`. At 1.3.0 it had no `str` ([ubxreader.py @ v1.4.3 L170-185](https://github.com/semuconsulting/pyubx2/blob/v1.4.3/src/pyubx2/ubxreader.py#L170-L185) vs [@ v1.3.0](https://github.com/semuconsulting/pyubx2/blob/v1.3.0/src/pyubx2/ubxreader.py#L146-L160)). The `str` only appears under `PARSE_META`, which we never use, so **nothing changes at runtime**. But pyright strict (a CI step: `uv run pyright src`) infers the type from pyubx2's source and reports **8 errors**: `Cannot access attribute "identity" for class "str"`, at 4 `hasattr(parsed, "identity")` sites in `ublox.py` (lines 1407, 1969, 2335, 2718).

Fix (verified in scratch): `if parsed is not None and not isinstance(parsed, str) and hasattr(parsed, "identity"):` at the 4 sites. Result: pyright `0 errors`, and 932 driver/baud/survey/gps/console/device unit tests pass. Don't use `isinstance(parsed, UBXMessage)`, because the unit tests feed `SimpleNamespace` stand-ins. mypy is unaffected (the import has `# type: ignore[import-untyped]`).

---

## 4. pyrtcm `RTCMReader` / `parse_msm` and the #285 / #286 workaround

**What changed.** `GLONASS_PRN_MAP` grew from slots 1–24 to 1–29:
- [rtcmtables.py @ v1.1.12 L38](https://github.com/semuconsulting/pyrtcm/blob/v1.1.12/src/pyrtcm/rtcmtables.py#L38): `range(1, 25)`
- [@ v1.2.4 L105](https://github.com/semuconsulting/pyrtcm/blob/v1.2.4/src/pyrtcm/rtcmtables.py#L105): `range(1, 30)`

The other PRN maps didn't change:
- GPS/BeiDou 1–63 (64 → `N/A`)
- Galileo 1–50 plus `GIOVE-A`/`GIOVE-B` at 51/52
- QZSS 1–10
- SBAS 1–39
- NavIC 1–14

The `parse_msm` signature and the cell dict keys (`CELLPRN`, `CELLSIG`, `DF403`/`DF408`) are unchanged.

**Measured** (our own `tests/unit/msm_frames.msm_frame` encoder, every satellite slot 1–64 × MSM4/MSM7 for GPS/GLONASS/Galileo/QZSS/BeiDou, run through `parse_msm` and `MsmSnapshotAssembler._decode` in both environments):
- The only difference anywhere is GLONASS (1084/1087) slots 25–29. They used to come back as `'N/A'` and be skipped by #286. They now come back as `'025'…'029'` and count as satellites.
- Slots 30–64 are still `'N/A'`.
- All other constellations and slots decode identically, including C/N0 values.

**Is the #286 workaround still needed?** Yes. pyrtcm still returns placeholders for GLONASS 30–64, GPS/BeiDou 64, QZSS > 10, and Galileo 51/52 (`GIOVE-*`). The `int(cell["CELLPRN"])` guard in `msm.py` is still the right defence, and the 1.2.4 change needs no code change in `msm.py`.

**Is it still correct?** Yes, and slightly better. #285 never recorded which constellation produced the `'N/A'` cells on imperial-base. The ticket only suggested logging it. If they were GLONASS slots 25–29, pyrtcm 1.2.4 now counts those satellites instead of dropping them, which is the outcome #286 explicitly accepted giving up ("a skipped satellite isn't counted" — [PR #286](https://github.com/rodenj1/sp-rtk-base/pull/286)). Effect: up to +5 GLONASS satellites in `usable_satellites` on a base that sees them. That isn't a regression.

**Tests that break, and the fix.** Three tests in `tests/unit/test_signal_quality_relay.py` use GLONASS **slot 25** as their "unmappable" example. On 1.2.4 it maps, so they fail:
- `test_a_cell_pyrtcm_cannot_map_to_a_satellite_is_skipped[1084-valid0-25]`
- `test_an_msm_whose_only_cell_is_unmappable_still_closes_the_epoch`
- `test_a_skipped_cell_is_logged_at_debug_with_its_message_and_signal`

Changing `25` → `30` in those three places, and "above 24" → "above 29" in the comment, makes all 22 tests in the file pass on **both** the old and the new lock (verified in scratch).

---

## 5. Config key database: F9P / ZED-X20P keys

Method: downloaded both sdists from PyPI into separate empty scratch dirs. Parsed `ubxtypes_configdb.py` + `ubxtypes_core.py` **statically** (regex, no import). Matched against every `CFG_*` name and prefix in `src/`, `tests/` and `tools/` on `origin/main` (142 tokens: exact keys plus the prefixes config_audit groups by, e.g. `CFG_TMODE_`, `CFG_MSGOUT_RTCM_`, `CFG_SIGNAL_`). The dynamically built `CFG_MSGOUT_RTCM_3X_TYPE{n}_{port}` keys fall under the `CFG_MSGOUT_RTCM_` prefix.

| | pyubx2 1.3.0 | pyubx2 1.4.3 |
|---|---|---|
| Keys in DB | 1268 | 1353 |
| Removed keys | — | **0** |
| Keys whose keyID or type changed | — | **0** |
| Added keys | — | 85 |

- **Every exact key the apply/audit path uses** has the same keyID and type in both versions. That covers TMODE (mode, ECEF/LLH + HP, FIXED_POS_ACC, SVIN_MIN_DUR, SVIN_ACC_LIMIT), RATE, NAVSPG (DYNMODEL, FIXMODE, INFIL_MINELEV, UTCSTANDARD), SIGNAL_*_ENA incl. BDS_B2, SPI_ENABLED, UART1/2 baud and in/out protocol, USB protocol, and MSGOUT RTCM/UBX per port.
- The 13 added keys that fall inside our audit prefixes are: `CFG_I2C_PULL_UPS_DISABLED`, `CFG_NAVHPG_CORR_CONV_OSR`, `CFG_NAVSPG_DAHEADING_OFFSET`, `CFG_PM_AUTOSAVEPERIOD/POSRETRYPERIOD/SELECTIVE_L5`, `CFG_RTCM_DF028_OUT`, `CFG_RTCM_MSM_OUT_RANGERATE_SIGN`, `CFG_SEC_COM_SIGN_RATE/SCHEME`, `CFG_SIGNAL_LBAND_ENA/LBAND_PMP_ENA/QZSS_L1CB_ENA`. **Effect:** `sp-rtk-base-gps-audit` lists these extra keys in its groups. On an F9P they'll just fail to read (the audit already tolerates that via `ram_read_ok`). Cosmetic only.
- **Byte-level check** (run through each uv env's own interpreter). For all 525 DB keys matching our names/prefixes, the bytes are **identical** in both versions for:
  - `config_set` by name (layer 5) and by keyID (layer 1)
  - `config_poll`
  - `config_del`
  - a parsed CFG-VALGET reply

  Decoding synthetic payloads for NAV-PVT (including the pre-scaled lat/lon/pDOP/headMot that `_parse_nav_pvt` relies on), NAV-SVIN, NAV-HPPOSECEF, NAV-HPPOSLLH, NAV-STATUS, NAV-SAT, NAV-SIG, CFG-GNSS, MON-VER, MON-COMMS, RXM-RTCM and ACK-ACK/NAK also gives identical results. Encoding CFG-RST, CFG-CFG and the MON-VER/MON-COMMS/NAV-SVIN/CFG-GNSS polls gives identical bytes. The only decode difference is MON-RF (`reserved0` split, adding `msgSource`, from 1.4.1), which we don't read.

---

## 6. Local test evidence

A throwaway copy of `origin/main @ b9ca601` (`git archive`, no checkout touched) at `~/.hermes/cache/scratch/r323/`. The baseline is a second, unmodified copy. Python 3.10.20 (the CI matrix floor). Commands follow CI: `uv sync --locked --all-extras`, `uv run pytest tests/unit`.

**Lock change** (`uv lock -P pyubx2 -P pyrtcm -P pynmeagps`): `Resolved 137 packages`. Only these three entries changed (version, sdist and wheel URL/hash). No other package moved and no new packages were added:

```
Updated pynmeagps v1.1.4 -> v1.2.2
Updated pyrtcm v1.1.12 -> v1.2.4
Updated pyubx2 v1.3.0 -> v1.4.3
```

| Check | Baseline lock (1.3.0 / 1.1.12 / 1.1.4) | Bumped lock (1.4.3 / 1.2.4 / 1.2.2) |
|---|---|---|
| `pytest tests/unit` | **3683 passed**, 1 xfailed, cov 96.01% | **3680 passed, 3 failed**, 1 xfailed, cov 96.01% |
| Failures | — | the 3 GLONASS-slot-25 tests in §4 (all caused by the bump, and expected) |
| …with the §4 test fix | 22/22 in that file | 22/22 in that file |
| `ruff check .` | — | clean |
| `mypy src` | — | `Success: no issues found in 154 source files` |
| `pyright src` (strict, CI) | **0 errors** | **8 errors** (§3.3) → 0 with the 4-site fix |

---

## 7. Minimum Python

All three latest releases declare `requires_python >=3.10` on PyPI ([pyubx2 1.4.3](https://pypi.org/pypi/pyubx2/1.4.3/json), [pyrtcm 1.2.4](https://pypi.org/pypi/pyrtcm/1.2.4/json), [pynmeagps 1.2.2](https://pypi.org/pypi/pynmeagps/1.2.2/json)). That matches our `requires-python = ">=3.10"`.

Caveat: upstream stopped *testing* on 3.10 (pyubx2 1.4.1, pyrtcm 1.2.2, pynmeagps 1.1.9 notes: "will continue to work under 3.10 until otherwise advised"). Our CI matrix still covers 3.10, and the run above was on 3.10. A future upstream release may raise the minimum to 3.11. If that happens, uv/pip will simply resolve an older release for 3.10 hosts.

---

## 8. Recommendation

1. **pyproject floors:**
   ```toml
   "pyrtcm>=1.2.4",   # GLONASS slots 25–29 mapped; our MSM tests pin this behaviour
   "pyubx2>=1.4.3",   # tested version; itself requires pyrtcm>=1.2.4, pynmeagps>=1.2.1
   ```
   - **Why not the lowest un-yanked releases** (pyubx2 1.3.9 / pyrtcm 1.2.0)? They would let a fresh or upgraded Pi combine pyrtcm < 1.2.4 with tests written for ≥ 1.2.4. A floor should be the version CI actually tested.
   - **Why no direct pynmeagps floor?** We never import it, and pyubx2 1.4.3 already forces `pynmeagps>=1.2.1` ([PyPI requires_dist](https://pypi.org/pypi/pyubx2/1.4.3/json)). Add `pynmeagps>=1.2.1` to the transitive-floor block only if you want it explicit. 1.2.2 only fixes `utc2wnotow` edge cases, which we don't call.
   - These floors will themselves be yanked as "obsolete" later (§2). That's harmless and doesn't need re-flooring each time.
2. **Same PR:** run `uv lock -P pyubx2 -P pyrtcm -P pynmeagps`. Then make the two code fixes: change slot 25 → 30 in the 3 tests (§4), and add the `not isinstance(parsed, str)` guard at the 4 `ublox.py` sites (§3.3). Add a CHANGELOG line noting that GLONASS slots 25–29 now count in Signal Quality.
3. **Hardware:** unit tests are enough for correctness of the config path. Every CFG key we write or read back encodes and decodes byte-identically, and the survey-in keys and NAV-SVIN are identical. Since pyubx2 1.4.3 is one day old and is an internal performance refactor of every payload table, do a **15-minute bench smoke on one base** before tagging the release, not a field campaign:
   - `sp-rtk-base-gps-audit` (VALGET readback across layers)
   - apply the standard profile and confirm "Applied and verified"
   - start survey-in and watch NAV-SVIN progress
   - watch Signal Quality for a few epochs with GLONASS visible

   These exercise real mixed UBX/NMEA/RTCM streams through `UBXReader`, which the synthetic checks here don't. This is low risk anyway: any Pi installed fresh with pip since these versions came out is already running them.
4. **To stop this recurring:** the drift came from a stale lock, not from the floors. With `lockFileMaintenance` off, Renovate never touches `uv.lock` for satisfied `>=` ranges, and it never flags yanked locks. Enabling weekly `lockFileMaintenance` (see the homelab Renovate config) would have bumped these automatically, and CI would have caught the 3 tests and the pyright errors at that point.

---

## 9. Sources

- PyPI JSON (yank flags/reasons, upload dates, `requires_python`, `requires_dist`): https://pypi.org/pypi/pyubx2/json, https://pypi.org/pypi/pyrtcm/json, https://pypi.org/pypi/pynmeagps/json (read 2026-12-21)
- Upstream release notes at tags: [pyubx2 v1.4.3](https://github.com/semuconsulting/pyubx2/blob/v1.4.3/RELEASE_NOTES.md) (commit `f306c3b`), [pyrtcm v1.2.4](https://github.com/semuconsulting/pyrtcm/blob/v1.2.4/RELEASE_NOTES.md) (`205a717`), [pynmeagps v1.2.2](https://github.com/semuconsulting/pynmeagps/blob/v1.2.2/RELEASE_NOTES.md) (`1a3e077`)
- pyrtcm GLONASS PRN map: [PR #99](https://github.com/semuconsulting/pyrtcm/pull/99), [commit 09eb092](https://github.com/semuconsulting/pyrtcm/commit/09eb092ed9), [rtcmtables.py v1.1.12](https://github.com/semuconsulting/pyrtcm/blob/v1.1.12/src/pyrtcm/rtcmtables.py) vs [v1.2.4](https://github.com/semuconsulting/pyrtcm/blob/v1.2.4/src/pyrtcm/rtcmtables.py)
- pyubx2 issues: [#204](https://github.com/semuconsulting/pyubx2/issues/204), [#216](https://github.com/semuconsulting/pyubx2/issues/216). pynmeagps [#102](https://github.com/semuconsulting/pynmeagps/issues/102), [#104](https://github.com/semuconsulting/pynmeagps/issues/104)
- PEP 592 (yanked release semantics): https://peps.python.org/pep-0592/
- sdists of pyubx2 1.3.0/1.4.3, pyrtcm 1.1.12/1.2.4 and pynmeagps 1.1.4/1.2.2 from PyPI, each unpacked into its own scratch dir and diffed. `ubxtypes_configdb.py` was parsed statically.
- sp-rtk-base `origin/main @ b9ca601`: `src/sp_rtk_base/services/drivers/ublox.py`, `cli/config_audit.py`, `services/signal_quality/msm.py`, `tests/unit/test_signal_quality_relay.py`, `tests/unit/msm_frames.py`, `.github/workflows/ci.yml`. Issue [#285](https://github.com/rodenj1/sp-rtk-base/issues/285), PR [#286](https://github.com/rodenj1/sp-rtk-base/pull/286).
- Scratch artefacts: `~/.hermes/cache/scratch/r323/` (`base-tests.log`, `new-tests.log`, `old.json`/`new.json` cross-version dumps, `tools/cfgdiff.py`, `tools/xver.py`)
