# Next experiments

The goal is a **working control change**, rather than another patched descriptor that only advertises a value.

1. **Trace the setter for PTP property `0x5010`.** Compare the successful +333 transaction with the failing +2333 transaction, then locate the native code path that returns the observed `0x2007`. Determine whether validation uses another table, a numerical bound, a mode condition, or transport behavior. Do not infer the cause from the descriptor alone.
2. **Trace the P-mode menu list.** The second 13-entry list at main-payload offset `0x68d244` was changed, yet the visible menu remained capped at +2.0 EV. Map the menu's actual source and the relationship between display options and internal exposure values.
3. **Design a narrowly scoped second patch only after both paths are understood.** Keep the official V1.6 hash gate, explicit expected bytes, length invariants, six record checks, and independent diff audit. Test acceptance and actual exposure with controlled captures and metadata before calling it a functional change.
4. **Return to 4K bitrate.** Trace the encoder rate source beyond video-mode geometry selectors, then compare matched moving clips before and after any future change. Current 74.7035 Mb/s is a one-clip baseline, not a rate-control target.
5. **Investigate recovery separately.** No V1.0 image, retail debug entry, same-version reinstall path, or physical flash-reader procedure has been verified on this B700. Any recovery claim needs direct model-specific evidence.

Evidence levels should remain explicit: offline structure, camera update-screen report, USB readback, menu behavior, and exposure in captured images are different claims. A new firmware image must not be called “working” from an offline checksum or descriptor alone.
