## Summary

<!-- Describe what changed and why. -->

## Halo OG Fidelity & Vision Checklist

- [ ] **Original Xbox baseline preserved:** Stock 30 Hz simulation, rules, menus, fonts, HUD, and 480p pixels are unchanged (or any intentional departure is an opt-in setting defaulted to stock Xbox).
- [ ] **No excluded OpenCE scope:** No PC-style menus, server browser, chat/ballot UI, non-OG visual re-interpretations (bloom, modern per-pixel shadows, HDR, reversed-Z, raised pools), online co-op, or upstream protocol tracking.
- [ ] **Cross-platform & Metal parity:** If rendering, shaders, or build configuration changed, native Metal parity and the 260-byte `nv2a_pixel_shader_key` ABI are verified (and `HALO_RELEASE` parity is preserved across platforms).
- [ ] **Upstream provenance recorded:** If porting from OpenCE / `halo-1` / `decomp`, upstream commit SHA(s), licence era (CC0 vs AGPL), and adaptations are recorded in `docs/xbox-fidelity.md`.
- [ ] **Validation & gaps stated honestly:** Checks run are listed below, and untested platforms/hardware are explicitly called out.

## Validation

- **Run:**
- **Not tested:**
