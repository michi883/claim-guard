# Evidence Dataset

## Source

**Dataset:** SANS Find Evil! hackathon evidence drop — SRL-2018 Compromised APT
Attack Scenarios folder.

**Specific image:** `base-wkstn-01-c-drive.E01` (EnCase/EWF format, C: drive
image from a Windows 10 consumer workstation).

## Mount procedure

```bash
# Expose the EWF image as a raw device (volume image, no partition table —
# the NTFS filesystem starts at byte 0, so no offset is needed)
sudo ewfmount base-wkstn-01-c-drive.E01 /mnt/ewf/

# Mount the NTFS volume read-only, owned by the current user (uid/gid 1000)
sudo ntfs-3g -o ro,show_sys_files,streams_interface=windows,uid=1000,gid=1000 \
    /mnt/ewf/ewf1 /mnt/wkstn01

# Prefetch files are at:
ls /mnt/wkstn01/Windows/Prefetch/
```

The `ro` flag keeps the mount read-only at the OS layer — write attempts against
the mounted volume are rejected. Prefetch artefacts were copied out of this
read-only mount into the working evidence directory; the source image was never
writable.

## Prefetch corpus

- **Count:** 129 `.pf` files
- **Location on SIFT:** `/cases/wkstn01/prefetch/` (pre-extracted, read-only)
- **File naming convention:** `{EXECUTABLE_NAME}-{HASH8}.pf`
  where HASH8 is the 8-character uppercase hex prefetch hash

## Activity time range

Based on observed `last_run` timestamps across the corpus:
- **Earliest:** ~2018 (CHROME.EXE last ran 2018-09-05; browser stopped then)
- **Latest:** ~2021-09 (SVCHOST.EXE and others still running September 2021)

The three-year span between the browser's last use and the system's continued
background activity fits a workstation whose interactive use largely ceased in
2018 but which stayed powered and networked through 2021.

## Host profile

- **OS:** Windows 10 consumer workstation
- **AV:** McAfee antivirus (`MCUPDATE.EXE`, `MCSCRIPT_INUSE.EXE` visible in
  prefetch)
- **Browser:** Chrome (stopped in September 2018; 103 runs recorded)
- **Office:** Excel present (`EXCEL.EXE-D2B961C3.pf`)
- **Notable gap:** No `PSEXEC.EXE` prefetch file — tool either never used or its
  Prefetch entry was deleted

## Selected reference artefacts (verified during development)

| File | Executable | Hash | Run Count | Last Run (UTC) |
|------|-----------|------|-----------|----------------|
| SVCHOST.EXE-FE99AE69.pf | SVCHOST.EXE | FE99AE69 | 47 | 2021-09-15 17:49:04.230948 |
| CHROME.EXE-D999B1BA.pf | CHROME.EXE | D999B1BA | 103 | 2018-09-05 02:19:57.385188 |

Both values are ground-truth from `pyscca` parsing — not estimated or inferred.
